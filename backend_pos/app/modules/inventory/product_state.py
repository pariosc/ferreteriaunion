"""Politica central para activar/desactivar productos operativos.

El estado del producto pertenece a la cuenta. Desactivarlo impide nuevas
operaciones comerciales, pero no elimina ni altera su stock o historial.
"""

from collections import defaultdict
from uuid import UUID

from fastapi import BackgroundTasks

from app.core.websocket_manager import manager
from app.modules.inventory.models import Producto


def set_producto_activo(producto: Producto, esta_activo: bool) -> bool:
    """Aplica el estado y devuelve True solamente cuando hubo un cambio."""
    target = bool(esta_activo)
    if bool(producto.esta_activo) == target:
        return False
    producto.esta_activo = target
    return True


def programar_eventos_estado_producto(
    background_tasks: BackgroundTasks,
    productos: list[Producto],
    esta_activo: bool,
    usuario_id: UUID | str,
) -> None:
    """Notifica únicamente a las cuentas afectadas después del commit."""
    ids_por_cuenta: dict[str, list[str]] = defaultdict(list)
    for producto in productos:
        ids_por_cuenta[str(producto.cuenta_admin_id)].append(str(producto.id))

    for cuenta_admin_id, producto_ids in ids_por_cuenta.items():
        background_tasks.add_task(
            manager.broadcast_cuenta,
            cuenta_admin_id,
            "productos_estado_actualizado",
            {
                "cuenta_admin_id": cuenta_admin_id,
                "producto_ids": producto_ids,
                "esta_activo": bool(esta_activo),
                "actualizados": len(producto_ids),
                "usuario_id": str(usuario_id),
            },
        )
