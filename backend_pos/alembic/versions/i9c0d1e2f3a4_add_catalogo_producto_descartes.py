"""Add per-account dismissal list for the shared catalog "traer" flow.

Revision ID: i9c0d1e2f3a4
Revises: h8b9c0d1e2f3
Create Date: 2026-09-17
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "i9c0d1e2f3a4"
down_revision: Union[str, Sequence[str], None] = "h8b9c0d1e2f3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "catalogo_producto_descartes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("cuenta_admin_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("catalogo_producto_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("creado_en", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["cuenta_admin_id"], ["cuentas_admin.id"], name="fk_catalogo_producto_descartes_cuenta_admin", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["catalogo_producto_id"], ["catalogo_productos.id"], name="fk_catalogo_producto_descartes_catalogo_producto", ondelete="CASCADE"),
        sa.UniqueConstraint("cuenta_admin_id", "catalogo_producto_id", name="uq_catalogo_producto_descartes_cuenta_producto"),
    )
    op.create_index("ix_catalogo_producto_descartes_cuenta_admin_id", "catalogo_producto_descartes", ["cuenta_admin_id"])


def downgrade() -> None:
    op.drop_index("ix_catalogo_producto_descartes_cuenta_admin_id", table_name="catalogo_producto_descartes")
    op.drop_table("catalogo_producto_descartes")
