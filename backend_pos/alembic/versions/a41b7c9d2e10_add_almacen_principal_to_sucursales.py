"""add almacen principal to sucursales

Revision ID: a41b7c9d2e10
Revises: d92c1a6b8e4f
Create Date: 2026-06-06 00:00:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = 'a41b7c9d2e10'
down_revision = 'd92c1a6b8e4f'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('sucursales', sa.Column('almacen_principal_id', sa.UUID(), nullable=True))
    op.execute(sa.text("""
        UPDATE sucursales s
        SET almacen_principal_id = (
            SELECT id
            FROM almacenes
            WHERE sucursal_id = s.id AND esta_activo = true
            ORDER BY creado_en ASC, id ASC
            LIMIT 1
        )
        WHERE s.almacen_principal_id IS NULL
    """))
    op.create_foreign_key(
        'fk_sucursales_almacen_principal_id',
        'sucursales',
        'almacenes',
        ['almacen_principal_id'],
        ['id'],
        ondelete='SET NULL',
    )


def downgrade() -> None:
    op.drop_constraint('fk_sucursales_almacen_principal_id', 'sucursales', type_='foreignkey')
    op.drop_column('sucursales', 'almacen_principal_id')
