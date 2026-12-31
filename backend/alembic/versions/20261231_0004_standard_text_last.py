"""Store standard version text after the other columns.

SQLite reads a row's columns in order, so listing versions stepped over every version's text to reach chunk_count and approval_status.
Other databases store long text out of the row, so only SQLite is rebuilt.

Revision ID: 20261231_0004
Revises: 20261231_0003
"""

from alembic import op

revision = "20261231_0004"
down_revision = "20261231_0003"
branch_labels = None
depends_on = None

COLUMNS = (
    "id",
    "standard_pk",
    "version",
    "source_file_name",
    "source_format",
    "chunk_count",
    "indexed",
    "effective_date",
    "approval_status",
    "created_by",
    "created_date",
    "modified_by",
    "modified_date",
    "content",
)


def upgrade() -> None:
    if op.get_bind().dialect.name == "sqlite":
        with op.batch_alter_table("standard_versions", recreate="always", partial_reordering=[COLUMNS]):
            pass


def downgrade() -> None:
    """Column order does not change behaviour, so there is nothing to undo."""
