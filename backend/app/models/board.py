"""Founder board records. No participant integrations or action queue."""

from datetime import datetime

from sqlalchemy import JSON, CheckConstraint, DateTime, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class BoardMeetingRecord(Base):
    __tablename__ = "board_meetings"
    __table_args__ = (
        CheckConstraint("expires_at > created_at", name="ck_board_meeting_expiry"),
        CheckConstraint("version > 0", name="ck_board_meeting_version"),
        Index("ix_board_meeting_owner_page", "owner_key", "created_at", "id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner_key: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    agenda: Mapped[str] = mapped_column(Text, nullable=False)
    minutes: Mapped[str | None] = mapped_column(Text)
    decisions: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    policy_reference: Mapped[str] = mapped_column(String(200), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
