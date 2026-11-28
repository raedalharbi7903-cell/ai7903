from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.config.settings import get_settings
from app.database.session import get_db_session
from app.main import create_app
from app.security.dependencies import get_session_verifier
from app.security.identity import VerifiedSession


@pytest.mark.parametrize(
    ("subject", "mfa", "broken", "expected"),
    [
        (None, False, False, 401),
        ("customer", True, False, 403),
        ("founder", False, False, 403),
        ("founder", True, False, 200),
        ("founder", True, True, 200),
    ],
)
def test_engineering_status_only_opens_database_for_founder_mfa(
    subject, mfa, broken, expected
):
    application = create_app()
    settings = get_settings().model_copy(
        update={
            "founder_identity_issuer": "synthetic",
            "founder_identity_subject": "founder",
        }
    )
    engine = create_engine("sqlite://")
    opened = []

    if broken:

        @event.listens_for(engine, "before_cursor_execute")
        def unavailable(*_args):
            raise OperationalError("PRIVATE_SQL", {}, Exception("PRIVATE_CREDENTIAL"))

    def database():
        opened.append(True)
        with Session(engine) as session:
            yield session

    class Verifier:
        async def verify(self, request):
            return VerifiedSession(
                issuer="synthetic",
                subject=subject,
                email_verified=True,
                mfa_verified=mfa,
                expires_at=datetime.now(UTC) + timedelta(minutes=5),
            )

    application.dependency_overrides[get_settings] = lambda: settings
    application.dependency_overrides[get_db_session] = database
    if subject is not None:
        application.dependency_overrides[get_session_verifier] = Verifier
    try:
        with TestClient(application) as client:
            response = client.get(
                "/api/v1/founder/engineering/status",
                headers={"X-Role": "founder", "X-MFA": "true"},
            )
        assert response.status_code == expected
        assert response.headers["Cache-Control"] == "private, no-store"
        assert opened == ([True] if expected == 200 else [])
        assert "PRIVATE" not in response.text
        if expected == 200:
            assert response.json() == {
                "contract_version": "1.0",
                "api": "reachable",
                "database": "unavailable" if broken else "reachable",
            }
    finally:
        engine.dispose()
