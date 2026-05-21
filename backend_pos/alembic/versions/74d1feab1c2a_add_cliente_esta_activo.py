"""add cliente esta_activo

Revision ID: 74d1feab1c2a
Revises: 878f46d01271
Create Date: 2026-05-18 22:40:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '74d1feab1c2a'
down_revision: Union[str, Sequence[str], None] = '878f46d01271'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('clientes', sa.Column('esta_activo', sa.Boolean(), nullable=True, server_default=sa.true()))
    op.execute("UPDATE clientes SET esta_activo = TRUE WHERE esta_activo IS NULL")
    op.alter_column('clientes', 'esta_activo', server_default=None)


def downgrade() -> None:
    op.drop_column('clientes', 'esta_activo')
