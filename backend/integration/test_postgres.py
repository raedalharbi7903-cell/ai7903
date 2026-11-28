"""Actual PostgreSQL acceptance; explicitly run only by the owned-server harness."""

import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier, local

import pytest
from fastapi import Request
from fastapi.testclient import TestClient
from pydantic import AnyHttpUrl
from sqlalchemy import func, make_url, select, text
from sqlalchemy.exc import IntegrityError

from app.analysis.models import AnalysisResult
from app.config.settings import get_settings
from app.core.exceptions import APIError
from app.database.session import get_db_session, get_engine, get_session_factory
from app.main import create_app
from app.models.analysis_history import AnalysisHistoryRecord
from app.models.audit import AuditEvent
from app.models.billing import BillingEventRecord, SubscriptionRecord
from app.models.support import SupportMessageRecord, SupportTicketRecord
from app.models.watchlist import WatchlistRecord
from app.repositories.analysis_history import AnalysisHistoryRepository
from app.repositories.billing import BillingRepository
from app.repositories.watchlist import WatchlistRepository
from app.schemas.billing import BillingHistoryQuery, VerifiedBillingEvent
from app.schemas.governance import DecisionInput, ProposalInput
from app.schemas.support import (
    SupportMessageInput,
    SupportQuery,
    SupportStatusInput,
    SupportTicketCreate,
)
from app.schemas.watchlist import WatchlistInput, WatchlistQuery
from app.security.dependencies import get_session_verifier
from app.security.identity import (
    SessionVerificationError,
    VerifiedSession,
    principal_key,
)
from app.services.analysis_history import AnalysisHistoryService, HistoryPolicy
from app.services.billing import BillingPolicy, BillingService
from app.services.governance import GovernancePolicy, GovernanceService
from app.services.history_mutations import AuditPolicy, HistoryMutationService
from app.services.support import SupportPolicy, SupportService
from app.services.watchlist import WatchlistPolicy, WatchlistService
from tests.analysis.test_pipeline import fixture_input
from tests.api.test_analysis import payload as api_payload


def owned_test_url() -> None:
    url = make_url(os.environ.get("DATABASE_URL", "sqlite://"))
    if (
        os.environ.get("APP_ENVIRONMENT") != "testing"
        or not re.fullmatch(
            r"[0-9a-f]{64}", os.environ.get("POSTGRES_ACCEPTANCE_OWNED_CONTAINER", "")
        )
        or url.drivername != "postgresql+psycopg"
        or url.host != "127.0.0.1"
        or not url.port
        or url.username != "ci_owner"
        or not url.password
        or not re.fullmatch(r"ai_ci_[0-9a-f]{16}", url.database or "")
    ):
        raise RuntimeError("Refusing PostgreSQL acceptance outside owned test server")


def migrate(*arguments: str) -> str:
    result = subprocess.run(
        [sys.executable, "-m", "alembic", *arguments],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, "Owned PostgreSQL migration command failed"
    return result.stdout


@pytest.fixture(scope="module", autouse=True)
def owned_database():
    owned_test_url()
    get_settings.cache_clear()
    get_session_factory.cache_clear()
    get_engine.cache_clear()
    migrate("upgrade", "head")
    engine = get_engine()
    with engine.begin() as connection:
        connection.execute(
            text(
                "CREATE TABLE acceptance_probe "
                "(id integer PRIMARY KEY, value integer NOT NULL CHECK (value > 0))"
            )
        )
    yield engine
    with engine.begin() as connection:
        connection.execute(text("DROP TABLE acceptance_probe"))
    engine.dispose()
    get_session_factory.cache_clear()
    get_engine.cache_clear()
    get_settings.cache_clear()


def test_actual_psycopg_connection_and_migration_roundtrip(owned_database):
    assert owned_database.dialect.driver == "psycopg"
    with owned_database.connect() as connection:
        assert connection.scalar(text("SELECT current_database()")).startswith("ai_ci_")
        assert "PostgreSQL 17." in connection.scalar(text("SELECT version()"))
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == (
            "20261129_0009"
        )
    migrate("downgrade", "base")
    migrate("upgrade", "head")
    assert "20261129_0009" in migrate("current")


def test_governance_concurrent_decisions_leave_one_audited_outcome(owned_database):
    actor = VerifiedSession(
        issuer="synthetic-ci",
        subject="governance-founder",
        email_verified=True,
        mfa_verified=True,
        expires_at=datetime.now(UTC) + timedelta(minutes=10),
    )
    session_factory = get_session_factory()

    def service(session):
        return GovernanceService(
            session,
            policy=GovernancePolicy(
                retention_seconds=3600, approval_reference="synthetic"
            ),
            audit_policy=AuditPolicy(
                retention_seconds=3600, approval_reference="synthetic"
            ),
            founder_issuer=actor.issuer,
            founder_subject=actor.subject,
        )

    with session_factory() as session:
        proposal = service(session).create(
            actor,
            ProposalInput(
                title="Synthetic proposal",
                summary="No real action",
                risk_classification="Synthetic",
            ),
        )
    barrier = Barrier(2, timeout=10)

    def decide(outcome):
        with session_factory() as session:
            barrier.wait()
            try:
                return (
                    service(session)
                    .decide(
                        actor,
                        proposal.id,
                        DecisionInput(
                            outcome=outcome,
                            rationale="Synthetic terminal decision",
                        ),
                    )
                    .status
                )
            except APIError as error:
                assert error.status_code == 409
                return "conflict"

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(decide, ["approved", "rejected"]))
    assert results.count("conflict") == 1
    with session_factory() as session:
        assert service(session).detail(actor, proposal.id).status in {
            "approved",
            "rejected",
        }
        assert (
            session.scalar(
                select(func.count())
                .select_from(AuditEvent)
                .where(AuditEvent.resource_id == str(proposal.id))
            )
            == 2
        )


