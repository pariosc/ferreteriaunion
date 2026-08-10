"""add delivery visit fields

Revision ID: f6a7b8c9d0e1
Revises: f5a6b7c8d9e0
Create Date: 2026-08-02 23:00:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'f6a7b8c9d0e1'
down_revision: Union[str, Sequence[str], None] = 'f5a6b7c8d9e0'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('delivery_ubicaciones', sa.Column('lugar_nombre', sa.String(length=180), nullable=True))
    op.add_column('delivery_ubicaciones', sa.Column('tipo_visita', sa.String(length=40), nullable=True))
    op.add_column('delivery_ubicaciones', sa.Column('resultado', sa.String(length=40), nullable=True))


def downgrade() -> None:
    op.drop_column('delivery_ubicaciones', 'resultado')
    op.drop_column('delivery_ubicaciones', 'tipo_visita')
    op.drop_column('delivery_ubicaciones', 'lugar_nombre')
