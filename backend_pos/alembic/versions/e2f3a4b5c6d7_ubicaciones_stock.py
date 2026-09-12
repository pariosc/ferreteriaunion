"""Ubicaciones fisicas con cantidad por almacen (picking).

Revision ID: e2f3a4b5c6d7
Revises: bd5e6f7a8b9c
Create Date: 2026-09-04 00:00:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "e2f3a4b5c6d7"
down_revision: Union[str, Sequence[str], None] = "bd5e6f7a8b9c"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "ubicaciones",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("almacen_id", sa.Uuid(), nullable=False),
        sa.Column("nombre", sa.String(50), nullable=False),
        sa.Column("prioridad", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("esta_activo", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("creado_en", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("actualizado_en", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["almacen_id"], ["almacenes.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("almacen_id", "nombre", name="uq_ubicaciones_almacen_nombre"),
    )
    op.create_index("ix_ubicaciones_almacen_id", "ubicaciones", ["almacen_id"])

    op.create_table(
        "stock_ubicacion",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("producto_id", sa.Uuid(), nullable=False),
        sa.Column("ubicacion_id", sa.Uuid(), nullable=False),
        sa.Column("cantidad", sa.Numeric(18, 6), nullable=False, server_default="0"),
        sa.Column("actualizado_en", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["producto_id"], ["productos.id"]),
        sa.ForeignKeyConstraint(["ubicacion_id"], ["ubicaciones.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("producto_id", "ubicacion_id", name="uq_stock_ubicacion_producto_ubicacion"),
    )
    op.create_index("ix_stock_ubicacion_producto_id", "stock_ubicacion", ["producto_id"])
    op.create_index("ix_stock_ubicacion_ubicacion_id", "stock_ubicacion", ["ubicacion_id"])

    op.add_column(
        "conteos_fisicos_detalle",
        sa.Column("desglose_ubicaciones", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("conteos_fisicos_detalle", "desglose_ubicaciones")
    op.drop_index("ix_stock_ubicacion_ubicacion_id", table_name="stock_ubicacion")
    op.drop_index("ix_stock_ubicacion_producto_id", table_name="stock_ubicacion")
    op.drop_table("stock_ubicacion")
    op.drop_index("ix_ubicaciones_almacen_id", table_name="ubicaciones")
    op.drop_table("ubicaciones")
