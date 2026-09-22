"""Add grupos_precio and grupo_precio_items for bulk price updates on a curated set of presentations.

Revision ID: k9c0d1e2f3a5
Revises: j9c0d1e2f3a4
Create Date: 2026-09-21
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "k9c0d1e2f3a5"
down_revision: Union[str, Sequence[str], None] = "j9c0d1e2f3a4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "grupos_precio",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), primary_key=True),
        sa.Column("cuenta_admin_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("cuentas_admin.id"), nullable=False),
        sa.Column("nombre", sa.String(120), nullable=False),
        sa.Column("creado_en", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("actualizado_en", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_grupos_precio_cuenta_admin_id", "grupos_precio", ["cuenta_admin_id"])

    op.create_table(
        "grupo_precio_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), primary_key=True),
        sa.Column("grupo_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("grupos_precio.id", ondelete="CASCADE"), nullable=False),
        sa.Column("presentacion_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("producto_presentaciones.id", ondelete="CASCADE"), nullable=False),
    )
    op.create_index("ix_grupo_precio_items_grupo_id", "grupo_precio_items", ["grupo_id"])
    op.create_index("uq_grupo_precio_item", "grupo_precio_items", ["grupo_id", "presentacion_id"], unique=True)


def downgrade() -> None:
    op.drop_table("grupo_precio_items")
    op.drop_table("grupos_precio")
