"""initial schema

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-23
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_initial"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "runs",
        sa.Column("run_id", sa.String(), nullable=False),
        sa.Column("adapter", sa.String(), nullable=False),
        sa.Column("suite", sa.String(), nullable=False),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("started_at", sa.String(), nullable=False),
        sa.Column("finished_at", sa.String(), nullable=True),
        sa.Column("metadata_json", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("run_id"),
    )
    op.create_table(
        "case_results",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("run_id", sa.String(), nullable=False),
        sa.Column("case_id", sa.String(), nullable=False),
        sa.Column("hard_pass", sa.Integer(), nullable=False),
        sa.Column("soft_warning_count", sa.Integer(), nullable=False),
        sa.Column("result_json", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("run_id", "case_id", name="uq_case_results_run_case"),
    )
    op.create_index("ix_case_results_run_id", "case_results", ["run_id"])
    op.create_table(
        "run_cases",
        sa.Column("run_id", sa.String(), nullable=False),
        sa.Column("case_id", sa.String(), nullable=False),
        sa.Column("case_sha256", sa.String(), nullable=False),
        sa.PrimaryKeyConstraint("run_id", "case_id"),
    )
    op.create_table(
        "reviews",
        sa.Column("run_id", sa.String(), nullable=False),
        sa.Column("case_id", sa.String(), nullable=False),
        sa.Column("decision", sa.String(), nullable=False),
        sa.Column("conclusion", sa.Text(), nullable=False),
        sa.Column("reviewed_at", sa.String(), nullable=False),
        sa.PrimaryKeyConstraint("run_id", "case_id"),
    )


def downgrade() -> None:
    op.drop_table("reviews")
    op.drop_table("run_cases")
    op.drop_index("ix_case_results_run_id", table_name="case_results")
    op.drop_table("case_results")
    op.drop_table("runs")
