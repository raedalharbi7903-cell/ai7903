"""Actual SQLite owner/founder support persistence and sensitive-text isolation."""

import sqlite3
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.core.exceptions import APIError
from app.database.base import Base
from app.models.audit import AuditEvent
from app.models.support import SupportMessageRecord, SupportTicketRecord
from app.schemas.support import (
    SupportMessageInput,
    SupportQuery,
    SupportStatusInput,
    SupportTicketCreate,
)
from app.security.identity import VerifiedSession, principal_key
from app.services.history_mutations import AuditPolicy
from app.services.support import SupportPolicy, SupportService
from tests.test_migration_recovery import migrate

NOW = datetime(2026, 11, 5, tzinfo=UTC)
INPUT = SupportTicketCreate(
    subject="سؤال تقني", body="PRIVATE_SUPPORT_TEXT <script>example</script>"
)


def actor(subject="alice", *, mfa=False, issuer="synthetic-support", expires=None):
    return VerifiedSession(
        issuer=issuer,
        subject=subject,
        email_verified=True,
        mfa_verified=mfa,
        expires_at=expires or NOW + timedelta(hours=1),
    )


def founder():
    return actor("founder", mfa=True)


@pytest.fixture
def engine():
    database = create_engine("sqlite://")

    @event.listens_for(database, "connect")
    def foreign_keys(connection, record):
        connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(database)
    yield database
    database.dispose()


def service(session, now=NOW, *, policy=True, audit=True, binding=True):
    return SupportService(
        session,
        clock=lambda: now,
        policy=(
            SupportPolicy(
                retention_seconds=60, approval_reference="synthetic-support-only"
            )
            if policy
            else None
        ),
        audit_policy=(
            AuditPolicy(retention_seconds=3600, approval_reference="synthetic-audit")
            if audit
            else None
        ),
        founder_issuer="synthetic-support" if binding else None,
        founder_subject="founder" if binding else None,
    )


def saved(engine, identity=None):
    with Session(engine) as session:
        return service(session).create(identity or actor(), INPUT)


def counts(engine):
    with Session(engine) as session:
        return tuple(
            session.scalar(select(func.count()).select_from(model))
            for model in (SupportTicketRecord, SupportMessageRecord, AuditEvent)
        )


def detail(engine, identifier, identity=None, now=NOW):
    with Session(engine) as session:
        return service(session, now).detail(
            identity or actor(), identifier, SupportQuery()
        )


def test_create_is_real_atomic_plain_text_and_returns_minimal_owned_detail(
    engine, caplog
):
    result = saved(engine)
    assert result.ticket.status == "open"
    assert result.messages[0].body == INPUT.body
    assert result.messages[0].author == "customer"
    assert result.messages[0].ticket_id == result.ticket.id
    assert result.next_cursor is None
    assert result.ticket.expires_at == NOW + timedelta(seconds=60)
    assert counts(engine) == (1, 1, 1)
    assert "owner_key" not in result.model_dump_json()
    assert "PRIVATE_SUPPORT_TEXT" not in caplog.text
    with Session(engine) as session:
        audit = session.scalar(select(AuditEvent))
        assert audit.owner_key == principal_key(actor())
        assert audit.resource_id == str(result.ticket.id)
        assert audit.action == "support.ticket_created"
        assert "PRIVATE_SUPPORT_TEXT" not in str(vars(audit))


@pytest.mark.parametrize("other", [actor("bob"), actor(issuer="other"), founder()])
def test_other_customer_or_founder_customer_route_cannot_read_or_reply_to_ticket(
    engine, other
):
    result = saved(engine)
    for operation in ("detail", "reply"):
        with Session(engine) as session:
            with pytest.raises(APIError) as denied:
                if operation == "detail":
                    service(session).detail(other, result.ticket.id, SupportQuery())
                else:
                    service(session).reply(
                        other, result.ticket.id, SupportMessageInput(body="not allowed")
                    )
            assert denied.value.status_code == 404
    assert counts(engine) == (1, 1, 1)


def test_missing_and_foreign_identifiers_have_same_non_disclosing_error(engine):
    result = saved(engine)
    errors = []
    for identifier in (result.ticket.id, uuid4()):
        with Session(engine) as session:
            with pytest.raises(APIError) as missing:
                service(session).detail(actor("bob"), identifier, SupportQuery())
            errors.append(
                (missing.value.status_code, missing.value.code, missing.value.message)
            )
    assert errors[0] == errors[1]


