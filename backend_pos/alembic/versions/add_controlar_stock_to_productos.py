"""Add controlar_stock column to productos

Revision ID: add_controlar_stock_to_productos
Revises: 190591c24afd
Create Date: 2026-05-01 15:30:00.000000

"""
from alembic import op
import sqlalchemy as sa

revision = 'add_controlar_stock_to_productos'
down_revision = '190591c24afd'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('productos', sa.Column('controlar_stock', sa.Boolean(), nullable=False, server_default='true'))


def downgrade() -> None:
    op.drop_column('productos', 'controlar_stock')
