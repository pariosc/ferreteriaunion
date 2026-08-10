"""add_conteo_fisico

Revision ID: a5be9588fecc
Revises: fa1b2c3d4e5f
Create Date: 2026-08-07 01:23:34.073272

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a5be9588fecc'
down_revision: Union[str, Sequence[str], None] = 'fa1b2c3d4e5f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('conteos_fisicos',
        sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('almacen_id', sa.Uuid(), nullable=False),
        sa.Column('usuario_id', sa.Uuid(), nullable=False),
        sa.Column('sucursal_id', sa.Uuid(), nullable=False),
        sa.Column('estado', sa.String(20), nullable=False, server_default='borrador'),
        sa.Column('numero', sa.String(30), nullable=True),
        sa.Column('nota', sa.Text(), nullable=True),
        sa.Column('creado_en', sa.DateTime(), server_default=sa.func.now()),
        sa.Column('actualizado_en', sa.DateTime(), server_default=sa.func.now()),
        sa.Column('iniciado_en', sa.DateTime(), nullable=True),
        sa.Column('completado_en', sa.DateTime(), nullable=True),
        sa.Column('anulado_en', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['almacen_id'], ['almacenes.id']),
        sa.ForeignKeyConstraint(['usuario_id'], ['usuarios.id']),
        sa.ForeignKeyConstraint(['sucursal_id'], ['sucursales.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_conteos_fisicos_almacen_creado', 'conteos_fisicos', ['almacen_id', 'creado_en'])
    op.create_index('ix_conteos_fisicos_estado', 'conteos_fisicos', ['estado'])

    op.create_table('conteos_fisicos_detalle',
        sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('conteo_id', sa.Uuid(), nullable=False),
        sa.Column('producto_id', sa.Uuid(), nullable=False),
        sa.Column('stock_sistema', sa.Numeric(12, 3), nullable=False, server_default='0'),
        sa.Column('cantidad_contada', sa.Numeric(12, 3), nullable=True),
        sa.Column('diferencia', sa.Numeric(12, 3), nullable=True),
        sa.ForeignKeyConstraint(['conteo_id'], ['conteos_fisicos.id']),
        sa.ForeignKeyConstraint(['producto_id'], ['productos.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_conteos_fisicos_detalle_conteo', 'conteos_fisicos_detalle', ['conteo_id'])


def downgrade() -> None:
    op.drop_index('ix_conteos_fisicos_detalle_conteo')
    op.drop_table('conteos_fisicos_detalle')
    op.drop_index('ix_conteos_fisicos_estado')
    op.drop_index('ix_conteos_fisicos_almacen_creado')
    op.drop_table('conteos_fisicos')
