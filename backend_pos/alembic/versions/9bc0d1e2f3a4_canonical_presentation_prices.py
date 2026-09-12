"""Precio canónico por sucursal y presentación.

Revision ID: 9bc0d1e2f3a4
Revises: 8ab9c0d1e2f3
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "9bc0d1e2f3a4"
down_revision = "8ab9c0d1e2f3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Los registros canónicos existentes siempre ganan. Solo se completan
    # combinaciones faltantes para la presentación base.
    op.execute(
        """
        INSERT INTO sucursal_presentacion_precios (
            sucursal_id, presentacion_id, cuenta_admin_id,
            precio_venta, precio_minimo, esta_activo
        )
        SELECT s.id, pp.id, p.cuenta_admin_id,
               COALESCE(p.precio_venta, 0), p.precio_venta_minimo,
               COALESCE(p.precio_venta, 0) > 0
        FROM productos p
        JOIN producto_presentaciones pp
          ON pp.producto_id = p.id AND pp.es_base = true AND pp.esta_activo = true
        JOIN sucursales s
          ON s.cuenta_admin_id = p.cuenta_admin_id AND s.esta_activo = true
        ON CONFLICT (sucursal_id, presentacion_id) DO NOTHING;

        INSERT INTO sucursal_productos (
            sucursal_id, producto_id, cuenta_admin_id, esta_habilitado_venta
        )
        SELECT s.id, p.id, p.cuenta_admin_id, false
        FROM productos p
        JOIN sucursales s ON s.cuenta_admin_id = p.cuenta_admin_id AND s.esta_activo = true
        ON CONFLICT (sucursal_id, producto_id) DO NOTHING;

        UPDATE sucursal_presentacion_precios
        SET precio_minimo = precio_venta
        WHERE precio_minimo IS NOT NULL AND precio_minimo > precio_venta;

        UPDATE sucursal_presentacion_precios
        SET esta_activo = false
        WHERE precio_venta <= 0 AND esta_activo = true;
        """
    )

    op.create_check_constraint(
        "ck_sucursal_presentacion_precio_min_lte_venta",
        "sucursal_presentacion_precios",
        "precio_minimo IS NULL OR precio_minimo <= precio_venta",
    )
    op.create_check_constraint(
        "ck_sucursal_presentacion_precio_activo_positivo",
        "sucursal_presentacion_precios",
        "esta_activo = false OR precio_venta > 0",
    )

    op.create_table(
        "historial_precios_presentacion",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("cuenta_admin_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("cuentas_admin.id"), nullable=False),
        sa.Column("sucursal_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("sucursales.id", ondelete="CASCADE"), nullable=False),
        sa.Column("presentacion_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("producto_presentaciones.id", ondelete="CASCADE"), nullable=False),
        sa.Column("precio_venta_anterior", sa.Numeric(12, 2), nullable=True),
        sa.Column("precio_venta_nuevo", sa.Numeric(12, 2), nullable=False),
        sa.Column("precio_minimo_anterior", sa.Numeric(12, 2), nullable=True),
        sa.Column("precio_minimo_nuevo", sa.Numeric(12, 2), nullable=True),
        sa.Column("activo_anterior", sa.Boolean(), nullable=True),
        sa.Column("activo_nuevo", sa.Boolean(), nullable=False),
        sa.Column("origen", sa.String(30), nullable=False, server_default="manual"),
        sa.Column("usuario_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("usuarios.id"), nullable=True),
        sa.Column("creado_en", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_historial_precios_presentacion_cuenta", "historial_precios_presentacion", ["cuenta_admin_id"])
    op.create_index("ix_historial_precios_presentacion_presentacion", "historial_precios_presentacion", ["presentacion_id"])
    op.create_index("ix_historial_precios_presentacion_sucursal", "historial_precios_presentacion", ["sucursal_id"])


def downgrade() -> None:
    op.drop_table("historial_precios_presentacion")
    op.drop_constraint("ck_sucursal_presentacion_precio_activo_positivo", "sucursal_presentacion_precios", type_="check")
    op.drop_constraint("ck_sucursal_presentacion_precio_min_lte_venta", "sucursal_presentacion_precios", type_="check")
