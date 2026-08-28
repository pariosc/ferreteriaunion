"""venta intercambio (devolucion + venta de reemplazo)

Revision ID: u1a2b3c4d5e6
Revises: t1a2b3c4d5e6
Create Date: 2026-08-24 00:00:00.000000
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "u1a2b3c4d5e6"
down_revision = "t1a2b3c4d5e6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "ventas",
        sa.Column("credito_intercambio_aplicado", sa.Numeric(12, 2), nullable=True, server_default="0"),
    )
    op.add_column(
        "devoluciones",
        sa.Column("venta_intercambio_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_devoluciones_venta_intercambio_id",
        "devoluciones",
        "ventas",
        ["venta_intercambio_id"],
        ["id"],
    )


def downgrade() -> None:
    op.drop_constraint("fk_devoluciones_venta_intercambio_id", "devoluciones", type_="foreignkey")
    op.drop_column("devoluciones", "venta_intercambio_id")
    op.drop_column("ventas", "credito_intercambio_aplicado")
