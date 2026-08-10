"""apply category product rules

Revision ID: fa0b1c2d3e4f
Revises: f9a0b1c2d3e4
Create Date: 2026-08-06

"""
from alembic import op


revision = 'fa0b1c2d3e4f'
down_revision = 'f9a0b1c2d3e4'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        UPDATE productos p
        SET controlar_stock = false,
            unidad = 'litro',
            equivalencia_litros = 1.0,
            usa_conversion = false,
            unidad_venta = 'unidad',
            factor_conversion = 1.0
        FROM categorias c
        WHERE p.categoria_id = c.id
          AND c.tipo_uso = 'preparado'
    """)
    op.execute("""
        UPDATE productos p
        SET controlar_stock = true,
            unidad = 'unidad',
            usa_conversion = false,
            unidad_venta = 'unidad',
            factor_conversion = 1.0,
            equivalencia_litros = CASE
                WHEN p.equivalencia_litros IS NULL OR p.equivalencia_litros <= 0 THEN 1.0
                ELSE p.equivalencia_litros
            END
        FROM categorias c
        WHERE p.categoria_id = c.id
          AND c.tipo_uso = 'base'
    """)
    op.execute("""
        UPDATE productos p
        SET controlar_stock = true
        FROM categorias c
        WHERE p.categoria_id = c.id
          AND c.tipo_uso = 'catalizador'
    """)


def downgrade():
    pass
