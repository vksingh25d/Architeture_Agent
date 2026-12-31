"""Waiver decision comment.

Revision ID: 20261231_0002
Revises: 0001
"""

import sqlalchemy as sa

from alembic import op

revision = "20261231_0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("waivers", sa.Column("decision_comment", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("waivers", "decision_comment")
