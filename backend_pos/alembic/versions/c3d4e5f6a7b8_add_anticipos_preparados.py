"""add anticipos preparados

Revision ID: c3d4e5f6a7b8
Revises: c2d3e4f5a6b7
Create Date: 2026-07-19 20:00:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c3d4e5f6a7b8'
down_revision: Union[str, Sequence[str], None] = 'c2d3e4f5a6b7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('ventas', sa.Column('total_bruto', sa.Numeric(12, 2), nullable=True))
    op.add_column('ventas', sa.Column('acuenta_aplicado', sa.Numeric(12, 2), nullable=False, server_default=sa.text('0')))
    op.create_table(
        'anticipos_preparados',
        sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('cliente_id', sa.UUID(), nullable=False),
        sa.Column('sucursal_id', sa.UUID(), nullable=False),
        sa.Column('orden_preparado_id', sa.UUID(), nullable=True),
        sa.Column('sesion_caja_id', sa.UUID(), nullable=False),
        sa.Column('usuario_id', sa.UUID(), nullable=False),
        sa.Column('monto_original', sa.Numeric(12, 2), nullable=False),
        sa.Column('monto_disponible', sa.Numeric(12, 2), nullable=False),
        sa.Column('metodo_pago', sa.String(20), nullable=False, server_default=sa.text("'efectivo'")),
        sa.Column('estado', sa.String(20), nullable=False, server_default=sa.text("'disponible'")),
        sa.Column('creado_en', sa.DateTime(), nullable=False, server_default=sa.text('now()')),
        sa.ForeignKeyConstraint(['cliente_id'], ['clientes.id']),
        sa.ForeignKeyConstraint(['orden_preparado_id'], ['ordenes_preparados.id']),
        sa.ForeignKeyConstraint(['sesion_caja_id'], ['sesiones_caja.id']),
        sa.ForeignKeyConstraint(['sucursal_id'], ['sucursales.id']),
        sa.ForeignKeyConstraint(['usuario_id'], ['usuarios.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_anticipos_preparados_cliente_sucursal', 'anticipos_preparados', ['cliente_id', 'sucursal_id'], unique=False)
    op.create_index('ix_anticipos_preparados_orden_id', 'anticipos_preparados', ['orden_preparado_id'], unique=False)
    op.create_table(
        'aplicaciones_anticipos_preparados',
        sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('anticipo_id', sa.UUID(), nullable=False),
        sa.Column('venta_id', sa.UUID(), nullable=False),
        sa.Column('orden_preparado_id', sa.UUID(), nullable=True),
        sa.Column('monto_aplicado', sa.Numeric(12, 2), nullable=False),
        sa.Column('creado_en', sa.DateTime(), nullable=False, server_default=sa.text('now()')),
        sa.ForeignKeyConstraint(['anticipo_id'], ['anticipos_preparados.id']),
        sa.ForeignKeyConstraint(['orden_preparado_id'], ['ordenes_preparados.id']),
        sa.ForeignKeyConstraint(['venta_id'], ['ventas.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_aplicaciones_anticipos_anticipo_id', 'aplicaciones_anticipos_preparados', ['anticipo_id'], unique=False)
    op.create_index('ix_aplicaciones_anticipos_venta_id', 'aplicaciones_anticipos_preparados', ['venta_id'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_aplicaciones_anticipos_venta_id', table_name='aplicaciones_anticipos_preparados')
    op.drop_index('ix_aplicaciones_anticipos_anticipo_id', table_name='aplicaciones_anticipos_preparados')
    op.drop_table('aplicaciones_anticipos_preparados')
    op.drop_index('ix_anticipos_preparados_orden_id', table_name='anticipos_preparados')
    op.drop_index('ix_anticipos_preparados_cliente_sucursal', table_name='anticipos_preparados')
    op.drop_table('anticipos_preparados')
    op.drop_column('ventas', 'acuenta_aplicado')
    op.drop_column('ventas', 'total_bruto')
