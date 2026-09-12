"""Reconcile lotes/notifications and remove legacy modules

Revision ID: i1a2b3c4d5e6
Revises: h1a2b3c4d5e6
Create Date: 2026-08-12 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'i1a2b3c4d5e6'
down_revision: Union[str, Sequence[str], None] = 'h1a2b3c4d5e6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _table_exists(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def _column_exists(table: str, column: str) -> bool:
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table(table):
        return False
    return any(c["name"] == column for c in inspector.get_columns(table))


def upgrade() -> None:
    bind = op.get_bind()

    if not _table_exists("notificaciones"):
        op.create_table(
            "notificaciones",
            sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
            sa.Column("usuario_id", sa.UUID(), nullable=False),
            sa.Column("tipo", sa.String(length=50), nullable=False),
            sa.Column("titulo", sa.String(length=200), nullable=False),
            sa.Column("mensaje", sa.Text(), nullable=True),
            sa.Column("referencia_tipo", sa.String(length=50), nullable=True),
            sa.Column("referencia_id", sa.UUID(), nullable=True),
            sa.Column("leida", sa.Boolean(), nullable=True),
            sa.Column("creado_en", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=True),
            sa.ForeignKeyConstraint(["usuario_id"], ["usuarios.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
    op.create_index("ix_notificaciones_usuario_creado", "notificaciones", ["usuario_id", "creado_en"], unique=False, if_not_exists=True)
    op.create_index("ix_notificaciones_no_leidas", "notificaciones", ["usuario_id", "leida"], unique=False, if_not_exists=True)

    if not _table_exists("lote_items"):
        op.create_table(
            "lote_items",
            sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
            sa.Column("lote_id", sa.UUID(), nullable=False),
            sa.Column("producto_id", sa.UUID(), nullable=False),
            sa.Column("costo_unitario", sa.Numeric(12, 2), nullable=False),
            sa.Column("precio_venta", sa.Numeric(12, 2), nullable=True),
            sa.Column("cantidad_original", sa.Numeric(12, 3), nullable=False),
            sa.Column("cantidad_restante", sa.Numeric(12, 3), nullable=False),
            sa.Column("compra_id", sa.UUID(), nullable=True),
            sa.Column("fecha_vencimiento", sa.DateTime(timezone=True), nullable=True),
            sa.ForeignKeyConstraint(["compra_id"], ["compras.id"]),
            sa.ForeignKeyConstraint(["lote_id"], ["lotes.id"]),
            sa.ForeignKeyConstraint(["producto_id"], ["productos.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
        if _column_exists("lotes", "producto_id"):
            bind.execute(sa.text("""
                INSERT INTO lote_items (
                    id, lote_id, producto_id, costo_unitario, precio_venta,
                    cantidad_original, cantidad_restante, compra_id, fecha_vencimiento
                )
                SELECT id, id, producto_id, costo_unitario, precio_venta,
                       cantidad_original, cantidad_restante, compra_id, fecha_vencimiento
                FROM lotes
            """))
    op.create_index("ix_lote_items_lote_id", "lote_items", ["lote_id"], unique=False, if_not_exists=True)
    op.create_index("ix_lote_items_producto_id", "lote_items", ["producto_id"], unique=False, if_not_exists=True)

    bind.execute(sa.text("ALTER TABLE detalle_venta_lotes DROP CONSTRAINT IF EXISTS detalle_venta_lotes_lote_id_fkey"))
    bind.execute(sa.text("ALTER TABLE detalle_venta_lotes DROP CONSTRAINT IF EXISTS detalle_venta_lotes_lote_item_id_fkey"))
    op.drop_index("ix_detalle_venta_lotes_lote_id", table_name="detalle_venta_lotes", if_exists=True)
    if _column_exists("detalle_venta_lotes", "lote_id") and not _column_exists("detalle_venta_lotes", "lote_item_id"):
        op.alter_column("detalle_venta_lotes", "lote_id", new_column_name="lote_item_id", existing_type=sa.UUID())
    op.create_index("ix_detalle_venta_lotes_lote_item_id", "detalle_venta_lotes", ["lote_item_id"], unique=False, if_not_exists=True)
    bind.execute(sa.text("""
        ALTER TABLE detalle_venta_lotes
        ADD CONSTRAINT detalle_venta_lotes_lote_item_id_fkey
        FOREIGN KEY (lote_item_id) REFERENCES lote_items(id)
    """))

    bind.execute(sa.text("ALTER TABLE detalle_compras DROP CONSTRAINT IF EXISTS detalle_compras_lote_id_fkey"))
    bind.execute(sa.text("ALTER TABLE detalle_compras DROP CONSTRAINT IF EXISTS detalle_compras_lote_item_id_fkey"))
    if _column_exists("detalle_compras", "lote_id") and not _column_exists("detalle_compras", "lote_item_id"):
        op.alter_column("detalle_compras", "lote_id", new_column_name="lote_item_id", existing_type=sa.UUID())
    bind.execute(sa.text("""
        ALTER TABLE detalle_compras
        ADD CONSTRAINT detalle_compras_lote_item_id_fkey
        FOREIGN KEY (lote_item_id) REFERENCES lote_items(id)
    """))

    bind.execute(sa.text("ALTER TABLE movimientos_stock DROP CONSTRAINT IF EXISTS movimientos_stock_lote_id_fkey"))
    bind.execute(sa.text("ALTER TABLE movimientos_stock DROP CONSTRAINT IF EXISTS movimientos_stock_lote_item_id_fkey"))
    if _column_exists("movimientos_stock", "lote_id") and not _column_exists("movimientos_stock", "lote_item_id"):
        op.alter_column("movimientos_stock", "lote_id", new_column_name="lote_item_id", existing_type=sa.UUID())
    bind.execute(sa.text("""
        ALTER TABLE movimientos_stock
        ADD CONSTRAINT movimientos_stock_lote_item_id_fkey
        FOREIGN KEY (lote_item_id) REFERENCES lote_items(id)
    """))

    op.drop_index("ix_lotes_producto_almacen_creado", table_name="lotes", if_exists=True)
    bind.execute(sa.text("ALTER TABLE lotes ADD COLUMN IF NOT EXISTS nota TEXT"))
    for column in ("producto_id", "costo_unitario", "precio_venta", "cantidad_original", "cantidad_restante", "compra_id", "fecha_vencimiento"):
        bind.execute(sa.text(f"ALTER TABLE lotes DROP COLUMN IF EXISTS {column} CASCADE"))
    op.create_index("ix_lotes_almacen_id", "lotes", ["almacen_id"], unique=False, if_not_exists=True)
    op.create_index("ix_lotes_creado_en", "lotes", ["creado_en"], unique=False, if_not_exists=True)

    bind.execute(sa.text("ALTER TABLE ventas DROP CONSTRAINT IF EXISTS fk_ventas_orden_preparado_id"))
    bind.execute(sa.text("ALTER TABLE ventas DROP COLUMN IF EXISTS orden_preparado_id CASCADE"))
    bind.execute(sa.text("ALTER TABLE ventas DROP COLUMN IF EXISTS acuenta_aplicado CASCADE"))
    bind.execute(sa.text("ALTER TABLE sucursales DROP COLUMN IF EXISTS penalizacion_preparados_pct CASCADE"))

    bind.execute(sa.text("""
        DELETE FROM rol_permisos
        WHERE permiso_id IN (
            SELECT id FROM permisos
            WHERE codigo IN ('preparados', 'calculadora', 'delivery', 'delivery_proformas')
        )
    """))
    bind.execute(sa.text("DELETE FROM permisos WHERE codigo IN ('preparados', 'calculadora', 'delivery', 'delivery_proformas')"))
    # Algunas instalaciones antiguas conservan usuarios históricos con este
    # rol. Mantenerlo sin permisos heredados es preferible a borrar usuarios o
    # romper la FK usuarios.rol_id durante la reconciliación.
    bind.execute(sa.text("""
        DELETE FROM roles r
        WHERE r.nombre = 'delivery'
          AND NOT EXISTS (SELECT 1 FROM usuarios u WHERE u.rol_id = r.id)
    """))
    bind.execute(sa.text("DELETE FROM configuracion_sistema WHERE clave LIKE 'WHATSAPP_%'"))

    op.drop_table("aplicaciones_anticipos_preparados", if_exists=True)
    op.drop_table("anticipos_preparados", if_exists=True)
    op.drop_table("mensajes_whatsapp", if_exists=True)
    op.drop_table("delivery_proforma_detalles", if_exists=True)
    op.drop_table("delivery_proformas", if_exists=True)
    op.drop_table("delivery_ubicaciones", if_exists=True)
    op.drop_table("consumos_bases", if_exists=True)
    op.drop_table("ordenes_preparados", if_exists=True)


def downgrade() -> None:
    bind = op.get_bind()

    bind.execute(sa.text("ALTER TABLE sucursales ADD COLUMN IF NOT EXISTS penalizacion_preparados_pct NUMERIC(5, 2)"))
    bind.execute(sa.text("ALTER TABLE ventas ADD COLUMN IF NOT EXISTS acuenta_aplicado NUMERIC(12, 2) NOT NULL DEFAULT 0"))
    bind.execute(sa.text("ALTER TABLE ventas ADD COLUMN IF NOT EXISTS orden_preparado_id UUID"))

    bind.execute(sa.text("ALTER TABLE lotes ADD COLUMN IF NOT EXISTS producto_id UUID"))
    bind.execute(sa.text("ALTER TABLE lotes ADD COLUMN IF NOT EXISTS costo_unitario NUMERIC(12, 2)"))
    bind.execute(sa.text("ALTER TABLE lotes ADD COLUMN IF NOT EXISTS precio_venta NUMERIC(12, 2)"))
    bind.execute(sa.text("ALTER TABLE lotes ADD COLUMN IF NOT EXISTS cantidad_original NUMERIC(12, 3)"))
    bind.execute(sa.text("ALTER TABLE lotes ADD COLUMN IF NOT EXISTS cantidad_restante NUMERIC(12, 3)"))
    bind.execute(sa.text("ALTER TABLE lotes ADD COLUMN IF NOT EXISTS compra_id UUID"))
    bind.execute(sa.text("ALTER TABLE lotes ADD COLUMN IF NOT EXISTS fecha_vencimiento TIMESTAMP WITH TIME ZONE"))
    bind.execute(sa.text("""
        UPDATE lotes l
        SET producto_id = li.producto_id,
            costo_unitario = li.costo_unitario,
            precio_venta = li.precio_venta,
            cantidad_original = li.cantidad_original,
            cantidad_restante = li.cantidad_restante,
            compra_id = li.compra_id,
            fecha_vencimiento = li.fecha_vencimiento
        FROM lote_items li
        WHERE li.id = l.id
    """))

    bind.execute(sa.text("ALTER TABLE detalle_venta_lotes DROP CONSTRAINT IF EXISTS detalle_venta_lotes_lote_item_id_fkey"))
    op.drop_index("ix_detalle_venta_lotes_lote_item_id", table_name="detalle_venta_lotes", if_exists=True)
    if _column_exists("detalle_venta_lotes", "lote_item_id") and not _column_exists("detalle_venta_lotes", "lote_id"):
        op.alter_column("detalle_venta_lotes", "lote_item_id", new_column_name="lote_id", existing_type=sa.UUID())
    op.create_index("ix_detalle_venta_lotes_lote_id", "detalle_venta_lotes", ["lote_id"], unique=False, if_not_exists=True)

    bind.execute(sa.text("ALTER TABLE detalle_compras DROP CONSTRAINT IF EXISTS detalle_compras_lote_item_id_fkey"))
    if _column_exists("detalle_compras", "lote_item_id") and not _column_exists("detalle_compras", "lote_id"):
        op.alter_column("detalle_compras", "lote_item_id", new_column_name="lote_id", existing_type=sa.UUID())

    bind.execute(sa.text("ALTER TABLE movimientos_stock DROP CONSTRAINT IF EXISTS movimientos_stock_lote_item_id_fkey"))
    if _column_exists("movimientos_stock", "lote_item_id") and not _column_exists("movimientos_stock", "lote_id"):
        op.alter_column("movimientos_stock", "lote_item_id", new_column_name="lote_id", existing_type=sa.UUID())

    op.drop_table("lote_items", if_exists=True)
    op.drop_index("ix_lotes_almacen_id", table_name="lotes", if_exists=True)
    op.drop_index("ix_lotes_creado_en", table_name="lotes", if_exists=True)
    op.create_index("ix_lotes_producto_almacen_creado", "lotes", ["producto_id", "almacen_id", "creado_en"], unique=False, if_not_exists=True)

    op.drop_table("notificaciones", if_exists=True)
