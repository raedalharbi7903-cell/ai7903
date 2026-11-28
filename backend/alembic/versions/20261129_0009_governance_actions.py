"""Add manual tracking records linked to retained governance proposals."""

import sqlalchemy as sa

from alembic import op

revision = "20261129_0009"
down_revision = "20261129_0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "governance_actions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "proposal_id",
            sa.String(36),
            sa.ForeignKey("governance_proposals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("owner_key", sa.String(64), nullable=False),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("details", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("policy_reference", sa.String(200), nullable=False),
        sa.Column("outcome", sa.String(16)),
        sa.Column("rationale", sa.Text()),
        sa.Column("resolved_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(
            "expires_at > created_at", name="ck_governance_action_expiry"
        ),
        sa.CheckConstraint(
            "(outcome IS NULL AND rationale IS NULL AND resolved_at IS NULL) OR "
            "(outcome IN ('completed', 'cancelled') AND rationale IS NOT NULL "
            "AND resolved_at IS NOT NULL AND resolved_at >= created_at "
            "AND resolved_at < expires_at)",
            name="ck_governance_action_resolution",
        ),
    )
    op.create_index(
        "ix_governance_action_page",
        "governance_actions",
        ["proposal_id", "owner_key", "created_at", "id"],
    )


def downgrade() -> None:
    op.drop_index("ix_governance_action_page", table_name="governance_actions")
    op.drop_table("governance_actions")
