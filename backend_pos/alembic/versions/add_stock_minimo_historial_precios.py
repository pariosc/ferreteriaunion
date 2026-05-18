"""add stock_minimo and historial_precios

Revision ID: add_stock_minimo_historial_precios
Revises: add_debe_cambiar_password
Create Date: 2026-04-24

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from sqlalchemy.sql import func, text

# revision identifiers, used by Alembic.
revision = 'add_stock_minimo_historial_precios'
down_revision = 'add_debe_cambiar_password'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Verificar si stock_minimo ya existe
    conn = op.get_bind()
    result = conn.execute(sa.text("""
        SELECT column_name 
        FROM information_schema.columns 
        WHERE table_name = 'productos' AND column_name = 'stock_minimo'
    """))
    if not result.fetchone():
        op.add_column('productos', sa.Column('stock_minimo', sa.Numeric(12, 3), nullable=True))
    
    # 2. Crear tabla historial_precios (sin foreign keys para evitar problemas de tipo)
    op.create_table(
        'historial_precios',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")),
        sa.Column('producto_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('precio_venta', sa.Numeric(12, 2), nullable=False),
        sa.Column('precio_compra', sa.Numeric(12, 2), nullable=False),
        sa.Column('usuario_id', postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column('creado_en', sa.DateTime(), server_default=func.now())
    )


def downgrade() -> None:
    op.drop_table('historial_precios')
    op.drop_column('productos', 'stock_minimo')