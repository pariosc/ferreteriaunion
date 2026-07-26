"""add ordenes preparados

Revision ID: c1d2e3f4a5b6
Revises: a9b2c3d4e5f7
Create Date: 2026-07-19 18:00:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c1d2e3f4a5b6'
down_revision: Union[str, Sequence[str], None] = 'a9b2c3d4e5f7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'ordenes_preparados',
        sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('sucursal_id', sa.UUID(), nullable=False),
        sa.Column('numero_preparado', sa.Integer(), nullable=False),
        sa.Column('cliente_nombre', sa.String(length=150), nullable=False),
        sa.Column('cliente_telefono', sa.String(length=30), nullable=True),
        sa.Column('descripcion_preparado', sa.Text(), nullable=False),
        sa.Column('codigo_color', sa.String(length=100), nullable=True),
        sa.Column('cantidad', sa.Numeric(precision=12, scale=3), nullable=False, server_default=sa.text('1')),
        sa.Column('unidad', sa.String(length=20), nullable=False, server_default=sa.text("'unidad'")),
        sa.Column('estado', sa.String(length=24), nullable=False, server_default=sa.text("'pendiente'")),
        sa.Column('urgencia', sa.String(length=20), nullable=False, server_default=sa.text("'normal'")),
        sa.Column('total', sa.Numeric(precision=12, scale=2), nullable=False, server_default=sa.text('0')),
        sa.Column('monto_a_cuenta', sa.Numeric(precision=12, scale=2), nullable=False, server_default=sa.text('0')),
        sa.Column('saldo', sa.Numeric(precision=12, scale=2), nullable=False, server_default=sa.text('0')),
        sa.Column('pagado', sa.Boolean(), nullable=False, server_default=sa.text('false')),
        sa.Column('cobrado', sa.Boolean(), nullable=False, server_default=sa.text('false')),
        sa.Column('metodo_pago_adelanto', sa.String(length=20), nullable=True),
        sa.Column('hora_recogida_estimada', sa.DateTime(), nullable=True),
        sa.Column('nota', sa.Text(), nullable=True),
        sa.Column('creado_por', sa.UUID(), nullable=False),
        sa.Column('preparado_por', sa.UUID(), nullable=True),
        sa.Column('venta_id', sa.UUID(), nullable=True),
        sa.Column('creado_en', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
        sa.Column('preparado_en', sa.DateTime(), nullable=True),
        sa.Column('listo_en', sa.DateTime(), nullable=True),
        sa.Column('recogido_en', sa.DateTime(), nullable=True),
        sa.Column('cobrado_en', sa.DateTime(), nullable=True),
        sa.Column('anulado_en', sa.DateTime(), nullable=True),
        sa.Column('anulado_por', sa.UUID(), nullable=True),
        sa.Column('motivo_anulacion', sa.String(length=500), nullable=True),
        sa.ForeignKeyConstraint(['anulado_por'], ['usuarios.id']),
        sa.ForeignKeyConstraint(['creado_por'], ['usuarios.id']),
        sa.ForeignKeyConstraint(['preparado_por'], ['usuarios.id']),
        sa.ForeignKeyConstraint(['sucursal_id'], ['sucursales.id']),
        sa.ForeignKeyConstraint(['venta_id'], ['ventas.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_ordenes_preparados_sucursal_numero', 'ordenes_preparados', ['sucursal_id', 'numero_preparado'], unique=True)
    op.create_index('ix_ordenes_preparados_sucursal_estado', 'ordenes_preparados', ['sucursal_id', 'estado'], unique=False)
    op.create_index('ix_ordenes_preparados_sucursal_creado', 'ordenes_preparados', ['sucursal_id', 'creado_en'], unique=False)
    op.create_index('ix_ordenes_preparados_urgencia', 'ordenes_preparados', ['urgencia'], unique=False)
    op.add_column('ventas', sa.Column('orden_preparado_id', sa.UUID(), nullable=True))
    op.create_foreign_key('fk_ventas_orden_preparado_id', 'ventas', 'ordenes_preparados', ['orden_preparado_id'], ['id'])


def downgrade() -> None:
    op.drop_constraint('fk_ventas_orden_preparado_id', 'ventas', type_='foreignkey')
    op.drop_column('ventas', 'orden_preparado_id')
    op.drop_index('ix_ordenes_preparados_urgencia', table_name='ordenes_preparados')
    op.drop_index('ix_ordenes_preparados_sucursal_creado', table_name='ordenes_preparados')
    op.drop_index('ix_ordenes_preparados_sucursal_estado', table_name='ordenes_preparados')
    op.drop_index('ix_ordenes_preparados_sucursal_numero', table_name='ordenes_preparados')
    op.drop_table('ordenes_preparados')