def test_audit_upgrade_preserves_previous_history_on_actual_postgres(owned_database):
    migrate("downgrade", "20261030_0002")
    identity = VerifiedSession(
        issuer="synthetic-migration",
        subject="history-probe",
        email_verified=True,
        mfa_verified=False,
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    )
    try:
        with get_session_factory()() as session:
            history = AnalysisHistoryService(
                AnalysisHistoryRepository(session),
                policy=HistoryPolicy(
                    retention_seconds=3600,
                    approval_reference="synthetic-migration-only",
                ),
            )
            entry = history.analyze_and_record(identity, fixture_input())
            session.commit()
    finally:
        migrate("upgrade", "head")
    with get_session_factory()() as session:
        history = AnalysisHistoryService(
            AnalysisHistoryRepository(session),
            policy=HistoryPolicy(
                retention_seconds=3600, approval_reference="synthetic-migration-only"
            ),
        )
        assert (
            history.get(identity, entry.id).result.model_dump()
            == entry.result.model_dump()
        )


def test_history_owner_isolation_and_pipeline_snapshot_on_postgres(owned_database):
    now = datetime.now(UTC)
    alice = VerifiedSession(
        issuer="synthetic-pg",
        subject="alice",
        email_verified=True,
        mfa_verified=False,
        expires_at=now + timedelta(hours=1),
    )
    bob = alice.model_copy(update={"subject": "bob"})
    with get_session_factory()() as session:
        history = AnalysisHistoryService(
            AnalysisHistoryRepository(session),
            policy=HistoryPolicy(
                retention_seconds=60, approval_reference="synthetic-pg-policy-only"
            ),
            clock=lambda: now,
        )
        entry = history.analyze_and_record(alice, fixture_input())
        session.commit()
        session.expire_all()
        saved = history.get(alice, entry.id)
        assert saved is not None
        assert len(saved.result.outputs) == 28
        assert saved.result.model_dump() == entry.result.model_dump()
        assert saved.created_at == now
        assert history.get(bob, entry.id) is None
        assert history.list(bob) == []
        assert history.delete(bob, entry.id) is False
        assert history.get(alice, entry.id) is not None


def test_history_bounded_expiry_purge_on_postgres(owned_database):
    clock = [datetime.now(UTC)]
    alice = VerifiedSession(
        issuer="synthetic-expiry",
        subject="alice",
        email_verified=True,
        mfa_verified=False,
        expires_at=clock[0] + timedelta(hours=1),
    )
    bob = alice.model_copy(update={"subject": "bob"})
    with get_session_factory()() as session:
        history = AnalysisHistoryService(
            AnalysisHistoryRepository(session),
            policy=HistoryPolicy(
                retention_seconds=5, approval_reference="synthetic-expiry-only"
            ),
            clock=lambda: clock[0],
        )
        for _ in range(3):
            history.record(alice, AnalysisResult(status="completed"))
        foreign = history.record(bob, AnalysisResult(status="completed"))
        session.commit()
        clock[0] += timedelta(seconds=5)
        assert history.list(alice) == []
        assert history.purge_expired(alice, limit=2) == 2
        assert history.purge_expired(alice, limit=2) == 1
        assert history.purge_expired(alice, limit=2) == 0
        session.commit()
        assert session.get(AnalysisHistoryRecord, str(foreign.id)) is not None


def test_registered_private_history_api_uses_actual_postgres(owned_database):
    actor = VerifiedSession(
        issuer="synthetic-api-pg",
        subject="alice",
        email_verified=True,
        mfa_verified=False,
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    )
    with get_session_factory()() as session:
        history = AnalysisHistoryService(
            AnalysisHistoryRepository(session),
            policy=HistoryPolicy(
                retention_seconds=3600, approval_reference="synthetic-api-pg-only"
            ),
        )
        saved = history.analyze_and_record(actor, fixture_input())
        session.commit()

    class Adapter:
        async def verify(self, request: Request):
            return actor

    application = create_app()
    configuration = get_settings().model_copy(
        update={
            "history_enabled": True,
            "history_retention_seconds": 3600,
            "history_policy_reference": "synthetic-api-pg-only",
            "history_mutations_enabled": True,
            "history_allowed_origin": AnyHttpUrl("https://frontend.test"),
            "history_audit_retention_seconds": 7200,
            "history_audit_policy_reference": "synthetic-api-pg-audit-only",
        }
    )
    # Only trusted identity/config are synthetic; database dependency is real.
    application.dependency_overrides[get_session_verifier] = Adapter
    application.dependency_overrides[get_settings] = lambda: configuration
    try:
        with TestClient(application) as client:
            page = client.get("/api/v1/history")
            assert page.status_code == 200
            assert page.headers["cache-control"] == "private, no-store"
            assert [item["id"] for item in page.json()["items"]] == [str(saved.id)]
            assert "result_json" not in page.text
            detail = client.get(f"/api/v1/history/{saved.id}")
            assert detail.status_code == 200
            assert detail.json()["result"] == saved.result.model_dump(mode="json")
            denied = client.post(
                "/api/v1/history",
                json=api_payload(),
                headers={"Origin": "https://foreign.test"},
            )
            assert denied.status_code == 403
            created = client.post(
                "/api/v1/history",
                json=api_payload(),
                headers={"Origin": "https://frontend.test"},
            )
            assert created.status_code == 201
            identifier = created.json()["id"]
            deleted = client.delete(
                f"/api/v1/history/{identifier}",
                headers={"Origin": "https://frontend.test"},
            )
            assert deleted.status_code == 204
            assert deleted.content == b""
            assert client.get(f"/api/v1/history/{identifier}").status_code == 404
    finally:
        application.dependency_overrides.clear()


def mutation_actor(subject):
    return VerifiedSession(
        issuer="synthetic-pg-mutations",
        subject=subject,
        email_verified=True,
        mfa_verified=False,
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    )


