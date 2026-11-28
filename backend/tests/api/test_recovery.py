from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.api.v1 import recovery
from app.config.settings import get_settings
from app.main import create_app
from app.security.dependencies import get_session_verifier
from app.security.identity import SessionVerificationError, VerifiedSession


@pytest.fixture
def client():
    app = create_app()

    class Verifier:
        async def verify(self, request):
            token = request.headers.get("Authorization")
            if token not in ("founder", "founder-no-mfa", "other"):
                raise SessionVerificationError
            return VerifiedSession(
                issuer="test",
                subject="other" if token == "other" else "founder",
                email_verified=True,
                mfa_verified=token != "founder-no-mfa",
                expires_at=datetime.now(UTC) + timedelta(minutes=1),
            )

    app.dependency_overrides[get_session_verifier] = Verifier
    app.dependency_overrides[get_settings] = lambda: SimpleNamespace(
        founder_identity_issuer="test", founder_identity_subject="founder"
    )
    with TestClient(app) as test_client:
        yield test_client


PATH = "/api/v1/founder/mission-control/recovery"


@pytest.mark.parametrize(
    ("token", "status"), [(None, 401), ("founder-no-mfa", 403), ("other", 403)]
)
def test_denial_precedes_receipt_read(client, monkeypatch, token, status):
    def unexpected():
        pytest.fail("Authorization must precede receipt access")

    monkeypatch.setattr(recovery, "read_receipt", unexpected)
    headers = {"Authorization": token} if token else {}
    result = client.get(PATH, headers=headers)
    assert result.status_code == status
    assert result.headers["Cache-Control"] == "private, no-store"


def test_returns_exact_historical_evidence_not_production_health(client):
    result = client.get(PATH, headers={"Authorization": "founder"})
    assert result.status_code == 200
    assert result.headers["Cache-Control"] == "private, no-store"
    assert result.json() == {
        "contract_version": "1.0",
        "production_backup_health": "unverified",
        "receipt": {
            "scope": "disposable_postgresql_ci",
            "source_commit": "2dd685f66b32c988179f32116b874d846e46a6a2",
            "workflow_run": 46190048012,
            "workflow_job": 141118545772,
            "completed_at": "2026-11-28T21:10:46Z",
            "integration_tests_passed": 30,
            "backup_restore": "pass",
            "migration_restore": "pass",
        },
    }


@pytest.mark.parametrize("contents", [None, b'{"password":"PRIVATE"}', b"x" * 4097])
def test_missing_invalid_or_oversized_receipt_is_unverified(
    client, monkeypatch, tmp_path, contents
):
    path = tmp_path / "recovery.json"
    if contents is not None:
        path.write_bytes(contents)
    monkeypatch.setattr(recovery, "RECEIPT_PATH", path)
    response = client.get(PATH, headers={"Authorization": "founder"})
    assert response.status_code == 200
    assert response.json() == {
        "contract_version": "1.0",
        "production_backup_health": "unverified",
        "receipt": None,
    }
    assert "PRIVATE" not in response.text
