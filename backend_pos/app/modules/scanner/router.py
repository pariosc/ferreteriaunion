import secrets
from datetime import timedelta
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.scope import assert_sucursal_access, is_superadmin
from app.core.timezone import utc_now
from app.core.websocket_manager import manager
from app.modules.auth.models import Usuario
from app.modules.inventory.barcodes import normalize_barcode
from app.modules.inventory.models import Sucursal
from app.modules.scanner.models import ScannerEvent, ScannerSession


router = APIRouter(prefix="/scanner", tags=["Scanner"])
PAIRING_TTL_HOURS = 12


class ScannerSessionCreate(BaseModel):
    sucursal_id: UUID


class ScannerPairRequest(BaseModel):
    pairing_code: str = Field(min_length=6, max_length=8)


class BarcodeEnvio(BaseModel):
    barcode: str = Field(min_length=3, max_length=50)
    session_id: UUID
    formato: Optional[str] = Field(default=None, max_length=30)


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


def _assert_session_scope(current_user: Usuario, scanner_session: ScannerSession) -> None:
    if not is_superadmin(current_user) and current_user.cuenta_admin_id != scanner_session.cuenta_admin_id:
        raise HTTPException(status_code=403, detail="La sesión de escáner pertenece a otra cuenta")
    assert_sucursal_access(current_user, scanner_session.sucursal_id)


def _new_pairing_code(db: Session) -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    for _ in range(20):
        code = ''.join(secrets.choice(alphabet) for _ in range(6))
        if not db.query(ScannerSession.id).filter(ScannerSession.pairing_code == code).first():
            return code
    raise HTTPException(status_code=503, detail="No se pudo generar un código de vinculación")


@router.post("/sesiones")
def crear_sesion_scanner(
    data: ScannerSessionCreate,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["ventas"], "No autorizado: scanner POS")
    assert_sucursal_access(current_user, data.sucursal_id)
    sucursal = db.query(Sucursal).filter(Sucursal.id == data.sucursal_id).first()
    if not sucursal:
        raise HTTPException(status_code=404, detail="Sucursal no encontrada")

    db.query(ScannerSession).filter(
        ScannerSession.pos_user_id == current_user.id,
        ScannerSession.sucursal_id == data.sucursal_id,
        ScannerSession.esta_activa == True,
    ).update({ScannerSession.esta_activa: False}, synchronize_session=False)

    scanner_session = ScannerSession(
        pairing_code=_new_pairing_code(db),
        cuenta_admin_id=sucursal.cuenta_admin_id,
        sucursal_id=sucursal.id,
        pos_user_id=current_user.id,
        expira_en=utc_now() + timedelta(hours=PAIRING_TTL_HOURS),
        esta_activa=True,
    )
    db.add(scanner_session)
    db.commit()
    db.refresh(scanner_session)
    return {
        "id": scanner_session.id,
        "pairing_code": scanner_session.pairing_code,
        "paired": False,
        "expira_en": scanner_session.expira_en,
    }


@router.post("/sesiones/vincular")
def vincular_scanner(
    data: ScannerPairRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["ventas", "operaciones", "inventario"], "No autorizado: scanner")
    code = data.pairing_code.strip().upper()
    scanner_session = db.query(ScannerSession).filter(
        ScannerSession.pairing_code == code,
        ScannerSession.esta_activa == True,
        ScannerSession.expira_en > utc_now(),
    ).with_for_update().first()
    if not scanner_session:
        raise HTTPException(status_code=404, detail="Código de vinculación inválido o vencido")
    _assert_session_scope(current_user, scanner_session)
    scanner_session.scanner_user_id = current_user.id
    db.commit()
    background_tasks.add_task(
        manager.send_to_user,
        str(scanner_session.pos_user_id),
        "scanner_vinculado",
        {"session_id": str(scanner_session.id)},
    )
    return {
        "id": scanner_session.id,
        "pairing_code": scanner_session.pairing_code,
        "sucursal_id": scanner_session.sucursal_id,
        "paired": True,
        "expira_en": scanner_session.expira_en,
    }


@router.post("/enviar")
def scanner_enviar_barcode(
    data: BarcodeEnvio,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["ventas", "operaciones", "inventario"], "No autorizado: scanner")
    scanner_session = db.query(ScannerSession).filter(ScannerSession.id == data.session_id).first()
    if not scanner_session or not scanner_session.esta_activa or scanner_session.expira_en <= utc_now():
        raise HTTPException(status_code=410, detail="La vinculación con el POS venció")
    _assert_session_scope(current_user, scanner_session)
    if scanner_session.scanner_user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Este dispositivo no está vinculado a la sesión")

    barcode = normalize_barcode(data.barcode)
    if not barcode:
        raise HTTPException(status_code=422, detail="Código vacío")
    event = ScannerEvent(
        session_id=scanner_session.id,
        barcode=barcode,
        formato=(data.formato or '').strip() or None,
    )
    db.add(event)
    db.commit()
    db.refresh(event)
    payload = {
        "id": str(event.id),
        "session_id": str(scanner_session.id),
        "barcode": event.barcode,
        "formato": event.formato,
        "creado_en": event.creado_en.isoformat(),
    }
    background_tasks.add_task(manager.send_to_user, str(scanner_session.pos_user_id), "scanner_codigo", payload)
    return {"ok": True, "event_id": event.id}


@router.get("/sesiones/{session_id}/eventos")
def eventos_scanner_pendientes(
    session_id: UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["ventas"], "No autorizado: scanner POS")
    scanner_session = db.query(ScannerSession).filter(ScannerSession.id == session_id).first()
    if not scanner_session:
        raise HTTPException(status_code=404, detail="Sesión de escáner no encontrada")
    _assert_session_scope(current_user, scanner_session)
    if scanner_session.pos_user_id != current_user.id:
        raise HTTPException(status_code=403, detail="La sesión pertenece a otro POS")

    events = db.query(ScannerEvent).filter(
        ScannerEvent.session_id == session_id,
        ScannerEvent.confirmado_en.is_(None),
    ).order_by(ScannerEvent.creado_en.asc(), ScannerEvent.id.asc()).limit(20).all()
    return [{
        "id": event.id,
        "session_id": event.session_id,
        "barcode": event.barcode,
        "formato": event.formato,
        "creado_en": event.creado_en,
    } for event in events]


@router.post("/eventos/{event_id}/confirmar")
def confirmar_evento_scanner(
    event_id: UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    event = db.query(ScannerEvent).filter(ScannerEvent.id == event_id).first()
    if not event:
        raise HTTPException(status_code=404, detail="Lectura no encontrada")
    _assert_session_scope(current_user, event.sesion)
    if event.sesion.pos_user_id != current_user.id:
        raise HTTPException(status_code=403, detail="La lectura pertenece a otro POS")
    if event.confirmado_en is None:
        event.confirmado_en = utc_now()
        db.commit()
    return {"ok": True}


@router.delete("/sesiones/{session_id}")
def cerrar_sesion_scanner(
    session_id: UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    scanner_session = db.query(ScannerSession).filter(ScannerSession.id == session_id).first()
    if not scanner_session:
        return {"ok": True}
    _assert_session_scope(current_user, scanner_session)
    if scanner_session.pos_user_id != current_user.id:
        raise HTTPException(status_code=403, detail="La sesión pertenece a otro POS")
    scanner_session.esta_activa = False
    db.commit()
    return {"ok": True}