def mutation_writer(session):
    return HistoryMutationService(
        session,
        history_policy=HistoryPolicy(
            retention_seconds=3600, approval_reference="synthetic-pg-history"
        ),
        audit_policy=AuditPolicy(
            retention_seconds=7200, approval_reference="synthetic-pg-audit"
        ),
    )


def test_actual_postgres_commits_minimal_audit_with_create_and_delete(owned_database):
    identity = mutation_actor("atomic-success")
    with get_session_factory()() as session:
        entry = mutation_writer(session).create(identity, fixture_input())
    with get_session_factory()() as session:
        rows = session.scalars(
            select(AuditEvent).where(AuditEvent.resource_id == str(entry.id))
        ).all()
        assert len(rows) == 1
        assert rows[0].owner_key == principal_key(identity)
        assert rows[0].action == "analysis_history.created"
        assert rows[0].expires_at - rows[0].occurred_at == timedelta(seconds=7200)
    with get_session_factory()() as session:
        mutation_writer(session).delete(identity, entry.id)
    with get_session_factory()() as session:
        assert session.get(AnalysisHistoryRecord, str(entry.id)) is None
        assert set(
            session.scalars(
                select(AuditEvent.action).where(AuditEvent.resource_id == str(entry.id))
            )
        ) == {"analysis_history.created", "analysis_history.deleted"}


@pytest.mark.parametrize("operation", ["create", "delete"])
def test_actual_audit_constraint_failure_rolls_back_history(
    owned_database, monkeypatch, operation
):
    identity = mutation_actor("atomic-failure-" + operation)
    entry = None
    if operation == "delete":
        with get_session_factory()() as session:
            entry = mutation_writer(session).create(identity, fixture_input())
    with get_session_factory()() as session:
        writer = mutation_writer(session)
        append = writer._audit.append

        def invalid_expiry(record):
            record.expires_at = record.occurred_at
            append(record)

        monkeypatch.setattr(writer._audit, "append", invalid_expiry)
        with pytest.raises(IntegrityError):
            if operation == "create":
                writer.create(identity, fixture_input())
            else:
                writer.delete(identity, entry.id)
    with get_session_factory()() as session:
        owner = principal_key(identity)
        history_count = session.scalar(
            select(func.count())
            .select_from(AnalysisHistoryRecord)
            .where(AnalysisHistoryRecord.owner_key == owner)
        )
        audit_count = session.scalar(
            select(func.count())
            .select_from(AuditEvent)
            .where(AuditEvent.owner_key == owner)
        )
        assert (history_count, audit_count) == (
            (0, 0) if operation == "create" else (1, 1)
        )


def watchlist_actor(subject):
    return VerifiedSession(
        issuer="synthetic-pg-watchlist",
        subject=subject,
        email_verified=True,
        mfa_verified=False,
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    )


def watchlist_writer(session):
    return WatchlistService(
        session,
        policy=WatchlistPolicy(
            retention_seconds=3600, approval_reference="synthetic-pg-watchlist"
        ),
        audit_policy=AuditPolicy(
            retention_seconds=7200, approval_reference="synthetic-pg-watchlist-audit"
        ),
    )


def test_actual_concurrent_watchlist_insert_has_one_item_and_audit(
    owned_database, monkeypatch
):
    identity = watchlist_actor("concurrent-duplicate")
    payload = WatchlistInput(pair="BTC-USDT", timeframe="5m")
    barrier = Barrier(2)
    state = local()
    matching = WatchlistRepository.matching

    def first_lookup(self, *args):
        result = matching(self, *args)
        if not getattr(state, "waited", False):
            state.waited = True
            assert result is None
            barrier.wait(timeout=10)
        return result

    # Synchronize two genuine SQL reads; neither persistence nor constraint is mocked.
    monkeypatch.setattr(WatchlistRepository, "matching", first_lookup)

    def create():
        with get_session_factory()() as session:
            item, created = watchlist_writer(session).create(identity, payload)
            return item, created

    with ThreadPoolExecutor(max_workers=2) as workers:
        futures = [workers.submit(create) for _ in range(2)]
        results = [future.result(timeout=20) for future in futures]
    assert {created for _, created in results} == {True, False}
    assert results[0][0] == results[1][0]
    with get_session_factory()() as session:
        owner = principal_key(identity)
        assert (
            session.scalar(
                select(func.count())
                .select_from(WatchlistRecord)
                .where(WatchlistRecord.owner_key == owner)
            )
            == 1
        )
        assert (
            session.scalar(
                select(func.count())
                .select_from(AuditEvent)
                .where(AuditEvent.owner_key == owner)
            )
            == 1
        )


@pytest.mark.parametrize("operation", ["create", "delete"])
def test_actual_watchlist_audit_failure_rolls_back_both_sides(
    owned_database, monkeypatch, operation
):
    identity = watchlist_actor("rollback-" + operation)
    payload = WatchlistInput(pair="ETH-USDT", timeframe="1h")
    item = None
    if operation == "delete":
        with get_session_factory()() as session:
            item, _ = watchlist_writer(session).create(identity, payload)
    with get_session_factory()() as session:
        writer = watchlist_writer(session)
        original = writer._audit.append

        def invalid_audit(record):
            record.expires_at = record.occurred_at
            original(record)

        monkeypatch.setattr(writer._audit, "append", invalid_audit)
        with pytest.raises(IntegrityError):
            if operation == "create":
                writer.create(identity, payload)
            else:
                writer.delete(identity, item.id)
    with get_session_factory()() as session:
        owner = principal_key(identity)
        assert (
            session.scalar(
                select(func.count())
                .select_from(WatchlistRecord)
                .where(WatchlistRecord.owner_key == owner)
            ),
            session.scalar(
                select(func.count())
                .select_from(AuditEvent)
                .where(AuditEvent.owner_key == owner)
            ),
        ) == ((0, 0) if operation == "create" else (1, 1))


