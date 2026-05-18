"""Create transferencias and movimientos_stock tables

Revision ID: create_transferencias_movimientos
Revises: add_color_productos
Create Date: 2026-04-25

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID, NUMERIC

revision = 'create_transferencias_movimientos'
down_revision = 'add_color_productos'
branch_labels = None
depends_on = None

def upgrade():
    # Transferencias table
    op.create_table(
        'transferencias',
        sa.Column('id', UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column('usuario_id', UUID(as_uuid=True), sa.ForeignKey('usuarios.id'), nullable=False),
        sa.Column('almacen_origen_id', UUID(as_uuid=True), sa.ForeignKey('almacenes.id'), nullable=False),
        sa.Column('almacen_destino_id', UUID(as_uuid=True), sa.ForeignKey('almacenes.id'), nullable=False),
        sa.Column('estado', sa.String(20), server_default='pendiente'),
        sa.Column('nota', sa.Text),
        sa.Column('creado_en', sa.DateTime, server_default=sa.text('now()')),
        sa.Column('completado_en', sa.DateTime)
    )

    # Detalle de transferencias
    op.create_table(
        'detalle_transferencias',
        sa.Column('id', UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column('transferencia_id', UUID(as_uuid=True), sa.ForeignKey('transferencias.id'), nullable=False),
        sa.Column('producto_id', UUID(as_uuid=True), sa.ForeignKey('productos.id'), nullable=False),
        sa.Column('cantidad', NUMERIC(12, 3), nullable=False)
    )

    # Movimientos de stock (historial de auditoría)
    op.create_table(
        'movimientos_stock',
        sa.Column('id', UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column('tipo', sa.String(20), nullable=False),  # entrada, salida, transferencia_out, transferencia_in, ajuste
        sa.Column('ref_id', UUID(as_uuid=True)),
        sa.Column('producto_id', UUID(as_uuid=True), sa.ForeignKey('productos.id'), nullable=False),
        sa.Column('almacen_id', UUID(as_uuid=True), sa.ForeignKey('almacenes.id'), nullable=False),
        sa.Column('cantidad', NUMERIC(12, 3), nullable=False),  # positivo=entrada, negativo=salida
        sa.Column('stock_antes', NUMERIC(12, 3)),
        sa.Column('stock_despues', NUMERIC(12, 3)),
        sa.Column('usuario_id', UUID(as_uuid=True), sa.ForeignKey('usuarios.id')),
        sa.Column('nota', sa.Text),
        sa.Column('creado_en', sa.DateTime, server_default=sa.text('now()'))
    )

def downgrade():
    op.drop_table('movimientos_stock')
    op.drop_table('detalle_transferencias')
    op.drop_table('transferencias')