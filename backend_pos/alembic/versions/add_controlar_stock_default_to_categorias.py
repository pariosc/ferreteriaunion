"""Add controlar_stock_default to categorias and update existing products.

Revision ID: add_controlar_stock_default_to_categorias
Revises: add_equivalencia_litros_and_nota_adicional
Create Date: 2026-05-02 04:30:00.000000
"""
from alembic import op
import sqlalchemy as sa

revision = 'add_controlar_stock_default_to_categorias'
down_revision = 'add_equivalencia_litros_and_nota_adicional'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Add column to categorias table
    op.add_column('categorias', sa.Column('controlar_stock_default', sa.Boolean(), server_default='true'))
    
    # Set existing products in "Preparados" category to controlar_stock=False
    op.execute("""
        UPDATE productos 
        SET controlar_stock = false 
        WHERE categoria_id IN (
            SELECT id FROM categorias WHERE LOWER(nombre) LIKE '%preparado%'
        )
    """)


def downgrade() -> None:
    op.drop_column('categorias', 'controlar_stock_default')
