"""Action attempts.

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-11
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "action_attempts",
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("action_name", sa.Text(), nullable=False),
        sa.Column("attempted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("error_summary", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["request_id"],
            ["customer_requests.id"],
            name="fk_action_attempts_request_id_customer_requests",
        ),
        sa.PrimaryKeyConstraint("request_id", "action_name", name="pk_action_attempts"),
    )


def downgrade() -> None:
    op.drop_table("action_attempts")
