"""add categoria to ordenes preparados

Revision ID: c4d5e6f7a8b9
Revises: c3d4e5f6a7b8
Create Date: 2026-07-19 21:00:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c4d5e6f7a8b9'
down_revision: Union[str, Sequence[str], None] = 'c3d4e5f6a7b8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('ordenes_preparados', sa.Column('categoria_id', sa.UUID(), nullable=True))
    op.create_foreign_key('fk_ordenes_preparados_categoria_id', 'ordenes_preparados', 'categorias', ['categoria_id'], ['id'])
    op.create_index('ix_ordenes_preparados_categoria_id', 'ordenes_preparados', ['categoria_id'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_ordenes_preparados_categoria_id', table_name='ordenes_preparados')
    op.drop_constraint('fk_ordenes_preparados_categoria_id', 'ordenes_preparados', type_='foreignkey')
    op.drop_column('ordenes_preparados', 'categoria_id')