def test_customer_and_founder_reply_preserve_authorship_and_fixed_expiry(engine):
    original = saved(engine)
    with Session(engine) as session:
        response = service(session, NOW + timedelta(seconds=1)).reply(
            actor(), original.ticket.id, SupportMessageInput(body="customer reply")
        )
    assert response.author == "customer"
    with Session(engine) as session:
        answer = service(session, NOW + timedelta(seconds=2)).founder_reply(
            founder(), original.ticket.id, SupportMessageInput(body="founder response")
        )
    assert answer.author == "founder"
    current = detail(engine, original.ticket.id, now=NOW + timedelta(seconds=3))
    assert current.ticket.expires_at == original.ticket.expires_at
    assert [message.body for message in current.messages] == [
        "founder response",
        "customer reply",
        INPUT.body,
    ]
    assert counts(engine) == (1, 3, 3)
    with Session(engine) as session:
        audit = session.scalar(
            select(AuditEvent).where(AuditEvent.resource_id == str(answer.id))
        )
        assert audit.owner_key == principal_key(founder())


def test_founder_management_is_actual_scope_not_a_customer_role_flag(engine):
    first = saved(engine)
    second = saved(engine, actor("bob"))
    with Session(engine) as session:
        page = service(session).founder_page(founder(), SupportQuery())
        assert {item.id for item in page.items} == {first.ticket.id, second.ticket.id}
    with Session(engine) as session:
        found = service(session).founder_detail(
            founder(), second.ticket.id, SupportQuery()
        )
        assert found.messages[0].body == INPUT.body


@pytest.mark.parametrize(
    "identity",
    [
        actor("founder"),
        actor("employee", mfa=True),
        actor("founder", mfa=True, issuer="other"),
        actor("founder", mfa=True).model_copy(update={"mfa_verified": "true"}),
    ],
)
@pytest.mark.parametrize("operation", ["page", "detail", "reply", "status"])
def test_every_founder_operation_rechecks_binding_and_mfa(engine, identity, operation):
    result = saved(engine)
    with Session(engine) as session:
        with pytest.raises(APIError) as denied:
            core = service(session)
            if operation == "page":
                core.founder_page(identity, SupportQuery())
            elif operation == "detail":
                core.founder_detail(identity, result.ticket.id, SupportQuery())
            elif operation == "reply":
                core.founder_reply(
                    identity, result.ticket.id, SupportMessageInput(body="denied")
                )
            else:
                core.set_status(
                    identity, result.ticket.id, SupportStatusInput(status="closed")
                )
        assert denied.value.status_code in {401, 403}
    assert counts(engine) == (1, 1, 1)


def test_absent_founder_binding_cannot_self_enroll_or_manage(engine):
    result = saved(engine)
    with Session(engine) as session:
        with pytest.raises(APIError) as denied:
            service(session, binding=False).founder_detail(
                founder(), result.ticket.id, SupportQuery()
            )
        assert denied.value.status_code == 403


def test_only_explicit_founder_status_change_closes_reopens_without_extending_expiry(
    engine,
):
    original = saved(engine)
    for _ in range(2):
        with Session(engine) as session:
            closed = service(session).set_status(
                founder(), original.ticket.id, SupportStatusInput(status="closed")
            )
        assert (
            closed.status == "closed"
            and closed.expires_at == original.ticket.expires_at
        )
        assert counts(engine) == (1, 1, 2)
    for identity in (actor(), founder()):
        with Session(engine) as session:
            with pytest.raises(APIError) as denied:
                writer = service(session)
                if identity.subject == "founder":
                    writer.founder_reply(
                        identity,
                        original.ticket.id,
                        SupportMessageInput(body="not reopened"),
                    )
                else:
                    writer.reply(
                        identity,
                        original.ticket.id,
                        SupportMessageInput(body="not reopened"),
                    )
            assert denied.value.status_code == 409
    with Session(engine) as session:
        opened = service(session).set_status(
            founder(), original.ticket.id, SupportStatusInput(status="open")
        )
    assert opened.status == "open" and opened.expires_at == original.ticket.expires_at
    assert counts(engine) == (1, 1, 3)


