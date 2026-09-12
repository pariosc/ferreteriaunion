"""Añade marca a los productos tenant.

Revision ID: ce6f7a8b9c0d
Revises: bd5e6f7a8b9c
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "ce6f7a8b9c0d"
down_revision: Union[str, Sequence[str], None] = "bd5e6f7a8b9c"
branch_labels = None
depends_on = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    columnas = {column["name"] for column in inspector.get_columns("productos")}
    if "marca" not in columnas:
        op.add_column("productos", sa.Column("marca", sa.String(length=120), nullable=True))
    op.create_index("ix_productos_marca", "productos", ["marca"], if_not_exists=True)
    op.execute(sa.text("""
        UPDATE productos p
        SET marca = c.marca
        FROM catalogo_productos c
        WHERE p.catalogo_producto_id = c.id
          AND c.marca IS NOT NULL
    """))


def downgrade() -> None:
    op.drop_index("ix_productos_marca", table_name="productos")
    op.drop_column("productos", "marca")
