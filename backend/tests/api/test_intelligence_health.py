from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from app.config.settings import get_settings
from app.main import create_app
from app.security.dependencies import get_session_verifier
from app.security.identity import VerifiedSession
from tests.api.test_analysis import payload


def test_founder_sees_only_real_demo_validation_counts():
    application = create_app()
    settings = get_settings().model_copy(
        update={
            "environment": "testing",
            "founder_identity_issuer": "synthetic",
            "founder_identity_subject": "founder",
        }
    )
    application.dependency_overrides[get_settings] = lambda: settings

    class Verifier:
        async def verify(self, request):
            return VerifiedSession(
                issuer="synthetic",
                subject="founder",
                email_verified=True,
                mfa_verified=request.headers.get("Authorization") == "synthetic-mfa",
                expires_at=datetime.now(UTC) + timedelta(minutes=5),
            )

    path = "/api/v1/founder/intelligence-health/analysis-activity"
    with TestClient(application) as client:
        assert client.get(path).status_code == 401
        application.dependency_overrides[get_session_verifier] = Verifier
        assert client.get(path, headers={"X-MFA": "true"}).status_code == 403
        assert client.post("/api/v1/analysis", json={}).status_code == 422
        analysis = client.post("/api/v1/analysis", json=payload())
        assert analysis.status_code == 200
        result = client.get(path, headers={"Authorization": "synthetic-mfa"})
        assert result.status_code == 200
        assert result.headers["Cache-Control"] == "private, no-store"
        assert result.json() == {
            "contract_version": "1.0",
            "scope": "application_instance_demo_api",
            "calibration": "uncalibrated",
            "validation_counts": {
                name: int(name == analysis.json()["validation"])
                for name in ("pass", "fail", "degraded")
            },
        }

    assert not any(create_app().state.analysis_activity.snapshot().values())