@pytest.mark.parametrize(
    "operation",
    [
        "page",
        "detail",
        "reply",
        "founder_page",
        "founder_detail",
        "founder_reply",
        "status",
    ],
)
def test_ticket_expiry_applies_to_all_customer_and_founder_operations(
    engine, operation
):
    original = saved(engine)
    with Session(engine) as session:
        core = service(session, original.ticket.expires_at)
        if operation in {"page", "founder_page"}:
            page = (
                core.page(actor(), SupportQuery())
                if operation == "page"
                else core.founder_page(founder(), SupportQuery())
            )
            assert page.items == []
        else:
            with pytest.raises(APIError) as missing:
                if operation == "detail":
                    core.detail(actor(), original.ticket.id, SupportQuery())
                elif operation == "reply":
                    core.reply(
                        actor(), original.ticket.id, SupportMessageInput(body="expired")
                    )
                elif operation == "founder_detail":
                    core.founder_detail(founder(), original.ticket.id, SupportQuery())
                elif operation == "founder_reply":
                    core.founder_reply(
                        founder(),
                        original.ticket.id,
                        SupportMessageInput(body="expired"),
                    )
                else:
                    core.set_status(
                        founder(),
                        original.ticket.id,
                        SupportStatusInput(status="closed"),
                    )
            assert missing.value.status_code == 404
    assert counts(engine) == (1, 1, 1)


def test_ticket_and_message_keyset_pagination_are_complete_without_owner_leakage(
    engine,
):
    tickets = [saved(engine) for _ in range(3)]
    saved(engine, actor("bob"))
    with Session(engine) as session:
        first = service(session).page(actor(), SupportQuery(limit=2))
    with Session(engine) as session:
        rest = service(session).page(
            actor(),
            SupportQuery(
                limit=2,
                before_created_at=first.next_cursor.created_at,
                before_id=first.next_cursor.id,
            ),
        )
    assert {item.id for item in first.items + rest.items} == {
        item.ticket.id for item in tickets
    }
    identifier = tickets[0].ticket.id
    for index in range(4):
        with Session(engine) as session:
            service(session).reply(
                actor(), identifier, SupportMessageInput(body=f"message-{index}")
            )
    collected = []
    query = SupportQuery(limit=2)
    while True:
        with Session(engine) as session:
            page = service(session).detail(actor(), identifier, query)
        collected.extend(page.messages)
        if page.next_cursor is None:
            break
        query = SupportQuery(
            limit=2,
            before_created_at=page.next_cursor.created_at,
            before_id=page.next_cursor.id,
        )
    assert len(collected) == len({item.id for item in collected}) == 5


@pytest.mark.parametrize("operation", ["create", "reply", "status"])
@pytest.mark.parametrize("failure", ["audit", "commit"])
def test_content_and_audit_failure_roll_back_every_write(
    engine, monkeypatch, operation, failure
):
    original = saved(engine) if operation != "create" else None
    before = counts(engine)
    with Session(engine) as session:
        core = service(session)

        def broken(*args):
            raise SQLAlchemyError("PRIVATE_SUPPORT_ERROR")

        if failure == "audit":
            monkeypatch.setattr(core._audit, "append", broken)
        else:
            event.listen(session, "before_commit", broken)
        try:
            with pytest.raises(SQLAlchemyError):
                if operation == "create":
                    core.create(actor(), INPUT)
                elif operation == "reply":
                    core.reply(
                        actor(),
                        original.ticket.id,
                        SupportMessageInput(body="uncommitted"),
                    )
                else:
                    core.set_status(
                        founder(),
                        original.ticket.id,
                        SupportStatusInput(status="closed"),
                    )
        finally:
            if failure == "commit":
                event.remove(session, "before_commit", broken)
    assert counts(engine) == before
    if original:
        assert detail(engine, original.ticket.id).ticket.status == "open"


@pytest.mark.parametrize("founder_mode", [False, True])
def test_identity_expiry_while_waiting_for_row_lock_cannot_append_content(
    engine, monkeypatch, founder_mode
):
    original = saved(engine)
    with Session(engine) as session:
        core = service(session)
        clock = [NOW]
        core._clock = lambda: clock[0]
        method = "founder_ticket" if founder_mode else "ticket"
        lookup = getattr(core._repository, method)

        def slow(*args, **kwargs):
            result = lookup(*args, **kwargs)
            clock[0] = NOW + timedelta(seconds=2)
            return result

        monkeypatch.setattr(core._repository, method, slow)
        identity = actor(
            "founder" if founder_mode else "alice",
            mfa=founder_mode,
            expires=NOW + timedelta(seconds=1),
        )
        with pytest.raises(APIError) as denied:
            if founder_mode:
                core.founder_reply(
                    identity, original.ticket.id, SupportMessageInput(body="expired")
                )
            else:
                core.reply(
                    identity, original.ticket.id, SupportMessageInput(body="expired")
                )
        assert denied.value.status_code == 401
    assert counts(engine) == (1, 1, 1)


