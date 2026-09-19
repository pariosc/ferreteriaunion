"""add durable scanner sessions

Revision ID: e4f5a6b7c8d9
Revises: d3e4f5a6b7c8
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "e4f5a6b7c8d9"
down_revision = "d3e4f5a6b7c8"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "scanner_sessions",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("pairing_code", sa.String(length=8), nullable=False),
        sa.Column("cuenta_admin_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("sucursal_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("pos_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("scanner_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("esta_activa", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("expira_en", sa.DateTime(timezone=True), nullable=False),
        sa.Column("creado_en", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("actualizado_en", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["cuenta_admin_id"], ["cuentas_admin.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["sucursal_id"], ["sucursales.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["pos_user_id"], ["usuarios.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["scanner_user_id"], ["usuarios.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_scanner_sessions_pairing_code", "scanner_sessions", ["pairing_code"], unique=True)
    op.create_index("ix_scanner_sessions_pos_user_active", "scanner_sessions", ["pos_user_id", "esta_activa"])
    op.create_index("ix_scanner_sessions_cuenta_sucursal", "scanner_sessions", ["cuenta_admin_id", "sucursal_id"])

    op.create_table(
        "scanner_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("session_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("barcode", sa.String(length=50), nullable=False),
        sa.Column("formato", sa.String(length=30), nullable=True),
        sa.Column("creado_en", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("confirmado_en", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["session_id"], ["scanner_sessions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_scanner_events_session_created", "scanner_events", ["session_id", "creado_en"])
    op.create_index("ix_scanner_events_pending", "scanner_events", ["session_id", "confirmado_en"])


def downgrade():
    op.drop_index("ix_scanner_events_pending", table_name="scanner_events")
    op.drop_index("ix_scanner_events_session_created", table_name="scanner_events")
    op.drop_table("scanner_events")
    op.drop_index("ix_scanner_sessions_cuenta_sucursal", table_name="scanner_sessions")
    op.drop_index("ix_scanner_sessions_pos_user_active", table_name="scanner_sessions")
    op.drop_index("ix_scanner_sessions_pairing_code", table_name="scanner_sessions")
    op.drop_table("scanner_sessions")
