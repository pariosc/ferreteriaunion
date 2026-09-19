"""Add one-level category hierarchy.

Revision ID: b1c2d3e4f5a6
Revises: 9bc0d1e2f3a4
Create Date: 2026-09-13
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "b1c2d3e4f5a6"
down_revision: Union[str, Sequence[str], None] = "9bc0d1e2f3a4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    duplicados = bind.execute(sa.text("""
        SELECT cuenta_admin_id, lower(trim(nombre))
        FROM categorias
        GROUP BY cuenta_admin_id, lower(trim(nombre))
        HAVING count(*) > 1
        LIMIT 1
    """)).first()
    if duplicados:
        raise RuntimeError(
            "No se puede crear la jerarquía: existen categorías duplicadas "
            "ignorando mayúsculas o espacios dentro de una cuenta"
        )

    op.drop_constraint("uq_categorias_cuenta_nombre", "categorias", type_="unique")
    op.add_column("categorias", sa.Column("padre_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_unique_constraint(
        "uq_categorias_id_cuenta_admin",
        "categorias",
        ["id", "cuenta_admin_id"],
    )
    op.create_foreign_key(
        "fk_categorias_padre_tenant",
        "categorias",
        "categorias",
        ["padre_id", "cuenta_admin_id"],
        ["id", "cuenta_admin_id"],
        ondelete="RESTRICT",
    )
    op.create_index("ix_categorias_cuenta_padre", "categorias", ["cuenta_admin_id", "padre_id"])
    op.create_index(
        "uq_categorias_cuenta_nombre_raiz",
        "categorias",
        ["cuenta_admin_id", sa.text("lower(trim(nombre))")],
        unique=True,
        postgresql_where=sa.text("padre_id IS NULL"),
    )
    op.create_index(
        "uq_categorias_cuenta_padre_nombre",
        "categorias",
        ["cuenta_admin_id", "padre_id", sa.text("lower(trim(nombre))")],
        unique=True,
        postgresql_where=sa.text("padre_id IS NOT NULL"),
    )
    op.execute(sa.text("""
        CREATE OR REPLACE FUNCTION validar_categoria_jerarquia()
        RETURNS trigger AS $$
        DECLARE
            padre_padre_id uuid;
        BEGIN
            IF NEW.padre_id IS NOT NULL THEN
                SELECT c.padre_id
                INTO padre_padre_id
                FROM categorias c
                WHERE c.id = NEW.padre_id
                  AND c.cuenta_admin_id = NEW.cuenta_admin_id;

                IF padre_padre_id IS NOT NULL THEN
                    RAISE EXCEPTION 'Una subcategoría no puede tener otra subcategoría como padre';
                END IF;

                IF EXISTS (
                    SELECT 1
                    FROM categorias hija
                    WHERE hija.padre_id = NEW.id
                      AND hija.id <> NEW.id
                ) THEN
                    RAISE EXCEPTION 'Una categoría con subcategorías no puede convertirse en subcategoría';
                END IF;
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
    """))
    op.execute(sa.text("""
        CREATE TRIGGER trg_validar_categoria_jerarquia
        BEFORE INSERT OR UPDATE OF padre_id, cuenta_admin_id ON categorias
        FOR EACH ROW EXECUTE FUNCTION validar_categoria_jerarquia();
    """))


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_validar_categoria_jerarquia ON categorias")
    op.execute("DROP FUNCTION IF EXISTS validar_categoria_jerarquia()")
    op.drop_index("uq_categorias_cuenta_padre_nombre", table_name="categorias")
    op.drop_index("uq_categorias_cuenta_nombre_raiz", table_name="categorias")
    op.drop_index("ix_categorias_cuenta_padre", table_name="categorias")
    op.drop_constraint("fk_categorias_padre_tenant", "categorias", type_="foreignkey")
    op.drop_constraint("uq_categorias_id_cuenta_admin", "categorias", type_="unique")
    op.drop_column("categorias", "padre_id")
    op.create_unique_constraint(
        "uq_categorias_cuenta_nombre",
        "categorias",
        ["cuenta_admin_id", "nombre"],
    )
