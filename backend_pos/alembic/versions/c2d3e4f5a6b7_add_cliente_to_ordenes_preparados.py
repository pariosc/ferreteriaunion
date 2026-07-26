"""add cliente to ordenes preparados

Revision ID: c2d3e4f5a6b7
Revises: c1d2e3f4a5b6
Create Date: 2026-07-19 19:00:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c2d3e4f5a6b7'
down_revision: Union[str, Sequence[str], None] = 'c1d2e3f4a5b6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('ordenes_preparados', sa.Column('cliente_id', sa.UUID(), nullable=True))
    op.create_foreign_key('fk_ordenes_preparados_cliente_id', 'ordenes_preparados', 'clientes', ['cliente_id'], ['id'])
    op.create_index('ix_ordenes_preparados_cliente_id', 'ordenes_preparados', ['cliente_id'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_ordenes_preparados_cliente_id', table_name='ordenes_preparados')
    op.drop_constraint('fk_ordenes_preparados_cliente_id', 'ordenes_preparados', type_='foreignkey')
    op.drop_column('ordenes_preparados', 'cliente_id')
