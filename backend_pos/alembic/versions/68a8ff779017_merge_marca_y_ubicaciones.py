"""merge marca y ubicaciones

Revision ID: 68a8ff779017
Revises: ce6f7a8b9c0d, f3a4b5c6d7e8
Create Date: 2026-09-05 13:02:25.149989

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '68a8ff779017'
down_revision: Union[str, Sequence[str], None] = ('ce6f7a8b9c0d', 'f3a4b5c6d7e8')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
