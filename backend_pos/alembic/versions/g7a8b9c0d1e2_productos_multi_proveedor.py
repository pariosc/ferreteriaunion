"""Add tenant-safe multi-supplier relation for products.

Revision ID: g7a8b9c0d1e2
Revises: f6c7d8e9a0b1
Create Date: 2026-09-16
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "g7a8b9c0d1e2"
down_revision = "f6c7d8e9a0b1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Estas claves compuestas permiten que PostgreSQL garantice que producto,
    # proveedor y relación pertenecen a la misma cuenta administrativa.
    op.create_unique_constraint(
        "uq_productos_id_cuenta_admin",
        "productos",
        ["id", "cuenta_admin_id"],
    )
    op.create_unique_constraint(
        "uq_proveedores_id_cuenta_admin",
        "proveedores",
        ["id", "cuenta_admin_id"],
    )
    op.create_table(
        "producto_proveedores",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("cuenta_admin_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("producto_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("proveedor_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("es_principal", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("codigo_proveedor", sa.String(length=80), nullable=True),
        sa.Column("costo_referencial", sa.Numeric(12, 2), nullable=True),
        sa.Column("esta_activo", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("creado_en", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("actualizado_en", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "costo_referencial IS NULL OR costo_referencial >= 0",
            name="ck_producto_proveedores_costo_no_negativo",
        ),
        sa.ForeignKeyConstraint(
            ["producto_id", "cuenta_admin_id"],
            ["productos.id", "productos.cuenta_admin_id"],
            name="fk_producto_proveedores_producto_tenant",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["proveedor_id", "cuenta_admin_id"],
            ["proveedores.id", "proveedores.cuenta_admin_id"],
            name="fk_producto_proveedores_proveedor_tenant",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "producto_id",
            "proveedor_id",
            name="uq_producto_proveedores_producto_proveedor",
        ),
    )
    op.create_index(
        "ix_producto_proveedores_cuenta_admin_id",
        "producto_proveedores",
        ["cuenta_admin_id"],
    )
    op.create_index(
        "ix_producto_proveedores_proveedor_id",
        "producto_proveedores",
        ["proveedor_id"],
    )
    op.create_index(
        "uq_producto_proveedores_principal_activo",
        "producto_proveedores",
        ["producto_id"],
        unique=True,
        postgresql_where=sa.text("es_principal = true AND esta_activo = true"),
    )

    # Una referencia entre tenants nunca fue válida. Se limpia antes del
    # backfill para que datos legacy inconsistentes no bloqueen el despliegue.
    op.execute(
        sa.text(
            """
            UPDATE productos AS p
            SET proveedor_id = NULL
            WHERE p.proveedor_id IS NOT NULL
              AND NOT EXISTS (
                  SELECT 1
                  FROM proveedores AS pr
                  WHERE pr.id = p.proveedor_id
                    AND pr.cuenta_admin_id = p.cuenta_admin_id
              )
            """
        )
    )

    # Todo proveedor histórico válido se conserva como principal en la nueva relación.
    op.execute(
        sa.text(
            """
            INSERT INTO producto_proveedores
                (cuenta_admin_id, producto_id, proveedor_id, es_principal, esta_activo)
            SELECT p.cuenta_admin_id, p.id, p.proveedor_id, true, true
            FROM productos AS p
            JOIN proveedores AS pr
              ON pr.id = p.proveedor_id
             AND pr.cuenta_admin_id = p.cuenta_admin_id
            ON CONFLICT (producto_id, proveedor_id) DO NOTHING
            """
        )
    )


def downgrade() -> None:
    op.drop_index("uq_producto_proveedores_principal_activo", table_name="producto_proveedores")
    op.drop_index("ix_producto_proveedores_proveedor_id", table_name="producto_proveedores")
    op.drop_index("ix_producto_proveedores_cuenta_admin_id", table_name="producto_proveedores")
    op.drop_table("producto_proveedores")
    op.drop_constraint("uq_proveedores_id_cuenta_admin", "proveedores", type_="unique")
    op.drop_constraint("uq_productos_id_cuenta_admin", "productos", type_="unique")
