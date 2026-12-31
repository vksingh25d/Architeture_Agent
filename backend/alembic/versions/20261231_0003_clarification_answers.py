"""Architect answers to extraction clarifications.

Revision ID: 20261231_0003
Revises: 20261231_0002
"""

import sqlalchemy as sa

from alembic import op

revision = "20261231_0003"
down_revision = "20261231_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("architectures", sa.Column("clarification_answers", sa.JSON(), nullable=False, server_default="{}"))


def downgrade() -> None:
    op.drop_column("architectures", "clarification_answers")
