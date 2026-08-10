"""add politica precios

Revision ID: f5a6b7c8d9e0
Revises: f4a5b6c7d8e9
Create Date: 2026-08-02 16:00:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'f5a6b7c8d9e0'
down_revision: Union[str, Sequence[str], None] = 'f4a5b6c7d8e9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('productos', sa.Column('precio_venta_minimo', sa.Numeric(12, 2), nullable=True))
    op.add_column('productos', sa.Column('margen_minimo_porcentaje', sa.Numeric(5, 2), nullable=False, server_default=sa.text("0")))


def downgrade() -> None:
    op.drop_column('productos', 'margen_minimo_porcentaje')
    op.drop_column('productos', 'precio_venta_minimo')