def test_registered_watchlist_api_on_actual_postgres_without_analysis(
    owned_database, monkeypatch
):
    identity = watchlist_actor("actual-http")

    class Verifier:
        async def verify(self, request: Request):
            return identity

    settings = get_settings().model_copy(
        update={
            "watchlist_enabled": True,
            "watchlist_retention_seconds": 3600,
            "watchlist_policy_reference": "synthetic-pg-http-watchlist",
            "watchlist_allowed_origin": AnyHttpUrl("https://frontend.test"),
            "watchlist_audit_retention_seconds": 7200,
            "watchlist_audit_policy_reference": "synthetic-pg-http-watchlist-audit",
        }
    )
    application = create_app()
    application.dependency_overrides[get_session_verifier] = Verifier
    application.dependency_overrides[get_settings] = lambda: settings

    def no_analysis(*args):
        pytest.fail("Watchlist must not run an analysis")

    monkeypatch.setattr("app.analysis.service.AnalysisService.analyze", no_analysis)
    headers = {"Origin": "https://frontend.test"}
    payload = {"pair": "BTC-USDT", "timeframe": "15m"}
    try:
        with TestClient(application) as client:
            assert client.post("/api/v1/watchlist", json=payload).status_code == 403
            created = client.post("/api/v1/watchlist", json=payload, headers=headers)
            assert created.status_code == 201
            assert created.headers["cache-control"] == "private, no-store"
            identifier = created.json()["id"]
            duplicate = client.post("/api/v1/watchlist", json=payload, headers=headers)
            assert duplicate.status_code == 200
            assert duplicate.json() == created.json()
            listed = client.get("/api/v1/watchlist")
            assert listed.status_code == 200
            assert [item["id"] for item in listed.json()["items"]] == [identifier]
            assert (
                client.delete(
                    f"/api/v1/watchlist/{identifier}", headers=headers
                ).status_code
                == 204
            )
            assert client.get("/api/v1/watchlist").json()["items"] == []
    finally:
        application.dependency_overrides.clear()


def test_watchlist_upgrade_preserves_history_and_audit_on_actual_postgres(
    owned_database,
):
    identity = mutation_actor("before-watchlist-upgrade")
    with get_session_factory()() as session:
        entry = mutation_writer(session).create(identity, fixture_input())
    migrate("downgrade", "20261030_0003")
    try:
        with get_session_factory()() as session:
            assert session.get(AnalysisHistoryRecord, str(entry.id)) is not None
            assert (
                session.scalar(
                    select(func.count())
                    .select_from(AuditEvent)
                    .where(AuditEvent.resource_id == str(entry.id))
                )
                == 1
            )
    finally:
        migrate("upgrade", "head")
    with get_session_factory()() as session:
        assert session.get(AnalysisHistoryRecord, str(entry.id)).result_json
        assert (
            watchlist_writer(session)
            .page(watchlist_actor("empty-after-upgrade"), WatchlistQuery())
            .items
            == []
        )

    # Retain nonempty synthetic preference data for the harness dump/restore.
    with get_session_factory()() as session:
        watchlist_writer(session).create(
            watchlist_actor("restore-probe"),
            WatchlistInput(pair="BTC-USDT", timeframe="1h"),
        )


def billing_actor(subject):
    return VerifiedSession(
        issuer="synthetic-pg-billing",
        subject=subject,
        email_verified=True,
        mfa_verified=False,
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    )


def billing_writer(session):
    return BillingService(
        session,
        policy=BillingPolicy(
            retention_seconds=86400, approval_reference="synthetic-pg-billing"
        ),
        audit_policy=AuditPolicy(
            retention_seconds=86400, approval_reference="synthetic-pg-billing-audit"
        ),
    )


def paid_event(identity, event_id):
    now = datetime.now(UTC)
    return VerifiedBillingEvent(
        provider="synthetic_pg",
        event_id=event_id,
        owner_key=principal_key(identity),
        kind="paid",
        occurred_at=now,
        paid_period_start=now - timedelta(days=1),
        paid_period_end=now + timedelta(days=20),
        amount_minor=9223372036854775807,
        currency="SAR",
        renewal_consent=True,
        consent_reference="synthetic-not-real-consent",
    )


def test_actual_billing_lifecycle_ownership_money_and_paid_end(owned_database):
    identity = billing_actor("lifecycle")
    event = paid_event(identity, "pg-lifecycle")
    with get_session_factory()() as session:
        receipt = billing_writer(session).process_event(event)
        assert receipt.processing_status == "applied" and not receipt.duplicate
    with get_session_factory()() as session:
        assert billing_writer(session).summary(identity).entitled
    with get_session_factory()() as session:
        rows = billing_writer(session).history(identity, BillingHistoryQuery()).items
        assert len(rows) == 1
        assert rows[0].amount_minor == "9223372036854775807"
    with get_session_factory()() as session:
        other = billing_actor("other-account")
        assert not billing_writer(session).summary(other).entitled
        assert billing_writer(session).history(other, BillingHistoryQuery()).items == []
    with get_session_factory()() as session:
        result = billing_writer(session).cancel(identity)
        assert result.entitled and result.cancel_at_period_end
        assert result.paid_period_end == event.paid_period_end
    with get_session_factory()() as session:
        duplicate = billing_writer(session).process_event(event)
        assert duplicate.duplicate and duplicate.id == receipt.id


