"""alerta_ignorada (silenciar alertas de stock)

Revision ID: g2a3b4c5d6e7f
Revises: g1a2b3c4d5e6f
Create Date: 2026-08-07 13:30:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'g2a3b4c5d6e7f'
down_revision: Union[str, Sequence[str], None] = 'g1a2b3c4d5e6f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('stock', sa.Column('alerta_ignorada', sa.Boolean(), nullable=False, server_default=sa.text("false")))
    op.add_column('stock', sa.Column('alerta_ignorada_en', sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column('stock', 'alerta_ignorada_en')
    op.drop_column('stock', 'alerta_ignorada')