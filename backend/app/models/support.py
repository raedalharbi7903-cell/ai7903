"""Expiring owner-scoped support content and immutable message authorship."""

from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class SupportTicketRecord(Base):
    __tablename__ = "support_tickets"
    __table_args__ = (
        UniqueConstraint("id", "owner_key", name="uq_support_ticket_owner"),
        CheckConstraint(
            "status IN ('open', 'closed')", name="ck_support_ticket_status"
        ),
        CheckConstraint("expires_at > created_at", name="ck_support_ticket_expiry"),
        CheckConstraint("version > 0", name="ck_support_ticket_version"),
        CheckConstraint("length(subject) BETWEEN 1 AND 160", name="ck_support_subject"),
        Index("ix_support_ticket_owner_page", "owner_key", "created_at", "id"),
        Index("ix_support_ticket_founder_page", "created_at", "id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner_key: Mapped[str] = mapped_column(String(64), nullable=False)
    subject: Mapped[str] = mapped_column(String(160), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    policy_reference: Mapped[str] = mapped_column(String(200), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)

    __mapper_args__ = {"version_id_col": version}


class SupportMessageRecord(Base):
    __tablename__ = "support_messages"
    __table_args__ = (
        ForeignKeyConstraint(
            ["ticket_id", "owner_key"],
            ["support_tickets.id", "support_tickets.owner_key"],
            name="fk_support_message_ticket_owner",
            ondelete="CASCADE",
        ),
        CheckConstraint("author IN ('customer', 'founder')", name="ck_support_author"),
        CheckConstraint(
            "length(body) BETWEEN 1 AND 4000", name="ck_support_message_body"
        ),
        Index("ix_support_message_page", "ticket_id", "owner_key", "created_at", "id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    ticket_id: Mapped[str] = mapped_column(String(36), nullable=False)
    owner_key: Mapped[str] = mapped_column(String(64), nullable=False)
    author: Mapped[str] = mapped_column(String(16), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