def test_actual_concurrent_billing_event_is_durable_and_idempotent(
    owned_database, monkeypatch
):
    identity = billing_actor("concurrent")
    event = paid_event(identity, "pg-same-event-race")
    barrier = Barrier(2)
    state = local()
    original = BillingRepository.event

    def synchronized_lookup(self, *args):
        row = original(self, *args)
        if row is None and not getattr(state, "waited", False):
            state.waited = True
            barrier.wait(timeout=10)
        return row

    monkeypatch.setattr(BillingRepository, "event", synchronized_lookup)

    def process():
        with get_session_factory()() as session:
            try:
                return billing_writer(session).process_event(event)
            except APIError as error:
                assert error.status_code == 409
                assert error.code == "billing_retry_required"
                return None

    with ThreadPoolExecutor(max_workers=2) as workers:
        futures = [workers.submit(process) for _ in range(2)]
        results = [future.result(timeout=20) for future in futures]
    assert sum(item is not None for item in results) == 1
    with get_session_factory()() as session:
        retried = billing_writer(session).process_event(event)
        assert retried.duplicate
    with get_session_factory()() as session:
        owner = principal_key(identity)
        assert (
            session.scalar(
                select(func.count())
                .select_from(BillingEventRecord)
                .where(BillingEventRecord.owner_key == owner)
            )
            == 1
        )
        assert (
            session.scalar(
                select(func.count())
                .select_from(SubscriptionRecord)
                .where(SubscriptionRecord.owner_key == owner)
            )
            == 1
        )
        assert (
            session.scalar(
                select(func.count())
                .select_from(AuditEvent)
                .where(AuditEvent.owner_key == owner)
            )
            == 1
        )


@pytest.mark.parametrize("operation", ["event", "cancel"])
def test_actual_billing_audit_constraint_failure_has_no_partial_commit(
    owned_database, monkeypatch, operation
):
    identity = billing_actor("audit-failure-" + operation)
    event = paid_event(identity, "pg-audit-failure-" + operation)
    if operation == "cancel":
        with get_session_factory()() as session:
            billing_writer(session).process_event(event)
    with get_session_factory()() as session:
        writer = billing_writer(session)
        append = writer._audit.append

        def broken(record):
            record.expires_at = record.occurred_at
            append(record)

        monkeypatch.setattr(writer._audit, "append", broken)
        with pytest.raises(IntegrityError):
            if operation == "event":
                writer.process_event(event)
            else:
                writer.cancel(identity)
    with get_session_factory()() as session:
        owner = principal_key(identity)
        stored = session.scalar(
            select(SubscriptionRecord).where(SubscriptionRecord.owner_key == owner)
        )
        if operation == "event":
            assert stored is None
            assert (
                session.scalar(
                    select(func.count())
                    .select_from(BillingEventRecord)
                    .where(BillingEventRecord.owner_key == owner)
                )
                == 0
            )
        else:
            assert stored is not None and not stored.cancel_at_period_end
            assert stored.paid_period_end == event.paid_period_end


def test_registered_billing_api_on_actual_postgres_uses_verified_raw_event(
    owned_database,
):
    import hashlib
    import hmac

    from app.dependencies.billing import get_billing_event_verifier
    from app.security.payment_events import BillingEventVerificationError

    identity = billing_actor("http-flow")
    normalized = paid_event(identity, "pg-http-flow")
    body = b"opaque synthetic exact signed bytes"
    key = b"synthetic-test-only-pg-key"
    signature = hmac.new(key, body, hashlib.sha256).hexdigest()

    class EventVerifier:
        provider_id = "synthetic_pg"

        async def verify(self, payload, headers):
            expected = hmac.new(key, payload, hashlib.sha256).hexdigest()
            if not hmac.compare_digest(
                headers.get("X-Synthetic-Signature", ""), expected
            ):
                raise BillingEventVerificationError
            return normalized

    class IdentityVerifier:
        async def verify(self, request):
            return identity

    settings = get_settings().model_copy(
        update={
            "billing_enabled": True,
            "billing_retention_seconds": 86400,
            "billing_policy_reference": "synthetic-pg-http",
            "billing_audit_retention_seconds": 86400,
            "billing_audit_policy_reference": "synthetic-pg-http-audit",
            "billing_allowed_origin": AnyHttpUrl("https://frontend.test"),
            "billing_provider_id": "synthetic_pg",
            "billing_provider_approval_reference": "synthetic-test-only",
        }
    )
    application = create_app()
    application.dependency_overrides[get_settings] = lambda: settings
    application.dependency_overrides[get_session_verifier] = IdentityVerifier
    application.dependency_overrides[get_billing_event_verifier] = EventVerifier
    try:
        with TestClient(application) as client:
            assert (
                client.post("/api/v1/billing/events", content=body).status_code == 401
            )
            created = client.post(
                "/api/v1/billing/events",
                content=body,
                headers={"X-Synthetic-Signature": signature},
            )
            assert created.status_code == 200 and not created.json()["duplicate"]
            summary = client.get("/api/v1/billing/subscription")
            assert summary.status_code == 200 and summary.json()["entitled"]
            assert summary.headers["cache-control"] == "private, no-store"
            history = client.get("/api/v1/billing/history")
            assert history.json()["items"][0]["amount_minor"] == "9223372036854775807"
            cancelled = client.post(
                "/api/v1/billing/subscription/cancel",
                json={},
                headers={"Origin": "https://frontend.test"},
            )
            assert cancelled.status_code == 200
            assert cancelled.json()["cancel_at_period_end"]
            assert (
                cancelled.json()["paid_period_end"] == summary.json()["paid_period_end"]
            )
    finally:
        application.dependency_overrides.clear()


def test_billing_upgrade_preserves_prior_data_and_seeds_recovery(owned_database):
    identity = watchlist_actor("before-billing-migration")
    with get_session_factory()() as session:
        item, _ = watchlist_writer(session).create(
            identity, WatchlistInput(pair="ETH-USDT", timeframe="1h")
        )
    migrate("downgrade", "20261030_0004")
    try:
        with get_session_factory()() as session:
            assert session.get(WatchlistRecord, str(item.id)) is not None
            assert (
                session.scalar(
                    select(func.count())
                    .select_from(AuditEvent)
                    .where(AuditEvent.resource_id == str(item.id))
                )
                == 1
            )
    finally:
        migrate("upgrade", "head")
    with get_session_factory()() as session:
        assert session.get(WatchlistRecord, str(item.id)) is not None
    with get_session_factory()() as session:
        actor = billing_actor("restore-probe")
        billing_writer(session).process_event(paid_event(actor, "pg-restore-billing"))


