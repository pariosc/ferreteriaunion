"""Enable PostgreSQL unaccent for text searches.

Revision ID: a6b7c8d9e0f1
Revises: k9c0d1e2f3a5
Create Date: 2026-09-27
"""

from typing import Sequence, Union

from alembic import op


revision: str = "a6b7c8d9e0f1"
down_revision: Union[str, Sequence[str], None] = "k9c0d1e2f3a5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS unaccent")


def downgrade() -> None:
    # Keep the extension installed: it is harmless without callers and may be
    # shared by database tooling outside this application.
    pass
