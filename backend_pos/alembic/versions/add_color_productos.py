"""Add color to productos

Revision ID: add_color_productos
Revises: add_stock_minimo_historial_precios
Create Date: 2026-04-25

"""
from alembic import op
import sqlalchemy as sa

revision = 'add_color_productos'
down_revision = 'add_stock_minimo_historial_precios'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('productos', sa.Column('color', sa.String(20), server_default='#E8000E'))

def downgrade():
    op.drop_column('productos', 'color')