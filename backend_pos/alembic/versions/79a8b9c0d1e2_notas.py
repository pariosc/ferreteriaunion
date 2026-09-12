"""Modulo multiempresa de notas y tareas operativas."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "79a8b9c0d1e2"
down_revision: Union[str, Sequence[str], None] = "68a8ff779017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "notas",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("cuenta_admin_id", sa.Uuid(), nullable=False),
        sa.Column("usuario_id", sa.Uuid(), nullable=False),
        sa.Column("responsable_id", sa.Uuid(), nullable=True),
        sa.Column("titulo", sa.String(160), nullable=False),
        sa.Column("contenido", sa.Text(), nullable=False, server_default=""),
        sa.Column("tipo", sa.String(20), nullable=False, server_default="informativa"),
        sa.Column("estado", sa.String(20), nullable=False, server_default="pendiente"),
        sa.Column("prioridad", sa.String(20), nullable=False, server_default="media"),
        sa.Column("categoria", sa.String(40), nullable=False, server_default="general"),
        sa.Column("color", sa.String(20), nullable=False, server_default="azul"),
        sa.Column("es_compartida", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("esta_fijada", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("esta_archivada", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("fecha_limite", sa.DateTime(timezone=True), nullable=True),
        sa.Column("fecha_completada", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completada_por", sa.Uuid(), nullable=True),
        sa.Column("creado_en", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("actualizado_en", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["cuenta_admin_id"], ["cuentas_admin.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["usuario_id"], ["usuarios.id"]),
        sa.ForeignKeyConstraint(["responsable_id"], ["usuarios.id"]),
        sa.ForeignKeyConstraint(["completada_por"], ["usuarios.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint("tipo IN ('informativa','tarea','entrega','seguimiento')", name="ck_notas_tipo"),
        sa.CheckConstraint("estado IN ('pendiente','en_progreso','completada','cancelada')", name="ck_notas_estado"),
        sa.CheckConstraint("prioridad IN ('baja','media','alta','urgente')", name="ck_notas_prioridad"),
    )
    op.create_index("ix_notas_cuenta_actualizado", "notas", ["cuenta_admin_id", "actualizado_en"])
    op.create_index("ix_notas_cuenta_estado", "notas", ["cuenta_admin_id", "estado"])
    op.create_index("ix_notas_responsable_estado", "notas", ["responsable_id", "estado"])
    op.create_table(
        "notas_historial",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("nota_id", sa.Uuid(), nullable=False),
        sa.Column("usuario_id", sa.Uuid(), nullable=False),
        sa.Column("campo", sa.String(40), nullable=False),
        sa.Column("valor_anterior", sa.Text(), nullable=True),
        sa.Column("valor_nuevo", sa.Text(), nullable=True),
        sa.Column("creado_en", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["nota_id"], ["notas.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["usuario_id"], ["usuarios.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_notas_historial_nota_creado", "notas_historial", ["nota_id", "creado_en"])
    op.execute(sa.text("""
        INSERT INTO permisos (id, codigo, nombre, descripcion)
        VALUES (gen_random_uuid(), 'notas', 'Notas', 'Acceso a notas y tareas operativas')
        ON CONFLICT (codigo) DO NOTHING
    """))
    op.execute(sa.text("""
        INSERT INTO rol_permisos (rol_id, permiso_id)
        SELECT r.id, p.id
        FROM roles r CROSS JOIN permisos p
        WHERE r.nombre IN ('admin', 'vendedor', 'superadmin') AND p.codigo = 'notas'
        ON CONFLICT DO NOTHING
    """))


def downgrade() -> None:
    op.execute(sa.text("DELETE FROM rol_permisos WHERE permiso_id IN (SELECT id FROM permisos WHERE codigo = 'notas')"))
    op.execute(sa.text("DELETE FROM permisos WHERE codigo = 'notas'"))
    op.drop_index("ix_notas_historial_nota_creado", table_name="notas_historial")
    op.drop_table("notas_historial")
    op.drop_index("ix_notas_responsable_estado", table_name="notas")
    op.drop_index("ix_notas_cuenta_estado", table_name="notas")
    op.drop_index("ix_notas_cuenta_actualizado", table_name="notas")
    op.drop_table("notas")
