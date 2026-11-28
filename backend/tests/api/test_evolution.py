from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.v1 import evolution as routes
from app.config.settings import Settings, get_settings
from app.database.base import Base
from app.database.session import get_db_session
from app.main import create_app
from app.models.audit import AuditEvent
from app.repositories.audit import AuditRepository
from app.security.dependencies import get_session_verifier
from app.security.identity import SessionVerificationError, VerifiedSession

PREFIX = "/api/v1/founder/evolution"
PATH = PREFIX + "/proposals"
ORIGIN = "https://evolution.test"
AUTH = {"Authorization": "Bearer synthetic-founder"}
WRITE = {**AUTH, "Origin": ORIGIN}
PROPOSAL = {
    "title": "تحسين اصطناعي",
    "summary": "PRIVATE_PROPOSAL",
    "evidence": "synthetic_replay",
}
EVALUATION = {"outcome": "inconclusive", "rationale": "PRIVATE_EVALUATION"}


@pytest.fixture
def evolution():
    engine = create_engine(
        "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(engine)
    settings = Settings(
        _env_file=None,
        APP_NAME="evolution-test",
        APP_ENVIRONMENT="testing",
        LOG_LEVEL="WARNING",
        DATABASE_URL="sqlite://",
        FOUNDER_IDENTITY_ISSUER="synthetic",
        FOUNDER_IDENTITY_SUBJECT="founder",
        EVOLUTION_ENABLED=True,
        EVOLUTION_RETENTION_SECONDS=3600,
        EVOLUTION_POLICY_REFERENCE="synthetic-evolution",
        EVOLUTION_ALLOWED_ORIGIN=ORIGIN,
        EVOLUTION_AUDIT_RETENTION_SECONDS=7200,
        EVOLUTION_AUDIT_POLICY_REFERENCE="synthetic-audit",
    )
    opens = []
    app = create_app()

    class Verifier:
        async def verify(self, request):
            token = request.headers.get("Authorization")
            if token not in ("Bearer synthetic-founder", "Bearer synthetic-no-mfa"):
                raise SessionVerificationError
            return VerifiedSession(
                issuer="synthetic",
                subject="founder",
                email_verified=True,
                mfa_verified=token == "Bearer synthetic-founder",
                expires_at=datetime.now(UTC) + timedelta(minutes=5),
            )

    def db():
        opens.append(True)
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_session_verifier] = Verifier
    app.dependency_overrides[get_db_session] = db
    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            yield client, opens, engine, app, settings
    finally:
        engine.dispose()


def test_auth_origin_and_validation_precede_database(evolution):
    client, opens, _, app, settings = evolution
    assert client.get(PATH, headers={"X-Role": "founder"}).status_code == 401
    assert (
        client.get(
            PATH, headers={"Authorization": "Bearer synthetic-no-mfa", "X-MFA": "true"}
        ).status_code
        == 403
    )
    assert client.post(PATH, headers=AUTH, json=PROPOSAL).status_code == 403
    assert (
        client.post(
            PATH, headers=WRITE, json={**PROPOSAL, "evidence": "other"}
        ).status_code
        == 422
    )
    app.dependency_overrides[get_settings] = lambda: settings.model_copy(
        update={"evolution_enabled": False}
    )
    assert client.get(PATH, headers=AUTH).status_code == 503
    assert not opens


def test_founder_evaluates_exact_local_evidence_once_and_audits(evolution):
    client, opens, engine, _, _ = evolution
    evidence = client.get(PREFIX + "/evidence", headers=AUTH)
    assert evidence.status_code == 200
    assert evidence.headers["cache-control"] == "private, no-store"
    assert not opens
    sources = {
        item["evidence"]: item["evidence_sha256"] for item in evidence.json()["items"]
    }
    assert set(sources) == {"synthetic_replay", "disposable_recovery"}
    created = client.post(PATH, headers=WRITE, json=PROPOSAL)
    assert created.status_code == 201
    record = created.json()
    assert record["evidence_sha256"] == sources["synthetic_replay"]
    assert record["outcome"] is None and record["evaluated_at"] is None
    endpoint = f"{PATH}/{record['id']}/evaluation"
    result = client.post(endpoint, headers=WRITE, json=EVALUATION)
    assert result.status_code == 200
    assert result.json()["outcome"] == "inconclusive"
    assert result.json()["expires_at"] == record["expires_at"]
    assert client.post(endpoint, headers=WRITE, json=EVALUATION).status_code == 409
    assert client.get(PATH, headers=AUTH).json()["items"] == [result.json()]
    with Session(engine) as session:
        audits = list(session.scalars(select(AuditEvent)))
        assert {row.action for row in audits} == {
            "evolution_proposal_created",
            "evolution_evaluation_recorded",
        }
        assert all(row.resource_id == record["id"] for row in audits)
        assert all("PRIVATE_" not in str(vars(row)) for row in audits)


def test_evaluation_refuses_missing_original_evidence_and_audit_failure(
    evolution, monkeypatch
):
    client, _, _, _, _ = evolution
    record = client.post(PATH, headers=WRITE, json=PROPOSAL).json()
    endpoint = f"{PATH}/{record['id']}/evaluation"
    original = routes.read_evidence()
    assert original is not None
    with monkeypatch.context() as patch:
        patch.setattr(routes, "read_evidence", lambda: None)
        assert client.post(endpoint, headers=WRITE, json=EVALUATION).status_code == 409
        assert client.post(PATH, headers=WRITE, json=PROPOSAL).status_code == 503
    with monkeypatch.context() as patch:
        changed = original.model_copy(update={"source_sha256": "0" * 64})
        patch.setattr(routes, "read_evidence", lambda: changed)
        assert client.post(endpoint, headers=WRITE, json=EVALUATION).status_code == 409

    def fail(*_args):
        raise RuntimeError("PRIVATE_BACKEND_FAILURE")

    monkeypatch.setattr(AuditRepository, "append", fail)
    failed = client.post(endpoint, headers=WRITE, json=EVALUATION)
    assert failed.status_code == 500 and "PRIVATE_BACKEND_FAILURE" not in failed.text
    assert client.get(PATH, headers=AUTH).json()["items"] == [record]
