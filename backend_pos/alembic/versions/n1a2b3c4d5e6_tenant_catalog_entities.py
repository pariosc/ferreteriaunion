"""Tenant catalog entities

Revision ID: n1a2b3c4d5e6
Revises: m1a2b3c4d5e6
Create Date: 2026-08-14 18:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "n1a2b3c4d5e6"
down_revision: Union[str, Sequence[str], None] = "m1a2b3c4d5e6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()

    op.add_column("categorias", sa.Column("cuenta_admin_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("proveedores", sa.Column("cuenta_admin_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("productos", sa.Column("cuenta_admin_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("clientes", sa.Column("cuenta_admin_id", postgresql.UUID(as_uuid=True), nullable=True))

    cuenta_id = bind.execute(sa.text("""
        SELECT id FROM cuentas_admin WHERE codigo = 'ferreteria-union' ORDER BY creado_en LIMIT 1
    """)).scalar_one_or_none()
    if cuenta_id is None:
        cuenta_id = bind.execute(sa.text("""
            INSERT INTO cuentas_admin (nombre, codigo, esta_activo)
            VALUES ('Ferretería Unión', 'ferreteria-union', true)
            RETURNING id
        """)).scalar_one()

    bind.execute(sa.text("UPDATE categorias SET cuenta_admin_id = :cuenta_id WHERE cuenta_admin_id IS NULL"), {"cuenta_id": cuenta_id})
    bind.execute(sa.text("UPDATE proveedores SET cuenta_admin_id = :cuenta_id WHERE cuenta_admin_id IS NULL"), {"cuenta_id": cuenta_id})
    bind.execute(sa.text("UPDATE productos SET cuenta_admin_id = :cuenta_id WHERE cuenta_admin_id IS NULL"), {"cuenta_id": cuenta_id})
    bind.execute(sa.text("UPDATE clientes SET cuenta_admin_id = :cuenta_id WHERE cuenta_admin_id IS NULL"), {"cuenta_id": cuenta_id})

    missing = bind.execute(sa.text("""
        SELECT 'categorias' AS tabla, count(*) FROM categorias WHERE cuenta_admin_id IS NULL
        UNION ALL SELECT 'proveedores', count(*) FROM proveedores WHERE cuenta_admin_id IS NULL
        UNION ALL SELECT 'productos', count(*) FROM productos WHERE cuenta_admin_id IS NULL
        UNION ALL SELECT 'clientes', count(*) FROM clientes WHERE cuenta_admin_id IS NULL
    """)).all()
    bad_missing = [(row[0], row[1]) for row in missing if row[1]]
    if bad_missing:
        raise RuntimeError(f"Registros de catálogo sin CuentaAdmin: {bad_missing}")

    dup_categorias = bind.execute(sa.text("""
        SELECT cuenta_admin_id, lower(trim(nombre)) AS nombre, count(*)
        FROM categorias
        GROUP BY cuenta_admin_id, lower(trim(nombre))
        HAVING count(*) > 1
        LIMIT 5
    """)).all()
    if dup_categorias:
        raise RuntimeError(f"Categorías duplicadas dentro de la misma CuentaAdmin; revisar antes de crear UNIQUE: {dup_categorias}")

    dup_productos = bind.execute(sa.text("""
        SELECT cuenta_admin_id, codigo, count(*)
        FROM productos
        GROUP BY cuenta_admin_id, codigo
        HAVING count(*) > 1
        LIMIT 5
    """)).all()
    if dup_productos:
        raise RuntimeError(f"Productos duplicados por código dentro de la misma CuentaAdmin: {dup_productos}")

    op.create_foreign_key("fk_categorias_cuenta_admin_id", "categorias", "cuentas_admin", ["cuenta_admin_id"], ["id"])
    op.create_foreign_key("fk_proveedores_cuenta_admin_id", "proveedores", "cuentas_admin", ["cuenta_admin_id"], ["id"])
    op.create_foreign_key("fk_productos_cuenta_admin_id", "productos", "cuentas_admin", ["cuenta_admin_id"], ["id"])
    op.create_foreign_key("fk_clientes_cuenta_admin_id", "clientes", "cuentas_admin", ["cuenta_admin_id"], ["id"])
    op.create_index("ix_categorias_cuenta_admin_id", "categorias", ["cuenta_admin_id"])
    op.create_index("ix_proveedores_cuenta_admin_id", "proveedores", ["cuenta_admin_id"])
    op.create_index("ix_productos_cuenta_admin_id", "productos", ["cuenta_admin_id"])
    op.create_index("ix_clientes_cuenta_admin_id", "clientes", ["cuenta_admin_id"])

    op.drop_constraint("productos_codigo_key", "productos", type_="unique")
    op.create_unique_constraint("uq_productos_cuenta_codigo", "productos", ["cuenta_admin_id", "codigo"])
    op.create_unique_constraint("uq_categorias_cuenta_nombre", "categorias", ["cuenta_admin_id", "nombre"])

    op.alter_column("categorias", "cuenta_admin_id", nullable=False)
    op.alter_column("proveedores", "cuenta_admin_id", nullable=False)
    op.alter_column("productos", "cuenta_admin_id", nullable=False)
    op.alter_column("clientes", "cuenta_admin_id", nullable=False)

    bind.execute(sa.text("""
        CREATE OR REPLACE FUNCTION validar_producto_catalogo_cuenta()
        RETURNS trigger AS $$
        DECLARE cat_cuenta uuid; prov_cuenta uuid;
        BEGIN
            IF NEW.categoria_id IS NOT NULL THEN
                SELECT cuenta_admin_id INTO cat_cuenta FROM categorias WHERE id = NEW.categoria_id;
                IF cat_cuenta IS NULL OR cat_cuenta <> NEW.cuenta_admin_id THEN
                    RAISE EXCEPTION 'Producto y categoría deben pertenecer a la misma CuentaAdmin';
                END IF;
            END IF;
            IF NEW.proveedor_id IS NOT NULL THEN
                SELECT cuenta_admin_id INTO prov_cuenta FROM proveedores WHERE id = NEW.proveedor_id;
                IF prov_cuenta IS NULL OR prov_cuenta <> NEW.cuenta_admin_id THEN
                    RAISE EXCEPTION 'Producto y proveedor deben pertenecer a la misma CuentaAdmin';
                END IF;
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
    """))
    bind.execute(sa.text("""
        CREATE TRIGGER trg_validar_producto_catalogo_cuenta
        BEFORE INSERT OR UPDATE OF cuenta_admin_id, categoria_id, proveedor_id ON productos
        FOR EACH ROW EXECUTE FUNCTION validar_producto_catalogo_cuenta();
    """))

    bind.execute(sa.text("""
        CREATE OR REPLACE FUNCTION validar_stock_producto_almacen_cuenta()
        RETURNS trigger AS $$
        DECLARE prod_cuenta uuid; alm_cuenta uuid;
        BEGIN
            SELECT cuenta_admin_id INTO prod_cuenta FROM productos WHERE id = NEW.producto_id;
            SELECT cuenta_admin_id INTO alm_cuenta FROM almacenes WHERE id = NEW.almacen_id;
            IF prod_cuenta IS NULL OR alm_cuenta IS NULL OR prod_cuenta <> alm_cuenta THEN
                RAISE EXCEPTION 'Producto y almacén deben pertenecer a la misma CuentaAdmin';
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
    """))
    bind.execute(sa.text("""
        CREATE TRIGGER trg_validar_stock_producto_almacen_cuenta
        BEFORE INSERT OR UPDATE OF producto_id, almacen_id ON stock
        FOR EACH ROW EXECUTE FUNCTION validar_stock_producto_almacen_cuenta();
    """))
    bind.execute(sa.text("""
        CREATE TRIGGER trg_validar_movimiento_producto_almacen_cuenta
        BEFORE INSERT OR UPDATE OF producto_id, almacen_id ON movimientos_stock
        FOR EACH ROW EXECUTE FUNCTION validar_stock_producto_almacen_cuenta();
    """))

    bind.execute(sa.text("""
        CREATE OR REPLACE FUNCTION validar_lote_item_producto_cuenta()
        RETURNS trigger AS $$
        DECLARE prod_cuenta uuid; alm_cuenta uuid;
        BEGIN
            SELECT p.cuenta_admin_id INTO prod_cuenta FROM productos p WHERE p.id = NEW.producto_id;
            SELECT a.cuenta_admin_id INTO alm_cuenta
            FROM lotes l JOIN almacenes a ON a.id = l.almacen_id
            WHERE l.id = NEW.lote_id;
            IF prod_cuenta IS NULL OR alm_cuenta IS NULL OR prod_cuenta <> alm_cuenta THEN
                RAISE EXCEPTION 'Producto y lote deben pertenecer a la misma CuentaAdmin';
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
    """))
    bind.execute(sa.text("""
        CREATE TRIGGER trg_validar_lote_item_producto_cuenta
        BEFORE INSERT OR UPDATE OF producto_id, lote_id ON lote_items
        FOR EACH ROW EXECUTE FUNCTION validar_lote_item_producto_cuenta();
    """))

    bind.execute(sa.text("""
        CREATE OR REPLACE FUNCTION validar_compra_catalogo_cuenta()
        RETURNS trigger AS $$
        DECLARE prov_cuenta uuid; alm_cuenta uuid;
        BEGIN
            SELECT cuenta_admin_id INTO prov_cuenta FROM proveedores WHERE id = NEW.proveedor_id;
            SELECT cuenta_admin_id INTO alm_cuenta FROM almacenes WHERE id = NEW.almacen_id;
            IF prov_cuenta IS NULL OR alm_cuenta IS NULL OR prov_cuenta <> alm_cuenta THEN
                RAISE EXCEPTION 'Proveedor y almacén de compra deben pertenecer a la misma CuentaAdmin';
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
    """))
    bind.execute(sa.text("""
        CREATE TRIGGER trg_validar_compra_catalogo_cuenta
        BEFORE INSERT OR UPDATE OF proveedor_id, almacen_id ON compras
        FOR EACH ROW EXECUTE FUNCTION validar_compra_catalogo_cuenta();
    """))

    bind.execute(sa.text("""
        CREATE OR REPLACE FUNCTION validar_detalle_compra_producto_cuenta()
        RETURNS trigger AS $$
        DECLARE prod_cuenta uuid; compra_cuenta uuid;
        BEGIN
            SELECT cuenta_admin_id INTO prod_cuenta FROM productos WHERE id = NEW.producto_id;
            SELECT a.cuenta_admin_id INTO compra_cuenta
            FROM compras c JOIN almacenes a ON a.id = c.almacen_id
            WHERE c.id = NEW.compra_id;
            IF prod_cuenta IS NULL OR compra_cuenta IS NULL OR prod_cuenta <> compra_cuenta THEN
                RAISE EXCEPTION 'Producto y compra deben pertenecer a la misma CuentaAdmin';
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
    """))
    bind.execute(sa.text("""
        CREATE TRIGGER trg_validar_detalle_compra_producto_cuenta
        BEFORE INSERT OR UPDATE OF producto_id, compra_id ON detalle_compras
        FOR EACH ROW EXECUTE FUNCTION validar_detalle_compra_producto_cuenta();
    """))

    bind.execute(sa.text("""
        CREATE OR REPLACE FUNCTION validar_venta_catalogo_cuenta()
        RETURNS trigger AS $$
        DECLARE suc_cuenta uuid; alm_cuenta uuid; cli_cuenta uuid; usr_cuenta uuid;
        BEGIN
            SELECT cuenta_admin_id INTO suc_cuenta FROM sucursales WHERE id = NEW.sucursal_id;
            SELECT cuenta_admin_id INTO alm_cuenta FROM almacenes WHERE id = NEW.almacen_id;
            SELECT cuenta_admin_id INTO usr_cuenta FROM usuarios WHERE id = NEW.usuario_id;
            IF NEW.cliente_id IS NOT NULL THEN
                SELECT cuenta_admin_id INTO cli_cuenta FROM clientes WHERE id = NEW.cliente_id;
                IF cli_cuenta IS NULL OR cli_cuenta <> suc_cuenta THEN
                    RAISE EXCEPTION 'Cliente y venta deben pertenecer a la misma CuentaAdmin';
                END IF;
            END IF;
            IF suc_cuenta IS NULL OR alm_cuenta IS NULL OR suc_cuenta <> alm_cuenta THEN
                RAISE EXCEPTION 'Sucursal y almacén de venta deben pertenecer a la misma CuentaAdmin';
            END IF;
            IF usr_cuenta IS NOT NULL AND usr_cuenta <> suc_cuenta THEN
                RAISE EXCEPTION 'Usuario y venta deben pertenecer a la misma CuentaAdmin';
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
    """))
    bind.execute(sa.text("""
        CREATE TRIGGER trg_validar_venta_catalogo_cuenta
        BEFORE INSERT OR UPDATE OF sucursal_id, almacen_id, cliente_id, usuario_id ON ventas
        FOR EACH ROW EXECUTE FUNCTION validar_venta_catalogo_cuenta();
    """))

    bind.execute(sa.text("""
        CREATE OR REPLACE FUNCTION validar_detalle_venta_producto_cuenta()
        RETURNS trigger AS $$
        DECLARE prod_cuenta uuid; principal_cuenta uuid; venta_cuenta uuid;
        BEGIN
            SELECT cuenta_admin_id INTO prod_cuenta FROM productos WHERE id = NEW.producto_id;
            SELECT s.cuenta_admin_id INTO venta_cuenta
            FROM ventas v JOIN sucursales s ON s.id = v.sucursal_id
            WHERE v.id = NEW.venta_id;
            IF prod_cuenta IS NULL OR venta_cuenta IS NULL OR prod_cuenta <> venta_cuenta THEN
                RAISE EXCEPTION 'Producto y venta deben pertenecer a la misma CuentaAdmin';
            END IF;
            IF NEW.producto_principal_id IS NOT NULL THEN
                SELECT cuenta_admin_id INTO principal_cuenta FROM productos WHERE id = NEW.producto_principal_id;
                IF principal_cuenta IS NULL OR principal_cuenta <> venta_cuenta THEN
                    RAISE EXCEPTION 'Producto principal y venta deben pertenecer a la misma CuentaAdmin';
                END IF;
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
    """))
    bind.execute(sa.text("""
        CREATE TRIGGER trg_validar_detalle_venta_producto_cuenta
        BEFORE INSERT OR UPDATE OF producto_id, producto_principal_id, venta_id ON detalle_ventas
        FOR EACH ROW EXECUTE FUNCTION validar_detalle_venta_producto_cuenta();
    """))

    bind.execute(sa.text("""
        CREATE OR REPLACE FUNCTION validar_producto_componente_cuenta()
        RETURNS trigger AS $$
        DECLARE principal_cuenta uuid; componente_cuenta uuid;
        BEGIN
            SELECT cuenta_admin_id INTO principal_cuenta FROM productos WHERE id = NEW.producto_principal_id;
            SELECT cuenta_admin_id INTO componente_cuenta FROM productos WHERE id = NEW.producto_componente_id;
            IF principal_cuenta IS NULL OR componente_cuenta IS NULL OR principal_cuenta <> componente_cuenta THEN
                RAISE EXCEPTION 'Producto principal y componente deben pertenecer a la misma CuentaAdmin';
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
    """))
    bind.execute(sa.text("""
        CREATE TRIGGER trg_validar_producto_componente_cuenta
        BEFORE INSERT OR UPDATE OF producto_principal_id, producto_componente_id ON producto_componentes_venta
        FOR EACH ROW EXECUTE FUNCTION validar_producto_componente_cuenta();
    """))


def downgrade() -> None:
    bind = op.get_bind()
    for table, trigger in [
        ("detalle_ventas", "trg_validar_detalle_venta_producto_cuenta"),
        ("producto_componentes_venta", "trg_validar_producto_componente_cuenta"),
        ("ventas", "trg_validar_venta_catalogo_cuenta"),
        ("detalle_compras", "trg_validar_detalle_compra_producto_cuenta"),
        ("compras", "trg_validar_compra_catalogo_cuenta"),
        ("lote_items", "trg_validar_lote_item_producto_cuenta"),
        ("movimientos_stock", "trg_validar_movimiento_producto_almacen_cuenta"),
        ("stock", "trg_validar_stock_producto_almacen_cuenta"),
        ("productos", "trg_validar_producto_catalogo_cuenta"),
    ]:
        bind.execute(sa.text(f"DROP TRIGGER IF EXISTS {trigger} ON {table}"))
    for fn in [
        "validar_detalle_venta_producto_cuenta",
        "validar_producto_componente_cuenta",
        "validar_venta_catalogo_cuenta",
        "validar_detalle_compra_producto_cuenta",
        "validar_compra_catalogo_cuenta",
        "validar_lote_item_producto_cuenta",
        "validar_stock_producto_almacen_cuenta",
        "validar_producto_catalogo_cuenta",
    ]:
        bind.execute(sa.text(f"DROP FUNCTION IF EXISTS {fn}"))

    op.drop_constraint("uq_categorias_cuenta_nombre", "categorias", type_="unique")
    op.drop_constraint("uq_productos_cuenta_codigo", "productos", type_="unique")
    op.create_unique_constraint("productos_codigo_key", "productos", ["codigo"])
    op.drop_index("ix_clientes_cuenta_admin_id", table_name="clientes")
    op.drop_index("ix_productos_cuenta_admin_id", table_name="productos")
    op.drop_index("ix_proveedores_cuenta_admin_id", table_name="proveedores")
    op.drop_index("ix_categorias_cuenta_admin_id", table_name="categorias")
    op.drop_constraint("fk_clientes_cuenta_admin_id", "clientes", type_="foreignkey")
    op.drop_constraint("fk_productos_cuenta_admin_id", "productos", type_="foreignkey")
    op.drop_constraint("fk_proveedores_cuenta_admin_id", "proveedores", type_="foreignkey")
    op.drop_constraint("fk_categorias_cuenta_admin_id", "categorias", type_="foreignkey")
    op.drop_column("clientes", "cuenta_admin_id")
    op.drop_column("productos", "cuenta_admin_id")
    op.drop_column("proveedores", "cuenta_admin_id")
    op.drop_column("categorias", "cuenta_admin_id")
