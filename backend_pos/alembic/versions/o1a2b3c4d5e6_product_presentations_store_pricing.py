"""Product presentations and store pricing

Revision ID: o1a2b3c4d5e6
Revises: n1a2b3c4d5e6
Create Date: 2026-08-15 00:00:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "o1a2b3c4d5e6"
down_revision: Union[str, None] = "n1a2b3c4d5e6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column("stock", "cantidad", type_=sa.Numeric(18, 6), existing_type=sa.Numeric(12, 3), existing_nullable=False)
    op.alter_column("lote_items", "cantidad_original", type_=sa.Numeric(18, 6), existing_type=sa.Numeric(12, 3), existing_nullable=False)
    op.alter_column("lote_items", "cantidad_restante", type_=sa.Numeric(18, 6), existing_type=sa.Numeric(12, 3), existing_nullable=False)
    op.alter_column("movimientos_stock", "cantidad", type_=sa.Numeric(18, 6), existing_type=sa.Numeric(12, 3), existing_nullable=False)
    op.alter_column("detalle_compras", "cantidad", type_=sa.Numeric(18, 6), existing_type=sa.Numeric(12, 3), existing_nullable=False)
    op.alter_column("detalle_transferencias", "cantidad", type_=sa.Numeric(18, 6), existing_type=sa.Numeric(12, 3), existing_nullable=False)
    op.alter_column("detalle_ventas", "cantidad", type_=sa.Numeric(18, 6), existing_type=sa.Numeric(12, 3), existing_nullable=False)
    op.alter_column("detalle_ventas", "cantidad_devuelta", type_=sa.Numeric(18, 6), existing_type=sa.Numeric(12, 3), existing_nullable=False)
    op.alter_column("detalle_venta_lotes", "cantidad", type_=sa.Numeric(18, 6), existing_type=sa.Numeric(12, 3), existing_nullable=False)
    op.alter_column("detalle_devoluciones", "cantidad", type_=sa.Numeric(18, 6), existing_type=sa.Numeric(12, 3), existing_nullable=False)
    op.alter_column("pos_session_items", "cantidad", type_=sa.Numeric(18, 6), existing_type=sa.Numeric(12, 3), existing_nullable=False)

    op.create_table(
        "producto_presentaciones",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("producto_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("productos.id", ondelete="CASCADE"), nullable=False),
        sa.Column("cuenta_admin_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("cuentas_admin.id"), nullable=False),
        sa.Column("nombre", sa.String(length=100), nullable=False),
        sa.Column("abreviatura", sa.String(length=20), nullable=True),
        sa.Column("factor_unidad_base", sa.Numeric(18, 6), nullable=False),
        sa.Column("codigo_barras", sa.String(length=50), nullable=True),
        sa.Column("permite_compra", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("permite_venta", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("es_base", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("esta_activo", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("orden_visual", sa.Numeric(6, 0), nullable=False, server_default=sa.text("0")),
        sa.Column("creado_en", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("factor_unidad_base > 0", name="ck_producto_presentaciones_factor_positive"),
        sa.CheckConstraint("es_base = false OR factor_unidad_base = 1", name="ck_producto_presentaciones_base_factor_1"),
    )
    op.create_index("ix_producto_presentaciones_producto_id", "producto_presentaciones", ["producto_id"])
    op.create_index("ix_producto_presentaciones_cuenta_admin_id", "producto_presentaciones", ["cuenta_admin_id"])
    op.create_index("uq_producto_presentacion_base_activa", "producto_presentaciones", ["producto_id"], unique=True, postgresql_where=sa.text("es_base = true AND esta_activo = true"))
    op.create_index("uq_producto_presentaciones_cuenta_barcode_activo", "producto_presentaciones", ["cuenta_admin_id", "codigo_barras"], unique=True, postgresql_where=sa.text("codigo_barras IS NOT NULL AND codigo_barras <> '' AND esta_activo = true"))

    op.create_table(
        "sucursal_productos",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("sucursal_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("sucursales.id", ondelete="CASCADE"), nullable=False),
        sa.Column("producto_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("productos.id", ondelete="CASCADE"), nullable=False),
        sa.Column("cuenta_admin_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("cuentas_admin.id"), nullable=False),
        sa.Column("esta_habilitado_venta", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("creado_en", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("actualizado_en", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("sucursal_id", "producto_id", name="uq_sucursal_productos_sucursal_producto"),
    )
    op.create_index("ix_sucursal_productos_cuenta_admin_id", "sucursal_productos", ["cuenta_admin_id"])
    op.create_index("ix_sucursal_productos_sucursal_id", "sucursal_productos", ["sucursal_id"])
    op.create_index("ix_sucursal_productos_producto_id", "sucursal_productos", ["producto_id"])

    op.create_table(
        "sucursal_presentacion_precios",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("sucursal_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("sucursales.id", ondelete="CASCADE"), nullable=False),
        sa.Column("presentacion_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("producto_presentaciones.id", ondelete="CASCADE"), nullable=False),
        sa.Column("cuenta_admin_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("cuentas_admin.id"), nullable=False),
        sa.Column("precio_venta", sa.Numeric(12, 2), nullable=False),
        sa.Column("precio_minimo", sa.Numeric(12, 2), nullable=True),
        sa.Column("esta_activo", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("creado_en", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("actualizado_en", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("sucursal_id", "presentacion_id", name="uq_sucursal_presentacion_precio"),
        sa.CheckConstraint("precio_venta >= 0", name="ck_sucursal_presentacion_precio_venta_nonnegative"),
        sa.CheckConstraint("precio_minimo IS NULL OR precio_minimo >= 0", name="ck_sucursal_presentacion_precio_minimo_nonnegative"),
    )
    op.create_index("ix_sucursal_presentacion_precios_cuenta_admin_id", "sucursal_presentacion_precios", ["cuenta_admin_id"])
    op.create_index("ix_sucursal_presentacion_precios_sucursal_id", "sucursal_presentacion_precios", ["sucursal_id"])
    op.create_index("ix_sucursal_presentacion_precios_presentacion_id", "sucursal_presentacion_precios", ["presentacion_id"])

    op.add_column("detalle_ventas", sa.Column("presentacion_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("producto_presentaciones.id"), nullable=True))
    op.add_column("detalle_ventas", sa.Column("cantidad_presentacion", sa.Numeric(18, 6), nullable=True))
    op.add_column("detalle_ventas", sa.Column("cantidad_base", sa.Numeric(18, 6), nullable=True))
    op.add_column("detalle_ventas", sa.Column("factor_unidad_base_snapshot", sa.Numeric(18, 6), nullable=True))
    op.add_column("detalle_ventas", sa.Column("unidad_base_snapshot", sa.String(length=20), nullable=True))
    op.add_column("detalle_ventas", sa.Column("presentacion_nombre_snapshot", sa.String(length=100), nullable=True))
    op.add_column("detalle_ventas", sa.Column("producto_nombre_snapshot", sa.String(length=200), nullable=True))
    op.add_column("detalle_ventas", sa.Column("producto_codigo_snapshot", sa.String(length=50), nullable=True))
    op.create_index("ix_detalle_ventas_presentacion_id", "detalle_ventas", ["presentacion_id"])

    op.add_column("pos_session_items", sa.Column("presentacion_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("producto_presentaciones.id"), nullable=True))
    op.add_column("pos_session_items", sa.Column("cantidad_base", sa.Numeric(18, 6), nullable=True))
    op.add_column("pos_session_items", sa.Column("factor_unidad_base_snapshot", sa.Numeric(18, 6), nullable=True))
    op.add_column("pos_session_items", sa.Column("presentacion_nombre_snapshot", sa.String(length=100), nullable=True))
    op.create_index("ix_pos_session_items_presentacion_id", "pos_session_items", ["presentacion_id"])

    op.add_column("detalle_compras", sa.Column("presentacion_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("producto_presentaciones.id"), nullable=True))
    op.add_column("detalle_compras", sa.Column("cantidad_presentacion", sa.Numeric(18, 6), nullable=True))
    op.add_column("detalle_compras", sa.Column("factor_unidad_base_snapshot", sa.Numeric(18, 6), nullable=True))
    op.create_index("ix_detalle_compras_presentacion_id", "detalle_compras", ["presentacion_id"])

    op.execute(
        """
        CREATE OR REPLACE FUNCTION validar_producto_presentacion_cuenta()
        RETURNS trigger AS $$
        DECLARE producto_cuenta uuid;
        BEGIN
            SELECT cuenta_admin_id INTO producto_cuenta FROM productos WHERE id = NEW.producto_id;
            IF producto_cuenta IS NULL OR producto_cuenta <> NEW.cuenta_admin_id THEN
                RAISE EXCEPTION 'Presentacion y producto deben pertenecer a la misma cuenta';
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;

        CREATE TRIGGER trg_validar_producto_presentacion_cuenta
        BEFORE INSERT OR UPDATE OF producto_id, cuenta_admin_id ON producto_presentaciones
        FOR EACH ROW EXECUTE FUNCTION validar_producto_presentacion_cuenta();

        CREATE OR REPLACE FUNCTION validar_sucursal_producto_cuenta()
        RETURNS trigger AS $$
        DECLARE suc_cuenta uuid; prod_cuenta uuid;
        BEGIN
            SELECT cuenta_admin_id INTO suc_cuenta FROM sucursales WHERE id = NEW.sucursal_id;
            SELECT cuenta_admin_id INTO prod_cuenta FROM productos WHERE id = NEW.producto_id;
            IF suc_cuenta IS NULL OR prod_cuenta IS NULL OR suc_cuenta <> NEW.cuenta_admin_id OR prod_cuenta <> NEW.cuenta_admin_id THEN
                RAISE EXCEPTION 'SucursalProducto debe pertenecer a una sola cuenta';
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;

        CREATE TRIGGER trg_validar_sucursal_producto_cuenta
        BEFORE INSERT OR UPDATE OF sucursal_id, producto_id, cuenta_admin_id ON sucursal_productos
        FOR EACH ROW EXECUTE FUNCTION validar_sucursal_producto_cuenta();

        CREATE OR REPLACE FUNCTION validar_sucursal_presentacion_precio_cuenta()
        RETURNS trigger AS $$
        DECLARE suc_cuenta uuid; pres_cuenta uuid;
        BEGIN
            SELECT cuenta_admin_id INTO suc_cuenta FROM sucursales WHERE id = NEW.sucursal_id;
            SELECT cuenta_admin_id INTO pres_cuenta FROM producto_presentaciones WHERE id = NEW.presentacion_id;
            IF suc_cuenta IS NULL OR pres_cuenta IS NULL OR suc_cuenta <> NEW.cuenta_admin_id OR pres_cuenta <> NEW.cuenta_admin_id THEN
                RAISE EXCEPTION 'Precio de presentacion debe pertenecer a una sola cuenta';
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;

        CREATE TRIGGER trg_validar_sucursal_presentacion_precio_cuenta
        BEFORE INSERT OR UPDATE OF sucursal_id, presentacion_id, cuenta_admin_id ON sucursal_presentacion_precios
        FOR EACH ROW EXECUTE FUNCTION validar_sucursal_presentacion_precio_cuenta();

        CREATE OR REPLACE FUNCTION validar_detalle_presentacion_producto()
        RETURNS trigger AS $$
        DECLARE pres_producto uuid;
        BEGIN
            IF NEW.presentacion_id IS NULL THEN
                RETURN NEW;
            END IF;
            SELECT producto_id INTO pres_producto FROM producto_presentaciones WHERE id = NEW.presentacion_id;
            IF pres_producto IS NULL OR pres_producto <> NEW.producto_id THEN
                RAISE EXCEPTION 'La presentacion no pertenece al producto del detalle';
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;

        CREATE TRIGGER trg_validar_detalle_venta_presentacion_producto
        BEFORE INSERT OR UPDATE OF producto_id, presentacion_id ON detalle_ventas
        FOR EACH ROW EXECUTE FUNCTION validar_detalle_presentacion_producto();

        CREATE TRIGGER trg_validar_detalle_compra_presentacion_producto
        BEFORE INSERT OR UPDATE OF producto_id, presentacion_id ON detalle_compras
        FOR EACH ROW EXECUTE FUNCTION validar_detalle_presentacion_producto();

        CREATE TRIGGER trg_validar_pos_item_presentacion_producto
        BEFORE INSERT OR UPDATE OF producto_id, presentacion_id ON pos_session_items
        FOR EACH ROW EXECUTE FUNCTION validar_detalle_presentacion_producto();
        """
    )

    op.execute(
        """
        INSERT INTO producto_presentaciones (
            producto_id, cuenta_admin_id, nombre, abreviatura, factor_unidad_base,
            codigo_barras, permite_compra, permite_venta, es_base, esta_activo, orden_visual
        )
        SELECT id, cuenta_admin_id, COALESCE(NULLIF(unidad, ''), 'unidad'), COALESCE(NULLIF(unidad, ''), 'unidad'), 1,
               NULLIF(codigo_barras, ''), true, true, true, esta_activo, 0
        FROM productos;

        INSERT INTO producto_presentaciones (
            producto_id, cuenta_admin_id, nombre, abreviatura, factor_unidad_base,
            codigo_barras, permite_compra, permite_venta, es_base, esta_activo, orden_visual
        )
        SELECT id, cuenta_admin_id, COALESCE(NULLIF(unidad_venta, ''), 'unidad'), COALESCE(NULLIF(unidad_venta, ''), 'unidad'),
               (1 / factor_conversion::numeric), NULL, false, true, false, esta_activo, 1
        FROM productos
        WHERE usa_conversion = true AND factor_conversion IS NOT NULL AND factor_conversion <> 0 AND factor_conversion <> 1;

        INSERT INTO sucursal_productos (sucursal_id, producto_id, cuenta_admin_id, esta_habilitado_venta)
        SELECT s.id, p.id, p.cuenta_admin_id, true
        FROM productos p
        JOIN sucursales s ON s.cuenta_admin_id = p.cuenta_admin_id AND s.esta_activo = true
        ON CONFLICT (sucursal_id, producto_id) DO NOTHING;

        INSERT INTO sucursal_presentacion_precios (sucursal_id, presentacion_id, cuenta_admin_id, precio_venta, precio_minimo, esta_activo)
        SELECT s.id, pp.id, pp.cuenta_admin_id,
               CASE WHEN pp.es_base THEN p.precio_venta ELSE (p.precio_venta * pp.factor_unidad_base)::numeric(12,2) END,
               CASE WHEN p.precio_venta_minimo IS NULL THEN NULL
                    WHEN pp.es_base THEN p.precio_venta_minimo
                    ELSE (p.precio_venta_minimo * pp.factor_unidad_base)::numeric(12,2)
               END,
               true
        FROM producto_presentaciones pp
        JOIN productos p ON p.id = pp.producto_id
        JOIN sucursales s ON s.cuenta_admin_id = pp.cuenta_admin_id AND s.esta_activo = true
        ON CONFLICT (sucursal_id, presentacion_id) DO NOTHING;

        UPDATE detalle_ventas dv
        SET cantidad_presentacion = dv.cantidad,
            cantidad_base = dv.cantidad,
            factor_unidad_base_snapshot = 1,
            unidad_base_snapshot = COALESCE(NULLIF(p.unidad, ''), 'unidad'),
            producto_nombre_snapshot = p.nombre,
            producto_codigo_snapshot = p.codigo
        FROM productos p
        WHERE p.id = dv.producto_id;

        UPDATE detalle_compras dc
        SET cantidad_presentacion = dc.cantidad,
            factor_unidad_base_snapshot = 1
        WHERE cantidad_presentacion IS NULL;
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DROP TRIGGER IF EXISTS trg_validar_sucursal_presentacion_precio_cuenta ON sucursal_presentacion_precios;
        DROP FUNCTION IF EXISTS validar_sucursal_presentacion_precio_cuenta();
        DROP TRIGGER IF EXISTS trg_validar_sucursal_producto_cuenta ON sucursal_productos;
        DROP FUNCTION IF EXISTS validar_sucursal_producto_cuenta();
        DROP TRIGGER IF EXISTS trg_validar_producto_presentacion_cuenta ON producto_presentaciones;
        DROP FUNCTION IF EXISTS validar_producto_presentacion_cuenta();
        DROP TRIGGER IF EXISTS trg_validar_pos_item_presentacion_producto ON pos_session_items;
        DROP TRIGGER IF EXISTS trg_validar_detalle_compra_presentacion_producto ON detalle_compras;
        DROP TRIGGER IF EXISTS trg_validar_detalle_venta_presentacion_producto ON detalle_ventas;
        DROP FUNCTION IF EXISTS validar_detalle_presentacion_producto();
        """
    )
    op.drop_index("ix_detalle_compras_presentacion_id", table_name="detalle_compras")
    op.drop_column("detalle_compras", "factor_unidad_base_snapshot")
    op.drop_column("detalle_compras", "cantidad_presentacion")
    op.drop_column("detalle_compras", "presentacion_id")
    op.drop_index("ix_pos_session_items_presentacion_id", table_name="pos_session_items")
    op.drop_column("pos_session_items", "presentacion_nombre_snapshot")
    op.drop_column("pos_session_items", "factor_unidad_base_snapshot")
    op.drop_column("pos_session_items", "cantidad_base")
    op.drop_column("pos_session_items", "presentacion_id")
    op.drop_index("ix_detalle_ventas_presentacion_id", table_name="detalle_ventas")
    op.drop_column("detalle_ventas", "producto_codigo_snapshot")
    op.drop_column("detalle_ventas", "producto_nombre_snapshot")
    op.drop_column("detalle_ventas", "presentacion_nombre_snapshot")
    op.drop_column("detalle_ventas", "unidad_base_snapshot")
    op.drop_column("detalle_ventas", "factor_unidad_base_snapshot")
    op.drop_column("detalle_ventas", "cantidad_base")
    op.drop_column("detalle_ventas", "cantidad_presentacion")
    op.drop_column("detalle_ventas", "presentacion_id")
    op.drop_table("sucursal_presentacion_precios")
    op.drop_table("sucursal_productos")
    op.drop_table("producto_presentaciones")
    op.alter_column("pos_session_items", "cantidad", type_=sa.Numeric(12, 3), existing_type=sa.Numeric(18, 6), existing_nullable=False)
    op.alter_column("detalle_devoluciones", "cantidad", type_=sa.Numeric(12, 3), existing_type=sa.Numeric(18, 6), existing_nullable=False)
    op.alter_column("detalle_venta_lotes", "cantidad", type_=sa.Numeric(12, 3), existing_type=sa.Numeric(18, 6), existing_nullable=False)
    op.alter_column("detalle_ventas", "cantidad_devuelta", type_=sa.Numeric(12, 3), existing_type=sa.Numeric(18, 6), existing_nullable=False)
    op.alter_column("detalle_ventas", "cantidad", type_=sa.Numeric(12, 3), existing_type=sa.Numeric(18, 6), existing_nullable=False)
    op.alter_column("detalle_transferencias", "cantidad", type_=sa.Numeric(12, 3), existing_type=sa.Numeric(18, 6), existing_nullable=False)
    op.alter_column("detalle_compras", "cantidad", type_=sa.Numeric(12, 3), existing_type=sa.Numeric(18, 6), existing_nullable=False)
    op.alter_column("movimientos_stock", "cantidad", type_=sa.Numeric(12, 3), existing_type=sa.Numeric(18, 6), existing_nullable=False)
    op.alter_column("lote_items", "cantidad_restante", type_=sa.Numeric(12, 3), existing_type=sa.Numeric(18, 6), existing_nullable=False)
    op.alter_column("lote_items", "cantidad_original", type_=sa.Numeric(12, 3), existing_type=sa.Numeric(18, 6), existing_nullable=False)
    op.alter_column("stock", "cantidad", type_=sa.Numeric(12, 3), existing_type=sa.Numeric(18, 6), existing_nullable=False)
