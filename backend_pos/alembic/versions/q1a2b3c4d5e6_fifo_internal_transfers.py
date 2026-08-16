"""fifo internal transfers

Revision ID: q1a2b3c4d5e6
Revises: p1a2b3c4d5e6
Create Date: 2026-08-15 00:00:00.000000
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "q1a2b3c4d5e6"
down_revision = "p1a2b3c4d5e6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("transferencias", sa.Column("cuenta_admin_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("transferencias", sa.Column("confirmado_en", sa.DateTime(timezone=True), nullable=True))
    op.create_foreign_key("fk_transferencias_cuenta_admin_id", "transferencias", "cuentas_admin", ["cuenta_admin_id"], ["id"])

    op.add_column("detalle_transferencias", sa.Column("cantidad_base", sa.Numeric(18, 6), nullable=True))
    op.add_column("detalle_transferencias", sa.Column("presentacion_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("detalle_transferencias", sa.Column("presentacion_nombre_snapshot", sa.String(length=100), nullable=True))
    op.add_column("detalle_transferencias", sa.Column("cantidad_presentacion", sa.Numeric(18, 6), nullable=True))
    op.add_column("detalle_transferencias", sa.Column("factor_unidad_base_snapshot", sa.Numeric(18, 6), nullable=True))
    op.create_foreign_key("fk_detalle_transferencias_presentacion_id", "detalle_transferencias", "producto_presentaciones", ["presentacion_id"], ["id"])

    op.create_table(
        "transferencia_detalle_lotes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("transferencia_detalle_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("lote_item_origen_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("lote_item_destino_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("cantidad_base", sa.Numeric(18, 6), nullable=False),
        sa.Column("costo_unitario", sa.Numeric(12, 2), nullable=False),
        sa.Column("creado_en", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["transferencia_detalle_id"], ["detalle_transferencias.id"]),
        sa.ForeignKeyConstraint(["lote_item_origen_id"], ["lote_items.id"]),
        sa.ForeignKeyConstraint(["lote_item_destino_id"], ["lote_items.id"]),
    )
    op.create_index("ix_transferencia_detalle_lotes_detalle_id", "transferencia_detalle_lotes", ["transferencia_detalle_id"])
    op.create_index("ix_transferencia_detalle_lotes_origen_id", "transferencia_detalle_lotes", ["lote_item_origen_id"])
    op.create_index("ix_transferencia_detalle_lotes_destino_id", "transferencia_detalle_lotes", ["lote_item_destino_id"])


def downgrade() -> None:
    op.drop_index("ix_transferencia_detalle_lotes_destino_id", table_name="transferencia_detalle_lotes")
    op.drop_index("ix_transferencia_detalle_lotes_origen_id", table_name="transferencia_detalle_lotes")
    op.drop_index("ix_transferencia_detalle_lotes_detalle_id", table_name="transferencia_detalle_lotes")
    op.drop_table("transferencia_detalle_lotes")

    op.drop_constraint("fk_detalle_transferencias_presentacion_id", "detalle_transferencias", type_="foreignkey")
    op.drop_column("detalle_transferencias", "factor_unidad_base_snapshot")
    op.drop_column("detalle_transferencias", "cantidad_presentacion")
    op.drop_column("detalle_transferencias", "presentacion_nombre_snapshot")
    op.drop_column("detalle_transferencias", "presentacion_id")
    op.drop_column("detalle_transferencias", "cantidad_base")

    op.drop_constraint("fk_transferencias_cuenta_admin_id", "transferencias", type_="foreignkey")
    op.drop_column("transferencias", "confirmado_en")
    op.drop_column("transferencias", "cuenta_admin_id")