def support_actor(subject, *, mfa=False):
    return VerifiedSession(
        issuer="synthetic-pg-support",
        subject=subject,
        email_verified=True,
        mfa_verified=mfa,
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    )


def support_writer(session):
    return SupportService(
        session,
        policy=SupportPolicy(
            retention_seconds=3600, approval_reference="synthetic-pg-support"
        ),
        audit_policy=AuditPolicy(
            retention_seconds=7200, approval_reference="synthetic-pg-support-audit"
        ),
        founder_issuer="synthetic-pg-support",
        founder_subject="founder",
    )


def test_registered_customer_and_founder_support_api_on_actual_postgres(owned_database):
    alice = support_actor("http-alice")
    bob = support_actor("http-bob")
    founder = support_actor("founder", mfa=True)
    no_mfa = support_actor("founder")

    class Verifier:
        async def verify(self, request):
            selected = {
                "alice": alice,
                "bob": bob,
                "founder": founder,
                "no-mfa": no_mfa,
            }
            identity = selected.get(request.headers.get("X-Synthetic-Actor"))
            if identity is None:
                raise SessionVerificationError
            return identity

    settings = get_settings().model_copy(
        update={
            "support_enabled": True,
            "support_retention_seconds": 3600,
            "support_policy_reference": "synthetic-pg-api-support",
            "support_audit_retention_seconds": 7200,
            "support_audit_policy_reference": "synthetic-pg-api-support-audit",
            "support_allowed_origin": AnyHttpUrl("https://frontend.test"),
            "founder_identity_issuer": "synthetic-pg-support",
            "founder_identity_subject": "founder",
        }
    )
    application = create_app()
    application.dependency_overrides[get_settings] = lambda: settings
    application.dependency_overrides[get_session_verifier] = Verifier
    customer = {"X-Synthetic-Actor": "alice", "Origin": "https://frontend.test"}
    owner = {"X-Synthetic-Actor": "founder", "Origin": "https://frontend.test"}
    try:
        with TestClient(application) as client:
            denied = client.post(
                "/api/v1/support/tickets",
                json={"subject": "synthetic", "body": "synthetic"},
                headers={"X-Synthetic-Actor": "alice"},
            )
            assert denied.status_code == 403
            created = client.post(
                "/api/v1/support/tickets",
                json={
                    "subject": "synthetic PG ticket",
                    "body": "synthetic private content",
                },
                headers=customer,
            )
            assert created.status_code == 201
            assert created.headers["cache-control"] == "private, no-store"
            identifier = created.json()["ticket"]["id"]
            assert (
                client.get(
                    f"/api/v1/support/tickets/{identifier}",
                    headers={"X-Synthetic-Actor": "bob"},
                ).status_code
                == 404
            )
            assert (
                client.get(
                    "/api/v1/founder/support/tickets", headers=customer
                ).status_code
                == 403
            )
            assert (
                client.get(
                    "/api/v1/founder/support/tickets",
                    headers={"X-Synthetic-Actor": "no-mfa"},
                ).status_code
                == 403
            )
            page = client.get("/api/v1/founder/support/tickets", headers=owner)
            assert page.status_code == 200
            assert identifier in {item["id"] for item in page.json()["items"]}
            reply = client.post(
                f"/api/v1/founder/support/tickets/{identifier}/messages",
                json={"body": "synthetic founder answer"},
                headers=owner,
            )
            assert reply.status_code == 201 and reply.json()["author"] == "founder"
            current = client.get(
                f"/api/v1/support/tickets/{identifier}", headers=customer
            )
            assert current.status_code == 200
            assert current.json()["messages"][0]["body"] == "synthetic founder answer"
            closed = client.post(
                f"/api/v1/founder/support/tickets/{identifier}/status",
                json={"status": "closed"},
                headers=owner,
            )
            assert closed.status_code == 200 and closed.json()["status"] == "closed"
            assert closed.json()["expires_at"] == created.json()["ticket"]["expires_at"]
            assert (
                client.post(
                    f"/api/v1/support/tickets/{identifier}/messages",
                    json={"body": "must not reopen"},
                    headers=customer,
                ).status_code
                == 409
            )
    finally:
        application.dependency_overrides.clear()


def test_actual_concurrent_support_reply_and_close_do_not_lose_content_or_audit(
    owned_database,
):
    identity = support_actor("concurrent-customer")
    founder = support_actor("founder", mfa=True)
    with get_session_factory()() as session:
        initial = support_writer(session).create(
            identity,
            SupportTicketCreate(subject="synthetic concurrent", body="initial"),
        )
    barrier = Barrier(2)

    def reply():
        with get_session_factory()() as session:
            barrier.wait(timeout=10)
            try:
                support_writer(session).reply(
                    identity,
                    initial.ticket.id,
                    SupportMessageInput(body="concurrent customer reply"),
                )
                return "replied"
            except APIError as error:
                assert error.status_code == 409
                return "closed_before_reply"

    def close():
        with get_session_factory()() as session:
            barrier.wait(timeout=10)
            return (
                support_writer(session)
                .set_status(
                    founder, initial.ticket.id, SupportStatusInput(status="closed")
                )
                .status
            )

    with ThreadPoolExecutor(max_workers=2) as workers:
        customer = workers.submit(reply)
        manager = workers.submit(close)
        reply_result = customer.result(timeout=20)
        assert manager.result(timeout=20) == "closed"
    with get_session_factory()() as session:
        ticket = session.get(SupportTicketRecord, str(initial.ticket.id))
        messages = list(
            session.scalars(
                select(SupportMessageRecord).where(
                    SupportMessageRecord.ticket_id == ticket.id
                )
            )
        )
        resources = [ticket.id, *[row.id for row in messages]]
        audits = list(
            session.scalars(
                select(AuditEvent).where(AuditEvent.resource_id.in_(resources))
            )
        )
        assert ticket.status == "closed"
        assert len(messages) == (2 if reply_result == "replied" else 1)
        assert len(audits) == len(messages) + 1
        assert ticket.expires_at == initial.ticket.expires_at


