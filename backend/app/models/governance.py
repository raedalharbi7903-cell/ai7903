"""Durable proposals and terminal founder decisions; no execution queue."""

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class GovernanceProposalRecord(Base):
    __tablename__ = "governance_proposals"
    __table_args__ = (
        CheckConstraint(
            "(status = 'pending' AND decided_at IS NULL AND rationale IS NULL) OR "
            "(status IN ('approved', 'rejected') AND decided_at IS NOT NULL "
            "AND rationale IS NOT NULL AND decided_at >= created_at "
            "AND decided_at < expires_at)",
            name="ck_governance_decision_state",
        ),
        CheckConstraint("expires_at > created_at", name="ck_governance_expiry"),
        Index("ix_governance_owner_page", "owner_key", "created_at", "id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner_key: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    risk_classification: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    policy_reference: Mapped[str] = mapped_column(String(200), nullable=False)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rationale: Mapped[str | None] = mapped_column(Text)
