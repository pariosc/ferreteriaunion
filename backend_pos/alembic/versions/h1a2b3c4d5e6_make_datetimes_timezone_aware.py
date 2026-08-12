"""Make datetime columns timezone-aware.

Revision ID: h1a2b3c4d5e6
Revises: g2a3b4c5d6e7f
Create Date: 2026-08-11
"""

from alembic import op


revision = "h1a2b3c4d5e6"
down_revision = "g2a3b4c5d6e7f"
branch_labels = None
depends_on = None


DATETIME_COLUMNS = [
    ("roles", "creado_en"),
    ("usuarios", "creado_en"),
    ("usuarios", "actualizado_en"),
    ("sucursales", "creado_en"),
    ("almacenes", "creado_en"),
    ("lotes", "creado_en"),
    ("lote_items", "fecha_vencimiento"),
    ("productos", "creado_en"),
    ("producto_componentes_venta", "creado_en"),
    ("historial_precios", "creado_en"),
    ("stock", "alerta_ignorada_en"),
    ("stock", "actualizado_en"),
    ("compras", "creado_en"),
    ("transferencias", "creado_en"),
    ("transferencias", "completado_en"),
    ("movimientos_stock", "anulado_en"),
    ("movimientos_stock", "creado_en"),
    ("operaciones_secuencia", "creado_en"),
    ("operacion_borradores", "creado_en"),
    ("operacion_borradores", "actualizado_en"),
    ("operacion_borradores", "enviado_en"),
    ("operacion_borradores", "revisado_en"),
    ("consumos_bases", "creado_en"),
    ("consumos_bases", "anulado_en"),
    ("conteos_fisicos", "creado_en"),
    ("conteos_fisicos", "actualizado_en"),
    ("conteos_fisicos", "iniciado_en"),
    ("conteos_fisicos", "completado_en"),
    ("conteos_fisicos", "anulado_en"),
    ("sesiones_caja", "apertura_en"),
    ("sesiones_caja", "cierre_en"),
    ("movimientos_caja", "created_at"),
    ("ventas", "anulada_en"),
    ("ventas", "creado_en"),
    ("devoluciones", "anulada_en"),
    ("devoluciones", "creado_en"),
    ("ordenes_en_espera", "creado_en"),
    ("pos_sessions", "creado_en"),
    ("pos_sessions", "actualizado_en"),
    ("pos_session_items", "creado_en"),
    ("pos_session_items", "actualizado_en"),
    ("solicitudes", "creado_en"),
    ("solicitudes", "actualizado_en"),
    ("solicitudes", "resuelto_en"),
    ("configuracion_sistema", "actualizado_en"),
    ("mensajes_whatsapp", "creado_en"),
    ("mensajes_whatsapp", "enviado_en"),
    ("notificaciones", "creado_en"),
    ("ordenes_preparados", "hora_recogida_estimada"),
    ("ordenes_preparados", "creado_en"),
    ("ordenes_preparados", "preparado_en"),
    ("ordenes_preparados", "listo_en"),
    ("ordenes_preparados", "recogido_en"),
    ("ordenes_preparados", "cobrado_en"),
    ("ordenes_preparados", "anulado_en"),
    ("anticipos_preparados", "creado_en"),
    ("aplicaciones_anticipos_preparados", "creado_en"),
    ("delivery_proformas", "ubicacion_registrada_en"),
    ("delivery_proformas", "fecha_entrega"),
    ("delivery_proformas", "entregado_en"),
    ("delivery_proformas", "cobrado_en"),
    ("delivery_proformas", "convertido_en"),
    ("delivery_proformas", "creado_en"),
    ("delivery_proformas", "sincronizado_en"),
    ("delivery_ubicaciones", "registrada_en"),
    ("delivery_ubicaciones", "sincronizado_en"),
    ("log_auditoria", "fecha"),
]


def _column_exists_sql(table: str, column: str) -> str:
    return f"""
    SELECT 1
    FROM information_schema.columns
    WHERE table_schema = current_schema()
      AND table_name = '{table}'
      AND column_name = '{column}'
    """


def _alter_if_exists(table: str, column: str, target_type: str) -> None:
    op.execute(f"""
    DO $$
    BEGIN
        IF EXISTS ({_column_exists_sql(table, column)}) THEN
            EXECUTE format(
                'ALTER TABLE %I ALTER COLUMN %I TYPE {target_type} USING %I AT TIME ZONE ''UTC''',
                '{table}',
                '{column}',
                '{column}'
            );
        END IF;
    END $$;
    """)


def upgrade() -> None:
    for table, column in DATETIME_COLUMNS:
        _alter_if_exists(
            table,
            column,
            "TIMESTAMP WITH TIME ZONE",
        )


def downgrade() -> None:
    for table, column in reversed(DATETIME_COLUMNS):
        _alter_if_exists(
            table,
            column,
            "TIMESTAMP WITHOUT TIME ZONE",
        )
