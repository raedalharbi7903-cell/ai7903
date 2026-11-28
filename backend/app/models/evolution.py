from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class EvolutionProposalRecord(Base):
    __tablename__ = "evolution_proposals"
    __table_args__ = (
        CheckConstraint("expires_at > created_at", name="ck_evolution_expiry"),
        CheckConstraint(
            "evidence IN ('synthetic_replay', 'disposable_recovery')",
            name="ck_evolution_evidence",
        ),
        CheckConstraint(
            "(outcome IS NULL AND rationale IS NULL AND evaluated_at IS NULL) OR "
            "(outcome IN ('supported', 'inconclusive', 'not_supported') "
            "AND rationale IS NOT NULL AND evaluated_at IS NOT NULL "
            "AND evaluated_at >= created_at AND evaluated_at < expires_at)",
            name="ck_evolution_evaluation",
        ),
        Index("ix_evolution_owner_page", "owner_key", "created_at", "id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner_key: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    evidence: Mapped[str] = mapped_column(String(32), nullable=False)
    evidence_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    policy_reference: Mapped[str] = mapped_column(String(200), nullable=False)
    outcome: Mapped[str | None] = mapped_column(String(16))
    rationale: Mapped[str | None] = mapped_column(Text)
    evaluated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
