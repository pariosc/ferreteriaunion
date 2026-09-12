"""Agrega contexto relacionado y control comercial a las notas."""
from alembic import op
import sqlalchemy as sa

revision = "8ab9c0d1e2f3"
down_revision = "79a8b9c0d1e2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("notas", sa.Column("referencia_tipo", sa.String(20), nullable=True))
    op.add_column("notas", sa.Column("referencia_id", sa.Uuid(), nullable=True))
    op.add_column("notas", sa.Column("referencia_nombre", sa.String(200), nullable=True))
    op.add_column("notas", sa.Column("monto", sa.Numeric(12, 2), nullable=True))
    op.add_column("notas", sa.Column("monto_pagado", sa.Numeric(12, 2), server_default="0", nullable=False))
    op.add_column("notas", sa.Column("moneda", sa.String(3), server_default="BOB", nullable=False))
    op.add_column("notas", sa.Column("condicion_pago", sa.String(20), server_default="sin_pago", nullable=False))
    op.create_index("ix_notas_referencia", "notas", ["cuenta_admin_id", "referencia_tipo", "referencia_id"])


def downgrade() -> None:
    op.drop_index("ix_notas_referencia", table_name="notas")
    for column in ("condicion_pago", "moneda", "monto_pagado", "monto", "referencia_nombre", "referencia_id", "referencia_tipo"):
        op.drop_column("notas", column)
