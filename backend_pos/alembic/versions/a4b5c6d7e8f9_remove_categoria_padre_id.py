"""Remove category hierarchy

Revision ID: a4b5c6d7e8f9
Revises: a3b4c5d6e7f8
Create Date: 2026-07-31 14:30:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'a4b5c6d7e8f9'
down_revision: Union[str, Sequence[str], None] = 'a3b4c5d6e7f8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("UPDATE categorias SET padre_id = NULL WHERE padre_id IS NOT NULL")
    op.drop_constraint('categorias_padre_id_fkey', 'categorias', type_='foreignkey')
    op.drop_column('categorias', 'padre_id')


def downgrade() -> None:
    op.add_column('categorias', sa.Column('padre_id', sa.UUID(), nullable=True))
    op.create_foreign_key('categorias_padre_id_fkey', 'categorias', 'categorias', ['padre_id'], ['id'])
