from typing import Optional
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.scope import is_admin, is_superadmin, require_user_cuenta_admin
from app.core.timezone import utc_now, utc_to_local_iso
from app.core.websocket_manager import manager
from app.core.search import contains_all_terms_without_accents
from app.modules.auth.models import Usuario
from app.modules.inventory.models import Producto, Proveedor
from app.modules.notes import models, schemas
from app.modules.sales.models import Cliente

router = APIRouter(prefix="/notes", tags=["Notes"])


def _require_notes(user: Usuario) -> None:
    if is_admin(user) or is_superadmin(user):
        return
    permisos = {p.codigo for p in (getattr(getattr(user, "rol", None), "permisos", []) or [])}
    if "notas" not in permisos:
        raise HTTPException(status_code=403, detail="No autorizado: notas")


def _cuenta_id(user: Usuario) -> UUID:
    if is_superadmin(user):
        raise HTTPException(status_code=400, detail="El superadmin debe operar desde una cuenta administrativa")
    return require_user_cuenta_admin(user)


def _nombre(user: Optional[Usuario]) -> Optional[str]:
    return (user.nombre_completo or user.nombre_usuario) if user else None


def _visible_query(db: Session, user: Usuario):
    query = db.query(models.Nota)
    if is_superadmin(user):
        return query
    cuenta_id = _cuenta_id(user)
    return query.filter(
        models.Nota.cuenta_admin_id == cuenta_id,
        or_(models.Nota.es_compartida.is_(True), models.Nota.usuario_id == user.id),
    )


def _can_edit(note: models.Nota, user: Usuario) -> bool:
    return is_admin(user) or is_superadmin(user) or note.usuario_id == user.id


def _validar_catalogos(data) -> None:
    for field, values in (("tipo", schemas.TIPOS), ("estado", schemas.ESTADOS), ("prioridad", schemas.PRIORIDADES), ("categoria", schemas.CATEGORIAS), ("color", schemas.COLORES)):
        value = getattr(data, field, None)
        if value is not None and value not in values:
            raise HTTPException(status_code=400, detail=f"{field.capitalize()} inválido")
    if data.referencia_tipo is not None and data.referencia_tipo not in schemas.REFERENCIAS:
        raise HTTPException(status_code=400, detail="Referencia inválida")
    if data.condicion_pago is not None and data.condicion_pago not in schemas.CONDICIONES_PAGO:
        raise HTTPException(status_code=400, detail="Condición de pago inválida")
    if getattr(data, "monto", None) is not None and getattr(data, "monto_pagado", None) is not None and data.monto_pagado > data.monto:
        raise HTTPException(status_code=400, detail="El monto pagado no puede superar el monto total")


def _referencia(db: Session, user: Usuario, tipo: Optional[str], ref_id: Optional[UUID], nombre: Optional[str]):
    if not tipo:
        return None, None
    if tipo == "otro":
        return None, (nombre or "").strip()[:200] or None
    if not ref_id:
        raise HTTPException(status_code=400, detail="Selecciona un registro relacionado")
    cuenta = _cuenta_id(user)
    mapping = {"cliente": Cliente, "proveedor": Proveedor, "producto": Producto}
    entity = mapping.get(tipo)
    if entity is None:
        return ref_id, (nombre or "").strip()[:200] or None
    row = db.query(entity).filter(entity.id == ref_id, entity.cuenta_admin_id == cuenta).first()
    if not row:
        raise HTTPException(status_code=400, detail="El registro relacionado no pertenece a la cuenta")
    label = getattr(row, "nombre_completo", None) or getattr(row, "nombre", None) or str(ref_id)
    return row.id, label