@pytest.mark.parametrize("operation", ["create", "reply", "status"])
def test_actual_support_audit_check_failure_rolls_back_all_content(
    owned_database, monkeypatch, operation
):
    identity = support_actor("audit-failure-" + operation)
    founder = support_actor("founder", mfa=True)
    initial = None
    if operation != "create":
        with get_session_factory()() as session:
            initial = support_writer(session).create(
                identity,
                SupportTicketCreate(subject="synthetic rollback", body="initial"),
            )
    with get_session_factory()() as session:
        writer = support_writer(session)
        append = writer._audit.append

        def invalid(record):
            record.expires_at = record.occurred_at
            append(record)

        monkeypatch.setattr(writer._audit, "append", invalid)
        with pytest.raises(IntegrityError):
            if operation == "create":
                writer.create(
                    identity,
                    SupportTicketCreate(subject="rollback", body="must rollback"),
                )
            elif operation == "reply":
                writer.reply(
                    identity,
                    initial.ticket.id,
                    SupportMessageInput(body="must rollback"),
                )
            else:
                writer.set_status(
                    founder, initial.ticket.id, SupportStatusInput(status="closed")
                )
    with get_session_factory()() as session:
        owner = principal_key(identity)
        tickets = list(
            session.scalars(
                select(SupportTicketRecord).where(
                    SupportTicketRecord.owner_key == owner
                )
            )
        )
        messages = list(
            session.scalars(
                select(SupportMessageRecord).where(
                    SupportMessageRecord.owner_key == owner
                )
            )
        )
        resources = [row.id for row in tickets] + [row.id for row in messages]
        audits = list(
            session.scalars(
                select(AuditEvent).where(AuditEvent.resource_id.in_(resources))
            )
        )
        assert (len(tickets), len(messages), len(audits)) == (
            (0, 0, 0) if operation == "create" else (1, 1, 1)
        )
        assert all(row.status == "open" for row in tickets)


def test_support_migration_preserves_billing_and_seeds_nonempty_recovery(
    owned_database,
):
    with owned_database.connect() as connection:
        before = {
            table: connection.execute(
                text(f"SELECT row_to_json(t)::text FROM {table} t ORDER BY id")
            )
            .scalars()
            .all()
            for table in ("billing_events", "billing_subscriptions", "watchlist")
        }
    migrate("downgrade", "20261105_0005")
    try:
        with owned_database.connect() as connection:
            for table, rows in before.items():
                assert (
                    connection.execute(
                        text(f"SELECT row_to_json(t)::text FROM {table} t ORDER BY id")
                    )
                    .scalars()
                    .all()
                    == rows
                )
    finally:
        migrate("upgrade", "head")
    with owned_database.connect() as connection:
        for table, rows in before.items():
            assert (
                connection.execute(
                    text(f"SELECT row_to_json(t)::text FROM {table} t ORDER BY id")
                )
                .scalars()
                .all()
                == rows
            )
    identity = support_actor("restore-probe")
    founder = support_actor("founder", mfa=True)
    with get_session_factory()() as session:
        ticket = support_writer(session).create(
            identity,
            SupportTicketCreate(
                subject="synthetic restore probe", body="synthetic initial message"
            ),
        )
    with get_session_factory()() as session:
        support_writer(session).founder_reply(
            founder,
            ticket.ticket.id,
            SupportMessageInput(body="synthetic founder restore message"),
        )
    with get_session_factory()() as session:
        saved = support_writer(session).detail(
            identity, ticket.ticket.id, SupportQuery()
        )
        assert len(saved.messages) == 2


def test_session_close_has_no_hidden_commit(owned_database):
    provider = get_db_session()
    session = next(provider)
    session.execute(text("INSERT INTO acceptance_probe VALUES (1, 1)"))
    provider.close()
    with owned_database.connect() as connection:
        assert (
            connection.scalar(text("SELECT count(*) FROM acceptance_probe WHERE id=1"))
            == 0
        )


def test_failed_request_rolls_back_real_transaction(owned_database):
    provider = get_db_session()
    session = next(provider)
    session.execute(text("INSERT INTO acceptance_probe VALUES (2, 1)"))
    with pytest.raises(RuntimeError, match="synthetic-request-failure"):
        provider.throw(RuntimeError("synthetic-request-failure"))
    with owned_database.connect() as connection:
        assert (
            connection.scalar(text("SELECT count(*) FROM acceptance_probe WHERE id=2"))
            == 0
        )


def test_constraints_and_parameter_binding(owned_database):
    with pytest.raises(IntegrityError):
        with owned_database.begin() as connection:
            connection.execute(text("INSERT INTO acceptance_probe VALUES (3, -1)"))
    with owned_database.begin() as connection:
        connection.execute(
            text("INSERT INTO acceptance_probe VALUES (:id, :value)"),
            {"id": 3, "value": 7},
        )
        value = "نص تجريبي ' ; DROP TABLE acceptance_probe; --"
        assert (
            connection.scalar(text("SELECT CAST(:value AS text)"), {"value": value})
            == value
        )
    with owned_database.connect() as connection:
        assert (
            connection.scalar(text("SELECT value FROM acceptance_probe WHERE id=3"))
            == 7
        )


