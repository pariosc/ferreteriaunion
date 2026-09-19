"""Add global reference supplier master list for the shared catalog.

Revision ID: h8b9c0d1e2f3
Revises: g7a8b9c0d1e2
Create Date: 2026-09-17
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "h8b9c0d1e2f3"
down_revision: Union[str, Sequence[str], None] = "g7a8b9c0d1e2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "proveedores_globales",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("codigo", sa.String(length=50), nullable=False),
        sa.Column("nombre", sa.String(length=160), nullable=False),
        sa.Column("esta_activo", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("creado_en", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("actualizado_en", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("codigo", name="uq_proveedores_globales_codigo"),
    )
    op.create_index(
        "uq_proveedores_globales_nombre",
        "proveedores_globales",
        [sa.text("lower(trim(nombre))")],
        unique=True,
    )
    op.add_column(
        "catalogo_productos",
        sa.Column("proveedor_global_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_catalogo_productos_proveedor_global",
        "catalogo_productos",
        "proveedores_globales",
        ["proveedor_global_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_catalogo_productos_proveedor_global_id", "catalogo_productos", ["proveedor_global_id"])


def downgrade() -> None:
    op.drop_index("ix_catalogo_productos_proveedor_global_id", table_name="catalogo_productos")
    op.drop_constraint("fk_catalogo_productos_proveedor_global", "catalogo_productos", type_="foreignkey")
    op.drop_column("catalogo_productos", "proveedor_global_id")
    op.drop_index("uq_proveedores_globales_nombre", table_name="proveedores_globales")
    op.drop_table("proveedores_globales")
