"""Add multiadmin tenancy and shared warehouses

Revision ID: l1a2b3c4d5e6
Revises: k1a2b3c4d5e6
Create Date: 2026-08-14 16:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "l1a2b3c4d5e6"
down_revision: Union[str, Sequence[str], None] = "k1a2b3c4d5e6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()

    op.create_table(
        "cuentas_admin",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("nombre", sa.String(length=150), nullable=False),
        sa.Column("codigo", sa.String(length=50), nullable=False),
        sa.Column("esta_activo", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("creado_en", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_cuentas_admin_codigo", "cuentas_admin", ["codigo"], unique=True)

    op.add_column("usuarios", sa.Column("cuenta_admin_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("sucursales", sa.Column("cuenta_admin_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("almacenes", sa.Column("cuenta_admin_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("almacenes", sa.Column("direccion", sa.Text(), nullable=True))

    op.create_foreign_key("fk_usuarios_cuenta_admin_id", "usuarios", "cuentas_admin", ["cuenta_admin_id"], ["id"])
    op.create_foreign_key("fk_sucursales_cuenta_admin_id", "sucursales", "cuentas_admin", ["cuenta_admin_id"], ["id"])
    op.create_foreign_key("fk_almacenes_cuenta_admin_id", "almacenes", "cuentas_admin", ["cuenta_admin_id"], ["id"])
    op.create_index("ix_usuarios_cuenta_admin_id", "usuarios", ["cuenta_admin_id"])
    op.create_index("ix_sucursales_cuenta_admin_id", "sucursales", ["cuenta_admin_id"])
    op.create_index("ix_almacenes_cuenta_admin_id", "almacenes", ["cuenta_admin_id"])

    cuenta_id = bind.execute(sa.text("""
        INSERT INTO cuentas_admin (nombre, codigo, esta_activo)
        VALUES ('Ferretería Unión', 'ferreteria-union', true)
        ON CONFLICT (codigo) DO UPDATE SET nombre = EXCLUDED.nombre
        RETURNING id
    """)).scalar_one()

    bind.execute(sa.text("""
        INSERT INTO roles (nombre, descripcion)
        VALUES ('superadmin', 'Superadministrador global')
        ON CONFLICT (nombre) DO NOTHING
    """))

    bind.execute(sa.text("""
        UPDATE usuarios u
        SET cuenta_admin_id = :cuenta_id
        FROM roles r
        WHERE u.rol_id = r.id
          AND u.cuenta_admin_id IS NULL
          AND lower(r.nombre) <> 'superadmin'
    """), {"cuenta_id": cuenta_id})
    bind.execute(sa.text("UPDATE sucursales SET cuenta_admin_id = :cuenta_id WHERE cuenta_admin_id IS NULL"), {"cuenta_id": cuenta_id})
    bind.execute(sa.text("""
        UPDATE almacenes a
        SET cuenta_admin_id = s.cuenta_admin_id
        FROM sucursales s
        WHERE a.sucursal_id = s.id
          AND a.cuenta_admin_id IS NULL
    """))

    bind.execute(sa.text("""
        DELETE FROM rol_permisos rp
        USING roles r, permisos p
        WHERE rp.rol_id = r.id
          AND rp.permiso_id = p.id
          AND lower(r.nombre) = 'vendedor'
          AND p.codigo = 'stock_ajustar'
    """))

    op.alter_column("sucursales", "cuenta_admin_id", nullable=False)
    op.alter_column("almacenes", "cuenta_admin_id", nullable=False)

    op.create_table(
        "sucursal_almacenes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("sucursal_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("almacen_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("cuenta_admin_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("es_principal", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("esta_activo", sa.Boolean(), nullable=True, server_default=sa.text("true")),
        sa.Column("creado_en", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["sucursal_id"], ["sucursales.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["almacen_id"], ["almacenes.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["cuenta_admin_id"], ["cuentas_admin.id"]),
        sa.UniqueConstraint("sucursal_id", "almacen_id", name="uq_sucursal_almacen"),
    )
    op.create_index("ix_sucursal_almacenes_cuenta_admin_id", "sucursal_almacenes", ["cuenta_admin_id"])
    op.create_index("ix_sucursal_almacenes_sucursal_id", "sucursal_almacenes", ["sucursal_id"])
    op.create_index("ix_sucursal_almacenes_almacen_id", "sucursal_almacenes", ["almacen_id"])
    op.create_index("uq_sucursal_almacen_principal", "sucursal_almacenes", ["sucursal_id"], unique=True, postgresql_where=sa.text("es_principal = true"))
    op.create_index("uq_almacen_principal_unico", "sucursal_almacenes", ["almacen_id"], unique=True, postgresql_where=sa.text("es_principal = true"))

    bind.execute(sa.text("""
        UPDATE sucursales s
        SET almacen_principal_id = (
            SELECT a.id
            FROM almacenes a
            WHERE a.sucursal_id = s.id
              AND a.esta_activo = true
            ORDER BY a.creado_en ASC, a.id ASC
            LIMIT 1
        )
        WHERE s.almacen_principal_id IS NULL
          AND EXISTS (
            SELECT 1 FROM almacenes a
            WHERE a.sucursal_id = s.id
              AND a.esta_activo = true
          )
    """))

    bind.execute(sa.text("""
        INSERT INTO sucursal_almacenes (sucursal_id, almacen_id, cuenta_admin_id, es_principal, esta_activo)
        SELECT a.sucursal_id,
               a.id,
               a.cuenta_admin_id,
               COALESCE(s.almacen_principal_id = a.id, false),
               a.esta_activo
        FROM almacenes a
        JOIN sucursales s ON s.id = a.sucursal_id
        ON CONFLICT (sucursal_id, almacen_id) DO NOTHING
    """))

    sin_principal = bind.execute(sa.text("""
        SELECT count(*)
        FROM sucursales s
        WHERE NOT EXISTS (
            SELECT 1 FROM sucursal_almacenes sa
            WHERE sa.sucursal_id = s.id AND sa.es_principal = true
        )
    """)).scalar_one()
    if sin_principal:
        print(f"Migración multiadmin: {sin_principal} sucursales quedaron sin almacén principal; requieren configuración manual.")

    bind.execute(sa.text("""
        CREATE OR REPLACE FUNCTION validar_sucursal_almacen_cuenta()
        RETURNS trigger AS $$
        DECLARE
            suc_cuenta uuid;
            alm_cuenta uuid;
        BEGIN
            SELECT cuenta_admin_id INTO suc_cuenta FROM sucursales WHERE id = NEW.sucursal_id;
            SELECT cuenta_admin_id INTO alm_cuenta FROM almacenes WHERE id = NEW.almacen_id;
            IF suc_cuenta IS NULL OR alm_cuenta IS NULL OR suc_cuenta <> alm_cuenta OR NEW.cuenta_admin_id <> suc_cuenta THEN
                RAISE EXCEPTION 'Sucursal y almacén deben pertenecer a la misma CuentaAdmin';
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
    """))
    bind.execute(sa.text("""
        CREATE TRIGGER trg_validar_sucursal_almacen_cuenta
        BEFORE INSERT OR UPDATE ON sucursal_almacenes
        FOR EACH ROW EXECUTE FUNCTION validar_sucursal_almacen_cuenta();
    """))


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("DROP TRIGGER IF EXISTS trg_validar_sucursal_almacen_cuenta ON sucursal_almacenes"))
    bind.execute(sa.text("DROP FUNCTION IF EXISTS validar_sucursal_almacen_cuenta"))
    op.drop_index("uq_almacen_principal_unico", table_name="sucursal_almacenes", postgresql_where=sa.text("es_principal = true"))
    op.drop_index("uq_sucursal_almacen_principal", table_name="sucursal_almacenes", postgresql_where=sa.text("es_principal = true"))
    op.drop_index("ix_sucursal_almacenes_almacen_id", table_name="sucursal_almacenes")
    op.drop_index("ix_sucursal_almacenes_sucursal_id", table_name="sucursal_almacenes")
    op.drop_index("ix_sucursal_almacenes_cuenta_admin_id", table_name="sucursal_almacenes")
    op.drop_table("sucursal_almacenes")

    op.alter_column("almacenes", "cuenta_admin_id", nullable=True)
    op.alter_column("sucursales", "cuenta_admin_id", nullable=True)
    op.drop_index("ix_almacenes_cuenta_admin_id", table_name="almacenes")
    op.drop_index("ix_sucursales_cuenta_admin_id", table_name="sucursales")
    op.drop_index("ix_usuarios_cuenta_admin_id", table_name="usuarios")
    op.drop_constraint("fk_almacenes_cuenta_admin_id", "almacenes", type_="foreignkey")
    op.drop_constraint("fk_sucursales_cuenta_admin_id", "sucursales", type_="foreignkey")
    op.drop_constraint("fk_usuarios_cuenta_admin_id", "usuarios", type_="foreignkey")
    op.drop_column("almacenes", "direccion")
    op.drop_column("almacenes", "cuenta_admin_id")
    op.drop_column("sucursales", "cuenta_admin_id")
    op.drop_column("usuarios", "cuenta_admin_id")
    op.drop_index("ix_cuentas_admin_codigo", table_name="cuentas_admin")
    op.drop_table("cuentas_admin")
