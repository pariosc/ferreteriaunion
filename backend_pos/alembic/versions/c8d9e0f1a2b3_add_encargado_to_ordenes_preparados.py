"""add encargado to ordenes preparados

Revision ID: c8d9e0f1a2b3
Revises: c7d8e9f0a1b2
Create Date: 2026-07-21 02:30:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c8d9e0f1a2b3'
down_revision: Union[str, Sequence[str], None] = 'c7d8e9f0a1b2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('ordenes_preparados', sa.Column('encargado_id', sa.UUID(), nullable=True))
    op.create_foreign_key('fk_ordenes_preparados_encargado_id', 'ordenes_preparados', 'usuarios', ['encargado_id'], ['id'])
    op.create_index('ix_ordenes_preparados_encargado_id', 'ordenes_preparados', ['encargado_id'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_ordenes_preparados_encargado_id', table_name='ordenes_preparados')
    op.drop_constraint('fk_ordenes_preparados_encargado_id', 'ordenes_preparados', type_='foreignkey')
    op.drop_column('ordenes_preparados', 'encargado_id')
