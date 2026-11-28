from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi import Request
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.config.settings import Settings, get_settings
from app.database.base import Base
from app.database.session import get_db_session
from app.main import create_app
from app.models.billing import BillingEventRecord, SubscriptionRecord
from app.security.dependencies import get_session_verifier
from app.security.identity import SessionVerificationError, VerifiedSession
from app.services.financial_overview import read_billing_overview

PATH = "/api/v1/founder/financial-center/billing-overview"
FOUNDER = {"Authorization": "Bearer synthetic-founder"}


def insert_rows(session: Session, now: datetime) -> None:
    for i, start, end, retained, review in (
        (1, -1, 1, 3, True),
        (2, 1, 3, 4, False),
        (3, -4, -1, 2, False),
        (4, None, None, 2, False),
        (5, -2, -1, -1, True),
    ):
        session.add(
            SubscriptionRecord(
                id=str(uuid4()),
                owner_key=f"{i:064x}",
                plan="monthly",
                created_at=now - timedelta(days=5),
                updated_at=now - timedelta(days=4),
                retained_until=now + timedelta(days=retained),
                paid_period_start=(
                    now + timedelta(days=start) if start is not None else None
                ),
                paid_period_end=now + timedelta(days=end) if end is not None else None,
                cancel_at_period_end=False,
                renewal_consent=False,
                consent_reference=None,
                review_required=review,
                version=1,
                policy_reference="PRIVATE_POLICY",
            )
        )
    for i, status, retained in (
        (1, "applied", 1),
        (2, "review_required", 1),
        (3, "applied", -1),
    ):
        session.add(
            BillingEventRecord(
                id=str(uuid4()),
                owner_key=f"{i:064x}",
                provider="PRIVATE_PROVIDER",
                provider_event_id=f"PRIVATE_EVENT_{i}",
                fingerprint=f"{i:064x}",
                kind="refund",
                occurred_at=now - timedelta(days=3),
                recorded_at=now - timedelta(days=2),
                retained_until=now + timedelta(days=retained),
                policy_reference="PRIVATE_POLICY",
                amount_minor=123456,
                currency="USD",
                processing_status=status,
                review_reason=None,
            )
        )
    session.commit()


@pytest.fixture
def finance():
    engine = create_engine(
        "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        insert_rows(session, datetime.now(UTC))
    opened = []
    settings = {
        "current": Settings(
            _env_file=None,
            APP_NAME="finance-test",
            APP_ENVIRONMENT="testing",
            LOG_LEVEL="WARNING",
            DATABASE_URL="sqlite://",
            FOUNDER_IDENTITY_ISSUER="synthetic",
            FOUNDER_IDENTITY_SUBJECT="founder",
            BILLING_ENABLED=True,
            BILLING_RETENTION_SECONDS=3600,
            BILLING_POLICY_REFERENCE="synthetic-billing",
            FINANCIAL_OVERVIEW_ENABLED=True,
            FINANCIAL_OVERVIEW_POLICY_REFERENCE="synthetic-finance",
        )
    }

    class Verifier:
        async def verify(self, request: Request):
            token = request.headers.get("Authorization", "")
            if token not in {
                "Bearer synthetic-founder",
                "Bearer synthetic-no-mfa",
                "Bearer synthetic-other",
            }:
                raise SessionVerificationError
            return VerifiedSession(
                issuer="synthetic",
                subject="other" if token.endswith("other") else "founder",
                email_verified=True,
                mfa_verified=not token.endswith("no-mfa"),
                expires_at=datetime.now(UTC) + timedelta(minutes=5),
            )

    def database():
        opened.append(True)
        with Session(engine) as session:
            yield session

    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings["current"]
    app.dependency_overrides[get_session_verifier] = Verifier
    app.dependency_overrides[get_db_session] = database
    try:
        with TestClient(app) as client:
            yield client, opened, settings
    finally:
        engine.dispose()


@pytest.mark.parametrize(
    ("token", "status"),
    [
        ("unknown", 401),
        ("no-mfa", 403),
        ("other", 403),
    ],
)
def test_founder_only_before_database(finance, token, status):
    client, opened, _ = finance
    response = client.get(
        PATH,
        headers={
            "Authorization": f"Bearer synthetic-{token}",
            "X-MFA": "true",
            "X-Role": "founder",
        },
    )
    assert response.status_code == status
    assert response.headers["cache-control"] == "private, no-store"
    assert opened == []


@pytest.mark.parametrize(
    "change",
    [
        {"financial_overview_enabled": False},
        {"financial_overview_policy_reference": None},
        {"billing_enabled": False},
    ],
)
def test_financial_and_billing_opt_in_are_both_required(finance, change):
    client, opened, settings = finance
    settings["current"] = settings["current"].model_copy(update=change)
    assert client.get(PATH, headers=FOUNDER).status_code == 503
    assert opened == []


def test_snapshot_counts_retained_records_and_no_individual_or_money_fields(finance):
    client, _, _ = finance
    response = client.get(PATH, headers=FOUNDER)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    body = response.json()
    assert set(body) == {
        "contract_version",
        "scope",
        "commercial_metrics",
        "as_of",
        "subscription_windows",
        "ledger_processing",
    }
    assert body["scope"] == "retained_internal_billing_records"
    assert body["commercial_metrics"] == "unverified"
    assert body["subscription_windows"] == {
        "active": 1,
        "scheduled": 1,
        "expired": 1,
        "no_window": 1,
        "review_required": 1,
    }
    assert body["ledger_processing"] == {"applied": 1, "review_required": 1}
    for private in ("PRIVATE_", "123456", "USD", "owner_key", "provider", "currency"):
        assert private not in response.text


def test_empty_and_exact_retention_and_access_boundaries():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    now = datetime(2026, 11, 29, tzinfo=UTC)
    try:
        with Session(engine) as session:
            empty = read_billing_overview(session, now)
            assert empty.commercial_metrics == "unverified"
            assert not any(empty.subscription_windows.model_dump().values())
            assert not any(empty.ledger_processing.model_dump().values())
        with Session(engine) as session:
            insert_rows(session, now)
        with Session(engine) as session:
            end = read_billing_overview(session, now + timedelta(days=1))
            assert end.subscription_windows.active == 1  # scheduled window now active
            assert end.subscription_windows.expired == 2
            assert end.subscription_windows.scheduled == 0
            assert not any(end.ledger_processing.model_dump().values())
    finally:
        engine.dispose()
