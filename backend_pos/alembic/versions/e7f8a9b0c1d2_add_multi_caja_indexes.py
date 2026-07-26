"""add multi-caja indexes and unique constraint per user per sucursal

Revision ID: e7f8a9b0c1d2
Revises: d2e3f4a5b6c7
Create Date: 2026-07-25 10:00:00.000000
"""

from alembic import op


revision = 'e7f8a9b0c1d2'
down_revision = 'd2e3f4a5b6c7'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index('ix_sesiones_caja_sucursal_estado', 'sesiones_caja', ['sucursal_id', 'estado'], unique=False)
    op.create_index('ix_sesiones_caja_usuario_estado', 'sesiones_caja', ['usuario_id', 'estado'], unique=False)
    op.create_index('ix_sesiones_caja_apertura_en', 'sesiones_caja', ['apertura_en'], unique=False)

    op.execute("""
        CREATE UNIQUE INDEX ix_sesiones_caja_unique_active
        ON sesiones_caja (sucursal_id, usuario_id)
        WHERE estado = 'abierta'
    """)

    op.create_index('ix_movimientos_caja_sesion_id', 'movimientos_caja', ['sesion_caja_id'], unique=False)
    op.create_index('ix_movimientos_caja_created_at', 'movimientos_caja', ['created_at'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_movimientos_caja_created_at', table_name='movimientos_caja')
    op.drop_index('ix_movimientos_caja_sesion_id', table_name='movimientos_caja')

    op.execute("DROP INDEX IF EXISTS ix_sesiones_caja_unique_active")

    op.drop_index('ix_sesiones_caja_apertura_en', table_name='sesiones_caja')
    op.drop_index('ix_sesiones_caja_usuario_estado', table_name='sesiones_caja')
    op.drop_index('ix_sesiones_caja_sucursal_estado', table_name='sesiones_caja')
