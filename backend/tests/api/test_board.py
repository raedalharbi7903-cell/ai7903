from datetime import UTC, datetime, timedelta

import pytest
from fastapi import Request
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.config.settings import Settings, get_settings
from app.database.base import Base
from app.database.session import get_db_session
from app.main import create_app
from app.models.audit import AuditEvent
from app.models.board import BoardMeetingRecord
from app.repositories.audit import AuditRepository
from app.schemas.board import MAX_DECISIONS
from app.security.dependencies import get_session_verifier
from app.security.identity import SessionVerificationError, VerifiedSession

PATH = "/api/v1/founder/board-meetings"
ORIGIN = "https://founder.test"
FOUNDER = {"Authorization": "Bearer synthetic-founder"}
WRITE = {**FOUNDER, "Origin": ORIGIN}
INPUT = {"title": "اجتماع اصطناعي", "agenda": "PRIVATE_SYNTHETIC_AGENDA"}


@pytest.fixture
def board():
    engine = create_engine(
        "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(engine)
    opens = []
    settings = {
        "value": Settings(
            _env_file=None,
            APP_NAME="board-test",
            APP_ENVIRONMENT="testing",
            LOG_LEVEL="WARNING",
            DATABASE_URL="sqlite://",
            FOUNDER_IDENTITY_ISSUER="synthetic",
            FOUNDER_IDENTITY_SUBJECT="founder",
            BOARD_ENABLED=True,
            BOARD_ALLOWED_ORIGIN=ORIGIN,
            BOARD_RETENTION_SECONDS=3600,
            BOARD_POLICY_REFERENCE="synthetic-only",
            BOARD_AUDIT_RETENTION_SECONDS=7200,
            BOARD_AUDIT_POLICY_REFERENCE="synthetic-audit-only",
        )
    }

    class Verifier:
        async def verify(self, request: Request):
            mode = request.headers.get("Authorization", "").removeprefix(
                "Bearer synthetic-"
            )
            if mode not in {"founder", "no-mfa", "other", "expired"}:
                raise SessionVerificationError
            return VerifiedSession(
                issuer="synthetic",
                subject="other" if mode == "other" else "founder",
                email_verified=True,
                mfa_verified=mode != "no-mfa",
                expires_at=datetime.now(UTC)
                + timedelta(minutes=-5 if mode == "expired" else 5),
            )

    def database():
        opens.append(True)
        with Session(engine) as session:
            yield session

    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings["value"]
    app.dependency_overrides[get_session_verifier] = Verifier
    app.dependency_overrides[get_db_session] = database
    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            yield client, opens, engine, settings
    finally:
        engine.dispose()


@pytest.mark.parametrize(
    ("token", "status"),
    [("unknown", 401), ("other", 403), ("no-mfa", 403), ("expired", 401)],
)
def test_founder_mfa_required_before_persistence_and_parse(board, token, status):
    client, opens, _, _ = board
    response = client.post(
        PATH,
        content=b"{malformed",
        headers={"Authorization": f"Bearer synthetic-{token}", "X-MFA": "true"},
    )
    assert response.status_code == status
    assert response.headers["cache-control"] == "private, no-store"
    assert opens == []


def test_policy_origin_and_payload_gates_precede_database(board):
    client, opens, _, settings = board
    assert client.post(PATH, headers=FOUNDER, json=INPUT).status_code == 403
    duplicate = client.post(
        PATH,
        headers=WRITE,
        content=b'{"title":"one","title":"two","agenda":"a"}',
    )
    assert duplicate.status_code == 422
    assert (
        client.post(PATH, headers=WRITE, json={**INPUT, "execute": True}).status_code
        == 422
    )
    assert (
        client.post(PATH, headers=WRITE, content=b"x" * (96 * 1024 + 1)).status_code
        == 413
    )
    settings["value"] = settings["value"].model_copy(
        update={"board_audit_policy_reference": None}
    )
    assert client.post(PATH, headers=WRITE, json=INPUT).status_code == 503
    settings["value"] = settings["value"].model_copy(update={"board_enabled": False})
    assert client.get(PATH, headers=FOUNDER).status_code == 503
    assert opens == []


def test_agenda_minutes_and_manual_decisions_survive_new_requests(board):
    client, _, engine, _ = board
    created = client.post(PATH, headers=WRITE, json=INPUT)
    assert created.status_code == 201
    meeting = created.json()
    identifier = meeting["id"]
    url = f"{PATH}/{identifier}"
    assert meeting["minutes"] is None and meeting["decisions"] == []
    assert "owner_key" not in meeting
    minutes = client.post(
        url + "/minutes", headers=WRITE, json={"minutes": "PRIVATE_MINUTES"}
    )
    assert minutes.status_code == 200
    assert (
        client.post(
            url + "/minutes", headers=WRITE, json={"minutes": "Overwrite"}
        ).status_code
        == 409
    )
    outcome = client.post(
        url + "/decisions", headers=WRITE, json={"decision": "PRIVATE_DECISION"}
    )
    assert outcome.status_code == 200
    assert outcome.json()["decisions"] == ["PRIVATE_DECISION"]
    assert outcome.json()["minutes"] == "PRIVATE_MINUTES"
    assert outcome.json()["expires_at"] == meeting["expires_at"]
    assert client.get(url, headers=FOUNDER).json() == outcome.json()
    summary = client.get(PATH, headers=FOUNDER)
    assert summary.headers["cache-control"] == "private, no-store"
    assert list(summary.json()["items"][0].keys()) == [
        "id",
        "created_at",
        "expires_at",
        "title",
    ]
    with Session(engine) as session:
        persisted = session.get(BoardMeetingRecord, identifier)
        assert persisted.version == 3
        audit = list(session.scalars(select(AuditEvent)))
        assert {item.action for item in audit} == {
            "board_meeting_created",
            "board_minutes_recorded",
            "board_decision_recorded",
        }
        assert len(audit) == 3
        assert all(item.resource_id == identifier for item in audit)
        assert all("PRIVATE_" not in str(vars(item)) for item in audit)


def test_board_decision_budget_and_expiration(board):
    client, _, engine, _ = board
    identifier = client.post(PATH, headers=WRITE, json=INPUT).json()["id"]
    url = f"{PATH}/{identifier}"
    with Session(engine) as session:
        row = session.get(BoardMeetingRecord, identifier)
        row.decisions = ["Synthetic"] * MAX_DECISIONS
        session.commit()
    response = client.post(
        url + "/decisions", headers=WRITE, json={"decision": "Extra"}
    )
    assert response.status_code == 409
    with Session(engine) as session:
        row = session.get(BoardMeetingRecord, identifier)
        row.created_at = datetime.now(UTC) - timedelta(minutes=5)
        row.expires_at = row.created_at + timedelta(minutes=1)
        session.commit()
    assert client.get(url, headers=FOUNDER).status_code == 404
    assert client.get(PATH, headers=FOUNDER).json()["items"] == []


def test_audit_failure_rolls_back_meeting_mutation(board, monkeypatch):
    client, _, engine, _ = board
    meeting = client.post(PATH, headers=WRITE, json=INPUT).json()
    url = f"{PATH}/{meeting['id']}"

    def fail(_self, _event):
        raise RuntimeError("PRIVATE_AUDIT_FAILURE")

    monkeypatch.setattr(AuditRepository, "append", fail)
    response = client.post(
        url + "/minutes", headers=WRITE, json={"minutes": "No commit"}
    )
    assert response.status_code == 500
    assert "PRIVATE_AUDIT_FAILURE" not in response.text
    assert client.get(url, headers=FOUNDER).json() == meeting
    with Session(engine) as session:
        assert len(list(session.scalars(select(AuditEvent)))) == 1


def test_owner_scope_and_stable_keyset_order(board):
    client, _, _, settings = board
    created = [client.post(PATH, headers=WRITE, json=INPUT).json() for _ in range(3)]
    expected = sorted(
        created,
        key=lambda row: (datetime.fromisoformat(row["created_at"]), row["id"]),
        reverse=True,
    )
    first = client.get(PATH, headers=FOUNDER, params={"limit": 1}).json()
    cursor = first["next_cursor"]
    second = client.get(
        PATH,
        headers=FOUNDER,
        params={
            "limit": 1,
            "before_created_at": cursor["created_at"],
            "before_id": cursor["id"],
        },
    ).json()
    assert first["items"][0]["id"] == expected[0]["id"]
    assert second["items"][0]["id"] == expected[1]["id"]
    settings["value"] = settings["value"].model_copy(
        update={"founder_identity_subject": "other"}
    )
    other = {"Authorization": "Bearer synthetic-other"}
    assert client.get(PATH, headers=other).json()["items"] == []
    assert client.get(f"{PATH}/{expected[0]['id']}", headers=other).status_code == 404
