"""add conversion columns to productos

Revision ID: f3e1b4a2c5d6
Revises: d92c1a6b8e4f
Create Date: 2026-07-11

"""
from alembic import op
import sqlalchemy as sa

revision = 'f3e1b4a2c5d6'
down_revision = 'a41b7c9d2e10'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('productos', sa.Column('usa_conversion', sa.Boolean(), nullable=False, server_default=sa.text('false')))
    op.add_column('productos', sa.Column('unidad_venta', sa.String(20), nullable=False, server_default=sa.text("'unidad'")))
    op.add_column('productos', sa.Column('factor_conversion', sa.Numeric(12, 3), nullable=False, server_default=sa.text('1.0')))


def downgrade():
    op.drop_column('productos', 'factor_conversion')
    op.drop_column('productos', 'unidad_venta')
    op.drop_column('productos', 'usa_conversion')
