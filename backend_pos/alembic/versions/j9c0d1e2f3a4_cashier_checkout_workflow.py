"""Add cashier checkout workflow and POS FIFO reservations.

Revision ID: j9c0d1e2f3a4
Revises: i9c0d1e2f3a4
Create Date: 2026-09-21
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "j9c0d1e2f3a4"
down_revision: Union[str, Sequence[str], None] = "i9c0d1e2f3a4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("ventas", sa.Column("cobrado_por_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key(
        "fk_ventas_cobrado_por",
        "ventas",
        "usuarios",
        ["cobrado_por_id"],
        ["id"],
    )
    op.execute(
        """
        UPDATE ventas AS v
        SET cobrado_por_id = COALESCE(
            (SELECT sc.usuario_id FROM sesiones_caja AS sc WHERE sc.id = v.sesion_caja_id),
            v.usuario_id
        )
        WHERE v.cobrado_por_id IS NULL
        """
    )
    op.alter_column("ventas", "cobrado_por_id", nullable=False)
    op.create_index("ix_ventas_cobrado_por_creado_en", "ventas", ["cobrado_por_id", "creado_en"])

    op.add_column("pos_sessions", sa.Column("codigo_cobro", sa.String(length=12), nullable=True))
    op.add_column("pos_sessions", sa.Column("enviado_caja_en", sa.DateTime(timezone=True), nullable=True))
    op.add_column("pos_sessions", sa.Column("expira_en", sa.DateTime(timezone=True), nullable=True))
    op.add_column("pos_sessions", sa.Column("tomado_por_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("pos_sessions", sa.Column("tomado_en", sa.DateTime(timezone=True), nullable=True))
    op.add_column("pos_sessions", sa.Column("tomado_hasta", sa.DateTime(timezone=True), nullable=True))
    op.add_column("pos_sessions", sa.Column("rechazado_por_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("pos_sessions", sa.Column("rechazado_en", sa.DateTime(timezone=True), nullable=True))
    op.add_column("pos_sessions", sa.Column("motivo_rechazo", sa.String(length=500), nullable=True))
    op.add_column("pos_sessions", sa.Column("venta_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key("fk_pos_sessions_tomado_por", "pos_sessions", "usuarios", ["tomado_por_id"], ["id"])
    op.create_foreign_key("fk_pos_sessions_rechazado_por", "pos_sessions", "usuarios", ["rechazado_por_id"], ["id"])
    op.create_foreign_key("fk_pos_sessions_venta", "pos_sessions", "ventas", ["venta_id"], ["id"])
    op.create_unique_constraint("uq_pos_sessions_codigo_cobro", "pos_sessions", ["codigo_cobro"])
    op.create_unique_constraint("uq_pos_sessions_venta_id", "pos_sessions", ["venta_id"])
    op.create_index("ix_pos_sessions_sucursal_estado_enviado", "pos_sessions", ["sucursal_id", "estado", "enviado_caja_en"])
    op.create_index("ix_pos_sessions_usuario_estado_enviado", "pos_sessions", ["usuario_id", "estado", "enviado_caja_en"])
    op.create_index("ix_pos_sessions_expira_estado", "pos_sessions", ["expira_en", "estado"])

    op.create_table(
        "pos_session_reservas",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("session_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("session_item_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("lote_item_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("cantidad_reservada", sa.Numeric(18, 6), nullable=False),
        sa.Column("cantidad_consumida", sa.Numeric(18, 6), nullable=False, server_default=sa.text("0")),
        sa.Column("costo_unitario_snapshot", sa.Numeric(12, 2), nullable=False),
        sa.Column("estado", sa.String(length=20), nullable=False, server_default="reservada"),
        sa.Column("expira_en", sa.DateTime(timezone=True), nullable=False),
        sa.Column("creado_en", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("actualizado_en", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["session_id"], ["pos_sessions.id"], name="fk_pos_reserva_session", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["session_item_id"], ["pos_session_items.id"], name="fk_pos_reserva_session_item", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["lote_item_id"], ["lote_items.id"], name="fk_pos_reserva_lote_item", ondelete="RESTRICT"),
        sa.CheckConstraint("cantidad_reservada > 0", name="ck_pos_reserva_cantidad_positiva"),
        sa.CheckConstraint("cantidad_consumida >= 0 AND cantidad_consumida <= cantidad_reservada", name="ck_pos_reserva_consumida_valida"),
        sa.CheckConstraint("estado IN ('reservada', 'consumida', 'liberada', 'vencida')", name="ck_pos_reserva_estado"),
    )
    op.create_index("ix_pos_reserva_lote_estado", "pos_session_reservas", ["lote_item_id", "estado"])
    op.create_index("ix_pos_reserva_session_estado", "pos_session_reservas", ["session_id", "estado"])
    op.create_index("ix_pos_reserva_expira_estado", "pos_session_reservas", ["expira_en", "estado"])

    op.execute(
        """
        INSERT INTO permisos (id, codigo, nombre, descripcion)
        VALUES
            (gen_random_uuid(), 'cajero', 'Cobros', 'Acceso a la pagina de cobros'),
            (gen_random_uuid(), 'ventas_enviar_caja', 'Enviar ventas a caja', 'Permite congelar y enviar una nota a caja'),
            (gen_random_uuid(), 'caja_cobrar', 'Cobrar notas', 'Permite tomar y cobrar notas pendientes')
        ON CONFLICT (codigo) DO NOTHING
        """
    )
    op.execute(
        """
        INSERT INTO roles (id, nombre, descripcion)
        VALUES (gen_random_uuid(), 'vendedor_cajero', 'Vendedor autorizado para operar caja y cobrar notas')
        ON CONFLICT (nombre) DO NOTHING
        """
    )
    op.execute(
        """
        INSERT INTO rol_permisos (rol_id, permiso_id)
        SELECT r.id, p.id
        FROM roles r
        JOIN permisos p ON p.codigo IN ('cajero', 'ventas_enviar_caja', 'caja_cobrar')
        WHERE r.nombre IN ('admin', 'superadmin', 'vendedor_cajero')
        ON CONFLICT DO NOTHING
        """
    )
    op.execute(
        """
        INSERT INTO rol_permisos (rol_id, permiso_id)
        SELECT r.id, p.id
        FROM roles r
        JOIN permisos p ON p.codigo = 'ventas_enviar_caja'
        WHERE r.nombre = 'vendedor'
        ON CONFLICT DO NOTHING
        """
    )
    op.execute(
        """
        INSERT INTO rol_permisos (rol_id, permiso_id)
        SELECT vc.id, p.id
        FROM roles vc
        JOIN permisos p ON p.codigo IN (
            'dashboard', 'ventas', 'clientes', 'ventas_historial', 'inventario',
            'operaciones', 'solicitudes', 'notas', 'caja', 'caja_abrir', 'caja_cerrar',
            'cajero', 'ventas_enviar_caja', 'caja_cobrar'
        )
        WHERE vc.nombre = 'vendedor_cajero'
        ON CONFLICT DO NOTHING
        """
    )
    op.execute(
        """
        DELETE FROM rol_permisos rp
        USING roles r, permisos p
        WHERE rp.rol_id = r.id
          AND rp.permiso_id = p.id
          AND r.nombre = 'vendedor'
          AND p.codigo IN ('caja', 'caja_abrir', 'caja_cerrar', 'cajero', 'caja_cobrar')
        """
    )


def downgrade() -> None:
    op.execute(
        """
        INSERT INTO rol_permisos (rol_id, permiso_id)
        SELECT r.id, p.id
        FROM roles r
        JOIN permisos p ON p.codigo IN ('caja', 'caja_abrir', 'caja_cerrar')
        WHERE r.nombre = 'vendedor'
        ON CONFLICT DO NOTHING
        """
    )
    op.execute("DELETE FROM roles WHERE nombre = 'vendedor_cajero' AND NOT EXISTS (SELECT 1 FROM usuarios WHERE usuarios.rol_id = roles.id)")
    op.execute("DELETE FROM permisos WHERE codigo IN ('cajero', 'ventas_enviar_caja', 'caja_cobrar')")

    op.drop_index("ix_pos_reserva_expira_estado", table_name="pos_session_reservas")
    op.drop_index("ix_pos_reserva_session_estado", table_name="pos_session_reservas")
    op.drop_index("ix_pos_reserva_lote_estado", table_name="pos_session_reservas")
    op.drop_table("pos_session_reservas")

    op.drop_index("ix_pos_sessions_expira_estado", table_name="pos_sessions")
    op.drop_index("ix_pos_sessions_usuario_estado_enviado", table_name="pos_sessions")
    op.drop_index("ix_pos_sessions_sucursal_estado_enviado", table_name="pos_sessions")
    op.drop_constraint("uq_pos_sessions_venta_id", "pos_sessions", type_="unique")
    op.drop_constraint("uq_pos_sessions_codigo_cobro", "pos_sessions", type_="unique")
    op.drop_constraint("fk_pos_sessions_venta", "pos_sessions", type_="foreignkey")
    op.drop_constraint("fk_pos_sessions_rechazado_por", "pos_sessions", type_="foreignkey")
    op.drop_constraint("fk_pos_sessions_tomado_por", "pos_sessions", type_="foreignkey")
    for column in (
        "venta_id", "motivo_rechazo", "rechazado_en", "rechazado_por_id", "tomado_hasta",
        "tomado_en", "tomado_por_id", "expira_en", "enviado_caja_en", "codigo_cobro",
    ):
        op.drop_column("pos_sessions", column)

    op.drop_index("ix_ventas_cobrado_por_creado_en", table_name="ventas")
    op.drop_constraint("fk_ventas_cobrado_por", "ventas", type_="foreignkey")
    op.drop_column("ventas", "cobrado_por_id")
