"""Add the founder governance proposal register without changing existing data."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20261129_0007"
down_revision: str | None = "20261105_0006"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "governance_proposals",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner_key", sa.String(64), nullable=False),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("risk_classification", sa.String(80), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("policy_reference", sa.String(200), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
        sa.Column("rationale", sa.Text()),
        sa.CheckConstraint(
            "(status = 'pending' AND decided_at IS NULL AND rationale IS NULL) OR "
            "(status IN ('approved', 'rejected') AND decided_at IS NOT NULL "
            "AND rationale IS NOT NULL AND decided_at >= created_at "
            "AND decided_at < expires_at)",
            name="ck_governance_decision_state",
        ),
        sa.CheckConstraint("expires_at > created_at", name="ck_governance_expiry"),
    )
    op.create_index(
        "ix_governance_owner_page",
        "governance_proposals",
        ["owner_key", "created_at", "id"],
    )


def downgrade() -> None:
    op.drop_index("ix_governance_owner_page", table_name="governance_proposals")
    op.drop_table("governance_proposals")
