from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.database.session import get_db_session
from app.main import create_app
from app.security.dependencies import get_session_verifier
from app.security.identity import VerifiedSession


@pytest.mark.parametrize("mode", ["verified", "expired", "unverified", "default"])
def test_account_session_is_private_minimal_and_does_not_open_database(mode):
    app = create_app()
    expiry = datetime.now(UTC) + timedelta(minutes=-5 if mode == "expired" else 5)

    class Verifier:
        async def verify(self, request):
            return VerifiedSession(
                issuer="private-issuer",
                subject="private-subject",
                email_verified=mode != "unverified",
                mfa_verified=True,
                expires_at=expiry,
            )

    def unexpected_db():
        pytest.fail("Account session must not open a database connection")

    app.dependency_overrides[get_db_session] = unexpected_db
    if mode != "default":
        app.dependency_overrides[get_session_verifier] = Verifier
    with TestClient(app) as client:
        response = client.get(
            "/api/v1/account/session",
            headers={
                "Authorization": "Bearer synthetic-support-test",
                "X-Role": "founder",
            },
        )
    assert response.headers["Cache-Control"] == "private, no-store"
    if mode == "verified":
        assert response.status_code == 200
        assert response.json() == {
            "contract_version": "1.0",
            "email_verified": True,
            "expires_at": expiry.isoformat().replace("+00:00", "Z"),
        }
    else:
        assert response.status_code == 401
    assert "private-" not in response.text
