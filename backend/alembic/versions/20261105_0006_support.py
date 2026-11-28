"""Add owner-isolated support content without changing financial or analysis data."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20261105_0006"
down_revision: str | None = "20261105_0005"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "support_tickets",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner_key", sa.String(64), nullable=False),
        sa.Column("subject", sa.String(160), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("policy_reference", sa.String(200), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.UniqueConstraint("id", "owner_key", name="uq_support_ticket_owner"),
        sa.CheckConstraint(
            "status IN ('open', 'closed')", name="ck_support_ticket_status"
        ),
        sa.CheckConstraint("expires_at > created_at", name="ck_support_ticket_expiry"),
        sa.CheckConstraint("version > 0", name="ck_support_ticket_version"),
        sa.CheckConstraint(
            "length(subject) BETWEEN 1 AND 160", name="ck_support_subject"
        ),
    )
    op.create_index(
        "ix_support_ticket_owner_page",
        "support_tickets",
        ["owner_key", "created_at", "id"],
    )
    op.create_index(
        "ix_support_ticket_founder_page", "support_tickets", ["created_at", "id"]
    )
    op.create_table(
        "support_messages",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("ticket_id", sa.String(36), nullable=False),
        sa.Column("owner_key", sa.String(64), nullable=False),
        sa.Column("author", sa.String(16), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["ticket_id", "owner_key"],
            ["support_tickets.id", "support_tickets.owner_key"],
            name="fk_support_message_ticket_owner",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "author IN ('customer', 'founder')", name="ck_support_author"
        ),
        sa.CheckConstraint(
            "length(body) BETWEEN 1 AND 4000", name="ck_support_message_body"
        ),
    )
    op.create_index(
        "ix_support_message_page",
        "support_messages",
        ["ticket_id", "owner_key", "created_at", "id"],
    )


def downgrade() -> None:
    op.drop_index("ix_support_message_page", table_name="support_messages")
    op.drop_table("support_messages")
    op.drop_index("ix_support_ticket_founder_page", table_name="support_tickets")
    op.drop_index("ix_support_ticket_owner_page", table_name="support_tickets")
    op.drop_table("support_tickets")
