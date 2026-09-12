"""Catalogo maestro compartido de productos

Revision ID: aa1b2c3d4e5f
Revises: z1a2b3c4d5e6
Create Date: 2026-08-30 00:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "aa1b2c3d4e5f"
down_revision: Union[str, Sequence[str], None] = "z1a2b3c4d5e6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "catalogo_productos",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("nombre", sa.String(length=200), nullable=False),
        sa.Column("marca", sa.String(length=120), nullable=True),
        sa.Column("descripcion", sa.Text(), nullable=True),
        sa.Column("codigo_barras_global", sa.String(length=50), nullable=True),
        sa.Column("imagen_url", sa.String(length=500), nullable=True),
        sa.Column("estado", sa.String(length=20), nullable=False, server_default=sa.text("'pendiente'")),
        sa.Column("creado_por_cuenta_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("creado_por_usuario_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("fusionado_en_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("esta_activo", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("creado_en", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("actualizado_en", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("estado IN ('pendiente', 'verificado', 'inactivo')", name="ck_catalogo_productos_estado"),
        sa.ForeignKeyConstraint(["creado_por_cuenta_id"], ["cuentas_admin.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["creado_por_usuario_id"], ["usuarios.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["fusionado_en_id"], ["catalogo_productos.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_catalogo_productos_nombre", "catalogo_productos", ["nombre"])
    op.create_index("ix_catalogo_productos_codigo_barras_global", "catalogo_productos", ["codigo_barras_global"])
    op.create_index("ix_catalogo_productos_estado", "catalogo_productos", ["estado"])

    op.add_column("productos", sa.Column("catalogo_producto_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key(
        "fk_productos_catalogo_producto_id",
        "productos",
        "catalogo_productos",
        ["catalogo_producto_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index("ix_productos_catalogo_producto_id", "productos", ["catalogo_producto_id"])
    op.create_index(
        "uq_productos_cuenta_catalogo_vinculado",
        "productos",
        ["cuenta_admin_id", "catalogo_producto_id"],
        unique=True,
        postgresql_where=sa.text("catalogo_producto_id IS NOT NULL"),
    )

    # Una fila maestra por producto es el backfill más conservador. Las
    # coincidencias entre cuentas se concilian después mediante una operación
    # explícita que solo cambia esta FK y nunca los IDs operativos.
    op.execute(
        """
        DO $$
        DECLARE producto_actual record; catalogo_id uuid;
        BEGIN
            FOR producto_actual IN
                SELECT id, cuenta_admin_id, nombre, codigo_barras, imagen_url, creado_en
                FROM productos
                WHERE catalogo_producto_id IS NULL
                ORDER BY creado_en, id
            LOOP
                INSERT INTO catalogo_productos (
                    nombre, codigo_barras_global, imagen_url, estado,
                    creado_por_cuenta_id, esta_activo, creado_en, actualizado_en
                ) VALUES (
                    producto_actual.nombre,
                    NULLIF(btrim(producto_actual.codigo_barras), ''),
                    NULLIF(btrim(producto_actual.imagen_url), ''),
                    'pendiente', producto_actual.cuenta_admin_id, true,
                    COALESCE(producto_actual.creado_en, now()), now()
                ) RETURNING id INTO catalogo_id;

                UPDATE productos
                SET catalogo_producto_id = catalogo_id
                WHERE id = producto_actual.id;
            END LOOP;
        END $$;
        """
    )


def downgrade() -> None:
    op.drop_index("uq_productos_cuenta_catalogo_vinculado", table_name="productos")
    op.drop_index("ix_productos_catalogo_producto_id", table_name="productos")
    op.drop_constraint("fk_productos_catalogo_producto_id", "productos", type_="foreignkey")
    op.drop_column("productos", "catalogo_producto_id")
    op.drop_index("ix_catalogo_productos_estado", table_name="catalogo_productos")
    op.drop_index("ix_catalogo_productos_codigo_barras_global", table_name="catalogo_productos")
    op.drop_index("ix_catalogo_productos_nombre", table_name="catalogo_productos")
    op.drop_table("catalogo_productos")
