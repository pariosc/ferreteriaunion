"""force initial superadmin password change

Revision ID: f6c7d8e9a0b1
Revises: e4f5a6b7c8d9
"""

from alembic import op
import sqlalchemy as sa


revision = "f6c7d8e9a0b1"
down_revision = "e4f5a6b7c8d9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # La comprobación de aplicación se refuerza en PostgreSQL para que dos
    # solicitudes concurrentes nunca creen dos dueños en la misma cuenta.
    op.create_index(
        "uq_usuarios_cuenta_admin_dueno",
        "usuarios",
        ["cuenta_admin_id"],
        unique=True,
        postgresql_where=sa.text("es_dueno = true"),
    )

    # Actualización de seguridad de una sola ejecución: también cubre al
    # superadmin ya creado por entregas anteriores, cuya clave de bootstrap se
    # consideraba definitiva cuando venía desde SUPERADMIN_PASSWORD.
    op.execute(
        """
        UPDATE usuarios AS u
        SET debe_cambiar_password = true
        FROM roles AS r
        WHERE r.id = u.rol_id
          AND lower(r.nombre) = 'superadmin'
        """
    )


def downgrade() -> None:
    # No es seguro inferir si una contraseña ya fue cambiada; la obligación no
    # se revierte automáticamente al bajar la migración.
    op.drop_index("uq_usuarios_cuenta_admin_dueno", table_name="usuarios")