def test_no_dirty_reads_and_explicit_commit(owned_database):
    with get_session_factory()() as writer:
        writer.execute(text("INSERT INTO acceptance_probe VALUES (4, 1)"))
        with owned_database.connect() as reader:
            assert (
                reader.scalar(text("SELECT count(*) FROM acceptance_probe WHERE id=4"))
                == 0
            )
        writer.commit()
        with owned_database.connect() as reader:
            assert (
                reader.scalar(text("SELECT count(*) FROM acceptance_probe WHERE id=4"))
                == 1
            )


def test_concurrent_atomic_updates_do_not_lose_committed_values(owned_database):
    with owned_database.begin() as connection:
        connection.execute(text("INSERT INTO acceptance_probe VALUES (5, 1)"))

    def increment(_):
        with get_session_factory()() as session:
            session.execute(text("SET LOCAL statement_timeout = '5s'"))
            session.execute(
                text("UPDATE acceptance_probe SET value=value+1 WHERE id=5")
            )
            session.commit()

    with ThreadPoolExecutor(max_workers=8) as executor:
        list(executor.map(increment, range(32)))
    with owned_database.connect() as connection:
        assert (
            connection.scalar(text("SELECT value FROM acceptance_probe WHERE id=5"))
            == 33
        )


def test_registered_governance_api_seeds_nonempty_recovery(owned_database):
    class Verifier:
        async def verify(self, request):
            return VerifiedSession(
                issuer="synthetic-ci",
                subject="recovery-founder",
                email_verified=True,
                mfa_verified=True,
                expires_at=datetime.now(UTC) + timedelta(minutes=5),
            )

    application = create_app()
    settings = get_settings().model_copy(
        update={
            "founder_identity_issuer": "synthetic-ci",
            "founder_identity_subject": "recovery-founder",
            "governance_enabled": True,
            "governance_actions_enabled": True,
            "governance_retention_seconds": 3600,
            "governance_policy_reference": "synthetic",
            "governance_audit_retention_seconds": 3600,
            "governance_audit_policy_reference": "synthetic",
            "governance_allowed_origin": AnyHttpUrl("https://frontend.test"),
        }
    )
    application.dependency_overrides[get_settings] = lambda: settings
    application.dependency_overrides[get_session_verifier] = Verifier
    path = "/api/v1/founder/decisions/proposals"
    headers = {"Origin": "https://frontend.test"}
    with TestClient(application) as client:
        response = client.post(
            path,
            headers=headers,
            json={
                "title": "Synthetic restore probe",
                "summary": "No action",
                "risk_classification": "Synthetic",
            },
        )
        assert response.status_code == 201
        detail = f"{path}/{response.json()['id']}"
        decided = client.post(
            detail + "/decision",
            headers=headers,
            json={
                "outcome": "approved",
                "rationale": "Synthetic retention probe",
            },
        )
        assert decided.status_code == 200
        assert client.get(detail).json() == decided.json()
        action = client.post(
            detail + "/actions",
            headers=headers,
            json={
                "title": "Synthetic follow-up",
                "details": "Recording only",
            },
        )
        assert action.status_code == 201
        result = client.post(
            detail + f"/actions/{action.json()['id']}/resolution",
            headers=headers,
            json={"outcome": "completed", "rationale": "Synthetic restore probe"},
        )
        assert result.status_code == 200
        assert client.get(detail + "/actions").json()["items"] == [result.json()]


@pytest.mark.parametrize("purpose", ["board", "evolution"])
def test_new_founder_records_are_nonempty_in_recovery_source(owned_database, purpose):
    class Verifier:
        async def verify(self, request):
            return VerifiedSession(
                issuer="synthetic-ci",
                subject="founder-records",
                email_verified=True,
                mfa_verified=True,
                expires_at=datetime.now(UTC) + timedelta(minutes=5),
            )

    application = create_app()
    settings = get_settings().model_copy(
        update={
            "founder_identity_issuer": "synthetic-ci",
            "founder_identity_subject": "founder-records",
            f"{purpose}_enabled": True,
            f"{purpose}_retention_seconds": 3600,
            f"{purpose}_policy_reference": "synthetic-restore",
            f"{purpose}_audit_retention_seconds": 7200,
            f"{purpose}_audit_policy_reference": "synthetic-restore-audit",
            f"{purpose}_allowed_origin": AnyHttpUrl("https://frontend.test"),
        }
    )
    application.dependency_overrides[get_settings] = lambda: settings
    application.dependency_overrides[get_session_verifier] = Verifier
    origin = {"Origin": "https://frontend.test"}
    with TestClient(application) as client:
        if purpose == "board":
            path = "/api/v1/founder/board-meetings"
            original = client.post(
                path,
                headers=origin,
                json={"title": "Restore probe", "agenda": "Synthetic agenda"},
            )
            assert original.status_code == 201
            detail = f"{path}/{original.json()['id']}"
            minutes = client.post(
                detail + "/minutes", headers=origin, json={"minutes": "Restore minutes"}
            )
            assert minutes.status_code == 200
            decision = client.post(
                detail + "/decisions",
                headers=origin,
                json={"decision": "Restore decision"},
            )
            assert decision.status_code == 200
            assert client.get(detail).json() == decision.json()
        else:
            path = "/api/v1/founder/evolution/proposals"
            original = client.post(
                path,
                headers=origin,
                json={
                    "title": "Restore probe",
                    "summary": "Synthetic proposal",
                    "evidence": "synthetic_replay",
                },
            )
            assert original.status_code == 201
            detail = f"{path}/{original.json()['id']}"
            evaluation = client.post(
                detail + "/evaluation",
                headers=origin,
                json={
                    "outcome": "inconclusive",
                    "rationale": "Restore evaluation",
                },
            )
            assert evaluation.status_code == 200
            result = client.get(path).json()
            assert result["items"] == [evaluation.json()]
