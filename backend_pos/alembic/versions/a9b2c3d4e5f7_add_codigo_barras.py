"""Add codigo_barras to productos

Revision ID: a9b2c3d4e5f7
Revises: a8b2c3d4e5f6
Create Date: 2026-07-19 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'a9b2c3d4e5f7'
down_revision: Union[str, Sequence[str], None] = 'b7c6e5f4a3d2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('productos', sa.Column('codigo_barras', sa.String(length=50), nullable=True))
    op.create_index('ix_productos_codigo_barras', 'productos', ['codigo_barras'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_productos_codigo_barras', table_name='productos')
    op.drop_column('productos', 'codigo_barras')
