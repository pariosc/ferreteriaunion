"""Guard shared warehouse ownership changes

Revision ID: m1a2b3c4d5e6
Revises: l1a2b3c4d5e6
Create Date: 2026-08-14 17:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "m1a2b3c4d5e6"
down_revision: Union[str, Sequence[str], None] = "l1a2b3c4d5e6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("""
        CREATE OR REPLACE FUNCTION validar_sucursal_cuenta_no_rompe_almacenes()
        RETURNS trigger AS $$
        BEGIN
            IF NEW.cuenta_admin_id IS DISTINCT FROM OLD.cuenta_admin_id
               AND EXISTS (
                    SELECT 1
                    FROM sucursal_almacenes sa
                    JOIN almacenes a ON a.id = sa.almacen_id
                    WHERE sa.sucursal_id = NEW.id
                      AND sa.esta_activo = true
                      AND (sa.cuenta_admin_id <> NEW.cuenta_admin_id OR a.cuenta_admin_id <> NEW.cuenta_admin_id)
               ) THEN
                RAISE EXCEPTION 'No se puede cambiar la CuentaAdmin de la sucursal con almacenes relacionados de otra cuenta';
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
    """))
    bind.execute(sa.text("""
        CREATE TRIGGER trg_validar_sucursal_cuenta_no_rompe_almacenes
        BEFORE UPDATE OF cuenta_admin_id ON sucursales
        FOR EACH ROW EXECUTE FUNCTION validar_sucursal_cuenta_no_rompe_almacenes();
    """))
    bind.execute(sa.text("""
        CREATE OR REPLACE FUNCTION validar_almacen_cuenta_no_rompe_sucursales()
        RETURNS trigger AS $$
        BEGIN
            IF NEW.cuenta_admin_id IS DISTINCT FROM OLD.cuenta_admin_id
               AND EXISTS (
                    SELECT 1
                    FROM sucursal_almacenes sa
                    JOIN sucursales s ON s.id = sa.sucursal_id
                    WHERE sa.almacen_id = NEW.id
                      AND sa.esta_activo = true
                      AND (sa.cuenta_admin_id <> NEW.cuenta_admin_id OR s.cuenta_admin_id <> NEW.cuenta_admin_id)
               ) THEN
                RAISE EXCEPTION 'No se puede cambiar la CuentaAdmin del almacén con sucursales relacionadas de otra cuenta';
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
    """))
    bind.execute(sa.text("""
        CREATE TRIGGER trg_validar_almacen_cuenta_no_rompe_sucursales
        BEFORE UPDATE OF cuenta_admin_id ON almacenes
        FOR EACH ROW EXECUTE FUNCTION validar_almacen_cuenta_no_rompe_sucursales();
    """))


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("DROP TRIGGER IF EXISTS trg_validar_almacen_cuenta_no_rompe_sucursales ON almacenes"))
    bind.execute(sa.text("DROP FUNCTION IF EXISTS validar_almacen_cuenta_no_rompe_sucursales"))
    bind.execute(sa.text("DROP TRIGGER IF EXISTS trg_validar_sucursal_cuenta_no_rompe_almacenes ON sucursales"))
    bind.execute(sa.text("DROP FUNCTION IF EXISTS validar_sucursal_cuenta_no_rompe_almacenes"))
