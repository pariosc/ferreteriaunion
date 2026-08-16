"""goods receipt approval workflow

Revision ID: p1a2b3c4d5e6
Revises: o1a2b3c4d5e6
Create Date: 2026-08-15 00:00:00.000000
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "p1a2b3c4d5e6"
down_revision = "o1a2b3c4d5e6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("operacion_borradores", sa.Column("cuenta_admin_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("operacion_borradores", sa.Column("sucursal_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("operacion_borradores", sa.Column("confirmado_en", sa.DateTime(timezone=True), nullable=True))
    op.add_column("operacion_borradores", sa.Column("almacen_destino_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("operacion_borradores", sa.Column("operacion_generada_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key("fk_operacion_borradores_cuenta_admin_id", "operacion_borradores", "cuentas_admin", ["cuenta_admin_id"], ["id"])
    op.create_foreign_key("fk_operacion_borradores_sucursal_id", "operacion_borradores", "sucursales", ["sucursal_id"], ["id"])
    op.create_foreign_key("fk_operacion_borradores_almacen_destino_id", "operacion_borradores", "almacenes", ["almacen_destino_id"], ["id"])

    op.add_column("compras", sa.Column("cuenta_admin_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("compras", sa.Column("sucursal_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("compras", sa.Column("origen_borrador_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key("fk_compras_cuenta_admin_id", "compras", "cuentas_admin", ["cuenta_admin_id"], ["id"])
    op.create_foreign_key("fk_compras_sucursal_id", "compras", "sucursales", ["sucursal_id"], ["id"])
    op.create_foreign_key("fk_compras_origen_borrador_id", "compras", "operacion_borradores", ["origen_borrador_id"], ["id"])
    op.create_unique_constraint("uq_compras_origen_borrador_id", "compras", ["origen_borrador_id"])

    op.create_foreign_key("fk_operacion_borradores_operacion_generada_id", "operacion_borradores", "compras", ["operacion_generada_id"], ["id"])

    op.add_column("detalle_compras", sa.Column("presentacion_nombre_snapshot", sa.String(length=100), nullable=True))
    op.add_column("detalle_compras", sa.Column("costo_presentacion_original", sa.Numeric(12, 2), nullable=True))
    op.add_column("lote_items", sa.Column("presentacion_compra_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("lote_items", sa.Column("presentacion_nombre_snapshot", sa.String(length=100), nullable=True))
    op.add_column("lote_items", sa.Column("cantidad_presentacion_original", sa.Numeric(18, 6), nullable=True))
    op.add_column("lote_items", sa.Column("factor_unidad_base_snapshot", sa.Numeric(18, 6), nullable=True))
    op.add_column("lote_items", sa.Column("costo_presentacion_original", sa.Numeric(12, 2), nullable=True))
    op.create_foreign_key("fk_lote_items_presentacion_compra_id", "lote_items", "producto_presentaciones", ["presentacion_compra_id"], ["id"])


def downgrade() -> None:
    op.drop_constraint("fk_lote_items_presentacion_compra_id", "lote_items", type_="foreignkey")
    op.drop_column("lote_items", "costo_presentacion_original")
    op.drop_column("lote_items", "factor_unidad_base_snapshot")
    op.drop_column("lote_items", "cantidad_presentacion_original")
    op.drop_column("lote_items", "presentacion_nombre_snapshot")
    op.drop_column("lote_items", "presentacion_compra_id")
    op.drop_column("detalle_compras", "costo_presentacion_original")
    op.drop_column("detalle_compras", "presentacion_nombre_snapshot")

    op.drop_constraint("fk_operacion_borradores_operacion_generada_id", "operacion_borradores", type_="foreignkey")
    op.drop_constraint("uq_compras_origen_borrador_id", "compras", type_="unique")
    op.drop_constraint("fk_compras_origen_borrador_id", "compras", type_="foreignkey")
    op.drop_constraint("fk_compras_sucursal_id", "compras", type_="foreignkey")
    op.drop_constraint("fk_compras_cuenta_admin_id", "compras", type_="foreignkey")
    op.drop_column("compras", "origen_borrador_id")
    op.drop_column("compras", "sucursal_id")
    op.drop_column("compras", "cuenta_admin_id")

    op.drop_constraint("fk_operacion_borradores_almacen_destino_id", "operacion_borradores", type_="foreignkey")
    op.drop_constraint("fk_operacion_borradores_sucursal_id", "operacion_borradores", type_="foreignkey")
    op.drop_constraint("fk_operacion_borradores_cuenta_admin_id", "operacion_borradores", type_="foreignkey")
    op.drop_column("operacion_borradores", "operacion_generada_id")
    op.drop_column("operacion_borradores", "almacen_destino_id")
    op.drop_column("operacion_borradores", "confirmado_en")
    op.drop_column("operacion_borradores", "sucursal_id")
    op.drop_column("operacion_borradores", "cuenta_admin_id")
