"""pagos multiples por venta

Revision ID: x1a2b3c4d5e6
Revises: w1a2b3c4d5e6
Create Date: 2026-08-27 00:00:00.000000
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "x1a2b3c4d5e6"
down_revision = "w1a2b3c4d5e6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "pagos_venta",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("venta_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("ventas.id", ondelete="CASCADE"), nullable=False),
        sa.Column("metodo_pago", sa.String(length=20), nullable=False),
        sa.Column("monto", sa.Numeric(12, 2), nullable=False),
        sa.Column("monto_recibido", sa.Numeric(12, 2), nullable=True),
        sa.Column("creado_en", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_pagos_venta_venta_id", "pagos_venta", ["venta_id"])

    op.create_table(
        "devolucion_pagos",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("devolucion_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("devoluciones.id", ondelete="CASCADE"), nullable=False),
        sa.Column("metodo_pago", sa.String(length=20), nullable=False),
        sa.Column("monto", sa.Numeric(12, 2), nullable=False),
        sa.Column("creado_en", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_devolucion_pagos_devolucion_id", "devolucion_pagos", ["devolucion_id"])

    # Backfill: cada venta/devolucion existente tenia un solo metodo (columna
    # plana). Se crea su fila de pago equivalente para que los calculos nuevos
    # (caja, reversion, reportes) funcionen igual para datos historicos.
    op.execute(
        """
        INSERT INTO pagos_venta (venta_id, metodo_pago, monto, monto_recibido, creado_en)
        SELECT id, COALESCE(metodo_pago, 'efectivo'), total, total, creado_en
        FROM ventas
        """
    )
    op.execute(
        """
        INSERT INTO devolucion_pagos (devolucion_id, metodo_pago, monto, creado_en)
        SELECT id, COALESCE(tipo_reembolso, 'efectivo'), total, creado_en
        FROM devoluciones
        """
    )


def downgrade() -> None:
    op.drop_index("ix_devolucion_pagos_devolucion_id", table_name="devolucion_pagos")
    op.drop_table("devolucion_pagos")
    op.drop_index("ix_pagos_venta_venta_id", table_name="pagos_venta")
    op.drop_table("pagos_venta")
