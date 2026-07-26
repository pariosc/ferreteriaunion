"""add solicitudes

Revision ID: d1e2f3a4b5c6
Revises: c8d9e0f1a2b3
Create Date: 2026-07-23 01:45:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'd1e2f3a4b5c6'
down_revision: Union[str, Sequence[str], None] = 'c8d9e0f1a2b3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'solicitudes',
        sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('tipo', sa.String(length=50), nullable=False),
        sa.Column('modulo', sa.String(length=50), nullable=True),
        sa.Column('titulo', sa.String(length=160), nullable=False),
        sa.Column('descripcion', sa.Text(), nullable=False),
        sa.Column('prioridad', sa.String(length=20), nullable=False),
        sa.Column('estado', sa.String(length=20), nullable=False),
        sa.Column('referencia_id', sa.String(length=80), nullable=True),
        sa.Column('referencia_label', sa.String(length=160), nullable=True),
        sa.Column('respuesta', sa.Text(), nullable=True),
        sa.Column('solicitante_id', sa.UUID(), nullable=False),
        sa.Column('sucursal_id', sa.UUID(), nullable=True),
        sa.Column('resuelto_por', sa.UUID(), nullable=True),
        sa.Column('creado_en', sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column('actualizado_en', sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column('resuelto_en', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['resuelto_por'], ['usuarios.id']),
        sa.ForeignKeyConstraint(['solicitante_id'], ['usuarios.id']),
        sa.ForeignKeyConstraint(['sucursal_id'], ['sucursales.id']),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_solicitudes_estado', 'solicitudes', ['estado'], unique=False)
    op.create_index('ix_solicitudes_solicitante', 'solicitudes', ['solicitante_id'], unique=False)
    op.create_index('ix_solicitudes_sucursal_estado', 'solicitudes', ['sucursal_id', 'estado'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_solicitudes_sucursal_estado', table_name='solicitudes')
    op.drop_index('ix_solicitudes_solicitante', table_name='solicitudes')
    op.drop_index('ix_solicitudes_estado', table_name='solicitudes')
    op.drop_table('solicitudes')
