"""add performance indexes

Revision ID: d92c1a6b8e4f
Revises: f0d4f0b3c9a1
Create Date: 2026-06-01 12:00:00.000000
"""

from alembic import op


revision = 'd92c1a6b8e4f'
down_revision = 'f0d4f0b3c9a1'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index('ix_productos_categoria_id', 'productos', ['categoria_id'], unique=False)
    op.create_index('ix_productos_proveedor_id', 'productos', ['proveedor_id'], unique=False)

    op.create_index('ix_ventas_sucursal_creado_en', 'ventas', ['sucursal_id', 'creado_en'], unique=False)
    op.create_index('ix_ventas_almacen_creado_en', 'ventas', ['almacen_id', 'creado_en'], unique=False)
    op.create_index('ix_ventas_cliente_id', 'ventas', ['cliente_id'], unique=False)

    op.create_index('ix_detalle_ventas_venta_id', 'detalle_ventas', ['venta_id'], unique=False)
    op.create_index('ix_detalle_ventas_producto_id', 'detalle_ventas', ['producto_id'], unique=False)

    op.create_index('ix_stock_almacen_id', 'stock', ['almacen_id'], unique=False)

    op.create_index('ix_detalle_compras_compra_id', 'detalle_compras', ['compra_id'], unique=False)
    op.create_index('ix_detalle_compras_producto_id', 'detalle_compras', ['producto_id'], unique=False)
    op.create_index('ix_compras_almacen_id', 'compras', ['almacen_id'], unique=False)
    op.create_index('ix_compras_proveedor_id', 'compras', ['proveedor_id'], unique=False)
    op.create_index('ix_compras_creado_en', 'compras', ['creado_en'], unique=False)

    op.create_index('ix_transferencias_almacen_origen_id', 'transferencias', ['almacen_origen_id'], unique=False)
    op.create_index('ix_transferencias_almacen_destino_id', 'transferencias', ['almacen_destino_id'], unique=False)
    op.create_index('ix_transferencias_creado_en', 'transferencias', ['creado_en'], unique=False)

    op.create_index('ix_detalle_transferencias_transferencia_id', 'detalle_transferencias', ['transferencia_id'], unique=False)
    op.create_index('ix_detalle_transferencias_producto_id', 'detalle_transferencias', ['producto_id'], unique=False)

    op.create_index('ix_movimientos_stock_almacen_creado_en', 'movimientos_stock', ['almacen_id', 'creado_en'], unique=False)
    op.create_index('ix_movimientos_stock_producto_creado_en', 'movimientos_stock', ['producto_id', 'creado_en'], unique=False)
    op.create_index('ix_movimientos_stock_tipo_creado_en', 'movimientos_stock', ['tipo', 'creado_en'], unique=False)
    op.create_index('ix_movimientos_stock_operacion_id', 'movimientos_stock', ['operacion_id'], unique=False)
    op.create_index('ix_movimientos_stock_ref_id', 'movimientos_stock', ['ref_id'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_movimientos_stock_ref_id', table_name='movimientos_stock')
    op.drop_index('ix_movimientos_stock_operacion_id', table_name='movimientos_stock')
    op.drop_index('ix_movimientos_stock_tipo_creado_en', table_name='movimientos_stock')
    op.drop_index('ix_movimientos_stock_producto_creado_en', table_name='movimientos_stock')
    op.drop_index('ix_movimientos_stock_almacen_creado_en', table_name='movimientos_stock')

    op.drop_index('ix_detalle_transferencias_producto_id', table_name='detalle_transferencias')
    op.drop_index('ix_detalle_transferencias_transferencia_id', table_name='detalle_transferencias')

    op.drop_index('ix_transferencias_creado_en', table_name='transferencias')
    op.drop_index('ix_transferencias_almacen_destino_id', table_name='transferencias')
    op.drop_index('ix_transferencias_almacen_origen_id', table_name='transferencias')

    op.drop_index('ix_compras_creado_en', table_name='compras')
    op.drop_index('ix_compras_proveedor_id', table_name='compras')
    op.drop_index('ix_compras_almacen_id', table_name='compras')
    op.drop_index('ix_detalle_compras_producto_id', table_name='detalle_compras')
    op.drop_index('ix_detalle_compras_compra_id', table_name='detalle_compras')

    op.drop_index('ix_stock_almacen_id', table_name='stock')

    op.drop_index('ix_detalle_ventas_producto_id', table_name='detalle_ventas')
    op.drop_index('ix_detalle_ventas_venta_id', table_name='detalle_ventas')

    op.drop_index('ix_ventas_cliente_id', table_name='ventas')
    op.drop_index('ix_ventas_almacen_creado_en', table_name='ventas')
    op.drop_index('ix_ventas_sucursal_creado_en', table_name='ventas')

    op.drop_index('ix_productos_proveedor_id', table_name='productos')
    op.drop_index('ix_productos_categoria_id', table_name='productos')
