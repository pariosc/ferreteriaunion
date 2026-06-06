"""create venta numero seq if missing

Revision ID: f0d4f0b3c9a1
Revises: c6f4c8f7f102
Create Date: 2026-05-23 19:20:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = 'f0d4f0b3c9a1'
down_revision = 'c6f4c8f7f102'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(sa.text("CREATE SEQUENCE IF NOT EXISTS venta_numero_seq START 1"))
    op.execute(sa.text("SELECT setval('venta_numero_seq', COALESCE((SELECT MAX(numero_nota) FROM ventas), 0) + 1, false)"))


def downgrade() -> None:
    op.execute(sa.text("DROP SEQUENCE IF EXISTS venta_numero_seq"))
