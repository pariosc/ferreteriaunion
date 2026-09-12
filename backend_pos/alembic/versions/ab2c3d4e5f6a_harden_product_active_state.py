"""Endurecer estado operativo de productos

Revision ID: ab2c3d4e5f6a
Revises: aa1b2c3d4e5f
Create Date: 2026-09-03 00:00:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "ab2c3d4e5f6a"
down_revision: Union[str, Sequence[str], None] = "aa1b2c3d4e5f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("UPDATE productos SET esta_activo = true WHERE esta_activo IS NULL")
    op.alter_column(
        "productos",
        "esta_activo",
        existing_type=sa.Boolean(),
        nullable=False,
        server_default=sa.text("true"),
    )
    op.create_index(
        "ix_productos_cuenta_activo",
        "productos",
        ["cuenta_admin_id", "esta_activo"],
    )


def downgrade() -> None:
    op.drop_index("ix_productos_cuenta_activo", table_name="productos")
    op.alter_column(
        "productos",
        "esta_activo",
        existing_type=sa.Boolean(),
        nullable=True,
        server_default=None,
    )
