"""Add global catalog taxonomy and local category mappings.

Revision ID: d3e4f5a6b7c8
Revises: b1c2d3e4f5a6
Create Date: 2026-09-13
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "d3e4f5a6b7c8"
down_revision: Union[str, Sequence[str], None] = "b1c2d3e4f5a6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "categorias_globales",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("codigo", sa.String(length=50), nullable=False),
        sa.Column("nombre", sa.String(length=100), nullable=False),
        sa.Column("padre_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("nivel", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("esta_activa", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("orden_visual", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("color_pastel", sa.String(length=20), nullable=True),
        sa.Column("creado_en", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("actualizado_en", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("nivel IN (0, 1)", name="ck_categorias_globales_nivel"),
        sa.ForeignKeyConstraint(["padre_id"], ["categorias_globales.id"], name="fk_categorias_globales_padre", ondelete="RESTRICT"),
        sa.UniqueConstraint("codigo", name="uq_categorias_globales_codigo"),
    )
    op.create_index("ix_categorias_globales_padre_id", "categorias_globales", ["padre_id"])
    op.create_index(
        "uq_categorias_globales_nombre_raiz",
        "categorias_globales",
        [sa.text("lower(trim(nombre))")],
        unique=True,
        postgresql_where=sa.text("padre_id IS NULL"),
    )
    op.create_index(
        "uq_categorias_globales_padre_nombre",
        "categorias_globales",
        ["padre_id", sa.text("lower(trim(nombre))")],
        unique=True,
        postgresql_where=sa.text("padre_id IS NOT NULL"),
    )
    op.add_column(
        "catalogo_productos",
        sa.Column("categoria_global_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_catalogo_productos_categoria_global",
        "catalogo_productos",
        "categorias_globales",
        ["categoria_global_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_catalogo_productos_categoria_global_id", "catalogo_productos", ["categoria_global_id"])
    op.add_column(
        "categorias",
        sa.Column("categoria_global_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_categorias_categoria_global",
        "categorias",
        "categorias_globales",
        ["categoria_global_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_categorias_categoria_global_id", "categorias", ["categoria_global_id"])
    op.execute(sa.text("""
        CREATE OR REPLACE FUNCTION validar_categoria_global_jerarquia()
        RETURNS trigger AS $$
        DECLARE
            padre_padre_id uuid;
        BEGIN
            IF NEW.padre_id IS NOT NULL THEN
                SELECT padre_id INTO padre_padre_id
                FROM categorias_globales
                WHERE id = NEW.padre_id;
                IF padre_padre_id IS NOT NULL THEN
                    RAISE EXCEPTION 'Una subcategoría global no puede tener otra subcategoría como padre';
                END IF;
                IF NEW.nivel <> 1 THEN
                    RAISE EXCEPTION 'Una subcategoría global debe tener nivel 1';
                END IF;
            ELSIF NEW.nivel <> 0 THEN
                RAISE EXCEPTION 'Una categoría global raíz debe tener nivel 0';
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
    """))
    op.execute(sa.text("""
        CREATE TRIGGER trg_validar_categoria_global_jerarquia
        BEFORE INSERT OR UPDATE OF padre_id, nivel ON categorias_globales
        FOR EACH ROW EXECUTE FUNCTION validar_categoria_global_jerarquia();
    """))


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_validar_categoria_global_jerarquia ON categorias_globales")
    op.execute("DROP FUNCTION IF EXISTS validar_categoria_global_jerarquia()")
    op.drop_index("ix_categorias_categoria_global_id", table_name="categorias")
    op.drop_constraint("fk_categorias_categoria_global", "categorias", type_="foreignkey")
    op.drop_column("categorias", "categoria_global_id")
    op.drop_index("ix_catalogo_productos_categoria_global_id", table_name="catalogo_productos")
    op.drop_constraint("fk_catalogo_productos_categoria_global", "catalogo_productos", type_="foreignkey")
    op.drop_column("catalogo_productos", "categoria_global_id")
    op.drop_index("uq_categorias_globales_padre_nombre", table_name="categorias_globales")
    op.drop_index("uq_categorias_globales_nombre_raiz", table_name="categorias_globales")
    op.drop_index("ix_categorias_globales_padre_id", table_name="categorias_globales")
    op.drop_table("categorias_globales")
