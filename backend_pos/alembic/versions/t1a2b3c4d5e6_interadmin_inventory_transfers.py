"""interadmin inventory transfers

Revision ID: t1a2b3c4d5e6
Revises: s1a2b3c4d5e6
Create Date: 2026-08-16 12:00:00.000000
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "t1a2b3c4d5e6"
down_revision = "s1a2b3c4d5e6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(sa.text("CREATE SEQUENCE IF NOT EXISTS interadmin_transferencia_numero_seq START 1"))

    op.create_table(
        "transferencias_interadmin",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("numero", sa.String(length=20), nullable=True),
        sa.Column("cuenta_origen_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("cuenta_destino_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("almacen_origen_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("estado", sa.String(length=20), nullable=False, server_default="borrador"),
        sa.Column("creado_por", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("observacion", sa.Text, nullable=True),
        sa.Column("motivo_rechazo", sa.Text, nullable=True),
        sa.Column("enviado_en", sa.DateTime(timezone=True), nullable=True),
        sa.Column("aceptado_en", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rechazado_en", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelado_en", sa.DateTime(timezone=True), nullable=True),
        sa.Column("creado_en", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["cuenta_origen_id"], ["cuentas_admin.id"]),
        sa.ForeignKeyConstraint(["cuenta_destino_id"], ["cuentas_admin.id"]),
        sa.ForeignKeyConstraint(["almacen_origen_id"], ["almacenes.id"]),
        sa.ForeignKeyConstraint(["creado_por"], ["usuarios.id"]),
    )
    op.create_index("ix_transferencia_interadmin_cuenta_origen", "transferencias_interadmin", ["cuenta_origen_id"])
    op.create_index("ix_transferencia_interadmin_cuenta_destino", "transferencias_interadmin", ["cuenta_destino_id"])
    op.create_index("ix_transferencia_interadmin_estado", "transferencias_interadmin", ["estado"])
    op.create_index("ix_transferencia_interadmin_almacen_origen", "transferencias_interadmin", ["almacen_origen_id"])
    op.create_index("ix_transferencia_interadmin_creado_en", "transferencias_interadmin", ["creado_en"])
    op.create_index("ix_transferencia_interadmin_numero", "transferencias_interadmin", ["numero"], unique=True)

    op.create_table(
        "transferencia_interadmin_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("transferencia_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("producto_origen_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("producto_destino_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("presentacion_origen_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("cantidad_presentacion", sa.Numeric(18, 6), nullable=True),
        sa.Column("factor_unidad_base_snapshot", sa.Numeric(18, 6), nullable=True),
        sa.Column("cantidad_base", sa.Numeric(18, 6), nullable=False),
        sa.Column("costo_transferencia_presentacion", sa.Numeric(12, 2), nullable=True),
        sa.Column("costo_transferencia_base", sa.Numeric(12, 2), nullable=False),
        sa.Column("producto_origen_nombre_snapshot", sa.String(length=200), nullable=True),
        sa.Column("producto_origen_codigo_snapshot", sa.String(length=50), nullable=True),
        sa.Column("presentacion_origen_nombre_snapshot", sa.String(length=100), nullable=True),
        sa.Column("almacen_destino_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("creado_en", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["transferencia_id"], ["transferencias_interadmin.id"]),
        sa.ForeignKeyConstraint(["producto_origen_id"], ["productos.id"]),
        sa.ForeignKeyConstraint(["producto_destino_id"], ["productos.id"]),
        sa.ForeignKeyConstraint(["presentacion_origen_id"], ["producto_presentaciones.id"]),
        sa.ForeignKeyConstraint(["almacen_destino_id"], ["almacenes.id"]),
    )
    op.create_index("ix_transferencia_interadmin_items_transferencia", "transferencia_interadmin_items", ["transferencia_id"])
    op.create_index("ix_transferencia_interadmin_items_producto_origen", "transferencia_interadmin_items", ["producto_origen_id"])

    op.create_table(
        "transferencia_interadmin_lotes_origen",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("item_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("lote_item_origen_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("cantidad_reservada", sa.Numeric(18, 6), nullable=False),
        sa.Column("costo_origen_snapshot", sa.Numeric(12, 2), nullable=False),
        sa.Column("estado", sa.String(length=20), nullable=False, server_default="reservada"),
        sa.Column("creado_en", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["item_id"], ["transferencia_interadmin_items.id"]),
        sa.ForeignKeyConstraint(["lote_item_origen_id"], ["lote_items.id"]),
    )
    op.create_index("ix_transferencia_interadmin_lotes_item", "transferencia_interadmin_lotes_origen", ["item_id"])
    op.create_index("ix_transferencia_interadmin_lotes_lote_item", "transferencia_interadmin_lotes_origen", ["lote_item_origen_id"])
    op.create_index("ix_transferencia_interadmin_lotes_estado", "transferencia_interadmin_lotes_origen", ["estado"])

    op.create_table(
        "producto_equivalencias",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("cuenta_origen_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("producto_origen_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("cuenta_destino_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("producto_destino_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("creado_por", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("creado_en", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["cuenta_origen_id"], ["cuentas_admin.id"]),
        sa.ForeignKeyConstraint(["producto_origen_id"], ["productos.id"]),
        sa.ForeignKeyConstraint(["cuenta_destino_id"], ["cuentas_admin.id"]),
        sa.ForeignKeyConstraint(["producto_destino_id"], ["productos.id"]),
        sa.ForeignKeyConstraint(["creado_por"], ["usuarios.id"]),
        sa.UniqueConstraint("cuenta_origen_id", "producto_origen_id", "cuenta_destino_id", "producto_destino_id", name="uq_producto_equivalencias"),
    )
    op.create_index("ix_producto_equivalencias_origen", "producto_equivalencias", ["cuenta_origen_id", "producto_origen_id"])
    op.create_index("ix_producto_equivalencias_destino", "producto_equivalencias", ["cuenta_destino_id", "producto_destino_id"])


def downgrade() -> None:
    op.drop_index("ix_producto_equivalencias_destino", table_name="producto_equivalencias")
    op.drop_index("ix_producto_equivalencias_origen", table_name="producto_equivalencias")
    op.drop_table("producto_equivalencias")

    op.drop_index("ix_transferencia_interadmin_lotes_estado", table_name="transferencia_interadmin_lotes_origen")
    op.drop_index("ix_transferencia_interadmin_lotes_lote_item", table_name="transferencia_interadmin_lotes_origen")
    op.drop_index("ix_transferencia_interadmin_lotes_item", table_name="transferencia_interadmin_lotes_origen")
    op.drop_table("transferencia_interadmin_lotes_origen")

    op.drop_index("ix_transferencia_interadmin_items_producto_origen", table_name="transferencia_interadmin_items")
    op.drop_index("ix_transferencia_interadmin_items_transferencia", table_name="transferencia_interadmin_items")
    op.drop_table("transferencia_interadmin_items")

    op.drop_index("ix_transferencia_interadmin_numero", table_name="transferencias_interadmin")
    op.drop_index("ix_transferencia_interadmin_creado_en", table_name="transferencias_interadmin")
    op.drop_index("ix_transferencia_interadmin_almacen_origen", table_name="transferencias_interadmin")
    op.drop_index("ix_transferencia_interadmin_estado", table_name="transferencias_interadmin")
    op.drop_index("ix_transferencia_interadmin_cuenta_destino", table_name="transferencias_interadmin")
    op.drop_index("ix_transferencia_interadmin_cuenta_origen", table_name="transferencias_interadmin")
    op.drop_table("transferencias_interadmin")

    op.execute(sa.text("DROP SEQUENCE IF EXISTS interadmin_transferencia_numero_seq"))
