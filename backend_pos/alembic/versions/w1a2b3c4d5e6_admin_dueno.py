"""admin dueno

Revision ID: w1a2b3c4d5e6
Revises: v1a2b3c4d5e6
Create Date: 2026-08-26 00:00:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "w1a2b3c4d5e6"
down_revision = "v1a2b3c4d5e6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("usuarios", sa.Column("es_dueno", sa.Boolean(), nullable=False, server_default=sa.false()))

    # Migracion de datos: por cada cuenta_admin con usuarios de rol "admin",
    # el admin mas antiguo (creado_en minimo) pasa a ser el dueno.
    op.execute(
        """
        UPDATE usuarios u
        SET es_dueno = true
        FROM (
            SELECT DISTINCT ON (usu.cuenta_admin_id) usu.id
            FROM usuarios usu
            JOIN roles r ON r.id = usu.rol_id
            WHERE r.nombre = 'admin' AND usu.cuenta_admin_id IS NOT NULL
            ORDER BY usu.cuenta_admin_id, usu.creado_en ASC
        ) AS mas_antiguo
        WHERE u.id = mas_antiguo.id
        """
    )


def downgrade() -> None:
    op.drop_column("usuarios", "es_dueno")