def test_ticket_expiry_while_waiting_for_row_lock_cannot_be_extended(
    engine, monkeypatch
):
    original = saved(engine)
    with Session(engine) as session:
        core = service(session)
        clock = [NOW]
        core._clock = lambda: clock[0]
        lookup = core._repository.ticket

        def slow(*args, **kwargs):
            result = lookup(*args, **kwargs)
            clock[0] = original.ticket.expires_at
            return result

        monkeypatch.setattr(core._repository, "ticket", slow)
        with pytest.raises(APIError) as denied:
            core.reply(actor(), original.ticket.id, SupportMessageInput(body="late"))
        assert denied.value.status_code == 404
    assert counts(engine) == (1, 1, 1)


def test_optimistic_version_rejects_stale_close_reply_ordering(engine):
    original = saved(engine)
    with Session(engine) as first, Session(engine) as second:
        one = first.get(SupportTicketRecord, str(original.ticket.id))
        two = second.get(SupportTicketRecord, str(original.ticket.id))
        one.status = "closed"
        first.commit()
        two.updated_at = NOW + timedelta(seconds=1)
        two.version += 1
        with pytest.raises(StaleDataError):
            second.commit()
    assert detail(engine, original.ticket.id).ticket.status == "closed"


def test_database_composite_fk_prevents_cross_owner_message_attachment(engine):
    original = saved(engine)
    with Session(engine) as session:
        session.add(
            SupportMessageRecord(
                id=str(uuid4()),
                ticket_id=str(original.ticket.id),
                owner_key=principal_key(actor("bob")),
                author="customer",
                body="foreign",
                created_at=NOW,
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
    assert counts(engine) == (1, 1, 1)


@pytest.mark.parametrize("body", ["", " ", "x" * 4001, "\u0000", "\ud800", True])
def test_invalid_or_unbounded_message_text_is_rejected(body):
    with pytest.raises(ValidationError):
        SupportMessageInput(body=body)


@pytest.mark.parametrize("subject", ["", " ", "x" * 161, "a\nb", "\u0000", True])
def test_invalid_subject_is_rejected(subject):
    with pytest.raises(ValidationError):
        SupportTicketCreate(subject=subject, body="valid")


def test_client_author_owner_and_extra_status_cannot_grant_privileges(engine):
    with pytest.raises(ValidationError):
        SupportMessageInput(body="text", author="founder")
    with pytest.raises(ValidationError):
        SupportTicketCreate(subject="text", body="text", owner_key="other")
    with pytest.raises(ValidationError):
        SupportStatusInput(status="refunded")
    with pytest.raises(ValidationError):
        SupportQuery(owner_key="other")
    with Session(engine) as session:
        with pytest.raises(ValueError):
            service(session).create(actor(), INPUT.model_copy(update={"body": True}))
        with pytest.raises(ValueError):
            service(session).page(
                actor(), SupportQuery().model_copy(update={"limit": True})
            )
    assert counts(engine) == (0, 0, 0)


def test_missing_purpose_policy_audit_and_naive_clock_do_not_enable_support(engine):
    with Session(engine) as session:
        with pytest.raises(APIError) as missing:
            SupportService(session).page(actor(), SupportQuery())
        assert missing.value.status_code == 503
        with pytest.raises(APIError) as missing:
            service(session, audit=False).create(actor(), INPUT)
        assert missing.value.status_code == 503
        with pytest.raises(ValueError, match="timezone"):
            service(session, NOW.replace(tzinfo=None)).create(actor(), INPUT)
    assert counts(engine) == (0, 0, 0)


def test_support_upgrade_and_downgrade_preserve_billing_schema(tmp_path):
    path = tmp_path / "synthetic-support-migration.db"
    first = migrate(path, "upgrade", "20261105_0005")
    assert first.returncode == 0, first.stderr
    upgraded = migrate(path, "upgrade", "20261105_0006")
    assert upgraded.returncode == 0, upgraded.stderr
    with sqlite3.connect(path) as connection:
        assert connection.execute(
            "SELECT version_num FROM alembic_version"
        ).fetchone() == ("20261105_0006",)
        assert connection.execute("PRAGMA table_info(support_tickets)").fetchall()
        assert connection.execute("PRAGMA table_info(support_messages)").fetchall()
        assert connection.execute("PRAGMA table_info(billing_events)").fetchall()
    downgraded = migrate(path, "downgrade", "20261105_0005")
    assert downgraded.returncode == 0, downgraded.stderr
    with sqlite3.connect(path) as connection:
        assert not connection.execute("PRAGMA table_info(support_tickets)").fetchall()
        assert not connection.execute("PRAGMA table_info(support_messages)").fetchall()
        assert connection.execute("PRAGMA table_info(billing_events)").fetchall()
