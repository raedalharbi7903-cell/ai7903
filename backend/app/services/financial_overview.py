"""Read-only aggregate of retained billing state, not a financial report."""

from datetime import UTC, datetime
from typing import Literal

from pydantic import AwareDatetime, BaseModel
from sqlalchemy import and_, case, func, select, true
from sqlalchemy.orm import Session

from app.models.billing import BillingEventRecord, SubscriptionRecord


class SubscriptionWindowCounts(BaseModel):
    active: int
    scheduled: int
    expired: int
    no_window: int
    review_required: int


class LedgerProcessingCounts(BaseModel):
    applied: int
    review_required: int


class BillingOverview(BaseModel):
    contract_version: Literal["1.0"] = "1.0"
    scope: Literal["retained_internal_billing_records"] = (
        "retained_internal_billing_records"
    )
    commercial_metrics: Literal["unverified"] = "unverified"
    as_of: AwareDatetime
    subscription_windows: SubscriptionWindowCounts
    ledger_processing: LedgerProcessingCounts


def read_billing_overview(session: Session, as_of: datetime) -> BillingOverview:
    if as_of.tzinfo is None or as_of.utcoffset() is None:
        raise ValueError("Financial overview requires an aware clock")
    now = as_of.astimezone(UTC)
    subscription = SubscriptionRecord
    ledger = BillingEventRecord
    starts = subscription.paid_period_start
    ends = subscription.paid_period_end

    def count_if(condition):
        return func.count(case((condition, 1)))

    # A single statement provides one DB snapshot and returns only scalar counts.
    # A review-required record can still hold an active paid window; the review
    # count is an overlapping flag, not a replacement for access-window state.
    windows = (
        select(
            count_if(and_(starts <= now, now < ends)).label("active"),
            count_if(now < starts).label("scheduled"),
            count_if(ends <= now).label("expired"),
            count_if(starts.is_(None)).label("no_window"),
            count_if(subscription.review_required.is_(True)).label(
                "subscription_review"
            ),
        )
        .where(subscription.created_at <= now, subscription.retained_until > now)
        .subquery()
    )
    events = (
        select(
            count_if(ledger.processing_status == "applied").label("applied"),
            count_if(ledger.processing_status == "review_required").label(
                "ledger_review"
            ),
        )
        .where(ledger.recorded_at <= now, ledger.retained_until > now)
        .subquery()
    )
    row = session.execute(
        select(windows, events).select_from(windows.join(events, true()))
    ).one()
    return BillingOverview(
        as_of=now,
        subscription_windows=SubscriptionWindowCounts(
            active=row.active,
            scheduled=row.scheduled,
            expired=row.expired,
            no_window=row.no_window,
            review_required=row.subscription_review,
        ),
        ledger_processing=LedgerProcessingCounts(
            applied=row.applied,
            review_required=row.ledger_review,
        ),
    )
