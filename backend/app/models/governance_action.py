"""Founder-entered work records linked to governance, never executable tasks."""

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class GovernanceActionRecord(Base):
    __tablename__ = "governance_actions"
    __table_args__ = (
        CheckConstraint("expires_at > created_at", name="ck_governance_action_expiry"),
        CheckConstraint(
            "(outcome IS NULL AND rationale IS NULL AND resolved_at IS NULL) OR "
            "(outcome IN ('completed', 'cancelled') AND rationale IS NOT NULL "
            "AND resolved_at IS NOT NULL AND resolved_at >= created_at "
            "AND resolved_at < expires_at)",
            name="ck_governance_action_resolution",
        ),
        Index(
            "ix_governance_action_page", "proposal_id", "owner_key", "created_at", "id"
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    proposal_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("governance_proposals.id", ondelete="CASCADE"),
        nullable=False,
    )
    owner_key: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    details: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    policy_reference: Mapped[str] = mapped_column(String(200), nullable=False)
    outcome: Mapped[str | None] = mapped_column(String(16))
    rationale: Mapped[str | None] = mapped_column(Text)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
