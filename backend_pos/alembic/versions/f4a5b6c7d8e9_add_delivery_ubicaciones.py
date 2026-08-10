"""add delivery ubicaciones

Revision ID: f4a5b6c7d8e9
Revises: f2a3b4c5d6e7
Create Date: 2026-08-02 00:00:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'f4a5b6c7d8e9'
down_revision: Union[str, Sequence[str], None] = 'f2a3b4c5d6e7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'delivery_ubicaciones',
        sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('offline_id', sa.String(length=80), nullable=False),
        sa.Column('usuario_id', sa.UUID(), nullable=False),
        sa.Column('sucursal_id', sa.UUID(), nullable=False),
        sa.Column('latitud', sa.Numeric(10, 7), nullable=False),
        sa.Column('longitud', sa.Numeric(10, 7), nullable=False),
        sa.Column('accuracy', sa.Numeric(10, 2), nullable=True),
        sa.Column('registrada_en', sa.DateTime(), nullable=False),
        sa.Column('nota', sa.String(length=250), nullable=True),
        sa.Column('sincronizado_en', sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(['sucursal_id'], ['sucursales.id']),
        sa.ForeignKeyConstraint(['usuario_id'], ['usuarios.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('offline_id', name='uq_delivery_ubicaciones_offline_id')
    )
    op.create_index('ix_delivery_ubicaciones_sucursal_registrada', 'delivery_ubicaciones', ['sucursal_id', 'registrada_en'], unique=False)
    op.create_index('ix_delivery_ubicaciones_usuario_registrada', 'delivery_ubicaciones', ['usuario_id', 'registrada_en'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_delivery_ubicaciones_usuario_registrada', table_name='delivery_ubicaciones')
    op.drop_index('ix_delivery_ubicaciones_sucursal_registrada', table_name='delivery_ubicaciones')
    op.drop_table('delivery_ubicaciones')
