"""post-sale reversals, returns, corrections

Revision ID: s1a2b3c4d5e6
Revises: r1a2b3c4d5e6
Create Date: 2026-08-16 01:00:00.000000
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "s1a2b3c4d5e6"
down_revision = "r1a2b3c4d5e6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Venta corregida apunta a la venta original (vinculo de correccion).
    op.add_column("ventas", sa.Column("venta_original_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key("fk_ventas_venta_original_id", "ventas", "ventas", ["venta_original_id"], ["id"])

    op.create_table(
        "venta_reversiones",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("venta_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tipo", sa.String(20), nullable=False),
        sa.Column("estado", sa.String(20), nullable=False, server_default="completada"),
        sa.Column("motivo", sa.String(500), nullable=False),
        sa.Column("observacion", sa.Text(), nullable=True),
        sa.Column("numero_operacion", sa.String(20), nullable=True),
        sa.Column("usuario_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("solicitud_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("venta_corregida_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("creado_en", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("completado_en", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["venta_id"], ["ventas.id"]),
        sa.ForeignKeyConstraint(["usuario_id"], ["usuarios.id"]),
        sa.ForeignKeyConstraint(["solicitud_id"], ["solicitudes.id"]),
        sa.ForeignKeyConstraint(["venta_corregida_id"], ["ventas.id"]),
    )
    op.create_index("ix_venta_reversiones_venta_id", "venta_reversiones", ["venta_id"], unique=True)
    op.create_index("ix_venta_reversiones_creado_en", "venta_reversiones", ["creado_en"])
    op.create_index("ix_venta_reversiones_usuario_id", "venta_reversiones", ["usuario_id"])

    op.create_table(
        "venta_reversion_lotes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("reversion_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("detalle_venta_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("lote_item_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("cantidad", sa.Numeric(18, 6), nullable=False),
        sa.Column("costo_unitario", sa.Numeric(12, 2), nullable=False),
        sa.Column("creado_en", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["reversion_id"], ["venta_reversiones.id"]),
        sa.ForeignKeyConstraint(["detalle_venta_id"], ["detalle_ventas.id"]),
        sa.ForeignKeyConstraint(["lote_item_id"], ["lote_items.id"]),
    )
    op.create_index("ix_venta_reversion_lotes_reversion_id", "venta_reversion_lotes", ["reversion_id"])
    op.create_index("ix_venta_reversion_lotes_lote_item_id", "venta_reversion_lotes", ["lote_item_id"])
    op.create_index("ix_venta_reversion_lotes_detalle_id", "venta_reversion_lotes", ["detalle_venta_id"])

    op.create_table(
        "devolucion_lotes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("devolucion_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("detalle_devolucion_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("detalle_venta_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("lote_item_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("cantidad", sa.Numeric(18, 6), nullable=False),
        sa.Column("costo_unitario", sa.Numeric(12, 2), nullable=False),
        sa.Column("creado_en", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["devolucion_id"], ["devoluciones.id"]),
        sa.ForeignKeyConstraint(["detalle_devolucion_id"], ["detalle_devoluciones.id"]),
        sa.ForeignKeyConstraint(["detalle_venta_id"], ["detalle_ventas.id"]),
        sa.ForeignKeyConstraint(["lote_item_id"], ["lote_items.id"]),
    )
    op.create_index("ix_devolucion_lotes_devolucion_id", "devolucion_lotes", ["devolucion_id"])
    op.create_index("ix_devolucion_lotes_lote_item_id", "devolucion_lotes", ["lote_item_id"])
    op.create_index("ix_devolucion_lotes_detalle_venta_id", "devolucion_lotes", ["detalle_venta_id"])

    # Condicion fisica del producto devuelto (bueno / danado).
    op.add_column("detalle_devoluciones", sa.Column("condicion", sa.String(20), nullable=False, server_default="bueno"))


def downgrade() -> None:
    op.drop_column("detalle_devoluciones", "condicion")

    op.drop_index("ix_devolucion_lotes_detalle_venta_id", table_name="devolucion_lotes")
    op.drop_index("ix_devolucion_lotes_lote_item_id", table_name="devolucion_lotes")
    op.drop_index("ix_devolucion_lotes_devolucion_id", table_name="devolucion_lotes")
    op.drop_table("devolucion_lotes")

    op.drop_index("ix_venta_reversion_lotes_detalle_id", table_name="venta_reversion_lotes")
    op.drop_index("ix_venta_reversion_lotes_lote_item_id", table_name="venta_reversion_lotes")
    op.drop_index("ix_venta_reversion_lotes_reversion_id", table_name="venta_reversion_lotes")
    op.drop_table("venta_reversion_lotes")

    op.drop_index("ix_venta_reversiones_usuario_id", table_name="venta_reversiones")
    op.drop_index("ix_venta_reversiones_creado_en", table_name="venta_reversiones")
    op.drop_index("ix_venta_reversiones_venta_id", table_name="venta_reversiones")
    op.drop_table("venta_reversiones")

    op.drop_constraint("fk_ventas_venta_original_id", "ventas", type_="foreignkey")
    op.drop_column("ventas", "venta_original_id")