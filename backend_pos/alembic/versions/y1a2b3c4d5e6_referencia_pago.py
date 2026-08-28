"""referencia opcional en pagos_venta

Revision ID: y1a2b3c4d5e6
Revises: x1a2b3c4d5e6
Create Date: 2026-08-27 00:00:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "y1a2b3c4d5e6"
down_revision = "x1a2b3c4d5e6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("pagos_venta", sa.Column("referencia", sa.String(length=100), nullable=True))


def downgrade() -> None:
    op.drop_column("pagos_venta", "referencia")
