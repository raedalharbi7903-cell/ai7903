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
from app.models.governance import GovernanceProposalRecord
from app.repositories.audit import AuditRepository
from app.security.dependencies import get_session_verifier
from app.security.identity import SessionVerificationError, VerifiedSession

PATH = "/api/v1/founder/decisions/proposals"
ORIGIN = "https://founder.test"
FOUNDER = {"Authorization": "Bearer synthetic-founder"}
WRITE = {**FOUNDER, "Origin": ORIGIN}
INPUT = {
    "title": "مقترح اصطناعي",
    "summary": "PRIVATE_PROPOSAL_TEXT",
    "risk_classification": "تصنيف يدوي",
}


@pytest.fixture
def governance():
    engine = create_engine(
        "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(engine)
    opens = []
    settings = {
        "value": Settings(
            _env_file=None,
            APP_NAME="governance-test",
            APP_ENVIRONMENT="testing",
            LOG_LEVEL="WARNING",
            DATABASE_URL="sqlite://",
            FOUNDER_IDENTITY_ISSUER="synthetic",
            FOUNDER_IDENTITY_SUBJECT="founder",
            GOVERNANCE_ENABLED=True,
            GOVERNANCE_ALLOWED_ORIGIN=ORIGIN,
            GOVERNANCE_RETENTION_SECONDS=3600,
            GOVERNANCE_POLICY_REFERENCE="synthetic-only",
            GOVERNANCE_AUDIT_RETENTION_SECONDS=7200,
            GOVERNANCE_AUDIT_POLICY_REFERENCE="synthetic-audit-only",
        ),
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
def test_founder_is_verified_before_payload_or_db(governance, token, status):
    client, opens, _, _ = governance
    headers = {
        "Authorization": f"Bearer synthetic-{token}",
        "X-MFA": "true",
        "X-Role": "founder",
    }
    response = client.post(PATH, content=b"{bad json", headers=headers)
    assert response.status_code == status
    assert response.headers["cache-control"] == "private, no-store"
    assert opens == []


@pytest.mark.parametrize(
    "missing",
    [
        "governance_enabled",
        "governance_policy_reference",
        "governance_retention_seconds",
        "governance_audit_retention_seconds",
        "governance_audit_policy_reference",
        "governance_allowed_origin",
    ],
)
def test_purpose_and_audit_configuration_gate_writes_before_the_database(
    governance, missing
):
    client, opens, _, settings = governance
    settings["value"] = settings["value"].model_copy(
        update={missing: False if missing == "governance_enabled" else None}
    )
    assert client.post(PATH, headers=WRITE, json=INPUT).status_code == 503
    assert not opens


def test_origin_and_ambiguous_payloads_fail_before_database(governance):
    client, opens, _, _ = governance
    assert client.post(PATH, headers=FOUNDER, json=INPUT).status_code == 403
    assert (
        client.post(
            PATH, headers=WRITE, content=b'{"title":"private","title":"duplicate"}'
        ).status_code
        == 422
    )
    assert (
        client.post(
            PATH, headers=WRITE, json={**INPUT, "owner_key": "forged"}
        ).status_code
        == 422
    )
    assert client.post(PATH, headers=WRITE, content=b"x" * 65537).status_code == 413
    assert not opens


def test_recorded_decision_is_terminal_and_never_enqueues_work(governance):
    client, _, engine, _ = governance
    response = client.post(PATH, headers=WRITE, json=INPUT)
    assert response.status_code == 201
    assert response.headers["cache-control"] == "private, no-store"
    proposal = response.json()
    assert proposal["status"] == "pending"
    assert proposal["decided_at"] is None
    assert proposal["rationale"] is None
    assert "owner_key" not in proposal
    path = f"{PATH}/{proposal['id']}"
    decided = client.post(
        f"{path}/decision",
        headers=WRITE,
        json={"outcome": "approved", "rationale": "PRIVATE_DECISION_TEXT"},
    )
    assert decided.status_code == 200
    assert decided.json()["status"] == "approved"
    assert decided.json()["expires_at"] == proposal["expires_at"]
    assert (
        client.post(
            f"{path}/decision",
            headers=WRITE,
            json={
                "outcome": "rejected",
                "rationale": "Another outcome",
            },
        ).status_code
        == 409
    )
    assert client.get(path, headers=FOUNDER).json() == decided.json()
    with Session(engine) as session:
        rows = list(session.scalars(select(GovernanceProposalRecord)))
        audits = list(session.scalars(select(AuditEvent)))
        assert len(rows) == 1
        assert {audit.action for audit in audits} == {
            "governance_proposal_created",
            "governance_proposal_approved",
        }
        for audit in audits:
            assert audit.resource_id == proposal["id"]
            assert audit.policy_reference == "synthetic-audit-only"
            assert all("PRIVATE_" not in str(value) for value in vars(audit).values())


def test_status_filter_keyset_retention_and_identity_scope(governance):
    client, _, engine, settings = governance
    created = [client.post(PATH, headers=WRITE, json=INPUT).json() for _ in range(3)]
    ids = [
        row["id"]
        for row in sorted(
            created,
            key=lambda row: (datetime.fromisoformat(row["created_at"]), row["id"]),
        )
    ]
    response = client.get(f"{PATH}?limit=1&status=pending", headers=FOUNDER)
    first = response.json()
    cursor = first["next_cursor"]
    second = client.get(
        PATH,
        headers=FOUNDER,
        params={
            "limit": 1,
            "status": "pending",
            "before_created_at": cursor["created_at"],
            "before_id": cursor["id"],
        },
    ).json()
    assert first["items"][0]["id"] == ids[2]
    assert second["items"][0]["id"] == ids[1]
    with Session(engine) as session:
        row = session.get(GovernanceProposalRecord, ids[0])
        row.created_at = datetime.now(UTC) - timedelta(minutes=5)
        row.expires_at = row.created_at + timedelta(minutes=1)
        session.commit()
    assert client.get(f"{PATH}/{ids[0]}", headers=FOUNDER).status_code == 404
    settings["value"] = settings["value"].model_copy(
        update={"founder_identity_subject": "other"}
    )
    headers = {"Authorization": "Bearer synthetic-other"}
    assert client.get(f"{PATH}/{ids[2]}", headers=headers).status_code == 404
    assert client.get(PATH, headers=headers).json()["items"] == []


def test_audit_failure_rolls_back_decision(governance, monkeypatch):
    client, _, engine, _ = governance
    proposal = client.post(PATH, headers=WRITE, json=INPUT).json()

    def fail(_self, _event):
        raise RuntimeError("PRIVATE AUDIT FAILURE")

    monkeypatch.setattr(AuditRepository, "append", fail)
    response = client.post(
        f"{PATH}/{proposal['id']}/decision",
        headers=WRITE,
        json={
            "outcome": "rejected",
            "rationale": "Not adopted",
        },
    )
    assert response.status_code == 500
    assert "PRIVATE AUDIT FAILURE" not in response.text
    assert client.get(f"{PATH}/{proposal['id']}", headers=FOUNDER).json() == proposal
    with Session(engine) as session:
        assert len(list(session.scalars(select(AuditEvent)))) == 1
