"""normalize product units

Revision ID: f9a0b1c2d3e4
Revises: f8a9b0c1d2e3
Create Date: 2026-08-06

"""
from alembic import op
import sqlalchemy as sa


revision = 'f9a0b1c2d3e4'
down_revision = 'f8a9b0c1d2e3'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        UPDATE productos
        SET unidad = CASE
            WHEN unidad IS NULL OR btrim(unidad) = '' THEN 'unidad'
            WHEN lower(btrim(unidad)) IN ('u', 'unidades', 'envase', 'envases', 'galon', 'galón', 'galones', 'caja', 'cajas', 'rollo', 'rollos') THEN 'unidad'
            WHEN lower(btrim(unidad)) IN ('l', 'litros') THEN 'litro'
            WHEN lower(btrim(unidad)) IN ('kg', 'kilogramos') THEN 'kilogramo'
            WHEN lower(btrim(unidad)) IN ('m', 'mt', 'mts', 'mtr', 'mtrs', 'metros') THEN 'metro'
            WHEN lower(btrim(unidad)) IN ('unidad', 'litro', 'kilogramo', 'metro') THEN lower(btrim(unidad))
            ELSE 'unidad'
        END,
        unidad_venta = CASE
            WHEN unidad_venta IS NULL OR btrim(unidad_venta) = '' THEN 'unidad'
            WHEN lower(btrim(unidad_venta)) IN ('u', 'unidades', 'envase', 'envases', 'galon', 'galón', 'galones', 'caja', 'cajas', 'rollo', 'rollos') THEN 'unidad'
            WHEN lower(btrim(unidad_venta)) IN ('l', 'litros') THEN 'litro'
            WHEN lower(btrim(unidad_venta)) IN ('kg', 'kilogramos') THEN 'kilogramo'
            WHEN lower(btrim(unidad_venta)) IN ('m', 'mt', 'mts', 'mtr', 'mtrs', 'metros') THEN 'metro'
            WHEN lower(btrim(unidad_venta)) IN ('unidad', 'litro', 'kilogramo', 'metro') THEN lower(btrim(unidad_venta))
            ELSE 'unidad'
        END,
        equivalencia_litros = CASE
            WHEN equivalencia_litros IS NULL OR equivalencia_litros <= 0 THEN 1.0
            ELSE equivalencia_litros
        END,
        usa_conversion = COALESCE(usa_conversion, false),
        factor_conversion = CASE
            WHEN factor_conversion IS NULL OR factor_conversion <= 0 THEN 1.0
            ELSE factor_conversion
        END,
        controlar_stock = COALESCE(controlar_stock, true)
    """)
    op.execute("""
        UPDATE productos
        SET unidad_venta = 'unidad', factor_conversion = 1.0
        WHERE usa_conversion = false
    """)

    op.alter_column('productos', 'unidad', existing_type=sa.String(length=20), nullable=False, server_default='unidad')
    op.alter_column('productos', 'equivalencia_litros', existing_type=sa.Numeric(12, 3), nullable=False, server_default=sa.text('1.0'))
    op.alter_column('productos', 'usa_conversion', existing_type=sa.Boolean(), nullable=False, server_default=sa.text('false'))
    op.alter_column('productos', 'unidad_venta', existing_type=sa.String(length=20), nullable=False, server_default='unidad')
    op.alter_column('productos', 'factor_conversion', existing_type=sa.Numeric(12, 3), nullable=False, server_default=sa.text('1.0'))
    op.alter_column('productos', 'controlar_stock', existing_type=sa.Boolean(), nullable=False, server_default=sa.text('true'))

    op.create_check_constraint('ck_productos_unidad_valida', 'productos', "unidad IN ('unidad', 'litro', 'kilogramo', 'metro')")
    op.create_check_constraint('ck_productos_unidad_venta_valida', 'productos', "unidad_venta IN ('unidad', 'litro', 'kilogramo', 'metro')")
    op.create_check_constraint('ck_productos_equivalencia_litros_pos', 'productos', 'equivalencia_litros > 0')
    op.create_check_constraint('ck_productos_factor_conversion_pos', 'productos', 'factor_conversion > 0')


def downgrade():
    op.drop_constraint('ck_productos_factor_conversion_pos', 'productos', type_='check')
    op.drop_constraint('ck_productos_equivalencia_litros_pos', 'productos', type_='check')
    op.drop_constraint('ck_productos_unidad_venta_valida', 'productos', type_='check')
    op.drop_constraint('ck_productos_unidad_valida', 'productos', type_='check')

    op.alter_column('productos', 'controlar_stock', existing_type=sa.Boolean(), nullable=True, server_default=sa.text('true'))
    op.alter_column('productos', 'factor_conversion', existing_type=sa.Numeric(12, 3), nullable=True, server_default=sa.text('1.0'))
    op.alter_column('productos', 'unidad_venta', existing_type=sa.String(length=20), nullable=True, server_default='unidad')
    op.alter_column('productos', 'usa_conversion', existing_type=sa.Boolean(), nullable=True, server_default=sa.text('false'))
    op.alter_column('productos', 'equivalencia_litros', existing_type=sa.Numeric(12, 3), nullable=True, server_default=sa.text('1.0'))
    op.alter_column('productos', 'unidad', existing_type=sa.String(length=20), nullable=True, server_default=None)
