"""add_telefono_direccion_to_usuarios

Revision ID: 92f7955e8813
Revises: 7d95b15d0d08
Create Date: 2026-04-30 23:00:44.508926

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '92f7955e8813'
down_revision: Union[str, Sequence[str], None] = '7d95b15d0d08'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('usuarios', sa.Column('telefono', sa.String(20), nullable=True))
    op.add_column('usuarios', sa.Column('direccion', sa.Text(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('usuarios', 'direccion')
    op.drop_column('usuarios', 'telefono')
