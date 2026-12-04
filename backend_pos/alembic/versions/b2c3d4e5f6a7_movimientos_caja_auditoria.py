"""Add immutable audit snapshots for cash movement corrections.

Revision ID: b2c3d4e5f6a7
Revises: a6b7c8d9e0f1
Create Date: 2026-10-08
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "b2c3d4e5f6a7"
down_revision: Union[str, Sequence[str], None] = "a6b7c8d9e0f1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "movimientos_caja_auditoria",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("movimiento_caja_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("usuario_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("motivo", sa.String(length=500), nullable=False),
        sa.Column("valores_anteriores", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("valores_nuevos", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("creado_en", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["movimiento_caja_id"], ["movimientos_caja.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["usuario_id"], ["usuarios.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_movimientos_caja_auditoria_movimiento_id",
        "movimientos_caja_auditoria", ["movimiento_caja_id"],
    )
    op.create_index(
        "ix_movimientos_caja_auditoria_creado_en",
        "movimientos_caja_auditoria", ["creado_en"],
    )


def downgrade() -> None:
    raise RuntimeError("El historial de auditoría no se elimina automáticamente para proteger la trazabilidad financiera")
