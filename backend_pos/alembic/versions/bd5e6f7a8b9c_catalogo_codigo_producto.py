"""Código legible para el catálogo maestro de productos.

Revision ID: bd5e6f7a8b9c
Revises: bc4d5e6f7a8b
Create Date: 2026-09-04 00:00:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "bd5e6f7a8b9c"
down_revision: Union[str, Sequence[str], None] = "bc4d5e6f7a8b"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Los catálogos creados automáticamente desde cuentas existentes quedan sin
    # código común hasta que Superadmin los normalice. Los códigos internos de
    # cada cuenta no son globalmente únicos y no deben copiarse implícitamente.
    op.add_column("catalogo_productos", sa.Column("codigo", sa.String(length=50), nullable=True))
    op.create_check_constraint(
        "ck_catalogo_productos_codigo_normalizado",
        "catalogo_productos",
        "codigo IS NULL OR codigo = upper(btrim(codigo))",
    )
    op.create_index(
        "uq_catalogo_productos_codigo",
        "catalogo_productos",
        ["codigo"],
        unique=True,
        postgresql_where=sa.text("codigo IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_catalogo_productos_codigo", table_name="catalogo_productos")
    op.drop_constraint(
        "ck_catalogo_productos_codigo_normalizado",
        "catalogo_productos",
        type_="check",
    )
    op.drop_column("catalogo_productos", "codigo")