def _responsable(db: Session, user: Usuario, responsable_id: Optional[UUID]) -> Optional[Usuario]:
    if not responsable_id:
        return None
    if is_superadmin(user):
        responsable = db.query(Usuario).filter(Usuario.id == responsable_id).first()
    else:
        responsable = db.query(Usuario).filter(Usuario.id == responsable_id, Usuario.cuenta_admin_id == _cuenta_id(user)).first()
    if not responsable:
        raise HTTPException(status_code=400, detail="El responsable no pertenece a la cuenta")
    return responsable


def _record(db: Session, note: models.Nota, user: Usuario, field: str, old, new) -> None:
    if str(old) == str(new):
        return
    db.add(models.NotaHistorial(nota_id=note.id, usuario_id=user.id, campo=field, valor_anterior=None if old is None else str(old), valor_nuevo=None if new is None else str(new)))


def _response(note: models.Nota, include_history: bool = False) -> schemas.NotaResponse:
    historial = []
    if include_history:
        historial = [schemas.NotaHistorialResponse(id=h.id, usuario_id=h.usuario_id, usuario_nombre=_nombre(h.usuario) or "", campo=h.campo, valor_anterior=h.valor_anterior, valor_nuevo=h.valor_nuevo, creado_en=utc_to_local_iso(h.creado_en)) for h in note.historial]
    return schemas.NotaResponse(
        id=note.id, cuenta_admin_id=note.cuenta_admin_id, usuario_id=note.usuario_id, usuario_nombre=_nombre(note.usuario) or "",
        responsable_id=note.responsable_id, responsable_nombre=_nombre(note.responsable), titulo=note.titulo, contenido=note.contenido,
        tipo=note.tipo, estado=note.estado, prioridad=note.prioridad, categoria=note.categoria, referencia_tipo=note.referencia_tipo, referencia_id=note.referencia_id, referencia_nombre=note.referencia_nombre,
        monto=note.monto, monto_pagado=note.monto_pagado or 0, saldo=(max(note.monto - (note.monto_pagado or 0), 0) if note.monto is not None else None), moneda=note.moneda, condicion_pago=note.condicion_pago, color=note.color,
        es_compartida=note.es_compartida, esta_fijada=note.esta_fijada, esta_archivada=note.esta_archivada,
        fecha_limite=utc_to_local_iso(note.fecha_limite), fecha_completada=utc_to_local_iso(note.fecha_completada), completada_por=note.completada_por,
        creado_en=utc_to_local_iso(note.creado_en), actualizado_en=utc_to_local_iso(note.actualizado_en), historial=historial,
    )


def _load(note_query):
    return note_query.options(
        joinedload(models.Nota.usuario), joinedload(models.Nota.responsable), selectinload(models.Nota.historial).joinedload(models.NotaHistorial.usuario)
    )


@router.get("", response_model=schemas.NotasListResponse)
def listar_notas(
    estado: Optional[str] = None, tipo: Optional[str] = None, categoria: Optional[str] = None,
    prioridad: Optional[str] = None, q: Optional[str] = None, archivadas: bool = False,
    solo_fijadas: bool = False, solo_vencidas: bool = False, skip: int = 0, limit: int = Query(100, ge=1, le=200),
    db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user),
):
    _require_notes(current_user)
    query = _visible_query(db, current_user)
    if estado and estado != "todos": query = query.filter(models.Nota.estado == estado)
    if tipo and tipo != "todos": query = query.filter(models.Nota.tipo == tipo)
    if categoria and categoria != "todos": query = query.filter(models.Nota.categoria == categoria)
    if prioridad and prioridad != "todos": query = query.filter(models.Nota.prioridad == prioridad)
    query = query.filter(models.Nota.esta_archivada == archivadas)
    if solo_fijadas: query = query.filter(models.Nota.esta_fijada.is_(True))
    if q and q.strip():
        query = query.filter(contains_all_terms_without_accents([
            models.Nota.titulo, models.Nota.contenido, models.Nota.categoria,
            models.Nota.referencia_nombre,
        ], q))
    now = utc_now()
    if solo_vencidas:
        query = query.filter(models.Nota.fecha_limite < now, models.Nota.estado.in_(["pendiente", "en_progreso"]))
    total = query.count()
    pendientes = _visible_query(db, current_user).filter(models.Nota.estado.in_(["pendiente", "en_progreso"]), models.Nota.esta_archivada.is_(False)).count()
    vencidas = _visible_query(db, current_user).filter(models.Nota.fecha_limite < now, models.Nota.estado.in_(["pendiente", "en_progreso"]), models.Nota.esta_archivada.is_(False)).count()
    rows = _load(query.order_by(models.Nota.esta_fijada.desc(), models.Nota.actualizado_en.desc()).offset(skip).limit(limit)).all()
    return schemas.NotasListResponse(notas=[_response(n) for n in rows], total=total, pendientes=pendientes, vencidas=vencidas)


