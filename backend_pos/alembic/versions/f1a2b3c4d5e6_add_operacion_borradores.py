"""add operacion borradores

Revision ID: f1a2b3c4d5e6
Revises: e7f8a9b0c1d2
Create Date: 2026-07-26 12:00:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = 'f1a2b3c4d5e6'
down_revision: Union[str, Sequence[str], None] = 'e7f8a9b0c1d2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'operacion_borradores',
        sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('usuario_id', sa.UUID(), nullable=False),
        sa.Column('revisado_por', sa.UUID(), nullable=True),
        sa.Column('tipo_operacion', sa.String(length=20), nullable=False),
        sa.Column('estado', sa.String(length=20), nullable=False, server_default=sa.text("'borrador'")),
        sa.Column('titulo', sa.String(length=160), nullable=False),
        sa.Column('payload', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('respuesta', sa.Text(), nullable=True),
        sa.Column('creado_en', sa.DateTime(), server_default=sa.func.now(), nullable=True),
        sa.Column('actualizado_en', sa.DateTime(), server_default=sa.func.now(), nullable=True),
        sa.Column('enviado_en', sa.DateTime(), nullable=True),
        sa.Column('revisado_en', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['revisado_por'], ['usuarios.id']),
        sa.ForeignKeyConstraint(['usuario_id'], ['usuarios.id']),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_operacion_borradores_estado', 'operacion_borradores', ['estado'], unique=False)
    op.create_index('ix_operacion_borradores_tipo_estado', 'operacion_borradores', ['tipo_operacion', 'estado'], unique=False)
    op.create_index('ix_operacion_borradores_usuario_estado', 'operacion_borradores', ['usuario_id', 'estado'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_operacion_borradores_usuario_estado', table_name='operacion_borradores')
    op.drop_index('ix_operacion_borradores_tipo_estado', table_name='operacion_borradores')
    op.drop_index('ix_operacion_borradores_estado', table_name='operacion_borradores')
    op.drop_table('operacion_borradores')
