"""add_esta_activo_to_sucursales_almacenes

Revision ID: 190591c24afd
Revises: 92f7955e8813
Create Date: 2026-05-01 15:06:43.249225

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '190591c24afd'
down_revision: Union[str, Sequence[str], None] = '92f7955e8813'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Add esta_activo column to sucursales table
    op.add_column('sucursales', sa.Column('esta_activo', sa.Boolean(), nullable=False, server_default=sa.text('true')))
    # Add esta_activo column to almacenes table
    op.add_column('almacenes', sa.Column('esta_activo', sa.Boolean(), nullable=False, server_default=sa.text('true')))

def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('almacenes', 'esta_activo')
    op.drop_column('sucursales', 'esta_activo')


def downgrade() -> None:
    """Downgrade schema."""
    pass
