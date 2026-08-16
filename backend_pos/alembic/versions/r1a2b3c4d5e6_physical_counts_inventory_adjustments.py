"""physical counts inventory adjustments

Revision ID: r1a2b3c4d5e6
Revises: q1a2b3c4d5e6
Create Date: 2026-08-15 23:55:00.000000
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "r1a2b3c4d5e6"
down_revision = "q1a2b3c4d5e6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("conteos_fisicos", sa.Column("cuenta_admin_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("conteos_fisicos", sa.Column("motivo", sa.String(50), nullable=True))
    op.add_column("conteos_fisicos", sa.Column("observacion", sa.Text(), nullable=True))
    op.add_column("conteos_fisicos", sa.Column("confirmado_en", sa.DateTime(timezone=True), nullable=True))
    op.create_foreign_key("fk_conteos_fisicos_cuenta_admin_id", "conteos_fisicos", "cuentas_admin", ["cuenta_admin_id"], ["id"])

    op.add_column("conteos_fisicos_detalle", sa.Column("presentacion_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("conteos_fisicos_detalle", sa.Column("presentacion_nombre_snapshot", sa.String(length=100), nullable=True))
    op.add_column("conteos_fisicos_detalle", sa.Column("factor_unidad_base_snapshot", sa.Numeric(18, 6), nullable=True))
    op.add_column("conteos_fisicos_detalle", sa.Column("cantidad_presentacion", sa.Numeric(18, 6), nullable=True))
    op.add_column("conteos_fisicos_detalle", sa.Column("costo_unitario", sa.Numeric(12, 2), nullable=True))
    op.add_column("conteos_fisicos_detalle", sa.Column("motivo", sa.String(50), nullable=True))
    op.create_foreign_key("fk_conteos_fisicos_detalle_presentacion_id", "conteos_fisicos_detalle", "producto_presentaciones", ["presentacion_id"], ["id"])

    op.create_table(
        "ajustes_inventario",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("cuenta_admin_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("almacen_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("usuario_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("sucursal_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("conteo_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("tipo_origen", sa.String(20), nullable=False),
        sa.Column("numero_operacion", sa.String(20), nullable=True),
        sa.Column("motivo", sa.String(50), nullable=False),
        sa.Column("observacion", sa.Text(), nullable=True),
        sa.Column("estado", sa.String(20), nullable=False, server_default="confirmado"),
        sa.Column("creado_en", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("confirmado_en", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["almacen_id"], ["almacenes.id"]),
        sa.ForeignKeyConstraint(["conteo_id"], ["conteos_fisicos.id"]),
        sa.ForeignKeyConstraint(["cuenta_admin_id"], ["cuentas_admin.id"]),
        sa.ForeignKeyConstraint(["sucursal_id"], ["sucursales.id"]),
        sa.ForeignKeyConstraint(["usuario_id"], ["usuarios.id"]),
    )
    op.create_index("ix_ajustes_inventario_almacen_creado", "ajustes_inventario", ["almacen_id", "creado_en"])
    op.create_index("ix_ajustes_inventario_cuenta_almacen", "ajustes_inventario", ["cuenta_admin_id", "almacen_id"])
    op.create_index("ix_ajustes_inventario_estado", "ajustes_inventario", ["estado"])
    op.create_index("ix_ajustes_inventario_conteo_id", "ajustes_inventario", ["conteo_id"])

    op.create_table(
        "ajuste_inventario_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("ajuste_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("producto_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("presentacion_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("presentacion_nombre_snapshot", sa.String(length=100), nullable=True),
        sa.Column("cantidad_presentacion", sa.Numeric(18, 6), nullable=True),
        sa.Column("factor_unidad_base_snapshot", sa.Numeric(18, 6), nullable=True),
        sa.Column("cantidad_base", sa.Numeric(18, 6), nullable=False),
        sa.Column("costo_unitario", sa.Numeric(12, 2), nullable=True),
        sa.Column("stock_sistema_snapshot", sa.Numeric(12, 3), nullable=True),
        sa.Column("stock_antes", sa.Numeric(12, 3), nullable=True),
        sa.Column("stock_despues", sa.Numeric(12, 3), nullable=True),
        sa.Column("creado_en", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["ajuste_id"], ["ajustes_inventario.id"]),
        sa.ForeignKeyConstraint(["presentacion_id"], ["producto_presentaciones.id"]),
        sa.ForeignKeyConstraint(["producto_id"], ["productos.id"]),
    )
    op.create_index("ix_ajuste_inventario_items_ajuste_id", "ajuste_inventario_items", ["ajuste_id"])
    op.create_index("ix_ajuste_inventario_items_producto_id", "ajuste_inventario_items", ["producto_id"])

    op.create_table(
        "ajuste_inventario_lotes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("ajuste_detalle_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("lote_item_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("cantidad_base", sa.Numeric(18, 6), nullable=False),
        sa.Column("costo_unitario", sa.Numeric(12, 2), nullable=True),
        sa.Column("creado_en", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["ajuste_detalle_id"], ["ajuste_inventario_items.id"]),
        sa.ForeignKeyConstraint(["lote_item_id"], ["lote_items.id"]),
    )
    op.create_index("ix_ajuste_inventario_lotes_detalle_id", "ajuste_inventario_lotes", ["ajuste_detalle_id"])
    op.create_index("ix_ajuste_inventario_lotes_lote_item_id", "ajuste_inventario_lotes", ["lote_item_id"])


def downgrade() -> None:
    op.drop_index("ix_ajuste_inventario_lotes_lote_item_id", table_name="ajuste_inventario_lotes")
    op.drop_index("ix_ajuste_inventario_lotes_detalle_id", table_name="ajuste_inventario_lotes")
    op.drop_table("ajuste_inventario_lotes")

    op.drop_index("ix_ajuste_inventario_items_producto_id", table_name="ajuste_inventario_items")
    op.drop_index("ix_ajuste_inventario_items_ajuste_id", table_name="ajuste_inventario_items")
    op.drop_table("ajuste_inventario_items")

    op.drop_index("ix_ajustes_inventario_conteo_id", table_name="ajustes_inventario")
    op.drop_index("ix_ajustes_inventario_estado", table_name="ajustes_inventario")
    op.drop_index("ix_ajustes_inventario_cuenta_almacen", table_name="ajustes_inventario")
    op.drop_index("ix_ajustes_inventario_almacen_creado", table_name="ajustes_inventario")
    op.drop_table("ajustes_inventario")

    op.drop_constraint("fk_conteos_fisicos_detalle_presentacion_id", "conteos_fisicos_detalle", type_="foreignkey")
    op.drop_column("conteos_fisicos_detalle", "motivo")
    op.drop_column("conteos_fisicos_detalle", "costo_unitario")
    op.drop_column("conteos_fisicos_detalle", "cantidad_presentacion")
    op.drop_column("conteos_fisicos_detalle", "factor_unidad_base_snapshot")
    op.drop_column("conteos_fisicos_detalle", "presentacion_nombre_snapshot")
    op.drop_column("conteos_fisicos_detalle", "presentacion_id")

    op.drop_constraint("fk_conteos_fisicos_cuenta_admin_id", "conteos_fisicos", type_="foreignkey")
    op.drop_column("conteos_fisicos", "confirmado_en")
    op.drop_column("conteos_fisicos", "observacion")
    op.drop_column("conteos_fisicos", "motivo")
    op.drop_column("conteos_fisicos", "cuenta_admin_id")