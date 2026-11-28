"""Add isolated founder records without changing earlier tables."""

import sqlalchemy as sa

from alembic import op

revision = "20261129_0008"
down_revision = "20261129_0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "board_meetings",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner_key", sa.String(64), nullable=False),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("agenda", sa.Text(), nullable=False),
        sa.Column("minutes", sa.Text()),
        sa.Column("decisions", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("policy_reference", sa.String(200), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.CheckConstraint("expires_at > created_at", name="ck_board_meeting_expiry"),
        sa.CheckConstraint("version > 0", name="ck_board_meeting_version"),
    )
    op.create_index(
        "ix_board_meeting_owner_page",
        "board_meetings",
        ["owner_key", "created_at", "id"],
    )
    op.create_table(
        "evolution_proposals",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner_key", sa.String(64), nullable=False),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("evidence", sa.String(32), nullable=False),
        sa.Column("evidence_sha256", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("policy_reference", sa.String(200), nullable=False),
        sa.Column("outcome", sa.String(16)),
        sa.Column("rationale", sa.Text()),
        sa.Column("evaluated_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("expires_at > created_at", name="ck_evolution_expiry"),
        sa.CheckConstraint(
            "evidence IN ('synthetic_replay', 'disposable_recovery')",
            name="ck_evolution_evidence",
        ),
        sa.CheckConstraint(
            "(outcome IS NULL AND rationale IS NULL AND evaluated_at IS NULL) OR "
            "(outcome IN ('supported', 'inconclusive', 'not_supported') "
            "AND rationale IS NOT NULL AND evaluated_at IS NOT NULL "
            "AND evaluated_at >= created_at AND evaluated_at < expires_at)",
            name="ck_evolution_evaluation",
        ),
    )
    op.create_index(
        "ix_evolution_owner_page",
        "evolution_proposals",
        ["owner_key", "created_at", "id"],
    )


def downgrade() -> None:
    op.drop_index("ix_evolution_owner_page", table_name="evolution_proposals")
    op.drop_table("evolution_proposals")
    op.drop_index("ix_board_meeting_owner_page", table_name="board_meetings")
    op.drop_table("board_meetings")
