"""apply category stock rules

Revision ID: fa1b2c3d4e5f
Revises: fa0b1c2d3e4f
Create Date: 2026-08-06

"""
from alembic import op


revision = 'fa1b2c3d4e5f'
down_revision = 'fa0b1c2d3e4f'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        UPDATE categorias
        SET controlar_stock_default = CASE
            WHEN tipo_uso = 'preparado' THEN false
            ELSE true
        END
    """)


def downgrade():
    pass
