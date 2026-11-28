"""Real support storage/API; trusted customer and sole-founder MFA fixtures only."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi import Request
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.config.settings import Settings, get_settings
from app.database.base import Base
from app.database.session import get_db_session
from app.dependencies.support import MAX_SUPPORT_BODY_BYTES
from app.main import create_app
from app.models.audit import AuditEvent
from app.repositories.audit import AuditRepository
from app.security.dependencies import get_session_verifier
from app.security.identity import SessionVerificationError, VerifiedSession

ORIGIN = "https://frontend.test"
CUSTOMER_PATH = "/api/v1/support/tickets"
FOUNDER_PATH = "/api/v1/founder/support/tickets"
ALICE = {"Authorization": "Bearer synthetic-alice"}
BOB = {"Authorization": "Bearer synthetic-bob"}
FOUNDER = {"Authorization": "Bearer synthetic-founder"}
WRITE = {**ALICE, "Origin": ORIGIN}
FOUNDER_WRITE = {**FOUNDER, "Origin": ORIGIN}
INPUT = {"subject": "مشكلة في عرض السجل", "body": "وصف اصطناعي للدعم"}


@pytest.fixture
def support_api():
    engine = create_engine(
        "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(engine)
    now = datetime.now(UTC)
    identity = VerifiedSession(
        issuer="synthetic-support",
        subject="alice",
        email_verified=True,
        mfa_verified=False,
        expires_at=now + timedelta(hours=1),
    )
    state = {
        "settings": Settings(
            _env_file=None,
            APP_NAME="support-api",
            APP_ENVIRONMENT="testing",
            LOG_LEVEL="WARNING",
            DATABASE_URL="sqlite://",
            SUPPORT_ENABLED=True,
            SUPPORT_RETENTION_SECONDS=3600,
            SUPPORT_POLICY_REFERENCE="synthetic-only",
            SUPPORT_ALLOWED_ORIGIN=ORIGIN,
            SUPPORT_AUDIT_RETENTION_SECONDS=7200,
            SUPPORT_AUDIT_POLICY_REFERENCE="synthetic-audit-only",
            FOUNDER_IDENTITY_ISSUER="synthetic-support",
            FOUNDER_IDENTITY_SUBJECT="founder",
        )
    }
    identities = {
        "Bearer synthetic-alice": identity,
        "Bearer synthetic-bob": identity.model_copy(update={"subject": "bob"}),
        "Bearer synthetic-founder": identity.model_copy(
            update={
                "subject": "founder",
                "mfa_verified": True,
            }
        ),
        "Bearer synthetic-no-mfa": identity.model_copy(update={"subject": "founder"}),
        "Bearer synthetic-other-issuer": identity.model_copy(
            update={
                "issuer": "other",
                "subject": "founder",
                "mfa_verified": True,
            }
        ),
        "Bearer synthetic-malformed": identity.model_copy(
            update={
                "subject": "founder",
                "mfa_verified": "true",
            }
        ),
        "Bearer synthetic-expired": identity.model_copy(
            update={
                "subject": "founder",
                "mfa_verified": True,
                "expires_at": now - timedelta(seconds=1),
            }
        ),
    }
    opened = []

    class Verifier:
        async def verify(self, request: Request):
            value = identities.get(request.headers.get("Authorization"))
            if value is None:
                raise SessionVerificationError
            return value

    def database():
        opened.append(True)
        with Session(engine) as session:
            yield session

    application = create_app()
    application.dependency_overrides[get_settings] = lambda: state["settings"]
    application.dependency_overrides[get_session_verifier] = Verifier
    application.dependency_overrides[get_db_session] = database
    with TestClient(application, raise_server_exceptions=False) as client:
        yield client, state, opened, engine, application
    application.dependency_overrides.clear()
    engine.dispose()


def create_ticket(client):
    response = client.post(CUSTOMER_PATH, headers=WRITE, json=INPUT)
    assert response.status_code == 201
    return response.json()


def test_full_customer_and_founder_ticket_lifecycle_is_real_and_owner_scoped(
    support_api,
):
    client, _, _, engine, _ = support_api
    assert client.get(CUSTOMER_PATH, headers=ALICE).json()["items"] == []
    detail = create_ticket(client)
    ticket = detail["ticket"]
    identifier = ticket["id"]
    assert ticket["subject"] == INPUT["subject"] and ticket["status"] == "open"
    assert detail["messages"][0]["body"] == INPUT["body"]
    assert detail["messages"][0]["author"] == "customer"
    assert client.get(CUSTOMER_PATH, headers=BOB).json()["items"] == []
    missing = client.get(CUSTOMER_PATH + "/" + str(uuid4()), headers=BOB)
    foreign = client.get(CUSTOMER_PATH + "/" + identifier, headers=BOB)
    assert missing.status_code == foreign.status_code == 404
    assert missing.json() == foreign.json()
    assert (
        client.post(
            CUSTOMER_PATH + "/" + identifier + "/messages",
            headers={**BOB, "Origin": ORIGIN},
            json={"body": "foreign reply"},
        ).status_code
        == 404
    )
    replied = client.post(
        CUSTOMER_PATH + "/" + identifier + "/messages",
        headers=WRITE,
        json={"body": "متابعة اصطناعية من العميل"},
    )
    assert replied.status_code == 201
    assert replied.json()["author"] == "customer"
    assert replied.headers["cache-control"] == "private, no-store"
    listing = client.get(FOUNDER_PATH, headers=FOUNDER)
    assert listing.status_code == 200
    assert listing.json()["items"][0]["id"] == identifier
    founder_reply = client.post(
        FOUNDER_PATH + "/" + identifier + "/messages",
        headers=FOUNDER_WRITE,
        json={"body": "رد اصطناعي من المؤسس، لا وعد تجاري"},
    )
    assert founder_reply.status_code == 201
    assert founder_reply.json()["author"] == "founder"
    closed = client.post(
        FOUNDER_PATH + "/" + identifier + "/status",
        headers=FOUNDER_WRITE,
        json={"status": "closed"},
    )
    assert closed.status_code == 200 and closed.json()["status"] == "closed"
    assert (
        client.post(
            CUSTOMER_PATH + "/" + identifier + "/messages",
            headers=WRITE,
            json={"body": "closed reply"},
        ).status_code
        == 409
    )
    assert (
        client.post(
            FOUNDER_PATH + "/" + identifier + "/status",
            headers=FOUNDER_WRITE,
            json={"status": "open"},
        ).status_code
        == 200
    )
    own = client.get(CUSTOMER_PATH + "/" + identifier, headers=ALICE)
    assert own.status_code == 200
    assert own.headers["cache-control"] == "private, no-store"
    assert len(own.json()["messages"]) == 3
    assert "owner_key" not in own.text and "issuer" not in own.text
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(AuditEvent)) == 5


@pytest.mark.parametrize(
    "method,path",
    [
        ("GET", CUSTOMER_PATH),
        ("POST", CUSTOMER_PATH),
        ("GET", FOUNDER_PATH),
        ("POST", FOUNDER_PATH + "/" + str(uuid4()) + "/messages"),
    ],
)
def test_unconfigured_app_denies_forged_identity_before_body_parse(
    method, path, monkeypatch
):
    def forbidden(*args):
        pytest.fail("Untrusted identity must not cause body read")

    monkeypatch.setattr(Request, "stream", forbidden)
    with TestClient(create_app()) as client:
        response = client.request(
            method,
            path,
            headers={
                "Authorization": "Bearer forged",
                "X-Role": "founder",
                "Origin": ORIGIN,
            },
            content=b"PRIVATE_BODY_SECRET",
        )
    assert response.status_code == 401


@pytest.mark.parametrize(
    "token,status",
    [
        ("synthetic-alice", 403),
        ("synthetic-no-mfa", 403),
        ("synthetic-other-issuer", 403),
        ("synthetic-malformed", 401),
        ("synthetic-expired", 401),
    ],
)
def test_only_configured_founder_with_verified_mfa_can_read_or_manage(
    support_api,
    monkeypatch,
    token,
    status,
):
    client, _, opened, _, _ = support_api
    headers = {
        "Authorization": "Bearer " + token,
        "Origin": ORIGIN,
        "X-Role": "founder",
    }

    def forbidden(*args):
        pytest.fail("Rejected founder claims must not cause body read")

    monkeypatch.setattr(Request, "stream", forbidden)
    assert client.get(FOUNDER_PATH, headers=headers).status_code == status
    response = client.post(
        FOUNDER_PATH + "/" + str(uuid4()) + "/status",
        headers=headers,
        content=b'{"status":"closed"}',
    )
    assert response.status_code == status and opened == []


@pytest.mark.parametrize(
    "field",
    [
        "support_enabled",
        "support_retention_seconds",
        "support_policy_reference",
        "support_allowed_origin",
        "support_audit_retention_seconds",
        "support_audit_policy_reference",
    ],
)
def test_missing_support_write_gate_denies_before_body_and_database(
    support_api,
    monkeypatch,
    field,
):
    client, state, opened, _, _ = support_api
    state["settings"] = state["settings"].model_copy(update={field: None})

    def forbidden(*args):
        pytest.fail("Disabled support must not read body")

    monkeypatch.setattr(Request, "stream", forbidden)
    assert (
        client.post(
            CUSTOMER_PATH, headers=WRITE, content=b"PRIVATE_BODY_SECRET"
        ).status_code
        == 503
    )
    assert opened == []


@pytest.mark.parametrize(
    "origin",
    [
        None,
        "null",
        "http://frontend.test",
        "https://foreign.test",
        "https://frontend.test.evil.test",
    ],
)
def test_origin_denial_precedes_body_parse_and_database(
    support_api, monkeypatch, origin
):
    client, _, opened, _, _ = support_api
    headers = dict(ALICE)
    if origin is not None:
        headers["Origin"] = origin

    def forbidden(*args):
        pytest.fail("Rejected Origin must not cause body read")

    monkeypatch.setattr(Request, "stream", forbidden)
    assert (
        client.post(
            CUSTOMER_PATH, headers=headers, content=b"PRIVATE_BODY_SECRET"
        ).status_code
        == 403
    )
    assert opened == []


@pytest.mark.parametrize(
    "change",
    [
        {"owner_key": "a" * 64},
        {"author": "founder"},
        {"status": "closed"},
        {"refund": True},
        {"subject": " "},
        {"body": " "},
        {"subject": "x" * 161},
        {"body": "x" * 4001},
        {"subject": "new\nheader"},
        {"body": 123},
    ],
)
def test_create_body_is_strict_bounded_and_cannot_select_owner_or_privilege(
    support_api,
    change,
):
    client, _, opened, _, _ = support_api
    response = client.post(CUSTOMER_PATH, headers=WRITE, json={**INPUT, **change})
    assert response.status_code == 422 and opened == []
    assert "a" * 64 not in response.text


@pytest.mark.parametrize(
    "payload",
    [
        {"body": "reply", "author": "founder"},
        {"body": "reply", "owner_key": "other"},
        {"body": "reply", "refund": True},
        {"body": " "},
        [],
    ],
)
def test_reply_body_cannot_select_identity_or_financial_action(support_api, payload):
    client, _, opened, _, _ = support_api
    response = client.post(
        CUSTOMER_PATH + "/" + str(uuid4()) + "/messages", headers=WRITE, json=payload
    )
    assert response.status_code == 422 and opened == []


@pytest.mark.parametrize(
    "payload",
    [
        {"status": "refunded"},
        {"status": "closed", "owner_key": "other"},
        {"status": True},
        {"status": "closed", "refund": True},
    ],
)
def test_founder_status_is_only_open_or_closed_without_other_actions(
    support_api, payload
):
    client, _, opened, _, _ = support_api
    response = client.post(
        FOUNDER_PATH + "/" + str(uuid4()) + "/status",
        headers=FOUNDER_WRITE,
        json=payload,
    )
    assert response.status_code == 422 and opened == []


@pytest.mark.parametrize(
    "query",
    [
        "?owner_key=other",
        "?limit=0",
        "?limit=101",
        "?before_id=" + str(uuid4()),
        "?before_created_at=2026-11-05T00:00:00",
    ],
)
def test_list_and_detail_queries_are_bounded_owner_free(support_api, query):
    client, _, _, _, _ = support_api
    for path, headers in ((CUSTOMER_PATH, ALICE), (FOUNDER_PATH, FOUNDER)):
        assert client.get(path + query, headers=headers).status_code == 422
        assert (
            client.get(path + "/" + str(uuid4()) + query, headers=headers).status_code
            == 422
        )


@pytest.mark.parametrize("operation", ["create", "reply", "status"])
def test_support_audit_failure_rolls_back_with_safe_response(
    support_api, monkeypatch, operation
):
    client, _, _, engine, _ = support_api
    detail = create_ticket(client)
    identifier = detail["ticket"]["id"]

    def broken(*args):
        raise SQLAlchemyError("PRIVATE_SUPPORT_AUDIT_SECRET")

    monkeypatch.setattr(AuditRepository, "append", broken)
    if operation == "create":
        response = client.post(CUSTOMER_PATH, headers=WRITE, json=INPUT)
    elif operation == "reply":
        response = client.post(
            CUSTOMER_PATH + "/" + identifier + "/messages",
            headers=WRITE,
            json={"body": "no partial reply"},
        )
    else:
        response = client.post(
            FOUNDER_PATH + "/" + identifier + "/status",
            headers=FOUNDER_WRITE,
            json={"status": "closed"},
        )
    assert response.status_code == 500 and "PRIVATE_" not in response.text
    saved = client.get(CUSTOMER_PATH + "/" + identifier, headers=ALICE).json()
    assert len(saved["messages"]) == 1 and saved["ticket"]["status"] == "open"
    assert len(client.get(CUSTOMER_PATH, headers=ALICE).json()["items"]) == 1
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(AuditEvent)) == 1


def test_raw_body_overflow_and_malformed_json_are_safe_before_database(support_api):
    client, _, opened, _, _ = support_api
    response = client.post(
        CUSTOMER_PATH,
        headers={**WRITE, "Content-Length": "1"},
        content=iter([b"x" * 32768, b"x" * 32768, b"x"]),
    )
    assert response.status_code == 413 and opened == []
    assert client.post(CUSTOMER_PATH, headers=WRITE, content=b"{").status_code == 422
    assert opened == []


def test_declared_body_limit_rejects_without_reading(support_api, monkeypatch):
    client, _, opened, _, _ = support_api

    def forbidden(*args):
        pytest.fail("Declared oversized body must not be read")

    monkeypatch.setattr(Request, "stream", forbidden)
    response = client.post(
        CUSTOMER_PATH,
        content=b"x",
        headers={**WRITE, "Content-Length": str(MAX_SUPPORT_BODY_BYTES + 1)},
    )
    assert response.status_code == 413 and opened == []


@pytest.mark.parametrize(
    "payload",
    [
        b'{"subject":"PRIVATE_PARSE_MARKER","subject":"Allowed","body":"Message"}',
        rb'{"sub\u006aect":"PRIVATE_PARSE_MARKER","subject":"Allowed","body":"Message"}',
        b'{"subject":"Normal","body":NaN,"body":"Allowed PRIVATE_PARSE_MARKER"}',
        b'{"subject":"Normal","body":Infinity,"body":"Allowed PRIVATE_PARSE_MARKER"}',
        b'{"subject":"Normal","body":-Infinity,"body":"Allowed PRIVATE_PARSE_MARKER"}',
        b'{"subject":"Normal","body":"PRIVATE_PARSE_MARKER\xff"}',
        '{"subject":"Normal","body":"PRIVATE_PARSE_MARKER"}'.encode("utf-16"),
        b'{"subject":"Normal","body":'
        + b"[" * 2000
        + b'"PRIVATE_PARSE_MARKER"'
        + b"]" * 2000
        + b"}",
    ],
)
def test_support_rejects_ambiguous_or_invalid_json_without_database_or_details(
    support_api, payload
):
    client, _, opened, _, _ = support_api
    response = client.post(
        CUSTOMER_PATH,
        headers={**WRITE, "Content-Type": "application/json"},
        content=payload,
    )
    assert response.status_code == 422 and opened == []
    assert response.json() == {
        "error": {"code": "validation_error", "message": "Request validation failed"}
    }
    assert response.headers["Cache-Control"] == "private, no-store"


@pytest.mark.parametrize(
    "path,action,headers,payload",
    [
        (CUSTOMER_PATH, "messages", WRITE, b'{"body":"Ignored","body":"Published"}'),
        (FOUNDER_PATH, "status", FOUNDER_WRITE, b'{"status":"closed","status":"open"}'),
        (
            FOUNDER_PATH,
            "messages",
            FOUNDER_WRITE,
            b'{"body":"Ignored","body":"Published"}',
        ),
    ],
)
def test_support_reply_and_status_reject_duplicate_json_before_database(
    support_api, path, action, headers, payload
):
    client, _, opened, _, _ = support_api
    response = client.post(
        f"{path}/{uuid4()}/{action}", headers=headers, content=payload
    )
    assert response.status_code == 422 and opened == []


def test_support_preserves_unambiguous_escaped_keys_and_unicode_text(support_api):
    client, _, opened, _, _ = support_api
    payload = (
        rb'{"sub\u006aect":"\u062f\u0639\u0645",'
        rb'"body":"\u0646\u0635 \ud83d\udc4b"}'
    )
    response = client.post(
        CUSTOMER_PATH,
        headers=WRITE,
        content=payload,
    )
    assert response.status_code == 201 and opened == [True]
    assert response.json()["ticket"]["subject"] == "دعم"
    assert response.json()["messages"][0]["body"] == "نص 👋"


@pytest.mark.parametrize(
    "field,value",
    [
        ("SUPPORT_RETENTION_SECONDS", 0),
        ("SUPPORT_AUDIT_RETENTION_SECONDS", -1),
        ("SUPPORT_POLICY_REFERENCE", ""),
        ("SUPPORT_AUDIT_POLICY_REFERENCE", " "),
        ("SUPPORT_ALLOWED_ORIGIN", "https://user:PRIVATE_SECRET@frontend.test"),
        ("SUPPORT_ALLOWED_ORIGIN", "https://frontend.test/path"),
    ],
)
def test_support_configuration_is_explicit_and_redacted(field, value):
    with pytest.raises(ValueError) as failure:
        Settings(_env_file=None, **{field: value})
    assert "PRIVATE_SECRET" not in str(failure.value)


def test_support_settings_have_no_implicit_activation_or_retention(monkeypatch):
    fields = [
        "SUPPORT_ENABLED",
        "SUPPORT_RETENTION_SECONDS",
        "SUPPORT_POLICY_REFERENCE",
        "SUPPORT_ALLOWED_ORIGIN",
        "SUPPORT_AUDIT_RETENTION_SECONDS",
        "SUPPORT_AUDIT_POLICY_REFERENCE",
    ]
    for field in fields:
        monkeypatch.delenv(field, raising=False)
    settings = Settings(_env_file=None)
    assert not settings.support_enabled
    assert all(getattr(settings, field.lower()) is None for field in fields[1:])


def test_openapi_write_schemas_are_bounded_and_owner_free():
    schema = create_app().openapi()
    create = schema["paths"][CUSTOMER_PATH]["post"]["requestBody"]["content"][
        "application/json"
    ]["schema"]
    assert create["additionalProperties"] is False
    assert set(create["properties"]) == {"subject", "body"}
    assert create["properties"]["body"]["maxLength"] == 4000
    status = schema["paths"][FOUNDER_PATH + "/{identifier}/status"]["post"][
        "requestBody"
    ]["content"]["application/json"]["schema"]
    assert status["properties"]["status"]["enum"] == ["open", "closed"]


def test_real_message_and_ticket_keyset_paging_uses_owner_scoped_cursors(support_api):
    client, _, _, _, _ = support_api
    first = create_ticket(client)
    second = create_ticket(client)
    identifier = first["ticket"]["id"]
    for index in range(4):
        response = client.post(
            CUSTOMER_PATH + "/" + identifier + "/messages",
            headers=WRITE,
            json={"body": f"synthetic reply {index}"},
        )
        assert response.status_code == 201
    seen = []
    cursor = None
    for _ in range(4):
        query = {"limit": 2}
        if cursor:
            query.update(before_created_at=cursor["created_at"], before_id=cursor["id"])
        response = client.get(
            CUSTOMER_PATH + "/" + identifier, headers=ALICE, params=query
        )
        assert response.status_code == 200
        detail = response.json()
        seen.extend(message["id"] for message in detail["messages"])
        cursor = detail["next_cursor"]
        if cursor is None:
            break
    assert len(seen) == len(set(seen)) == 5
    page = client.get(CUSTOMER_PATH, headers=ALICE, params={"limit": 1}).json()
    cursor = page["next_cursor"]
    next_page = client.get(
        CUSTOMER_PATH,
        headers=ALICE,
        params={
            "limit": 1,
            "before_created_at": cursor["created_at"],
            "before_id": cursor["id"],
        },
    ).json()
    assert {page["items"][0]["id"], next_page["items"][0]["id"]} == {
        first["ticket"]["id"],
        second["ticket"]["id"],
    }


@pytest.mark.parametrize(
    "field", ["founder_identity_issuer", "founder_identity_subject"]
)
def test_absent_server_founder_binding_never_grants_support_management(
    support_api,
    monkeypatch,
    field,
):
    client, state, opened, _, _ = support_api
    state["settings"] = state["settings"].model_copy(update={field: None})

    def forbidden(*args):
        pytest.fail("Unbound founder identity must not read request body")

    monkeypatch.setattr(Request, "stream", forbidden)
    assert client.get(FOUNDER_PATH, headers=FOUNDER).status_code == 403
    assert (
        client.post(
            FOUNDER_PATH + "/" + str(uuid4()) + "/status",
            headers=FOUNDER_WRITE,
            content=b'{"status":"closed"}',
        ).status_code
        == 403
    )
    assert opened == []
