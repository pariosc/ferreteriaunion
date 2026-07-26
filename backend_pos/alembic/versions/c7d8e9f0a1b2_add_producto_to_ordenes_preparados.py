"""add producto to ordenes preparados

Revision ID: c7d8e9f0a1b2
Revises: c6d7e8f9a0b1
Create Date: 2026-07-21 02:00:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c7d8e9f0a1b2'
down_revision: Union[str, Sequence[str], None] = 'c6d7e8f9a0b1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('ordenes_preparados', sa.Column('producto_id', sa.UUID(), nullable=True))
    op.create_foreign_key('fk_ordenes_preparados_producto_id', 'ordenes_preparados', 'productos', ['producto_id'], ['id'])
    op.create_index('ix_ordenes_preparados_producto_id', 'ordenes_preparados', ['producto_id'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_ordenes_preparados_producto_id', table_name='ordenes_preparados')
    op.drop_constraint('fk_ordenes_preparados_producto_id', 'ordenes_preparados', type_='foreignkey')
    op.drop_column('ordenes_preparados', 'producto_id')
