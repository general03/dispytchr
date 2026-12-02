"""Pending actions: the queue read by the worker.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "pending_actions",
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("action_name", sa.Text(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("tries", sa.Integer(), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["request_id"],
            ["customer_requests.id"],
            name="fk_pending_actions_request_id_customer_requests",
        ),
        sa.PrimaryKeyConstraint("request_id", "action_name", name="pk_pending_actions"),
    )
    op.create_index("ix_pending_actions_due_at", "pending_actions", ["due_at"])


def downgrade() -> None:
    op.drop_index("ix_pending_actions_due_at", table_name="pending_actions")
    op.drop_table("pending_actions")
