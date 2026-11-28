"""Founder-only Financial Center operational record overview."""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends

from app.core.exceptions import APIError
from app.dependencies.billing import configured_policy
from app.dependencies.factories import DatabaseSession
from app.dependencies.governance import Configuration, FounderIdentity
from app.dependencies.history import private_history_response
from app.services.financial_overview import BillingOverview, read_billing_overview

router = APIRouter(
    prefix="/founder/financial-center",
    tags=["founder-financial-center"],
    dependencies=[Depends(private_history_response)],
)


def require_overview_policy(_actor: FounderIdentity, settings: Configuration) -> None:
    if (
        not settings.financial_overview_enabled
        or not settings.financial_overview_policy_reference
    ):
        raise APIError(
            503, "financial_overview_unavailable", "Financial overview unavailable"
        )
    configured_policy(settings)


@router.get(
    "/billing-overview",
    response_model=BillingOverview,
    dependencies=[Depends(require_overview_policy)],
)
def billing_overview(actor: FounderIdentity, db: DatabaseSession) -> BillingOverview:
    now = datetime.now(UTC)
    if actor.expires_at <= now:
        raise APIError(401, "authentication_required", "Access denied")
    result = read_billing_overview(db, now)
    if actor.expires_at <= datetime.now(UTC):
        raise APIError(401, "authentication_required", "Access denied")
    return result