@router.get("/references")
def referencias_notas(db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_notes(current_user)
    cuenta = _cuenta_id(current_user)
    return {"clientes": [{"id": str(x.id), "label": x.nombre_completo, "detail": x.nit or x.telefono or ""} for x in db.query(Cliente).filter(Cliente.cuenta_admin_id == cuenta, Cliente.esta_activo.is_(True)).order_by(Cliente.nombre_completo).limit(500)], "proveedores": [{"id": str(x.id), "label": x.nombre, "detail": x.nit or x.telefono or ""} for x in db.query(Proveedor).filter(Proveedor.cuenta_admin_id == cuenta, Proveedor.esta_activo.is_(True)).order_by(Proveedor.nombre).limit(500)], "productos": [{"id": str(x.id), "label": x.nombre, "detail": x.codigo} for x in db.query(Producto).filter(Producto.cuenta_admin_id == cuenta, Producto.esta_activo.is_(True)).order_by(Producto.nombre).limit(500)]}


@router.post("", response_model=schemas.NotaResponse, status_code=status.HTTP_201_CREATED)
def crear_nota(data: schemas.NotaCreate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_notes(current_user)
    cuenta_id = _cuenta_id(current_user)
    _validar_catalogos(data)
    if data.es_compartida and not (is_admin(current_user) or is_superadmin(current_user)):
        raise HTTPException(status_code=403, detail="Solo administración puede compartir notas")
    _responsable(db, current_user, data.responsable_id)
    referencia_id, referencia_nombre = _referencia(db, current_user, data.referencia_tipo, data.referencia_id, data.referencia_nombre)
    note = models.Nota(cuenta_admin_id=cuenta_id, usuario_id=current_user.id, titulo=data.titulo.strip(), contenido=data.contenido.strip(), tipo=data.tipo, estado=data.estado, prioridad=data.prioridad, categoria=data.categoria, referencia_tipo=data.referencia_tipo, referencia_id=referencia_id, referencia_nombre=referencia_nombre, monto=data.monto, monto_pagado=data.monto_pagado, moneda=data.moneda.upper(), condicion_pago=data.condicion_pago, color=data.color, es_compartida=data.es_compartida, responsable_id=data.responsable_id, fecha_limite=data.fecha_limite)
    if note.estado == "completada": note.fecha_completada = utc_now(); note.completada_por = current_user.id
    db.add(note); db.flush()
    db.add(models.NotaHistorial(nota_id=note.id, usuario_id=current_user.id, campo="creada", valor_nuevo=note.estado))
    db.commit(); db.refresh(note)
    background_tasks.add_task(manager.broadcast_cuenta, str(cuenta_id), "nota_creada", {"nota_id": str(note.id)})
    return _response(note)


def _get_note(db: Session, user: Usuario, note_id: UUID) -> models.Nota:
    note = _load(_visible_query(db, user).filter(models.Nota.id == note_id)).first()
    if not note: raise HTTPException(status_code=404, detail="Nota no encontrada")
    return note


@router.get("/{note_id}", response_model=schemas.NotaResponse)
def obtener_nota(note_id: UUID, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_notes(current_user)
    return _response(_get_note(db, current_user, note_id), include_history=True)


@router.patch("/{note_id}", response_model=schemas.NotaResponse)
def actualizar_nota(note_id: UUID, data: schemas.NotaUpdate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_notes(current_user)
    note = _get_note(db, current_user, note_id)
    if not _can_edit(note, current_user): raise HTTPException(status_code=403, detail="No autorizado para editar esta nota")
    payload = data.model_dump(exclude_unset=True)
    _validar_catalogos(data)
    if payload.get("es_compartida") and not (is_admin(current_user) or is_superadmin(current_user)): raise HTTPException(status_code=403, detail="Solo administración puede compartir notas")
    if "responsable_id" in payload: _responsable(db, current_user, payload["responsable_id"])
    if any(key in payload for key in ("referencia_tipo", "referencia_id", "referencia_nombre")):
        ref_tipo = payload.get("referencia_tipo", note.referencia_tipo)
        ref_id, ref_nombre = _referencia(db, current_user, ref_tipo, payload.get("referencia_id", note.referencia_id), payload.get("referencia_nombre", note.referencia_nombre))
        payload["referencia_id"], payload["referencia_nombre"] = ref_id, ref_nombre
    if "monto" in payload or "monto_pagado" in payload:
        total = payload.get("monto", note.monto); paid = payload.get("monto_pagado", note.monto_pagado or 0)
        if total is not None and paid > total: raise HTTPException(status_code=400, detail="El monto pagado no puede superar el monto total")
    for field, value in payload.items():
        old = getattr(note, field)
        if field == "titulo": value = value.strip()
        if field == "contenido": value = value.strip()
        if old != value: setattr(note, field, value); _record(db, note, current_user, field, old, value)
    db.commit(); db.refresh(note)
    background_tasks.add_task(manager.broadcast_cuenta, str(note.cuenta_admin_id), "nota_actualizada", {"nota_id": str(note.id)})
    return _response(note)


@router.patch("/{note_id}/estado", response_model=schemas.NotaResponse)
def cambiar_estado(note_id: UUID, data: schemas.NotaEstadoUpdate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_notes(current_user)
    if data.estado not in schemas.ESTADOS: raise HTTPException(status_code=400, detail="Estado inválido")
    note = _get_note(db, current_user, note_id)
    if not _can_edit(note, current_user): raise HTTPException(status_code=403, detail="No autorizado para cambiar esta nota")
    if note.estado == data.estado: return _response(note)
    _record(db, note, current_user, "estado", note.estado, data.estado)
    note.estado = data.estado
    if data.estado == "completada": note.fecha_completada = utc_now(); note.completada_por = current_user.id
    elif note.estado != "completada": note.fecha_completada = None; note.completada_por = None
    db.commit(); db.refresh(note)
    background_tasks.add_task(manager.broadcast_cuenta, str(note.cuenta_admin_id), "nota_actualizada", {"nota_id": str(note.id), "estado": note.estado})
    return _response(note)


@router.delete("/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_nota(note_id: UUID, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_notes(current_user)
    note = _get_note(db, current_user, note_id)
    if not _can_edit(note, current_user): raise HTTPException(status_code=403, detail="No autorizado para eliminar esta nota")
    db.delete(note); db.commit()


@router.get("/{note_id}/history", response_model=list[schemas.NotaHistorialResponse])
def historial_nota(note_id: UUID, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_notes(current_user)
    note = _get_note(db, current_user, note_id)
    return [schemas.NotaHistorialResponse(id=h.id, usuario_id=h.usuario_id, usuario_nombre=_nombre(h.usuario) or "", campo=h.campo, valor_anterior=h.valor_anterior, valor_nuevo=h.valor_nuevo, creado_en=utc_to_local_iso(h.creado_en)) for h in note.historial]
