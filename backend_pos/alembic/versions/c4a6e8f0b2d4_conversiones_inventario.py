"""Trazabilidad de conversiones de inventario y sus capas FIFO.

Revision ID: c4a6e8f0b2d4
Revises: b2c3d4e5f6a7
Create Date: 2026-11-09
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "c4a6e8f0b2d4"
down_revision = "b2c3d4e5f6a7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "conversiones_inventario",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("cuenta_admin_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("almacen_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("producto_origen_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("producto_resultado_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("cantidad_origen", sa.Numeric(18, 6), nullable=False),
        sa.Column("cantidad_resultado", sa.Numeric(18, 6), nullable=False),
        sa.Column("costo_total", sa.Numeric(18, 2), nullable=False),
        sa.Column("precio_venta_aplicado", sa.Numeric(12, 2), nullable=True),
        sa.Column("precio_minimo_aplicado", sa.Numeric(12, 2), nullable=True),
        sa.Column("precios_actualizados", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("usuario_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("numero_operacion", sa.String(20), nullable=False),
        sa.Column("nota", sa.Text(), nullable=True),
        sa.Column("anulado", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("anulado_en", sa.DateTime(timezone=True), nullable=True),
        sa.Column("anulado_por", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("anulado_motivo", sa.Text(), nullable=True),
        sa.Column("creado_en", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["cuenta_admin_id"], ["cuentas_admin.id"]),
        sa.ForeignKeyConstraint(["almacen_id"], ["almacenes.id"]),
        sa.ForeignKeyConstraint(["producto_origen_id"], ["productos.id"]),
        sa.ForeignKeyConstraint(["producto_resultado_id"], ["productos.id"]),
        sa.ForeignKeyConstraint(["usuario_id"], ["usuarios.id"]),
        sa.ForeignKeyConstraint(["anulado_por"], ["usuarios.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("numero_operacion", name="uq_conversiones_inventario_numero_operacion"),
    )
    op.create_index("ix_conversiones_inventario_almacen_creado", "conversiones_inventario", ["almacen_id", "creado_en"])

    op.create_table(
        "conversiones_inventario_capas",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("conversion_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("lote_item_origen_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("lote_item_resultado_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("cantidad_origen", sa.Numeric(18, 6), nullable=False),
        sa.Column("cantidad_resultado", sa.Numeric(18, 6), nullable=False),
        sa.Column("costo_unitario_origen", sa.Numeric(12, 2), nullable=False),
        sa.Column("costo_unitario_resultado", sa.Numeric(12, 2), nullable=False),
        sa.ForeignKeyConstraint(["conversion_id"], ["conversiones_inventario.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["lote_item_origen_id"], ["lote_items.id"]),
        sa.ForeignKeyConstraint(["lote_item_resultado_id"], ["lote_items.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_conversiones_inventario_capas_conversion", "conversiones_inventario_capas", ["conversion_id"])


def downgrade() -> None:
    op.drop_index("ix_conversiones_inventario_capas_conversion", table_name="conversiones_inventario_capas")
    op.drop_table("conversiones_inventario_capas")
    op.drop_index("ix_conversiones_inventario_almacen_creado", table_name="conversiones_inventario")
    op.drop_table("conversiones_inventario")
