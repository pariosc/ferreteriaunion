import threading
import time
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.core.deps import get_current_user
from app.core.scope import assert_sucursal_access, is_admin, is_superadmin, require_user_sucursal
from app.modules.auth.models import Usuario


router = APIRouter(prefix="/scanner", tags=["Scanner"])


class BarcodeEnvio(BaseModel):
    barcode: str
    sucursal_id: Optional[UUID] = None


_scanner_queue: dict[str, dict] = {}
_scanner_lock = threading.Lock()


def _has_any_perm(user: Usuario, required: list[str]) -> bool:
    if user.rol and (user.rol.nombre or '').lower() in {'admin', 'superadmin'}:
        return True
    perms = getattr(getattr(user, 'rol', None), 'permisos', None)
    if not perms:
        return False
    codes = {p.codigo for p in perms}
    return any(c in codes for c in required)


def _require_any_perm(user: Usuario, required: list[str], detail: str):
    if not _has_any_perm(user, required):
        raise HTTPException(status_code=403, detail=detail)


def _scanner_key(current_user: Usuario, sucursal_id: Optional[UUID] = None) -> str:
    resolved_sucursal = sucursal_id or (None if is_superadmin(current_user) else require_user_sucursal(current_user)) or current_user.sucursal_id
    if sucursal_id:
        assert_sucursal_access(current_user, sucursal_id)
    return str(resolved_sucursal) if resolved_sucursal else '__global__'


@router.post("/enviar")
def scanner_enviar_barcode(
    data: BarcodeEnvio,
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["ventas", "operaciones", "inventario"], "No autorizado: scanner")
    key = _scanner_key(current_user, data.sucursal_id)
    with _scanner_lock:
        _scanner_queue[key] = {
            'barcode': data.barcode,
            'timestamp': time.time(),
        }
    return {'ok': True}


@router.get("/ultimo")
def scanner_ultimo_barcode(
    sucursal_id: Optional[UUID] = None,
    desde: float = 0,
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["ventas", "operaciones", "inventario"], "No autorizado: scanner")
    key = _scanner_key(current_user, sucursal_id)
    with _scanner_lock:
        entry = _scanner_queue.get(key)
        if entry and entry['timestamp'] > desde:
            return {'barcode': entry['barcode'], 'timestamp': entry['timestamp']}
        return {'barcode': None, 'timestamp': 0}
