"""arqueo de efectivo por denominacion en cierre de caja

Revision ID: z1a2b3c4d5e6
Revises: y1a2b3c4d5e6
Create Date: 2026-08-27 03:00:00.000000
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "z1a2b3c4d5e6"
down_revision = "y1a2b3c4d5e6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "arqueos_caja",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("sesion_caja_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("cuenta_admin_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("sucursal_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("usuario_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("desglose", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("total_billetes", sa.Numeric(12, 2), nullable=False),
        sa.Column("total_monedas", sa.Numeric(12, 2), nullable=False),
        sa.Column("total_contado", sa.Numeric(12, 2), nullable=False),
        sa.Column("efectivo_esperado_snapshot", sa.Numeric(12, 2), nullable=False),
        sa.Column("diferencia", sa.Numeric(12, 2), nullable=False),
        sa.Column("creado_en", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["cuenta_admin_id"], ["cuentas_admin.id"]),
        sa.ForeignKeyConstraint(["sesion_caja_id"], ["sesiones_caja.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["sucursal_id"], ["sucursales.id"]),
        sa.ForeignKeyConstraint(["usuario_id"], ["usuarios.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("sesion_caja_id", name="uq_arqueos_caja_sesion_caja_id"),
    )
    op.create_index("ix_arqueos_caja_cuenta_admin_id", "arqueos_caja", ["cuenta_admin_id"])
    op.create_index("ix_arqueos_caja_sucursal_id", "arqueos_caja", ["sucursal_id"])


def downgrade() -> None:
    op.drop_index("ix_arqueos_caja_sucursal_id", table_name="arqueos_caja")
    op.drop_index("ix_arqueos_caja_cuenta_admin_id", table_name="arqueos_caja")
    op.drop_table("arqueos_caja")
