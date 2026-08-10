"""add delivery assignment fields

Revision ID: f7a8b9c0d1e2
Revises: f6a7b8c9d0e1
Create Date: 2026-08-03 03:00:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'f7a8b9c0d1e2'
down_revision: Union[str, Sequence[str], None] = 'f6a7b8c9d0e1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('delivery_proformas', sa.Column('delivery_asignado_id', sa.UUID(), nullable=True))
    op.add_column('delivery_proformas', sa.Column('fecha_entrega', sa.DateTime(), nullable=True))
    op.add_column('delivery_proformas', sa.Column('prioridad', sa.String(length=20), nullable=False, server_default='normal'))
    op.add_column('delivery_proformas', sa.Column('direccion_referencia', sa.String(length=250), nullable=True))
    op.add_column('delivery_proformas', sa.Column('lugar_nombre', sa.String(length=180), nullable=True))
    op.add_column('delivery_proformas', sa.Column('estado_delivery', sa.String(length=30), nullable=False, server_default='pendiente'))
    op.add_column('delivery_proformas', sa.Column('monto_a_cobrar', sa.Numeric(12, 2), nullable=True))
    op.add_column('delivery_proformas', sa.Column('monto_cobrado', sa.Numeric(12, 2), nullable=False, server_default='0'))
    op.add_column('delivery_proformas', sa.Column('resultado_visita', sa.String(length=40), nullable=True))
    op.add_column('delivery_proformas', sa.Column('nota_delivery', sa.String(length=300), nullable=True))
    op.add_column('delivery_proformas', sa.Column('entregado_en', sa.DateTime(), nullable=True))
    op.add_column('delivery_proformas', sa.Column('cobrado_en', sa.DateTime(), nullable=True))
    op.create_foreign_key('fk_delivery_proformas_delivery_asignado', 'delivery_proformas', 'usuarios', ['delivery_asignado_id'], ['id'])
    op.create_index('ix_delivery_proformas_asignado_estado', 'delivery_proformas', ['delivery_asignado_id', 'estado_delivery'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_delivery_proformas_asignado_estado', table_name='delivery_proformas')
    op.drop_constraint('fk_delivery_proformas_delivery_asignado', 'delivery_proformas', type_='foreignkey')
    op.drop_column('delivery_proformas', 'cobrado_en')
    op.drop_column('delivery_proformas', 'entregado_en')
    op.drop_column('delivery_proformas', 'nota_delivery')
    op.drop_column('delivery_proformas', 'resultado_visita')
    op.drop_column('delivery_proformas', 'monto_cobrado')
    op.drop_column('delivery_proformas', 'monto_a_cobrar')
    op.drop_column('delivery_proformas', 'estado_delivery')
    op.drop_column('delivery_proformas', 'lugar_nombre')
    op.drop_column('delivery_proformas', 'direccion_referencia')
    op.drop_column('delivery_proformas', 'prioridad')
    op.drop_column('delivery_proformas', 'fecha_entrega')
    op.drop_column('delivery_proformas', 'delivery_asignado_id')
