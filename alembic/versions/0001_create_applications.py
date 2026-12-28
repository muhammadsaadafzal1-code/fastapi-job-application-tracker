"""Create the applications table.

Revision ID: 0001
Revises:
Create Date: 2026-12-28
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "applications",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("company", sa.String(length=200), nullable=False),
        sa.Column("role", sa.String(length=200), nullable=False),
        sa.Column("location", sa.String(length=200), nullable=True),
        sa.Column("source", sa.String(length=100), nullable=True),
        sa.Column("job_url", sa.String(length=1000), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("applied_date", sa.Date(), nullable=True),
        sa.Column("follow_up_date", sa.Date(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_applications_company", "applications", ["company"])
    op.create_index("ix_applications_role", "applications", ["role"])
    op.create_index("ix_applications_status", "applications", ["status"])
    op.create_index(
        "ix_applications_follow_up_date", "applications", ["follow_up_date"]
    )


def downgrade() -> None:
    op.drop_index("ix_applications_follow_up_date", table_name="applications")
    op.drop_index("ix_applications_status", table_name="applications")
    op.drop_index("ix_applications_role", table_name="applications")
    op.drop_index("ix_applications_company", table_name="applications")
    op.drop_table("applications")
