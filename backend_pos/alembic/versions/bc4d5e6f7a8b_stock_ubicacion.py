"""Ubicacion fisica del producto por almacen (stock.ubicacion)

Revision ID: bc4d5e6f7a8b
Revises: ab2c3d4e5f6a
Create Date: 2026-09-03 00:00:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "bc4d5e6f7a8b"
down_revision: Union[str, Sequence[str], None] = "ab2c3d4e5f6a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("stock", sa.Column("ubicacion", sa.String(length=50), nullable=True))


def downgrade() -> None:
    op.drop_column("stock", "ubicacion")
