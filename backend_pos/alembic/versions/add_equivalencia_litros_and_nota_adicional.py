"""Add equivalencia_litros to productos and nota_adicional to detalle_ventas

Revision ID: add_equivalencia_litros_and_nota_adicional
Revises: add_controlar_stock_to_productos
Create Date: 2026-05-01 16:00:00.000000
"""
from alembic import op
import sqlalchemy as sa

revision = 'add_equivalencia_litros_and_nota_adicional'
down_revision = 'add_controlar_stock_to_productos'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('productos', sa.Column('equivalencia_litros', sa.Numeric(12, 3), server_default='1.0'))
    op.add_column('detalle_ventas', sa.Column('nota_adicional', sa.String(200), nullable=True))


def downgrade() -> None:
    op.drop_column('detalle_ventas', 'nota_adicional')
    op.drop_column('productos', 'equivalencia_litros')
