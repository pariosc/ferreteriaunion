"""add_precios_to_movimientos_stock

Revision ID: 8087a52d5c61
Revises: create_transferencias_movimientos
Create Date: 2026-04-27 15:52:25.215338

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '8087a52d5c61'
down_revision: Union[str, Sequence[str], None] = 'create_transferencias_movimientos'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('movimientos_stock', sa.Column('precio_compra', sa.Numeric(precision=12, scale=2), nullable=True))
    op.add_column('movimientos_stock', sa.Column('precio_venta', sa.Numeric(precision=12, scale=2), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('movimientos_stock', 'precio_compra')
    op.drop_column('movimientos_stock', 'precio_venta')
