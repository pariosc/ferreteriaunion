from fastapi import APIRouter, Depends, HTTPException, status, UploadFile, File, BackgroundTasks
from fastapi.responses import StreamingResponse
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, Alignment, PatternFill
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import text, func
from typing import List, Optional
from uuid import UUID, uuid4
from decimal import Decimal
from datetime import datetime, time as dt_time, timedelta
import os

from app.core.timezone import local_day_to_utc_range as local_to_utc_range, utc_now, utc_to_local_iso as to_local_iso

import io
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.scope import assert_admin, assert_almacen_access, assert_sucursal_access, assert_transferencia_origin_access, get_allowed_almacen_ids, is_admin, require_user_sucursal
from app.core.websocket_manager import manager
from app.modules.inventory import models, schemas, crud
from app.modules.inventory.schemas import StockConProducto
from app.modules.auth.models import Usuario
from app.modules.notifications.helpers import notificar_admins, enviar_notificacion_ws

router = APIRouter(prefix="/inventory", tags=["Inventory"])

IMAGE_MAX_BYTES = 5 * 1024 * 1024
EXCEL_MAX_BYTES = 10 * 1024 * 1024
ALLOWED_IMAGE_TYPES = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
}


def _detect_image_extension(header: bytes, content_type: str | None) -> str | None:
    if header.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if header[:4] == b"RIFF" and header[8:12] == b"WEBP":
        return "webp"
    return None


def _has_any_perm(user: Usuario, required: list[str]) -> bool:
    if user.rol and (user.rol.nombre or '').lower() == 'admin':
        return True
    perms = getattr(getattr(user, 'rol', None), 'permisos', None)
    if not perms:
        return False
    codes = {p.codigo for p in perms}
    return any(c in codes for c in required)


def _has_perm(user: Usuario, required: str) -> bool:
    return _has_any_perm(user, [required])


def _require_any_perm(user: Usuario, required: list[str], detail: str):
    if not _has_any_perm(user, required):
        raise HTTPException(status_code=403, detail=detail)


def _require_perm(user: Usuario, required: str, detail: str):
    if not _has_perm(user, required):
        raise HTTPException(status_code=403, detail=detail)


def _require_module_action(user: Usuario, modules: list[str], action: str, detail: str):
    if not _has_any_perm(user, modules) or not _has_perm(user, action):
        raise HTTPException(status_code=403, detail=detail)


def _validate_equivalencia_litros(value):
    if value is None:
        return None
    try:
        equivalencia = Decimal(str(value))
    except Exception:
        raise HTTPException(status_code=400, detail="Litros por unidad/envase debe ser un número válido")
    if equivalencia <= 0:
        raise HTTPException(status_code=400, detail="Litros por unidad/envase debe ser mayor a 0")
    return equivalencia


def _apply_categoria_stock_default(db: Session, data: dict):
    categoria_id = data.get('categoria_id')
    if categoria_id:
        categoria = db.query(models.Categoria).filter(models.Categoria.id == categoria_id).first()
        if categoria:
            data['controlar_stock'] = categoria.controlar_stock_default
            return
    data['controlar_stock'] = True


def _apply_categoria_producto_rules(db: Session, data: dict, producto_actual: models.Producto | None = None):
    categoria_id = data.get('categoria_id') if 'categoria_id' in data else (producto_actual.categoria_id if producto_actual else None)
    categoria = None
    if categoria_id:
        categoria = db.query(models.Categoria).filter(models.Categoria.id == categoria_id).first()

    tipo_uso = categoria.tipo_uso if categoria else None
    if tipo_uso == 'preparado':
        data['controlar_stock'] = False
        data['unidad'] = 'litro'
        data['equivalencia_litros'] = Decimal('1')
        data['usa_conversion'] = False
        data['unidad_venta'] = 'unidad'
        data['factor_conversion'] = Decimal('1')
        return

    if tipo_uso == 'base':
        data['controlar_stock'] = True
        data['unidad'] = 'unidad'
        data['usa_conversion'] = False
        data['unidad_venta'] = 'unidad'
        data['factor_conversion'] = Decimal('1')
        equivalencia = _validate_equivalencia_litros(data.get('equivalencia_litros', producto_actual.equivalencia_litros if producto_actual else None))
        data['equivalencia_litros'] = equivalencia if equivalencia is not None else Decimal('1')
        return

    if tipo_uso == 'catalizador':
        data['controlar_stock'] = True
        return

    if categoria and 'categoria_id' in data:
        data['controlar_stock'] = categoria.controlar_stock_default
    elif not producto_actual:
        data['controlar_stock'] = True


def _validate_factor_conversion(value):
    try:
        factor = Decimal(str(value if value is not None else 1))
    except Exception:
        raise HTTPException(status_code=400, detail="Factor de conversión debe ser un número válido")
    if factor <= 0:
        raise HTTPException(status_code=400, detail="Factor de conversión debe ser mayor a 0")
    return factor


def _normalizar_unidad(value):
    unidad = str(value or "unidad").strip().lower()
    if unidad in ("u", "unidades", "envase", "envases", "galon", "galón", "galones", "caja", "cajas", "rollo", "rollos"):
        return "unidad"
    if unidad in ("l", "litros"):
        return "litro"
    if unidad in ("kg", "kilogramos"):
        return "kilogramo"
    if unidad in ("m", "mt", "mts", "mtr", "mtrs", "metros"):
        return "metro"
    if unidad in ("unidad", "litro", "kilogramo", "metro"):
        return unidad
    raise HTTPException(status_code=400, detail="Unidad inválida. Usa unidad, litro, kilogramo o metro")


def _parse_bool_optional(value):
    if value is None or str(value).strip() == "":
        return None
    raw = str(value).strip().lower()
    if raw in ('true', '1', 'si', 'sí', 'y', 'yes'):
        return True
    if raw in ('false', '0', 'no', 'n'):
        return False
    raise HTTPException(status_code=400, detail="Valor booleano inválido")


def _sync_componentes_venta(db: Session, producto_id: UUID, componentes: list | None):
    if componentes is None:
        return
    db.query(models.ProductoComponenteVenta).filter(
        models.ProductoComponenteVenta.producto_principal_id == producto_id
    ).delete(synchronize_session=False)
    for item in componentes:
        componente_id = item.get('producto_componente_id') if isinstance(item, dict) else item.producto_componente_id
        if componente_id == producto_id:
            raise HTTPException(status_code=400, detail="Un producto no puede ser componente de sí mismo")
        componente = db.query(models.Producto).filter(
            models.Producto.id == componente_id,
            models.Producto.esta_activo == True,
        ).first()
        if not componente:
            raise HTTPException(status_code=400, detail="Componente asociado no encontrado o inactivo")
        cantidad_raw = item.get('cantidad_por_unidad') if isinstance(item, dict) else item.cantidad_por_unidad
        cantidad = Decimal(str(cantidad_raw or 0))
        if cantidad <= 0:
            raise HTTPException(status_code=400, detail="La cantidad del componente debe ser mayor a 0")
        esta_activo = item.get('esta_activo', True) if isinstance(item, dict) else item.esta_activo
        db.add(models.ProductoComponenteVenta(
            producto_principal_id=producto_id,
            producto_componente_id=componente_id,
            cantidad_por_unidad=cantidad,
            esta_activo=esta_activo,
        ))


def _validate_categoria_tipo_uso(value):
    if value in (None, ""):
        return None
    if value not in ("preparado", "base", "catalizador"):
        raise HTTPException(status_code=400, detail="Tipo de uso de categoría inválido")
    return value


def _apply_categoria_rules(data: dict):
    tipo_uso = data.get('tipo_uso')
    if tipo_uso == 'preparado':
        data['controlar_stock_default'] = False
    else:
        data['controlar_stock_default'] = True


def _assert_producto_fisico_con_equivalencia(producto: models.Producto):
    if producto.controlar_stock == False:
        raise HTTPException(status_code=400, detail=f"El producto '{producto.nombre}' es libre stock/preparado y no puede procesarse en movimientos físicos")
    _validate_equivalencia_litros(producto.equivalencia_litros)


def _validar_almacen_principal(db: Session, sucursal_id: UUID, almacen_id: UUID | None):
    if not almacen_id:
        return
    almacen = db.query(models.Almacen).filter(
        models.Almacen.id == almacen_id,
        models.Almacen.sucursal_id == sucursal_id,
        models.Almacen.esta_activo == True,
    ).first()
    if not almacen:
        raise HTTPException(status_code=400, detail="El almacén principal debe pertenecer a la sucursal y estar activo")


def _limpiar_almacen_principal_si_corresponde(db: Session, almacen_id: UUID) -> models.Sucursal | None:
    sucursal = db.query(models.Sucursal).filter(models.Sucursal.almacen_principal_id == almacen_id).first()
    if not sucursal:
        return None
    sucursal.almacen_principal_id = None
    return sucursal


def _operacion_borrador_to_dict(db: Session, borrador: models.OperacionBorrador):
    usuarios = db.query(Usuario).filter(Usuario.id.in_([uid for uid in [borrador.usuario_id, borrador.revisado_por] if uid])).all()
    nombres = {u.id: (u.nombre_completo or u.nombre_usuario) for u in usuarios}
    return {
        "id": borrador.id,
        "usuario_id": borrador.usuario_id,
        "usuario_nombre": nombres.get(borrador.usuario_id),
        "revisado_por": borrador.revisado_por,
        "revisor_nombre": nombres.get(borrador.revisado_por),
        "tipo_operacion": borrador.tipo_operacion,
        "estado": borrador.estado,
        "titulo": borrador.titulo,
        "payload": borrador.payload,
        "respuesta": borrador.respuesta,
        "creado_en": borrador.creado_en,
        "actualizado_en": borrador.actualizado_en,
        "enviado_en": borrador.enviado_en,
        "revisado_en": borrador.revisado_en,
    }


def _assert_operacion_borrador_access(borrador: models.OperacionBorrador, current_user: Usuario):
    if is_admin(current_user) or borrador.usuario_id == current_user.id:
        return
    raise HTTPException(status_code=403, detail="No autorizado: solicitud de operación")


def _validate_operacion_borrador_payload(db: Session, current_user: Usuario, tipo_operacion: str, payload: dict):
    if tipo_operacion not in ["entrada", "salida", "transferencia"]:
        raise HTTPException(status_code=400, detail="Tipo de operación inválido")
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Payload inválido")

    almacen_ids = []
    if tipo_operacion in ["entrada", "salida"] and payload.get("almacen_id"):
        almacen_ids.append(payload.get("almacen_id"))
    if tipo_operacion == "transferencia":
        if payload.get("almacen_origen_id"):
            almacen_ids.append(payload.get("almacen_origen_id"))
    for almacen_id in almacen_ids:
        try:
            assert_almacen_access(db, current_user, UUID(str(almacen_id)))
        except ValueError:
            raise HTTPException(status_code=400, detail="Almacén inválido")

# --- Utilidades de precios (costo promedio ponderado + trazabilidad) ---

def _weighted_average_cost(stock_actual: Decimal, costo_actual: Decimal, qty_in: Decimal, cost_in: Decimal) -> Decimal:
    denom = stock_actual + qty_in
    if denom <= 0:
        return cost_in
    return ((stock_actual * costo_actual) + (qty_in * cost_in)) / denom


def _recalcular_precio_compra_promedio_global(db: Session, producto_id: UUID, costo_actual: Decimal, qty_in: Decimal, cost_in: Decimal) -> Decimal:
    # Stock global actual antes de aplicar la entrada (suma de todos los almacenes)
    # Endurecimiento: bloqueamos filas stock del producto para evitar carreras.
    stock_rows = db.query(models.Stock.cantidad).filter(
        models.Stock.producto_id == producto_id
    ).with_for_update().all()
    stock_actual = sum((Decimal(str(r[0] or 0)) for r in stock_rows), Decimal("0"))
    new_cost = _weighted_average_cost(
        stock_actual=stock_actual,
        costo_actual=Decimal(str(costo_actual or 0)),
        qty_in=Decimal(str(qty_in or 0)),
        cost_in=Decimal(str(cost_in or 0)),
    )
    return new_cost.quantize(Decimal("0.01"))


def _registrar_historial_precio_si_cambia(db: Session, producto: models.Producto, old_compra: Decimal, old_venta: Decimal, usuario_id: UUID):
    if Decimal(str(producto.precio_compra)) != Decimal(str(old_compra)) or Decimal(str(producto.precio_venta)) != Decimal(str(old_venta)):
        db.add(models.HistorialPrecio(
            producto_id=producto.id,
            precio_compra=producto.precio_compra,
            precio_venta=producto.precio_venta,
            usuario_id=usuario_id,
        ))

@router.post("/sucursales", response_model=schemas.Sucursal, status_code=status.HTTP_201_CREATED)
def crear_sucursal(sucursal: schemas.SucursalCreate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["sucursales"], "editar", "No autorizado: sucursales")
    assert_admin(current_user)
    data = sucursal.model_dump()
    data.pop('almacen_principal_id', None)
    db_sucursal = models.Sucursal(**data)
    db.add(db_sucursal)
    db.commit()
    db.refresh(db_sucursal)
    background_tasks.add_task(manager.broadcast, "sucursal_creada", {"sucursal_id": str(db_sucursal.id), "usuario_id": str(current_user.id)})
    return db_sucursal

@router.get("/sucursales", response_model=List[schemas.Sucursal])
def listar_sucursales(incluir_inactivos: bool = False, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["sucursales", "inventario", "ventas", "delivery"], "No autorizado: sucursales")
    query = db.query(models.Sucursal)
    if not is_admin(current_user):
        query = query.filter(models.Sucursal.id == require_user_sucursal(current_user))
    if not incluir_inactivos:
        query = query.filter(models.Sucursal.esta_activo == True)
    return query.all()

@router.get("/sucursales/{sucursal_id}", response_model=schemas.Sucursal)
def obtener_sucursal(sucursal_id: UUID, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["sucursales", "inventario"], "No autorizado: sucursales")
    assert_sucursal_access(current_user, sucursal_id)
    sucursal = db.query(models.Sucursal).filter(models.Sucursal.id == sucursal_id).first()
    if not sucursal:
        raise HTTPException(status_code=404, detail="Sucursal no encontrada")
    return sucursal

@router.put("/sucursales/{sucursal_id}", response_model=schemas.Sucursal)
def actualizar_sucursal(sucursal_id: UUID, sucursal: schemas.SucursalUpdate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["sucursales"], "editar", "No autorizado: editar")
    assert_admin(current_user)
    db_sucursal = db.query(models.Sucursal).filter(models.Sucursal.id == sucursal_id).first()
    if not db_sucursal:
        raise HTTPException(status_code=404, detail="Sucursal no encontrada")
    data = sucursal.model_dump(exclude_unset=True)
    if 'almacen_principal_id' in data:
        _validar_almacen_principal(db, sucursal_id, data['almacen_principal_id'])
    for key, value in data.items():
        setattr(db_sucursal, key, value)
    db.commit()
    db.refresh(db_sucursal)
    background_tasks.add_task(manager.broadcast, "sucursal_actualizada", {"sucursal_id": str(db_sucursal.id), "usuario_id": str(current_user.id)})
    return db_sucursal

@router.delete("/sucursales/{sucursal_id}", status_code=status.HTTP_204_NO_CONTENT)
def desactivar_sucursal(sucursal_id: UUID, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["sucursales"], "eliminar", "No autorizado: eliminar")
    assert_admin(current_user)
    db_sucursal = db.query(models.Sucursal).filter(models.Sucursal.id == sucursal_id).first()
    if not db_sucursal:
        raise HTTPException(status_code=404, detail="Sucursal no encontrada")
    db_sucursal.esta_activo = False
    db.commit()
    background_tasks.add_task(manager.broadcast, "sucursal_eliminada", {"sucursal_id": str(sucursal_id), "usuario_id": str(current_user.id)})
    return None

@router.post("/almacenes", response_model=schemas.Almacen, status_code=status.HTTP_201_CREATED)
def crear_almacen(almacen: schemas.AlmacenCreate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["sucursales"], "editar", "No autorizado: sucursales")
    assert_sucursal_access(current_user, almacen.sucursal_id)
    # Validar que la sucursal esté activa
    sucursal = db.query(models.Sucursal).filter(
        models.Sucursal.id == almacen.sucursal_id,
        models.Sucursal.esta_activo == True
    ).first()
    
    if not sucursal:
        raise HTTPException(status_code=400, detail="La sucursal seleccionada no está activa")
    
    db_almacen = models.Almacen(**almacen.model_dump())
    db.add(db_almacen)
    db.commit()
    db.refresh(db_almacen)
    if not sucursal.almacen_principal_id:
        sucursal.almacen_principal_id = db_almacen.id
        db.commit()
        background_tasks.add_task(manager.broadcast, "sucursal_actualizada", {"sucursal_id": str(sucursal.id), "usuario_id": str(current_user.id)})
    background_tasks.add_task(manager.broadcast, "almacen_creado", {"almacen_id": str(db_almacen.id), "sucursal_id": str(db_almacen.sucursal_id), "usuario_id": str(current_user.id)})
    return db_almacen

@router.get("/almacenes", response_model=List[schemas.AlmacenConSucursal])
def listar_almacenes(incluir_inactivos: bool = False, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["sucursales", "inventario", "ventas", "delivery"], "No autorizado: sucursales")
    query = db.query(models.Almacen)
    if not is_admin(current_user):
        query = query.filter(models.Almacen.sucursal_id == require_user_sucursal(current_user))
    if not incluir_inactivos:
        query = query.filter(models.Almacen.esta_activo == True)
    return query.all()

@router.get("/almacenes/{almacen_id}", response_model=schemas.Almacen)
def obtener_almacen(almacen_id: UUID, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["sucursales", "inventario"], "No autorizado: sucursales")
    assert_almacen_access(db, current_user, almacen_id)
    almacen = db.query(models.Almacen).filter(models.Almacen.id == almacen_id).first()
    if not almacen:
        raise HTTPException(status_code=404, detail="Almacén no encontrado")
    return almacen

@router.delete("/almacenes/{almacen_id}", status_code=status.HTTP_204_NO_CONTENT)
def desactivar_almacen(almacen_id: UUID, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["sucursales"], "eliminar", "No autorizado: eliminar")
    db_almacen = db.query(models.Almacen).filter(models.Almacen.id == almacen_id).first()
    if not db_almacen:
        raise HTTPException(status_code=404, detail="Almacén no encontrado")
    assert_almacen_access(db, current_user, almacen_id)
    principal = db.query(models.Sucursal).filter(
        models.Sucursal.id == db_almacen.sucursal_id,
        models.Sucursal.almacen_principal_id == almacen_id,
    ).first()
    if principal:
        principal.almacen_principal_id = None
    db_almacen.esta_activo = False
    db.commit()
    if principal:
        background_tasks.add_task(manager.broadcast, "sucursal_actualizada", {"sucursal_id": str(principal.id), "usuario_id": str(current_user.id)})
    background_tasks.add_task(manager.broadcast, "almacen_eliminado", {"almacen_id": str(almacen_id), "sucursal_id": str(db_almacen.sucursal_id), "usuario_id": str(current_user.id)})
    return None

@router.put("/almacenes/{almacen_id}", response_model=schemas.Almacen)
def actualizar_almacen(almacen_id: UUID, almacen: schemas.AlmacenUpdate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["sucursales"], "editar", "No autorizado: editar")
    db_almacen = db.query(models.Almacen).filter(models.Almacen.id == almacen_id).first()
    if not db_almacen:
        raise HTTPException(status_code=404, detail="Almacén no encontrado")
    assert_almacen_access(db, current_user, almacen_id)

    data = almacen.model_dump(exclude_unset=True)
    limpiar_principal = data.get('esta_activo') is False or (data.get('sucursal_id') and data['sucursal_id'] != db_almacen.sucursal_id)
    principal_actualizada = _limpiar_almacen_principal_si_corresponde(db, almacen_id) if limpiar_principal else None
    
    # Si se está actualizando la sucursal, validar que esté activa
    if almacen.sucursal_id is not None:
        assert_sucursal_access(current_user, almacen.sucursal_id)
        sucursal = db.query(models.Sucursal).filter(
            models.Sucursal.id == almacen.sucursal_id,
            models.Sucursal.esta_activo == True
        ).first()
        
        if not sucursal:
            raise HTTPException(status_code=400, detail="La sucursal seleccionada no está activa")
    
    for key, value in data.items():
        setattr(db_almacen, key, value)
    db.commit()
    db.refresh(db_almacen)
    if principal_actualizada:
        background_tasks.add_task(manager.broadcast, "sucursal_actualizada", {"sucursal_id": str(principal_actualizada.id), "usuario_id": str(current_user.id)})
    background_tasks.add_task(manager.broadcast, "almacen_actualizado", {"almacen_id": str(db_almacen.id), "sucursal_id": str(db_almacen.sucursal_id), "usuario_id": str(current_user.id)})
    return db_almacen

@router.post("/categorias", response_model=schemas.Categoria, status_code=status.HTTP_201_CREATED)
def crear_categoria(categoria: schemas.CategoriaCreate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["inventario"], "editar", "No autorizado: editar")
    data = categoria.model_dump()
    data['tipo_uso'] = _validate_categoria_tipo_uso(data.get('tipo_uso'))
    _apply_categoria_rules(data)
    db_categoria = models.Categoria(**data)
    db.add(db_categoria)
    db.commit()
    db.refresh(db_categoria)
    background_tasks.add_task(manager.broadcast, "categoria_creada", {"categoria_id": str(db_categoria.id), "usuario_id": str(current_user.id)})
    return db_categoria

@router.delete("/categorias/{categoria_id}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_categoria(categoria_id: UUID, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["inventario"], "eliminar", "No autorizado: eliminar")
    db_categoria = db.query(models.Categoria).filter(models.Categoria.id == categoria_id).first()
    if not db_categoria:
        raise HTTPException(status_code=404, detail="Categoría no encontrada")
    
    # Check for associated products
    productos = db.query(models.Producto).filter(models.Producto.categoria_id == categoria_id).first()
    if productos:
        raise HTTPException(status_code=400, detail="No se puede eliminar esta categoría porque tiene productos asociados. Reasigne los productos a otra categoría primero.")
    
    db.delete(db_categoria)
    db.commit()
    background_tasks.add_task(manager.broadcast, "categoria_eliminada", {"categoria_id": str(categoria_id), "usuario_id": str(current_user.id)})
    return None

@router.get("/categorias", response_model=List[schemas.Categoria])
def listar_categorias(db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["inventario", "ventas", "delivery"], "No autorizado: inventario")
    return db.query(models.Categoria).all()

@router.get("/categorias/{categoria_id}", response_model=schemas.Categoria)
def obtener_categoria(categoria_id: UUID, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["inventario"], "No autorizado: inventario")
    categoria = db.query(models.Categoria).filter(models.Categoria.id == categoria_id).first()
    if not categoria:
        raise HTTPException(status_code=404, detail="Categoría no encontrada")
    return categoria

@router.put("/categorias/{categoria_id}", response_model=schemas.Categoria)
def actualizar_categoria(categoria_id: UUID, categoria: schemas.CategoriaBase, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["inventario"], "editar", "No autorizado: editar")
    db_categoria = db.query(models.Categoria).filter(models.Categoria.id == categoria_id).first()
    if not db_categoria:
        raise HTTPException(status_code=404, detail="Categoría no encontrada")
    
    data = categoria.model_dump(exclude_unset=True)
    if 'tipo_uso' in data:
        data['tipo_uso'] = _validate_categoria_tipo_uso(data.get('tipo_uso'))
    else:
        data['tipo_uso'] = db_categoria.tipo_uso
    _apply_categoria_rules(data)
    for key, value in data.items():
        setattr(db_categoria, key, value)
    
    db.commit()
    db.refresh(db_categoria)
    background_tasks.add_task(manager.broadcast, "categoria_actualizada", {"categoria_id": str(db_categoria.id), "usuario_id": str(current_user.id)})
    return db_categoria

@router.post("/proveedores", response_model=schemas.Proveedor, status_code=status.HTTP_201_CREATED)
def crear_proveedor(proveedor: schemas.ProveedorCreate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["personas", "inventario"], "editar", "No autorizado: editar")
    db_proveedor = models.Proveedor(**proveedor.model_dump())
    db.add(db_proveedor)
    db.commit()
    db.refresh(db_proveedor)
    background_tasks.add_task(manager.broadcast, "proveedor_creado", {"proveedor_id": str(db_proveedor.id), "usuario_id": str(current_user.id)})
    return db_proveedor

@router.get("/proveedores", response_model=List[schemas.Proveedor])
def listar_proveedores(incluir_inactivos: bool = False, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["personas", "inventario"], "No autorizado: inventario")
    query = db.query(models.Proveedor)
    if not incluir_inactivos:
        query = query.filter(models.Proveedor.esta_activo == True)
    return query.all()

@router.get("/proveedores/{proveedor_id}", response_model=schemas.Proveedor)
def obtener_proveedor(proveedor_id: UUID, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["personas", "inventario"], "No autorizado: inventario")
    proveedor = db.query(models.Proveedor).filter(models.Proveedor.id == proveedor_id).first()
    if not proveedor:
        raise HTTPException(status_code=404, detail="Proveedor no encontrado")
    return proveedor

@router.put("/proveedores/{proveedor_id}", response_model=schemas.Proveedor)
def actualizar_proveedor(proveedor_id: UUID, proveedor: schemas.ProveedorUpdate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["personas", "inventario"], "editar", "No autorizado: editar")
    db_proveedor = db.query(models.Proveedor).filter(models.Proveedor.id == proveedor_id).first()
    if not db_proveedor:
        raise HTTPException(status_code=404, detail="Proveedor no encontrado")

    for key, value in proveedor.model_dump(exclude_unset=True).items():
        setattr(db_proveedor, key, value)

    db.commit()
    db.refresh(db_proveedor)
    background_tasks.add_task(manager.broadcast, "proveedor_actualizado", {"proveedor_id": str(db_proveedor.id), "usuario_id": str(current_user.id)})
    return db_proveedor

@router.delete("/proveedores/{proveedor_id}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_proveedor(proveedor_id: UUID, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["personas", "inventario"], "eliminar", "No autorizado: eliminar")
    db_proveedor = db.query(models.Proveedor).filter(models.Proveedor.id == proveedor_id).first()
    if not db_proveedor:
        raise HTTPException(status_code=404, detail="Proveedor no encontrado")

    tiene_productos = db.query(models.Producto).filter(
        models.Producto.proveedor_id == proveedor_id,
        models.Producto.esta_activo == True
    ).first()
    if tiene_productos:
        raise HTTPException(status_code=400, detail="No se puede eliminar un proveedor con productos activos asociados")

    db_proveedor.esta_activo = False
    db.commit()
    background_tasks.add_task(manager.broadcast, "proveedor_eliminado", {"proveedor_id": str(proveedor_id), "usuario_id": str(current_user.id)})
    return None


@router.patch("/proveedores/{proveedor_id}/toggle-activo", response_model=schemas.Proveedor)
def toggle_activo_proveedor(proveedor_id: UUID, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["personas", "inventario"], "editar", "No autorizado: editar")
    db_proveedor = db.query(models.Proveedor).filter(models.Proveedor.id == proveedor_id).first()
    if not db_proveedor:
        raise HTTPException(status_code=404, detail="Proveedor no encontrado")

    if db_proveedor.esta_activo:
        tiene_productos = db.query(models.Producto).filter(
            models.Producto.proveedor_id == proveedor_id,
            models.Producto.esta_activo == True
        ).first()
        if tiene_productos:
            raise HTTPException(status_code=400, detail="No se puede desactivar un proveedor con productos activos asociados")

    db_proveedor.esta_activo = not db_proveedor.esta_activo
    db.commit()
    db.refresh(db_proveedor)
    background_tasks.add_task(manager.broadcast, "proveedor_actualizado", {"proveedor_id": str(db_proveedor.id), "esta_activo": db_proveedor.esta_activo, "usuario_id": str(current_user.id)})
    return db_proveedor

@router.post("/productos", response_model=schemas.Producto, status_code=status.HTTP_201_CREATED)
def crear_producto(producto: schemas.ProductoCreate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["inventario"], "editar", "No autorizado: inventario")
    existente = db.query(models.Producto).filter(models.Producto.codigo == producto.codigo).first()
    if existente:
        raise HTTPException(status_code=400, detail="Código de producto ya existe")
    
    data = producto.model_dump()
    componentes = data.pop('componentes_venta', [])
    data['unidad'] = _normalizar_unidad(data.get('unidad'))
    data['unidad_venta'] = _normalizar_unidad(data.get('unidad_venta'))
    data['equivalencia_litros'] = _validate_equivalencia_litros(data.get('equivalencia_litros'))
    data['factor_conversion'] = _validate_factor_conversion(data.get('factor_conversion')) if data.get('usa_conversion') else Decimal('1')
    _apply_categoria_producto_rules(db, data)
    
    db_producto = models.Producto(**data)
    db.add(db_producto)
    db.flush()
    _sync_componentes_venta(db, db_producto.id, componentes)
    db.commit()
    db.refresh(db_producto)
    background_tasks.add_task(manager.broadcast, "producto_creado", {"producto_id": str(db_producto.id), "usuario_id": str(current_user.id)})
    return db_producto

@router.post("/productos/importar")
def importar_productos_excel(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)):

    _require_module_action(current_user, ["inventario"], "editar", "No autorizado: editar")
    
    if not file.filename.endswith('.xlsx'):
        raise HTTPException(status_code=400, detail="El archivo debe ser .xlsx")
    if file.size and file.size > EXCEL_MAX_BYTES:
        raise HTTPException(status_code=413, detail="El Excel es demasiado grande (máx. 10 MB)")
    
    try:
        contents = file.file.read()
        if len(contents) > EXCEL_MAX_BYTES:
            raise HTTPException(status_code=413, detail="El Excel es demasiado grande (máx. 10 MB)")
        workbook = load_workbook(io.BytesIO(contents))
        sheet = workbook.active
        
        headers = [cell.value for cell in sheet[1]]
        required = ['codigo', 'nombre']
        for req in required:
            if req not in headers:
                raise HTTPException(status_code=400, detail=f"Falta columna requerida: {req}")
        
        resultados = []
        actualizados = []
        errores = []
        
        for row_num, row in enumerate(sheet.iter_rows(min_row=2, values_only=True), start=2):
            if not row[0] and not row[1]:
                continue

            data = {}

            idx = headers.index('codigo')
            data['codigo'] = str(row[idx]) if idx < len(row) else ''
            idx = headers.index('nombre')
            data['nombre'] = str(row[idx]) if idx < len(row) else ''

            if not data['codigo'] or not data['nombre']:
                errores.append(f"Fila {row_num}: Código o nombre vacío")
                continue
            
            idx = headers.index('categoria') if 'categoria' in headers else -1
            data['categoria_id'] = None
            if idx >= 0 and idx < len(row) and row[idx]:
                cat_nombre = str(row[idx])
                cat = db.query(models.Categoria).filter(models.Categoria.nombre == cat_nombre).first()
                if cat:
                    data['categoria_id'] = cat.id
            
            idx = headers.index('proveedor') if 'proveedor' in headers else -1
            data['proveedor_id'] = None
            if idx >= 0 and idx < len(row) and row[idx]:
                prov_nombre = str(row[idx])
                prov = db.query(models.Proveedor).filter(models.Proveedor.nombre == prov_nombre).first()
                if prov:
                    data['proveedor_id'] = prov.id
            
            # Numericos opcionales: si viene vacio, no forzar a 0 (evita sobreescrituras accidentales)
            for col in ['precio_compra', 'precio_venta', 'stock_minimo', 'equivalencia_litros', 'precio_venta_minimo', 'margen_minimo_porcentaje']:
                idx = headers.index(col) if col in headers else -1
                data[col] = None
                if idx >= 0 and idx < len(row) and row[idx] is not None and str(row[idx]).strip() != '':
                    try:
                        data[col] = float(row[idx])
                    except:
                        data[col] = None

            # controlar_stock opcional (True/False)
            idx = headers.index('controlar_stock') if 'controlar_stock' in headers else -1
            data['controlar_stock'] = None
            if idx >= 0 and idx < len(row) and row[idx] is not None and str(row[idx]).strip() != '':
                try:
                    data['controlar_stock'] = _parse_bool_optional(row[idx])
                except HTTPException as exc:
                    errores.append(f"Fila {row_num}: controlar_stock - {exc.detail}")
                    continue

            idx = headers.index('unidad') if 'unidad' in headers else -1
            data['unidad'] = 'unidad'
            if idx >= 0 and idx < len(row) and row[idx]:
                try:
                    data['unidad'] = _normalizar_unidad(row[idx])
                except HTTPException as exc:
                    errores.append(f"Fila {row_num}: unidad - {exc.detail}")
                    continue

            idx = headers.index('usa_conversion') if 'usa_conversion' in headers else -1
            data['usa_conversion'] = False
            if idx >= 0 and idx < len(row) and row[idx] is not None and str(row[idx]).strip() != '':
                try:
                    data['usa_conversion'] = bool(_parse_bool_optional(row[idx]))
                except HTTPException as exc:
                    errores.append(f"Fila {row_num}: usa_conversion - {exc.detail}")
                    continue

            idx = headers.index('unidad_venta') if 'unidad_venta' in headers else -1
            data['unidad_venta'] = 'unidad'
            if idx >= 0 and idx < len(row) and row[idx]:
                try:
                    data['unidad_venta'] = _normalizar_unidad(row[idx])
                except HTTPException as exc:
                    errores.append(f"Fila {row_num}: unidad_venta - {exc.detail}")
                    continue

            idx = headers.index('factor_conversion') if 'factor_conversion' in headers else -1
            data['factor_conversion'] = 1.0
            if idx >= 0 and idx < len(row) and row[idx] is not None and str(row[idx]).strip() != '':
                try:
                    data['factor_conversion'] = float(row[idx])
                except Exception:
                    errores.append(f"Fila {row_num}: factor_conversion inválido")
                    continue
            
            idx = headers.index('color') if 'color' in headers else -1
            data['color'] = '#E8000E'
            if idx >= 0 and idx < len(row) and row[idx]:
                data['color'] = str(row[idx])
            
            # Defaults seguros
            precio_compra = data['precio_compra'] if data.get('precio_compra') is not None else 0
            precio_venta = data['precio_venta'] if data.get('precio_venta') is not None else 0
            stock_minimo = data['stock_minimo'] if data.get('stock_minimo') is not None else 0
            equivalencia_litros = data['equivalencia_litros'] if data.get('equivalencia_litros') is not None else None
            precio_venta_minimo = data.get('precio_venta_minimo')  # None = sin piso
            margen_minimo = data['margen_minimo_porcentaje'] if data.get('margen_minimo_porcentaje') is not None else 0
            if not data['usa_conversion']:
                data['unidad_venta'] = 'unidad'
                data['factor_conversion'] = 1.0
            try:
                equivalencia_litros = _validate_equivalencia_litros(equivalencia_litros)
                data['factor_conversion'] = _validate_factor_conversion(data['factor_conversion'])
                data['equivalencia_litros'] = equivalencia_litros
                _apply_categoria_producto_rules(db, data)
                equivalencia_litros = data['equivalencia_litros']
            except HTTPException as exc:
                errores.append(f"Fila {row_num}: {exc.detail}")
                continue

            existente = db.query(models.Producto).filter(models.Producto.codigo == data['codigo']).first()
            if existente:
                precio_compra_anterior = float(existente.precio_compra or 0)
                precio_venta_anterior = float(existente.precio_venta or 0)

                existente.nombre = data['nombre']
                existente.categoria_id = data.get('categoria_id')
                existente.proveedor_id = data.get('proveedor_id')
                existente.precio_compra = precio_compra
                existente.precio_venta = precio_venta
                existente.unidad = data['unidad']
                existente.stock_minimo = stock_minimo
                existente.equivalencia_litros = equivalencia_litros
                existente.usa_conversion = data['usa_conversion']
                existente.unidad_venta = data['unidad_venta'] if data['usa_conversion'] else 'unidad'
                existente.factor_conversion = data['factor_conversion'] if data['usa_conversion'] else 1
                existente.controlar_stock = data['controlar_stock'] if data['controlar_stock'] is not None else existente.controlar_stock
                existente.color = data['color']
                # Solo tocar pisos de precio si la plantilla trae las columnas (no borrar con plantillas viejas)
                if 'precio_venta_minimo' in headers:
                    existente.precio_venta_minimo = precio_venta_minimo
                if 'margen_minimo_porcentaje' in headers:
                    existente.margen_minimo_porcentaje = margen_minimo

                if precio_compra_anterior != float(precio_compra) or precio_venta_anterior != float(precio_venta):
                    db.add(models.HistorialPrecio(
                        producto_id=existente.id,
                        precio_compra=precio_compra,
                        precio_venta=precio_venta,
                        usuario_id=current_user.id,
                    ))
                actualizados.append(data['codigo'])
            else:
                nuevo = models.Producto(
                    codigo=data['codigo'],
                    nombre=data['nombre'],
                    categoria_id=data.get('categoria_id'),
                    proveedor_id=data.get('proveedor_id'),
                    precio_compra=precio_compra,
                    precio_venta=precio_venta,
                    unidad=data['unidad'],
                    stock_minimo=stock_minimo,
                    equivalencia_litros=equivalencia_litros,
                    usa_conversion=data['usa_conversion'],
                    unidad_venta=data['unidad_venta'] if data['usa_conversion'] else 'unidad',
                    factor_conversion=data['factor_conversion'] if data['usa_conversion'] else 1,
                    controlar_stock=data['controlar_stock'],
                    color=data['color'],
                    precio_venta_minimo=precio_venta_minimo,
                    margen_minimo_porcentaje=margen_minimo,
                )
                db.add(nuevo)
                db.flush()

                if (precio_compra != 0) or (precio_venta != 0):
                    db.add(models.HistorialPrecio(
                        producto_id=nuevo.id,
                        precio_compra=precio_compra,
                        precio_venta=precio_venta,
                        usuario_id=current_user.id,
                    ))
                resultados.append(data['codigo'])
        
        db.commit()
        background_tasks.add_task(manager.broadcast, "productos_importados", {"creados": len(resultados), "actualizados": len(actualizados), "usuario_id": str(current_user.id)})
        if actualizados:
            background_tasks.add_task(manager.broadcast, "precios_actualizados", {"tipo": "importacion", "usuario_id": str(current_user.id)})
        
        return {
            "success": True,
            "creados": len(resultados),
            "actualizados": len(actualizados),
            "errores": errores[:20]
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error procesando archivo: {str(e)}")

@router.get("/productos/plantilla")
def descargar_plantilla(db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_perm(current_user, "inventario", "No autorizado: inventario")
    wb = Workbook()
    ws = wb.active
    ws.title = "Productos"
    
    headers = ['codigo', 'nombre', 'categoria', 'proveedor', 'precio_compra', 'precio_venta', 'stock_minimo', 'unidad', 'equivalencia_litros', 'usa_conversion', 'unidad_venta', 'factor_conversion', 'color', 'precio_venta_minimo', 'margen_minimo_porcentaje']
    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="2563EB", end_color="2563EB", fill_type="solid")
    header_align = Alignment(horizontal="center")

    for col, header in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col, value=header)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = header_align

    example_data = [
        ['PREP-001', 'Preparado poliester', 'Preparados', 'Sherwin', 0.00, 85.00, 0, 'litro', 1.0, False, 'unidad', 1, '#10B981', None, 0],
        ['BASE-001', 'Base blanca galón', 'Bases', 'Sherwin', 62.00, 85.00, 4, 'unidad', 3.6, False, 'unidad', 1, '#2563EB', 70.00, 10],
        ['LIJA-001', 'Lija por rollo', 'Lijas', 'Proveedor', 300.00, 450.00, 1, 'unidad', 1.0, True, 'metro', 50, '#111827', None, 0],
    ]
    
    for row_idx, row_data in enumerate(example_data, 2):
        for col_idx, value in enumerate(row_data, 1):
            ws.cell(row=row_idx, column=col_idx, value=value)
    
    for col in range(1, len(headers) + 1):
        ws.column_dimensions[chr(64 + col)].width = 20
    
    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    
    return StreamingResponse(
        buffer,
        media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        headers={'Content-Disposition': 'attachment; filename=plantilla_productos.xlsx'}
    )


@router.post("/productos/{producto_id}/generar-barras")
def generar_codigo_barras(producto_id: UUID, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["inventario"], "No autorizado: inventario")

    producto = db.query(models.Producto).filter(models.Producto.id == producto_id).first()
    if not producto:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    if not producto.codigo:
        raise HTTPException(status_code=400, detail="El producto no tiene código interno asignado")

    if producto.codigo_barras:
        return {"codigo_barras": producto.codigo_barras}

    producto.codigo_barras = producto.codigo.strip()
    db.commit()
    background_tasks.add_task(manager.broadcast, "producto_actualizado", {"producto_id": str(producto.id), "usuario_id": str(current_user.id)})
    return {"codigo_barras": producto.codigo_barras}


@router.get("/productos/exportar")
def exportar_productos_excel(db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["inventario", "ventas", "delivery"], "No autorizado: inventario")

    wb = Workbook()
    ws = wb.active
    ws.title = "Productos"

    headers = ['codigo', 'nombre', 'categoria', 'proveedor', 'precio_compra', 'precio_venta', 'stock_minimo', 'unidad', 'equivalencia_litros', 'usa_conversion', 'unidad_venta', 'factor_conversion', 'color', 'precio_venta_minimo', 'margen_minimo_porcentaje']
    for col, header in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col, value=header)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill(start_color="2563EB", end_color="2563EB", fill_type="solid")
        cell.alignment = Alignment(horizontal="center")

    productos = db.query(models.Producto).options(
        joinedload(models.Producto.categoria),
        joinedload(models.Producto.proveedor),
    ).order_by(models.Producto.nombre.asc()).all()

    for row_idx, p in enumerate(productos, 2):
        values = [
            p.codigo,
            p.nombre,
            p.categoria.nombre if p.categoria else '',
            p.proveedor.nombre if getattr(p, 'proveedor', None) else '',
            float(p.precio_compra or 0),
            float(p.precio_venta or 0),
            float(p.stock_minimo or 0),
            p.unidad or '',
            float(p.equivalencia_litros) if p.equivalencia_litros is not None else '',
            bool(p.usa_conversion),
            p.unidad_venta or 'unidad',
            float(p.factor_conversion or 1),
            p.color or '#E8000E',
            float(p.precio_venta_minimo) if p.precio_venta_minimo is not None else '',
            float(p.margen_minimo_porcentaje or 0),
        ]
        for col_idx, value in enumerate(values, 1):
            ws.cell(row=row_idx, column=col_idx, value=value)

    for col in range(1, len(headers) + 1):
        ws.column_dimensions[chr(64 + col)].width = 20

    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)

    return StreamingResponse(
        buffer,
        media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        headers={'Content-Disposition': 'attachment; filename=productos.xlsx'}
    )

@router.get("/productos", response_model=List[schemas.Producto])
def listar_productos(skip: int = 0, limit: int = 500, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["inventario", "ventas", "delivery"], "No autorizado: inventario")
    return db.query(models.Producto).options(
        joinedload(models.Producto.categoria),
        joinedload(models.Producto.componentes_venta).joinedload(models.ProductoComponenteVenta.producto_componente),
    ).filter(
        models.Producto.esta_activo == True
    ).order_by(models.Producto.creado_en.desc()).offset(skip).limit(limit).all()

@router.get("/productos/{producto_id}", response_model=schemas.Producto)
def obtener_producto(producto_id: UUID, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["inventario"], "No autorizado: inventario")
    producto = db.query(models.Producto).options(
        joinedload(models.Producto.componentes_venta).joinedload(models.ProductoComponenteVenta.producto_componente)
    ).filter(models.Producto.id == producto_id).first()
    if not producto:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    return producto

@router.post("/productos/{producto_id}/imagen")
def subir_imagen_producto(
    producto_id: UUID,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_module_action(current_user, ["inventario"], "editar", "No autorizado: editar")
    producto = db.query(models.Producto).filter(models.Producto.id == producto_id).first()
    if not producto:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    
    if file.content_type not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(status_code=400, detail="Solo se permiten imágenes JPG, PNG o WebP")

    header = file.file.read(32)
    file.file.seek(0)
    ext = _detect_image_extension(header, file.content_type)
    if ext not in ALLOWED_IMAGE_TYPES.values():
        raise HTTPException(status_code=400, detail="El archivo no parece ser una imagen válida")

    filename = f"{producto_id}.{ext}"
    static_dir = os.path.join(os.path.dirname(__file__), "..", "..", "static", "productos")
    os.makedirs(static_dir, exist_ok=True)
    filepath = os.path.join(static_dir, filename)

    bytes_written = 0
    try:
        with open(filepath, "wb") as f:
            while chunk := file.file.read(1024 * 1024):
                bytes_written += len(chunk)
                if bytes_written > IMAGE_MAX_BYTES:
                    raise HTTPException(status_code=413, detail="La imagen es demasiado grande (máx. 5 MB)")
                f.write(chunk)
    except Exception:
        if os.path.exists(filepath):
            os.remove(filepath)
        raise
    
    imagen_url = f"/static/productos/{filename}"
    producto.imagen_url = imagen_url
    db.commit()
    background_tasks.add_task(manager.broadcast, "producto_actualizado", {"producto_id": str(producto.id), "usuario_id": str(current_user.id)})
    
    return {"imagen_url": imagen_url}

@router.put("/productos/{producto_id}", response_model=schemas.Producto)
def actualizar_producto(producto_id: UUID, producto: schemas.ProductoUpdate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["inventario"], "editar", "No autorizado: editar")
    db_producto = db.query(models.Producto).filter(models.Producto.id == producto_id).first()
    if not db_producto:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    
    # Guardar en historial si cambia precio
    data = producto.model_dump(exclude_unset=True)
    componentes = data.pop('componentes_venta', None)
    if 'unidad' in data:
        data['unidad'] = _normalizar_unidad(data.get('unidad'))
    if 'unidad_venta' in data:
        data['unidad_venta'] = _normalizar_unidad(data.get('unidad_venta'))
    if 'equivalencia_litros' in data:
        data['equivalencia_litros'] = _validate_equivalencia_litros(data.get('equivalencia_litros'))
    if 'factor_conversion' in data:
        data['factor_conversion'] = _validate_factor_conversion(data.get('factor_conversion'))

    _apply_categoria_producto_rules(db, data, db_producto)
    if 'precio_venta' in data and data['precio_venta'] != db_producto.precio_venta:
        historial = models.HistorialPrecio(
            producto_id=producto_id,
            precio_venta=data['precio_venta'],
            precio_compra=data.get('precio_compra', db_producto.precio_compra),
            usuario_id=current_user.id
        )
        db.add(historial)
    elif 'precio_compra' in data and data['precio_compra'] != db_producto.precio_compra:
        historial = models.HistorialPrecio(
            producto_id=producto_id,
            precio_venta=db_producto.precio_venta,
            precio_compra=data['precio_compra'],
            usuario_id=current_user.id
        )
        db.add(historial)
    
    for key, value in data.items():
        setattr(db_producto, key, value)
    _sync_componentes_venta(db, producto_id, componentes)
    db.commit()
    db.refresh(db_producto)
    background_tasks.add_task(manager.broadcast, "producto_actualizado", {"producto_id": str(db_producto.id), "usuario_id": str(current_user.id)})
    if 'precio_venta' in data or 'precio_compra' in data or 'precio_venta_minimo' in data or 'margen_minimo_porcentaje' in data:
        background_tasks.add_task(manager.broadcast, "precios_actualizados", {"tipo": "producto", "producto_id": str(db_producto.id), "usuario_id": str(current_user.id)})
    return db_producto

@router.delete("/productos/{producto_id}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_producto(producto_id: UUID, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["inventario"], "eliminar", "No autorizado: eliminar")
    db_producto = db.query(models.Producto).filter(models.Producto.id == producto_id).first()
    if not db_producto:
        raise HTTPException(status_code=404, detail="Producto no encontrado")

    # Validación 1: Verificar stock existente (bloqueo duro)
    stocks = db.query(models.Stock).filter(models.Stock.producto_id == producto_id).all()
    stock_total = sum(float(s.cantidad) for s in stocks)
    if stock_total > 0:
        raise HTTPException(
            status_code=400,
            detail="No se puede desactivar un producto con stock existente. Ajuste el stock a 0 antes de proceder."
        )

    # Validación 2: Verificar si hay historial
    tiene_movimientos = db.query(models.MovimientoStock).filter(models.MovimientoStock.producto_id == producto_id).first()
    tiene_transferencias = db.query(models.DetalleTransferencia).filter(models.DetalleTransferencia.producto_id == producto_id).first()
    tiene_historial_precios = db.query(models.HistorialPrecio).filter(models.HistorialPrecio.producto_id == producto_id).first()

    # Si hay cualquier tipo de historial → Soft Delete
    if tiene_movimientos or tiene_transferencias or tiene_historial_precios:
        db_producto.esta_activo = False
        db.commit()
        background_tasks.add_task(manager.broadcast, "producto_eliminado", {"producto_id": str(producto_id), "usuario_id": str(current_user.id)})
        return None

    # Si no hay historial → Hard Delete (producto creado por error)
    for stock in stocks:
        db.delete(stock)
    db.delete(db_producto)
    db.commit()
    background_tasks.add_task(manager.broadcast, "producto_eliminado", {"producto_id": str(producto_id), "usuario_id": str(current_user.id)})
    return None


@router.post("/productos/actualizar-precios")
def actualizar_precios_batch(
    data: schemas.ActualizarPreciosRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_module_action(current_user, ["inventario"], "editar", "No autorizado: editar")
    pct = data.aplicar_porcentaje
    actualizados = 0
    errores = []

    producto_ids = [item.producto_id for item in data.items]
    productos = db.query(models.Producto).filter(models.Producto.id.in_(producto_ids)).all()
    productos_map = {p.id: p for p in productos}

    for item in data.items:
        p = productos_map.get(item.producto_id)
        if not p:
            errores.append(f"Producto {item.producto_id} no encontrado")
            continue

        old_compra = Decimal(str(p.precio_compra))
        old_venta = Decimal(str(p.precio_venta))

        if pct is not None and pct != 0:
            factor = Decimal("1") + (Decimal(str(pct)) / Decimal("100"))
            if item.precio_venta is not None:
                p.precio_venta = (Decimal(str(item.precio_venta)) * factor).quantize(Decimal("0.01"))
            else:
                p.precio_venta = (old_venta * factor).quantize(Decimal("0.01"))
            if item.precio_venta_minimo is not None:
                p.precio_venta_minimo = (Decimal(str(item.precio_venta_minimo)) * factor).quantize(Decimal("0.01"))
            if item.margen_minimo_porcentaje is not None:
                p.margen_minimo_porcentaje = (Decimal(str(item.margen_minimo_porcentaje)) * factor).quantize(Decimal("0.01"))
        else:
            if item.precio_venta is not None:
                p.precio_venta = Decimal(str(item.precio_venta))
            if item.precio_venta_minimo is not None:
                p.precio_venta_minimo = Decimal(str(item.precio_venta_minimo))
            if item.margen_minimo_porcentaje is not None:
                p.margen_minimo_porcentaje = Decimal(str(item.margen_minimo_porcentaje))

        if Decimal(str(p.precio_compra)) != old_compra or Decimal(str(p.precio_venta)) != old_venta:
            db.add(models.HistorialPrecio(
                producto_id=p.id,
                precio_compra=p.precio_compra,
                precio_venta=p.precio_venta,
                usuario_id=current_user.id,
            ))
        actualizados += 1

    db.commit()
    background_tasks.add_task(manager.broadcast, "precios_actualizados", {"tipo": "batch", "actualizados": actualizados, "usuario_id": str(current_user.id)})
    background_tasks.add_task(manager.broadcast, "producto_actualizado", {"tipo": "batch", "actualizados": actualizados, "usuario_id": str(current_user.id)})
    return {"actualizados": actualizados, "errores": errores}


@router.get("/stock", response_model=List[schemas.Stock])
def listar_stock(almacen_id: UUID = None, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["inventario"], "No autorizado: inventario")
    query = db.query(models.Stock)
    if almacen_id:
        assert_almacen_access(db, current_user, almacen_id)
        query = query.filter(models.Stock.almacen_id == almacen_id)
    elif not is_admin(current_user):
        query = query.filter(models.Stock.almacen_id.in_(get_allowed_almacen_ids(db, current_user)))
    return query.all()

@router.get("/stock/detallado")
def listar_stock_detallado(almacen_id: UUID = None, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["inventario", "ventas", "delivery"], "No autorizado: inventario")
    q = (
        db.query(models.Stock, models.Producto, models.Almacen, models.Sucursal, models.Categoria)
        .join(models.Producto, models.Producto.id == models.Stock.producto_id)
        .join(models.Almacen, models.Almacen.id == models.Stock.almacen_id)
        .join(models.Sucursal, models.Sucursal.id == models.Almacen.sucursal_id)
        .outerjoin(models.Categoria, models.Categoria.id == models.Producto.categoria_id)
    )
    if almacen_id:
        assert_almacen_access(db, current_user, almacen_id)
        q = q.filter(models.Stock.almacen_id == almacen_id)
    elif not is_admin(current_user):
        q = q.filter(models.Stock.almacen_id.in_(get_allowed_almacen_ids(db, current_user)))

    ult_mov_rows = db.query(
        models.MovimientoStock.producto_id,
        models.MovimientoStock.almacen_id,
        func.max(models.MovimientoStock.creado_en).label("ultimo_en"),
    ).filter(models.MovimientoStock.anulado == False).group_by(
        models.MovimientoStock.producto_id,
        models.MovimientoStock.almacen_id,
    ).all()
    ult_mov_map = {(r.producto_id, r.almacen_id): r.ultimo_en for r in ult_mov_rows}

    resultados = []
    for stock, producto, almacen, sucursal, categoria in q.all():
        ultimo_en = ult_mov_map.get((stock.producto_id, stock.almacen_id))
        ignorada = bool(stock.alerta_ignorada)
        oculta_efectiva = ignorada and (stock.alerta_ignorada_en is not None) and (
            ultimo_en is None or stock.alerta_ignorada_en >= ultimo_en
        )
        resultados.append({
            "id": str(stock.id),
            "producto_id": str(stock.producto_id),
            "producto": producto.nombre if producto else "Sin nombre",
            "codigo": producto.codigo if producto else "",
            "codigo_barras": producto.codigo_barras if producto else "",
            "categoria": categoria.nombre if categoria else "(Sin categoría)",
            "categoria_id": str(producto.categoria_id) if producto and producto.categoria_id else None,
            "color": getattr(producto, 'color', None) if producto else None,
            "almacen_id": str(stock.almacen_id),
            "almacen": almacen.nombre if almacen else "Sin almacén",
            "sucursal": sucursal.nombre if sucursal else "Sin sucursal",
            "cantidad": float(stock.cantidad) if stock.cantidad else 0,
            "stock_minimo": float(producto.stock_minimo) if producto and producto.stock_minimo else 0,
            "unidad": producto.unidad if producto else "unidad",
            "precio_venta": float(producto.precio_venta) if producto else 0,
            "precio_compra": float(producto.precio_compra) if producto and producto.precio_compra else 0,
            "alerta_ignorada": ignorada,
            "alerta_ignorada_en": stock.alerta_ignorada_en.isoformat() if stock.alerta_ignorada_en else None,
            "alerta_oculta_efectiva": oculta_efectiva,
        })

    # Orden estable por categoria -> producto -> almacen
    resultados.sort(key=lambda r: ((r.get('categoria') or ''), (r.get('producto') or ''), (r.get('almacen') or '')))
    return resultados


@router.get("/stock/exportar")
def exportar_stock_excel(almacen_id: UUID = None, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_perm(current_user, "inventario", "No autorizado: inventario")
    if almacen_id:
        assert_almacen_access(db, current_user, almacen_id)
    # Usa el endpoint /stock/detallado para obtener datos enriquecidos
    data = listar_stock_detallado(almacen_id=almacen_id, db=db, current_user=current_user)

    wb = Workbook()
    ws = wb.active
    ws.title = "Stock"

    headers = ['categoria', 'producto', 'codigo', 'sucursal', 'almacen', 'cantidad', 'unidad', 'stock_minimo', 'precio_venta']
    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="111827", end_color="111827", fill_type="solid")
    header_align = Alignment(horizontal="center")

    for col, header in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col, value=header)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = header_align

    for row_idx, r in enumerate(data, 2):
        ws.cell(row=row_idx, column=1, value=r.get('categoria') or '')
        ws.cell(row=row_idx, column=2, value=r.get('producto') or '')
        ws.cell(row=row_idx, column=3, value=r.get('codigo') or '')
        ws.cell(row=row_idx, column=4, value=r.get('sucursal') or '')
        ws.cell(row=row_idx, column=5, value=r.get('almacen') or '')
        ws.cell(row=row_idx, column=6, value=float(r.get('cantidad') or 0))
        ws.cell(row=row_idx, column=7, value=r.get('unidad') or '')
        ws.cell(row=row_idx, column=8, value=float(r.get('stock_minimo') or 0))
        ws.cell(row=row_idx, column=9, value=float(r.get('precio_venta') or 0))

    for col in ws.columns:
        max_length = 0
        column = col[0].column_letter
        for cell in col:
            if cell.value is None:
                continue
            max_length = max(max_length, len(str(cell.value)))
        ws.column_dimensions[column].width = min(max_length + 2, 42)

    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)

    from fastapi.responses import Response
    return Response(
        content=buffer.getvalue(),
        media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        headers={'Content-Disposition': 'attachment; filename=stock.xlsx'}
    )

@router.post("/stock", response_model=schemas.Stock, status_code=status.HTTP_201_CREATED)
def crear_actualizar_stock(stock: schemas.StockBase, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["inventario", "operaciones"], "stock_ajustar", "No autorizado: stock")
    assert_almacen_access(db, current_user, stock.almacen_id)
    existente = db.query(models.Stock).filter(
        models.Stock.producto_id == stock.producto_id,
        models.Stock.almacen_id == stock.almacen_id
    ).first()
    if existente:
        existente.cantidad = stock.cantidad
        db.commit()
        db.refresh(existente)
        return existente
    db_stock = models.Stock(**stock.model_dump())
    db.add(db_stock)
    db.commit()
    db.refresh(db_stock)
    return db_stock

@router.put("/stock/{stock_id}", response_model=schemas.Stock)
def actualizar_stock(stock_id: UUID, stock: schemas.StockUpdate, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["inventario", "operaciones"], "stock_ajustar", "No autorizado: stock")
    db_stock = db.query(models.Stock).filter(models.Stock.id == stock_id).first()
    if not db_stock:
        raise HTTPException(status_code=404, detail="Stock no encontrado")
    assert_almacen_access(db, current_user, db_stock.almacen_id)
    db_stock.cantidad = stock.cantidad
    db.commit()
    db.refresh(db_stock)
    return db_stock

@router.post("/stock/{stock_id}/ignorar-alerta")
def ignorar_alerta_stock(stock_id: UUID, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["inventario"], "editar", "No autorizado: stock")
    db_stock = db.query(models.Stock).filter(models.Stock.id == stock_id).first()
    if not db_stock:
        raise HTTPException(status_code=404, detail="Stock no encontrado")
    assert_almacen_access(db, current_user, db_stock.almacen_id)
    db_stock.alerta_ignorada = True
    db_stock.alerta_ignorada_en = utc_now()
    db.commit()
    background_tasks.add_task(manager.broadcast, "stock_actualizado", {"stock_id": str(db_stock.id)})
    return {"ignorada": True, "stock_id": str(db_stock.id)}

@router.post("/stock/{stock_id}/restaurar-alerta")
def restaurar_alerta_stock(stock_id: UUID, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["inventario"], "editar", "No autorizado: stock")
    db_stock = db.query(models.Stock).filter(models.Stock.id == stock_id).first()
    if not db_stock:
        raise HTTPException(status_code=404, detail="Stock no encontrado")
    assert_almacen_access(db, current_user, db_stock.almacen_id)
    db_stock.alerta_ignorada = False
    db_stock.alerta_ignorada_en = None
    db.commit()
    background_tasks.add_task(manager.broadcast, "stock_actualizado", {"stock_id": str(db_stock.id)})
    return {"ignorada": False, "stock_id": str(db_stock.id)}

@router.post("/stock/alertas/restaurar-todas")
def restaurar_todas_alertas(background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["inventario"], "editar", "No autorizado: stock")
    q = db.query(models.Stock).filter(models.Stock.alerta_ignorada == True)
    if not is_admin(current_user):
        q = q.filter(models.Stock.almacen_id.in_(get_allowed_almacen_ids(db, current_user)))
    for s in q.all():
        s.alerta_ignorada = False
        s.alerta_ignorada_en = None
    db.commit()
    background_tasks.add_task(manager.broadcast, "stock_actualizado", {"restauradas": "todas"})
    return {"restauradas": True}

@router.post("/compras", response_model=schemas.Compra, status_code=status.HTTP_201_CREATED)
def crear_compra(compra: schemas.CompraCreate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["inventario"], "editar", "No autorizado: compras")
    assert_almacen_access(db, current_user, compra.almacen_id)
    db_compra = models.Compra(
        usuario_id=current_user.id,
        proveedor_id=compra.proveedor_id,
        almacen_id=compra.almacen_id,
        numero_factura=compra.numero_factura,
        total=compra.total
    )
    db.add(db_compra)
    db.flush()
    
    for detalle in compra.detalles:
        subtotal = detalle.cantidad * detalle.precio_unitario
        db_detalle = models.DetalleCompra(
            compra_id=db_compra.id,
            producto_id=detalle.producto_id,
            cantidad=detalle.cantidad,
            precio_unitario=detalle.precio_unitario,
            subtotal=subtotal
        )
        db.add(db_detalle)

        producto = db.query(models.Producto).filter(models.Producto.id == detalle.producto_id).first()
        if producto:
            # Promedio ponderado global por producto (producto.precio_compra es global, no por almacen)
            stock_actual = db.query(func.coalesce(func.sum(models.Stock.cantidad), 0)).filter(
                models.Stock.producto_id == detalle.producto_id
            ).scalar() or Decimal("0")
            stock_actual = Decimal(stock_actual)
            qty_in = Decimal(detalle.cantidad)
            cost_in = Decimal(detalle.precio_unitario)
            denom = stock_actual + qty_in
            if denom > 0:
                new_cost = (stock_actual * Decimal(producto.precio_compra) + qty_in * cost_in) / denom
                producto.precio_compra = new_cost.quantize(Decimal("0.01"))
            else:
                producto.precio_compra = cost_in

        db_stock_detalle = models.Stock(
            producto_id=detalle.producto_id,
            almacen_id=compra.almacen_id,
            cantidad=detalle.cantidad
        )
        existente = db.query(models.Stock).filter(
            models.Stock.producto_id == detalle.producto_id,
            models.Stock.almacen_id == compra.almacen_id
        ).first()
        if existente:
            existente.cantidad += detalle.cantidad
        else:
            db.add(db_stock_detalle)
    
    db.commit()
    db.refresh(db_compra)
    background_tasks.add_task(manager.broadcast, "stock_actualizado", {"tipo": "compra", "compra_id": str(db_compra.id)})
    return db_compra

@router.get("/compras", response_model=list[schemas.Compra])
def listar_compras(skip: int = 0, limit: int = 100, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_perm(current_user, "inventario", "No autorizado: inventario")
    query = db.query(models.Compra)
    if not is_admin(current_user):
        query = query.filter(models.Compra.almacen_id.in_(get_allowed_almacen_ids(db, current_user)))
    return query.offset(skip).limit(limit).all()

# === REGISTRAR ENTRADAS BULK ===
@router.post("/movimientos/entradas-bulk", response_model=schemas.OperacionBulkResponse)
def registrar_entradas_bulk(
    data: schemas.EntradaBulkCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)):

    _require_module_action(current_user, ["inventario", "operaciones"], "stock_ajustar", "No autorizado: stock_ajustar")

    exitosos = 0
    fallidos = 0
    mensajes = []
    detalles = []

    try:
        almacen = db.query(models.Almacen).filter(models.Almacen.id == data.almacen_id).first()
        if not almacen:
            raise HTTPException(status_code=404, detail="Almacén no encontrado")
        assert_almacen_access(db, current_user, data.almacen_id)

        operacion_id = uuid4()

        seq = db.connection().execute(text(
            "SELECT COALESCE(MAX(CAST(SPLIT_PART(numero, '-', 2) AS INTEGER)), 0) + 1 AS siguiente "
            "FROM operaciones_secuencia WHERE tipo = 'entrada'"
        )).fetchone()
        num_entrada = f"ENT-{seq[0]:05d}" if seq else f"ENT-{1:05d}"

        db.add(models.OperacionSecuencia(
            operacion_id=operacion_id,
            tipo='entrada',
            numero=num_entrada
        ))

        nota = f"Factura: {data.numero_factura}" if data.numero_factura and data.numero_factura.strip() else None
        lote_next_num = None
        lote_header = None

        for item in data.items:
            producto = db.query(models.Producto).filter(models.Producto.id == item.producto_id).with_for_update().first()
            if not producto:
                mensajes.append(f"Producto {item.producto_id} no encontrado")
                fallidos += 1
                continue

            if not producto.esta_activo:
                mensajes.append(f"El producto '{producto.nombre}' está inactivo y no puede procesarse")
                fallidos += 1
                continue

            if producto.controlar_stock == False:
                mensajes.append(f"El producto '{producto.nombre}' es un servicio/color preparado y no puede procesarse en movimientos físicos")
                fallidos += 1
                continue
            try:
                _validate_equivalencia_litros(producto.equivalencia_litros)
            except HTTPException as exc:
                mensajes.append(f"{producto.nombre}: {exc.detail}")
                fallidos += 1
                continue

            stock_reg = db.query(models.Stock).filter(
                models.Stock.producto_id == item.producto_id,
                models.Stock.almacen_id == data.almacen_id
            ).with_for_update().first()

            stock_antes = stock_reg.cantidad if stock_reg else 0

            # Precios: promedio ponderado global + historial (si aplica)
            if item.actualizar_precios:
                old_compra = Decimal(str(producto.precio_compra or 0))
                old_venta = Decimal(str(producto.precio_venta or 0))
                if item.precio_compra is not None:
                    producto.precio_compra = _recalcular_precio_compra_promedio_global(
                        db=db,
                        producto_id=producto.id,
                        costo_actual=old_compra,
                        qty_in=item.cantidad,
                        cost_in=item.precio_compra,
                    )
                if item.precio_venta is not None:
                    producto.precio_venta = item.precio_venta
                _registrar_historial_precio_si_cambia(db, producto, old_compra, old_venta, current_user.id)

            if stock_reg:
                stock_reg.cantidad += item.cantidad
            else:
                db.add(models.Stock(
                    producto_id=item.producto_id,
                    almacen_id=data.almacen_id,
                    cantidad=item.cantidad
                ))

            item_nota = nota or item.nota or ""

            mov = models.MovimientoStock(
                operacion_id=operacion_id,
                tipo='entrada',
                producto_id=item.producto_id,
                almacen_id=data.almacen_id,
                cantidad=item.cantidad,
                precio_compra=item.precio_compra,
                precio_venta=item.precio_venta,
                stock_antes=stock_antes,
                stock_despues=stock_antes + item.cantidad,
                usuario_id=current_user.id,
                nota=item_nota,
                numero_operacion=num_entrada,
                proveedor_id=data.proveedor_id if data.proveedor_id else None,
                numero_factura=data.numero_factura if data.numero_factura else None
            )
            db.add(mov)
            db.flush()
            if lote_header is None:
                if lote_next_num is None:
                    lote_next_num = db.execute(text(
                        "SELECT COALESCE(MAX(CAST(SUBSTRING(numero_lote FROM 6) AS INTEGER)), 0) + 1 "
                        "FROM lotes WHERE numero_lote ~ '^LOTE-[0-9]+$'"
                    )).scalar()
                else:
                    lote_next_num += 1
                lote_header = models.Lote(
                    almacen_id=data.almacen_id,
                    numero_lote=f"LOTE-{lote_next_num:05d}",
                    movimiento_id=mov.id,
                    usuario_id=current_user.id,
                )
                db.add(lote_header)
                db.flush()
            costo = item.precio_compra or producto.precio_compra or Decimal('0')
            db.add(models.LoteItem(
                lote_id=lote_header.id,
                producto_id=item.producto_id,
                costo_unitario=costo,
                precio_venta=item.precio_venta,
                cantidad_original=item.cantidad,
                cantidad_restante=item.cantidad,
            ))
            detalles.append(mov)
            exitosos += 1

        db.commit()
        for mov in detalles:
            db.refresh(mov)

        background_tasks.add_task(manager.broadcast, "stock_actualizado", {"tipo": "entrada_bulk", "operacion_id": str(operacion_id)})
        if exitosos > 0:
            for n in notificar_admins(
                db=db,
                tipo="entrada",
                titulo=f"Entrada {num_entrada}",
                mensaje=f"{exitosos} producto(s) ingresado(s) al almacén '{almacen.nombre}' por {current_user.nombre_completo or current_user.nombre_usuario}",
                referencia_tipo="operacion",
                referencia_id=operacion_id,
            ):
                background_tasks.add_task(enviar_notificacion_ws, n)
        return schemas.OperacionBulkResponse(
            operacion_id=operacion_id,
            numero_operacion=num_entrada,
            exitosos=exitosos,
            fallidos=fallidos,
            mensajes=mensajes,
            detalles=detalles
        )

    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error en transacción: {str(e)}")

# === REGISTRAR SALIDAS BULK ===
@router.post("/movimientos/salidas-bulk", response_model=schemas.OperacionBulkResponse)
def registrar_salidas_bulk(
    data: schemas.SalidaBulkCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)):

    _require_module_action(current_user, ["inventario", "operaciones"], "stock_ajustar", "No autorizado: stock_ajustar")
    
    exitosos = 0
    fallidos = 0
    mensajes = []
    detalles = []
    
    try:
        almacen = db.query(models.Almacen).filter(models.Almacen.id == data.almacen_id).first()
        if not almacen:
            raise HTTPException(status_code=404, detail="Almacén no encontrado")
        assert_almacen_access(db, current_user, data.almacen_id)
        
        operacion_id = uuid4()
        
        seq = db.connection().execute(text("SELECT COALESCE(MAX(CAST(SPLIT_PART(numero, '-', 2) AS INTEGER)), 0) + 1 AS siguiente FROM operaciones_secuencia WHERE tipo = 'salida'")).fetchone()
        num_salida = f"SAL-{seq[0]:05d}" if seq else f"SAL-{1:05d}"
        
        seq_operacion = models.OperacionSecuencia(
            operacion_id=operacion_id,
            tipo='salida',
            numero=num_salida
        )
        db.add(seq_operacion)
        
        for item in data.items:
            producto = db.query(models.Producto).filter(models.Producto.id == item.producto_id).first()
            if not producto:
                mensajes.append(f"Producto {item.producto_id} no encontrado")
                fallidos += 1
                continue
            
            # Validar que el producto esté activo (prevenir movimientos zombie)
            if not producto.esta_activo:
                mensajes.append(f"El producto '{producto.nombre}' está inactivo y no puede procesarse")
                fallidos += 1
                continue
            
            # Validar que no sea un servicio/color preparado
            try:
                _assert_producto_fisico_con_equivalencia(producto)
            except HTTPException as exc:
                mensajes.append(str(exc.detail))
                fallidos += 1
                continue
            
            stock_reg = db.query(models.Stock).filter(
                models.Stock.producto_id == item.producto_id,
                models.Stock.almacen_id == data.almacen_id
            ).with_for_update().first()
            
            if not stock_reg or stock_reg.cantidad < item.cantidad:
                stock_actual = stock_reg.cantidad if stock_reg else 0
                mensajes.append(f"Stock insuficiente para {producto.nombre}: disponible {stock_actual}, solicitado {item.cantidad}")
                fallidos += 1
                continue
            
            stock_antes = stock_reg.cantidad
            stock_reg.cantidad -= item.cantidad
            
            nota = f"{data.motivo}: {item.razon}" + (f" - {data.observaciones}" if data.observaciones else "")
            
            mov = models.MovimientoStock(
                operacion_id=operacion_id,
                tipo='salida',
                producto_id=item.producto_id,
                almacen_id=data.almacen_id,
                cantidad=item.cantidad,
                stock_antes=stock_antes,
                stock_despues=stock_antes - item.cantidad,
                usuario_id=current_user.id,
                nota=nota,
                numero_operacion=num_salida
            )
            db.add(mov)
            detalles.append(mov)
            exitosos += 1

        if data.proveedor_id:
            ids = [item.producto_id for item in data.items]
            db.query(models.Producto).filter(
                models.Producto.id.in_(ids),
                models.Producto.proveedor_id != data.proveedor_id
            ).update(
                {models.Producto.proveedor_id: data.proveedor_id},
                synchronize_session=False
            )

        db.commit()
        for mov in detalles:
            db.refresh(mov)
        
        background_tasks.add_task(manager.broadcast, "stock_actualizado", {"tipo": "salida_bulk", "operacion_id": str(operacion_id)})
        return schemas.OperacionBulkResponse(
            operacion_id=operacion_id,
            numero_operacion=num_salida,
            exitosos=exitosos,
            fallidos=fallidos,
            mensajes=mensajes,
            detalles=detalles
        )
        
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error en transacción: {str(e)}")

# === AJUSTE MASIVO DE STOCK ===
@router.post("/ajustes", response_model=schemas.AjusteResponse)
def realizar_ajuste_masivo(
    data: schemas.AjusteRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)):

    _require_module_action(current_user, ["inventario", "operaciones"], "stock_ajustar", "No autorizado: stock_ajustar")

    exitosos = 0
    fallidos = 0
    mensajes = []
    detalles = []

    try:
        almacen = db.query(models.Almacen).filter(models.Almacen.id == data.almacen_id).first()
        if not almacen:
            raise HTTPException(status_code=404, detail="Almacén no encontrado")
        assert_almacen_access(db, current_user, data.almacen_id)

        operacion_id = uuid4()

        seq = db.connection().execute(text(
            "SELECT COALESCE(MAX(CAST(SPLIT_PART(numero, '-', 2) AS INTEGER)), 0) + 1 AS siguiente "
            "FROM operaciones_secuencia WHERE tipo = 'ajuste'"
        )).fetchone()
        num_ajuste = f"AJU-{seq[0]:05d}" if seq else f"AJU-{1:05d}"

        db.add(models.OperacionSecuencia(
            operacion_id=operacion_id,
            tipo='ajuste',
            numero=num_ajuste
        ))

        for item in data.items:
            producto = db.query(models.Producto).filter(models.Producto.id == item.producto_id).with_for_update().first()
            if not producto:
                mensajes.append(f"Producto {item.producto_id} no encontrado")
                fallidos += 1
                continue

            if not producto.esta_activo:
                mensajes.append(f"El producto '{producto.nombre}' está inactivo")
                fallidos += 1
                continue

            try:
                _assert_producto_fisico_con_equivalencia(producto)
            except HTTPException as exc:
                mensajes.append(str(exc.detail))
                fallidos += 1
                continue

            stock_reg = db.query(models.Stock).filter(
                models.Stock.producto_id == item.producto_id,
                models.Stock.almacen_id == data.almacen_id
            ).with_for_update().first()

            stock_actual = stock_reg.cantidad if stock_reg else Decimal('0')
            diferencia = item.stock_real - stock_actual

            if diferencia == 0:
                mensajes.append(f"'{producto.nombre}': sin cambios (stock actual = {stock_actual})")
                exitosos += 1
                continue

            tipo_mov = 'entrada' if diferencia > 0 else 'salida'

            if stock_reg:
                stock_reg.cantidad = item.stock_real
            else:
                db.add(models.Stock(
                    producto_id=item.producto_id,
                    almacen_id=data.almacen_id,
                    cantidad=item.stock_real
                ))

            mov = models.MovimientoStock(
                operacion_id=operacion_id,
                tipo=tipo_mov,
                producto_id=item.producto_id,
                almacen_id=data.almacen_id,
                cantidad=abs(diferencia),
                stock_antes=stock_actual,
                stock_despues=item.stock_real,
                usuario_id=current_user.id,
                nota=f"Ajuste masivo: {data.motivo}",
                numero_operacion=num_ajuste
            )
            db.add(mov)
            detalles.append(mov)
            exitosos += 1

        db.commit()
        for mov in detalles:
            db.refresh(mov)

        background_tasks.add_task(manager.broadcast, "stock_actualizado", {"tipo": "ajuste_masivo", "operacion_id": str(operacion_id)})
        return schemas.AjusteResponse(
            operacion_id=operacion_id,
            numero_operacion=num_ajuste,
            exitosos=exitosos,
            fallidos=fallidos,
            mensajes=mensajes,
            detalles=detalles
        )

    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error en transacción: {str(e)}")

@router.get("/productos/{producto_id}/historial-precios", response_model=list[schemas.HistorialPrecio])
def ver_historial_precios(producto_id: UUID, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_perm(current_user, "inventario", "No autorizado: historial de precios")
    return db.query(models.HistorialPrecio).filter(
        models.HistorialPrecio.producto_id == producto_id
    ).order_by(models.HistorialPrecio.creado_en.desc()).all()

# === MOVIMIENTOS DE STOCK ===
@router.get("/movimientos", response_model=list[schemas.MovimientoStock])
def listar_movimientos(
    tipo: str = None,
    producto_id: UUID = None,
    almacen_id: UUID = None,
    fecha_desde: str = None,
    fecha_hasta: str = None,
    ordenar_por: str = 'fecha',
    orden: str = 'desc',
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["inventario", "operaciones"], "No autorizado: movimientos")
    query = db.query(models.MovimientoStock)
    if tipo:
        query = query.filter(models.MovimientoStock.tipo == tipo)
    if producto_id:
        query = query.filter(models.MovimientoStock.producto_id == producto_id)
    if almacen_id:
        assert_almacen_access(db, current_user, almacen_id)
        query = query.filter(models.MovimientoStock.almacen_id == almacen_id)
    elif not is_admin(current_user):
        query = query.filter(models.MovimientoStock.almacen_id.in_(get_allowed_almacen_ids(db, current_user)))
    
    if fecha_desde:
        try:
            local_start, _ = local_to_utc_range(fecha_desde)
            query = query.filter(models.MovimientoStock.creado_en >= local_start)
        except ValueError:
            pass
    
    if fecha_hasta:
        try:
            _, local_end = local_to_utc_range(fecha_hasta)
            query = query.filter(models.MovimientoStock.creado_en < local_end)
        except ValueError:
            pass
    
    ordenamiento = models.MovimientoStock.creado_en
    if ordenar_por == 'tipo':
        ordenamiento = models.MovimientoStock.tipo
    elif ordenar_por == 'cantidad':
        ordenamiento = models.MovimientoStock.cantidad
    
    if orden == 'asc':
        query = query.order_by(ordenamiento.asc())
    else:
        query = query.order_by(ordenamiento.desc())
    
    return query.offset(skip).limit(limit).all()

def _movimiento_to_dict(m):
    d = schemas.MovimientoStock.model_validate(m).model_dump()
    d['creado_en'] = to_local_iso(m.creado_en)
    if m.producto:
        d['producto_nombre'] = m.producto.nombre
        d['producto_codigo'] = m.producto.codigo or ''
    else:
        d['producto_nombre'] = ''
        d['producto_codigo'] = ''
    return d

@router.get("/movimientos/all")
def listar_movimientos_all(
    tipo: str = None,
    producto_id: UUID = None,
    almacen_id: UUID = None,
    fecha_desde: str = None,
    fecha_hasta: str = None,
    ordenar_por: str = 'fecha',
    orden: str = 'desc',
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["inventario", "operaciones"], "No autorizado: movimientos")
    query = db.query(models.MovimientoStock)
    if tipo:
        query = query.filter(models.MovimientoStock.tipo == tipo)
    if producto_id:
        query = query.filter(models.MovimientoStock.producto_id == producto_id)
    if almacen_id:
        assert_almacen_access(db, current_user, almacen_id)
        query = query.filter(models.MovimientoStock.almacen_id == almacen_id)
    elif not is_admin(current_user):
        query = query.filter(models.MovimientoStock.almacen_id.in_(get_allowed_almacen_ids(db, current_user)))
    
    if fecha_desde:
        try:
            local_start, _ = local_to_utc_range(fecha_desde)
            query = query.filter(models.MovimientoStock.creado_en >= local_start)
        except ValueError:
            pass
    
    if fecha_hasta:
        try:
            _, local_end = local_to_utc_range(fecha_hasta)
            query = query.filter(models.MovimientoStock.creado_en < local_end)
        except ValueError:
            pass
    
    ordenamiento = models.MovimientoStock.creado_en
    if ordenar_por == 'tipo':
        ordenamiento = models.MovimientoStock.tipo
    elif ordenar_por == 'cantidad':
        ordenamiento = models.MovimientoStock.cantidad
    
    if orden == 'asc':
        query = query.order_by(ordenamiento.asc())
    else:
        query = query.order_by(ordenamiento.desc())
    
    movimientos = query.offset(skip).limit(limit).all()
    return [_movimiento_to_dict(m) for m in movimientos]

@router.get("/movimientos/flat")
def listar_movimientos_flat(
    tipo: str = None,
    producto_id: UUID = None,
    almacen_id: UUID = None,
    fecha_desde: str = None,
    fecha_hasta: str = None,
    ordenar_por: str = 'fecha',
    orden: str = 'desc',
    skip: int = 0,
    limit: int = 100000,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["inventario", "operaciones"], "No autorizado: movimientos")
    query = db.query(models.MovimientoStock)
    if tipo:
        query = query.filter(models.MovimientoStock.tipo == tipo)
    if producto_id:
        query = query.filter(models.MovimientoStock.producto_id == producto_id)
    if almacen_id:
        assert_almacen_access(db, current_user, almacen_id)
        query = query.filter(models.MovimientoStock.almacen_id == almacen_id)
    elif not is_admin(current_user):
        query = query.filter(models.MovimientoStock.almacen_id.in_(get_allowed_almacen_ids(db, current_user)))
    
    if fecha_desde:
        try:
            local_start, _ = local_to_utc_range(fecha_desde)
            query = query.filter(models.MovimientoStock.creado_en >= local_start)
        except ValueError:
            pass
    
    if fecha_hasta:
        try:
            _, local_end = local_to_utc_range(fecha_hasta)
            query = query.filter(models.MovimientoStock.creado_en < local_end)
        except ValueError:
            pass
    
    ordenamiento = models.MovimientoStock.creado_en
    if ordenar_por == 'tipo':
        ordenamiento = models.MovimientoStock.tipo
    elif ordenar_por == 'cantidad':
        ordenamiento = models.MovimientoStock.cantidad
    
    if orden == 'asc':
        query = query.order_by(ordenamiento.asc())
    else:
        query = query.order_by(ordenamiento.desc())
    
    movimientos = query.offset(skip).limit(limit).all()
    return [_movimiento_to_dict(m) for m in movimientos]

@router.post("/movimientos/{movimiento_id}/anular", response_model=schemas.MovimientoStock)
def anular_movimiento(
    movimiento_id: UUID,
    body: schemas.AnularMovimientoRequest,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["inventario", "operaciones"], "stock_ajustar", "No autorizado: stock_ajustar")
    mov_actual = db.query(models.MovimientoStock).filter(models.MovimientoStock.id == movimiento_id).first()
    if not mov_actual:
        raise HTTPException(status_code=404, detail="Movimiento no encontrado o ya anulado")
    assert_almacen_access(db, current_user, mov_actual.almacen_id)
    mov = crud.anular_movimiento(db, movimiento_id, current_user.id, body.motivo)
    if not mov:
        raise HTTPException(status_code=404, detail="Movimiento no encontrado o ya anulado")
    return mov

@router.post("/movimientos/anular-grupo", response_model=list[schemas.MovimientoStock])
def anular_grupo_movimientos(
    body: schemas.AnularOperacionRequest,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["inventario", "operaciones"], "stock_ajustar", "No autorizado: stock_ajustar")
    operacion_id = body.operacion_id
    movimientos = db.query(models.MovimientoStock).filter(
        models.MovimientoStock.operacion_id == operacion_id,
        models.MovimientoStock.anulado == False
    ).all()
    
    if not movimientos:
        raise HTTPException(status_code=404, detail="No se encontraron movimientos para esta operación")
    for mov in movimientos:
        assert_almacen_access(db, current_user, mov.almacen_id)
    
    anulados = []
    for mov in movimientos:
        result = crud.anular_movimiento(db, mov.id, current_user.id, body.motivo)
        if result:
            anulados.append(result)
    
    return anulados

@router.put("/movimientos/operacion/{operacion_id}")
def editar_operacion(
    operacion_id: UUID,
    body: schemas.EditarOperacionRequest,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)):

    _require_module_action(current_user, ["inventario", "operaciones"], "stock_ajustar", "No autorizado: stock_ajustar")
    
    movimientos = db.query(models.MovimientoStock).filter(
        models.MovimientoStock.operacion_id == operacion_id,
        models.MovimientoStock.anulado == False
    ).all()

    if not movimientos:
        movimientos = db.query(models.MovimientoStock).filter(
            models.MovimientoStock.ref_id == operacion_id,
            models.MovimientoStock.anulado == False
        ).all()

    if not movimientos:
        raise HTTPException(status_code=404, detail="No se encontraron movimientos para esta operación")
    for mov in movimientos:
        assert_almacen_access(db, current_user, mov.almacen_id)
    
    primer = movimientos[0]
    tipo_op = primer.tipo
    
    # Revertir stock original
    if tipo_op in ('entrada', 'transferencia_in'):
        for m in movimientos:
            stock = db.query(models.Stock).filter(
                models.Stock.producto_id == m.producto_id,
                models.Stock.almacen_id == m.almacen_id
            ).first()
            if stock:
                stock.cantidad = Decimal(str(float(stock.cantidad) - float(m.cantidad)))
            m.anulado = True
            m.anulado_en = utc_now()
            m.anulado_por = current_user.id
            m.anulado_motivo = f"Editado - original"
    elif tipo_op in ('salida', 'transferencia_out'):
        for m in movimientos:
            stock = db.query(models.Stock).filter(
                models.Stock.producto_id == m.producto_id,
                models.Stock.almacen_id == m.almacen_id
            ).first()
            if stock:
                stock.cantidad = Decimal(str(float(stock.cantidad) + float(m.cantidad)))
            m.anulado = True
            m.anulado_en = utc_now()
            m.anulado_por = current_user.id
            m.anulado_motivo = f"Editado - original"
    
    db.commit()
    
    es_transferencia = tipo_op in ('transferencia_out', 'transferencia_in')
    almacenes = {}
    if es_transferencia:
        for m in movimientos:
            almacenes[m.tipo] = m.almacen_id
    
    # Crear nuevos movimientos con datos actualizados
    if body.items:
        for item_data in body.items:
            cantidad = Decimal(str(item_data['cantidad']))
            if es_transferencia:
                almacen_origen = almacenes.get('transferencia_out')
                almacen_destino = almacenes.get('transferencia_in')
                for mov_tipo, alm_id in [('transferencia_out', almacen_origen), ('transferencia_in', almacen_destino)]:
                    if not alm_id:
                        continue
                    cant = -cantidad if mov_tipo == 'transferencia_out' else cantidad
                    nuevo_mov = models.MovimientoStock(
                        producto_id=item_data['producto_id'],
                        almacen_id=alm_id,
                        cantidad=cant,
                        precio_compra=item_data.get('precio_compra'),
                        precio_venta=item_data.get('precio_venta'),
                        tipo=mov_tipo,
                        ref_id=operacion_id,
                        numero_operacion=primer.numero_operacion,
                        nota=item_data.get('nota') or body.nota,
                        usuario_id=current_user.id,
                        stock_antes=0,
                        stock_despues=0,
                        anulado=False,
                        creado_en=utc_now()
                    )
                    db.add(nuevo_mov)
                    db.flush()
                    stock = db.query(models.Stock).filter(
                        models.Stock.producto_id == item_data['producto_id'],
                        models.Stock.almacen_id == alm_id
                    ).first()
                    if stock:
                        stock.cantidad = Decimal(str(float(stock.cantidad) + float(cant)))
                        nuevo_mov.stock_antes = Decimal(str(float(stock.cantidad) - float(cant)))
                        nuevo_mov.stock_despues = stock.cantidad
                    else:
                        stock = models.Stock(
                            producto_id=item_data['producto_id'],
                            almacen_id=alm_id,
                            cantidad=cant
                        )
                        db.add(stock)
                        nuevo_mov.stock_antes = 0
                        nuevo_mov.stock_despues = cant
            else:
                nuevo_mov = models.MovimientoStock(
                    producto_id=item_data['producto_id'],
                    almacen_id=primer.almacen_id,
                    cantidad=cantidad,
                    precio_compra=item_data.get('precio_compra'),
                    precio_venta=item_data.get('precio_venta'),
                    tipo=tipo_op,
                    operacion_id=operacion_id,
                    numero_operacion=primer.numero_operacion,
                    nota=item_data.get('nota') or body.nota,
                    usuario_id=current_user.id,
                    proveedor_id=body.proveedor_id,
                    numero_factura=body.numero_factura,
                    stock_antes=0,
                    stock_despues=0,
                    anulado=False,
                    creado_en=utc_now()
                )
                db.add(nuevo_mov)
                db.flush()
                
                stock = db.query(models.Stock).filter(
                    models.Stock.producto_id == item_data['producto_id'],
                    models.Stock.almacen_id == primer.almacen_id
                ).first()
                
                if stock:
                    if tipo_op == 'entrada':
                        stock.cantidad = Decimal(str(float(stock.cantidad) + float(item_data['cantidad'])))
                        nuevo_mov.stock_antes = Decimal(str(float(stock.cantidad) - float(item_data['cantidad'])))
                        nuevo_mov.stock_despues = stock.cantidad
                    elif tipo_op == 'salida':
                        stock.cantidad = Decimal(str(float(stock.cantidad) - float(item_data['cantidad'])))
                        nuevo_mov.stock_antes = Decimal(str(float(stock.cantidad) + float(item_data['cantidad'])))
                        nuevo_mov.stock_despues = stock.cantidad
                else:
                    nuevo_mov.stock_antes = 0
                    nuevo_mov.stock_despues = float(item_data['cantidad'])
    
    # Actualizar metadata de movimientos originales (ya anulados)
    for m in movimientos:
        if body.nota is not None:
            m.nota = body.nota
        if body.numero_factura is not None:
            m.numero_factura = body.numero_factura
        if body.proveedor_id is not None:
            m.proveedor_id = body.proveedor_id
    
    db.commit()
    
    return {"success": True, "mensaje": "Operación actualizada correctamente"}

@router.get("/movimientos/agrupados", response_model=list[schemas.OperacionAgrupada])
def obtener_movimientos_agrupados(
    tipo_operacion: str = None,
    estado: str = None,
    fecha_desde: str = None,
    fecha_hasta: str = None,
    skip: int = 0,
    limit: int = 100000,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)):
    
    _require_any_perm(current_user, ["inventario", "operaciones"], "No autorizado: operaciones")
    start_filter = None
    end_filter = None
    if fecha_desde:
        s, _ = local_to_utc_range(fecha_desde)
        start_filter = s
    if fecha_hasta:
        _, e = local_to_utc_range(fecha_hasta)
        end_filter = e
    
    operaciones = []
    
    if not tipo_operacion or tipo_operacion in {'entrada', 'devolucion'}:
        query = db.query(models.MovimientoStock).filter(
            models.MovimientoStock.tipo.in_(['entrada', 'devolucion'])
        )
        if not is_admin(current_user):
            query = query.filter(models.MovimientoStock.almacen_id.in_(get_allowed_almacen_ids(db, current_user)))
        if estado != 'anulado':
            query = query.filter(models.MovimientoStock.anulado == False)
        if start_filter: query = query.filter(models.MovimientoStock.creado_en >= start_filter)
        if end_filter: query = query.filter(models.MovimientoStock.creado_en < end_filter)
        movs = query.order_by(models.MovimientoStock.creado_en.desc()).all()
        
        grupos = {}
        for m in movs:
            key = m.numero_operacion or str(m.id)
            # Excluir movimientos generados por ventas POS (VTA-)
            if not key or key.startswith('VTA-'):
                continue
            if key not in grupos:
                grupos[key] = []
            grupos[key].append(m)
        
        for num_op, items in grupos.items():
            if not num_op:
                continue
            primer = items[0]
            es_devolucion = bool(primer.tipo == 'devolucion' or num_op.startswith('DEV-') or (primer.nota or '').lower().startswith('devolución'))
            if tipo_operacion == 'entrada' and es_devolucion:
                continue
            if tipo_operacion == 'devolucion' and not es_devolucion:
                continue
            alm = db.query(models.Almacen).filter(models.Almacen.id == primer.almacen_id).first()
            usr = db.query(Usuario).filter(Usuario.id == primer.usuario_id).first()
            prov = None
            if hasattr(primer, 'proveedor_id') and primer.proveedor_id:
                prov = db.query(models.Proveedor).filter(models.Proveedor.id == primer.proveedor_id).first()
            anulado = any(getattr(i, 'anulado', False) for i in items)
            total = sum(float(i.precio_compra or 0) * float(i.cantidad) for i in items)
            operaciones.append(schemas.OperacionAgrupada(
                operacion_id=primer.operacion_id,
                numero_operacion=num_op,
                tipo='entrada',
                tipo_operacion='devolucion' if es_devolucion else 'entrada',
                fecha=to_local_iso(primer.creado_en),
                almacen_id=primer.almacen_id,
                almacen_nombre=alm.nombre if alm else None,
                nota=primer.nota,
                usuario_id=primer.usuario_id,
                usuario_nombre=usr.nombre_usuario if usr else None,
                proveedor_nombre=prov.nombre if prov else None,
                total=Decimal(str(total)),
                cantidad_total=sum(i.cantidad for i in items),
                anulado=anulado,
                detalles=[{
                    'producto_id': i.producto_id,
                    'cantidad': float(i.cantidad),
                    'precio_compra': float(i.precio_compra) if i.precio_compra else 0,
                    'stock_antes': float(i.stock_antes) if i.stock_antes else 0,
                    'stock_despues': float(i.stock_despues) if i.stock_despues else 0,
                } for i in items]
            ))
    
    if not tipo_operacion or tipo_operacion == 'salida':
        query = db.query(models.MovimientoStock).filter(
            models.MovimientoStock.tipo == 'salida'
        )
        if not is_admin(current_user):
            query = query.filter(models.MovimientoStock.almacen_id.in_(get_allowed_almacen_ids(db, current_user)))
        if start_filter: query = query.filter(models.MovimientoStock.creado_en >= start_filter)
        if end_filter: query = query.filter(models.MovimientoStock.creado_en < end_filter)
        movs = query.order_by(models.MovimientoStock.creado_en.desc()).all()
        
        grupos = {}
        for m in movs:
            key = m.numero_operacion or str(m.id)
            # Excluir movimientos generados por ventas POS (VTA-)
            if not key or key.startswith('VTA-'):
                continue
            if key not in grupos:
                grupos[key] = []
            grupos[key].append(m)
        
        for num_op, items in grupos.items():
            if not num_op:
                continue
            primer = items[0]
            alm = db.query(models.Almacen).filter(models.Almacen.id == primer.almacen_id).first()
            usr = db.query(Usuario).filter(Usuario.id == primer.usuario_id).first()
            anulado = any(getattr(i, 'anulado', False) for i in items)
            operaciones.append(schemas.OperacionAgrupada(
                operacion_id=primer.operacion_id,
                numero_operacion=num_op,
                tipo='salida',
                tipo_operacion='salida',
                fecha=to_local_iso(primer.creado_en),
                almacen_id=primer.almacen_id,
                almacen_nombre=alm.nombre if alm else None,
                nota=primer.nota,
                usuario_id=primer.usuario_id,
                usuario_nombre=usr.nombre_usuario if usr else None,
                proveedor_nombre=None,
                numero_factura=primer.numero_factura if hasattr(primer, 'numero_factura') else None,
                cantidad_total=sum(i.cantidad for i in items),
                anulado=anulado,
                detalles=[{
                    'producto_id': i.producto_id,
                    'cantidad': float(i.cantidad),
                    'stock_antes': float(i.stock_antes) if i.stock_antes else 0,
                    'stock_despues': float(i.stock_despues) if i.stock_despues else 0,
                    'nota': i.nota,
                    'numero_factura': i.numero_factura if hasattr(i, 'numero_factura') else None,
                } for i in items]
            ))
    
    if not tipo_operacion or tipo_operacion == 'transferencia':
        query = db.query(models.Transferencia)
        if not is_admin(current_user):
            allowed_ids = get_allowed_almacen_ids(db, current_user)
            query = query.filter(
                (models.Transferencia.almacen_origen_id.in_(allowed_ids)) |
                (models.Transferencia.almacen_destino_id.in_(allowed_ids))
            )
        if estado != 'anulado':
            query = query.filter(models.Transferencia.estado.in_(['completada', 'anulada']))
        if start_filter: query = query.filter(models.Transferencia.creado_en >= start_filter)
        if end_filter: query = query.filter(models.Transferencia.creado_en < end_filter)
        transferencias = query.order_by(models.Transferencia.creado_en.desc()).all()
        
        for t in transferencias:
            detalles = db.query(models.DetalleTransferencia).filter(
                models.DetalleTransferencia.transferencia_id == t.id
            ).all()
            alm_orig = db.query(models.Almacen).filter(models.Almacen.id == t.almacen_origen_id).first()
            alm_dest = db.query(models.Almacen).filter(models.Almacen.id == t.almacen_destino_id).first()
            usr = db.query(Usuario).filter(Usuario.id == t.usuario_id).first()
            
            anulado_t = t.estado in ('cancelada', 'anulada')
            operaciones.append(schemas.OperacionAgrupada(
                operacion_id=t.id,
                numero_operacion=t.numero_operacion or f"TRF-{t.id}",
                tipo='transferencia',
                tipo_operacion='transferencia',
                fecha=to_local_iso(t.creado_en),
                almacen_origen_id=t.almacen_origen_id,
                almacen_origen_nombre=alm_orig.nombre if alm_orig else None,
                almacen_destino_id=t.almacen_destino_id,
                almacen_destino_nombre=alm_dest.nombre if alm_dest else None,
                nota=t.nota,
                usuario_id=t.usuario_id,
                usuario_nombre=usr.nombre_usuario if usr else None,
                cantidad_total=sum(d.cantidad for d in detalles),
                estado=t.estado,
                anulado=anulado_t,
                detalles=[{
                    'producto_id': d.producto_id,
                    'cantidad': float(d.cantidad),
                } for d in detalles]
            ))
    
    operaciones.sort(key=lambda x: x.fecha, reverse=True)
    return operaciones[skip:skip+limit]

# === EXPORTAR MOVIMIENTOS A EXCEL ===
@router.get("/movimientos/exportar")
def exportar_movimientos(
    tipo: str = None,
    almacen_id: UUID = None,
    fecha_desde: str = None,
    fecha_hasta: str = None,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["inventario", "operaciones"], "No autorizado: movimientos")
    from io import BytesIO
    from openpyxl import Workbook
    from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
    
    query = db.query(models.MovimientoStock).order_by(models.MovimientoStock.creado_en.desc())
    
    if tipo:
        query = query.filter(models.MovimientoStock.tipo == tipo)
    if almacen_id:
        assert_almacen_access(db, current_user, almacen_id)
        query = query.filter(models.MovimientoStock.almacen_id == almacen_id)
    elif not is_admin(current_user):
        query = query.filter(models.MovimientoStock.almacen_id.in_(get_allowed_almacen_ids(db, current_user)))
    
    if fecha_desde:
        try:
            local_start, _ = local_to_utc_range(fecha_desde)
            query = query.filter(models.MovimientoStock.creado_en >= local_start)
        except ValueError:
            pass
    
    if fecha_hasta:
        try:
            _, local_end = local_to_utc_range(fecha_hasta)
            query = query.filter(models.MovimientoStock.creado_en < local_end)
        except ValueError:
            pass
    
    movimientos = query.all()
    
    wb = Workbook()
    ws = wb.active
    ws.title = "Movimientos de Stock"
    
    headers = ["Fecha", "Tipo", "Producto", "Almacén", "Cantidad", "Stock Anterior", "Stock Nuevo", "Nota"]
    for col, header in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col, value=header)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill(start_color="E8000E", end_color="E8000E", fill_type="solid")
        cell.alignment = Alignment(horizontal="center")
    
    productos = {p.id: p.nombre for p in db.query(models.Producto).all()}
    almacenes = {a.id: a.nombre for a in db.query(models.Almacen).all()}
    
    tipo_labels = {
        'entrada': 'Entrada',
        'salida': 'Salida',
        'transferencia_out': 'Transferencia (envío)',
        'transferencia_in': 'Transferencia (recepción)',
        'ajuste': 'Ajuste'
    }
    
    for row, m in enumerate(movimientos, 2):
        bolivia_dt = to_local_iso(m.creado_en)
        dt_obj = datetime.fromisoformat(bolivia_dt.replace('+00:00', '')) if bolivia_dt else None
        ws.cell(row=row, column=1, value=dt_obj.strftime('%d/%m/%Y %H:%M') if dt_obj else '')
        ws.cell(row=row, column=2, value=tipo_labels.get(m.tipo, m.tipo))
        ws.cell(row=row, column=3, value=productos.get(m.producto_id, 'N/A'))
        ws.cell(row=row, column=4, value=almacenes.get(m.almacen_id, 'N/A'))
        ws.cell(row=row, column=5, value=float(m.cantidad))
        ws.cell(row=row, column=6, value=float(m.stock_antes) if m.stock_antes else None)
        ws.cell(row=row, column=7, value=float(m.stock_despues) if m.stock_despues else None)
        ws.cell(row=row, column=8, value=m.nota or '')
    
    for col in ws.columns:
        max_length = 0
        column = col[0].column_letter
        for cell in col:
            if cell.value:
                max_length = max(max_length, len(str(cell.value)))
        ws.column_dimensions[column].width = max_length + 2
    
    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    
    from fastapi.responses import Response
    return Response(
        content=buffer.getvalue(),
        media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        headers={'Content-Disposition': 'attachment; filename=movimientos_stock.xlsx'}
    )

# === REGISTRAR ENTRADA (INGRESO) ===
@router.post("/movimientos/entradas", response_model=schemas.MovimientoStock)
def registrar_entrada(
    movimiento: schemas.MovimientoStockCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)):

    _require_module_action(current_user, ["inventario", "operaciones"], "stock_ajustar", "No autorizado: stock_ajustar")

    try:
        producto = db.query(models.Producto).filter(models.Producto.id == movimiento.producto_id).with_for_update().first()
        if not producto:
            raise HTTPException(status_code=404, detail="Producto no encontrado")

        # Validar que el producto esté activo (prevenir movimientos zombie)
        if not producto.esta_activo:
            raise HTTPException(
                status_code=400,
                detail="No se pueden registrar movimientos para un producto inactivo"
            )
        _assert_producto_fisico_con_equivalencia(producto)

        almacen = db.query(models.Almacen).filter(models.Almacen.id == movimiento.almacen_id).first()
        if not almacen:
            raise HTTPException(status_code=404, detail="Almacén no encontrado")
        assert_almacen_access(db, current_user, movimiento.almacen_id)

        stock_reg = db.query(models.Stock).filter(
            models.Stock.producto_id == movimiento.producto_id,
            models.Stock.almacen_id == movimiento.almacen_id
        ).with_for_update().first()

        stock_antes = stock_reg.cantidad if stock_reg else 0

        # Actualizacion de precios (si aplica) antes de ajustar stock
        if movimiento.actualizar_precios_producto:
            old_compra = Decimal(str(producto.precio_compra or 0))
            old_venta = Decimal(str(producto.precio_venta or 0))
            if movimiento.precio_compra is not None:
                producto.precio_compra = _recalcular_precio_compra_promedio_global(
                    db=db,
                    producto_id=producto.id,
                    costo_actual=old_compra,
                    qty_in=movimiento.cantidad,
                    cost_in=movimiento.precio_compra,
                )
            if movimiento.precio_venta is not None:
                producto.precio_venta = movimiento.precio_venta
            _registrar_historial_precio_si_cambia(db, producto, old_compra, old_venta, current_user.id)

        if stock_reg:
            stock_reg.cantidad += movimiento.cantidad
        else:
            db.add(models.Stock(
                producto_id=movimiento.producto_id,
                almacen_id=movimiento.almacen_id,
                cantidad=movimiento.cantidad
            ))

        mov = models.MovimientoStock(
            tipo='entrada',
            producto_id=movimiento.producto_id,
            almacen_id=movimiento.almacen_id,
            cantidad=movimiento.cantidad,
            precio_compra=movimiento.precio_compra,
            precio_venta=movimiento.precio_venta,
            stock_antes=stock_antes,
            stock_despues=stock_antes + movimiento.cantidad,
            usuario_id=current_user.id,
            nota=movimiento.nota
        )
        db.add(mov)
        if movimiento.crear_lote:
            db.flush()
            costo = movimiento.precio_compra or producto.precio_compra or Decimal('0')
            next_num = db.execute(text(
                "SELECT COALESCE(MAX(CAST(SUBSTRING(numero_lote FROM 6) AS INTEGER)), 0) + 1 "
                "FROM lotes WHERE numero_lote ~ '^LOTE-[0-9]+$'"
            )).scalar()
            db_lote = models.Lote(
                almacen_id=movimiento.almacen_id,
                numero_lote=f"LOTE-{next_num:05d}",
                movimiento_id=mov.id,
                usuario_id=current_user.id,
            )
            db.add(db_lote)
            db.flush()
            db.add(models.LoteItem(
                lote_id=db_lote.id,
                producto_id=movimiento.producto_id,
                costo_unitario=costo,
                precio_venta=movimiento.precio_venta,
                cantidad_original=movimiento.cantidad,
                cantidad_restante=movimiento.cantidad,
            ))
        db.commit()
        db.refresh(mov)
        for n in notificar_admins(
            db=db,
            tipo="entrada",
            titulo=f"Entrada de {producto.nombre}",
            mensaje=f"{float(mov.cantidad)} {producto.unidad} ingresado(s) al almacén '{almacen.nombre}' por {current_user.nombre_completo or current_user.nombre_usuario}",
            referencia_tipo="movimiento",
            referencia_id=mov.id,
        ):
            background_tasks.add_task(enviar_notificacion_ws, n)
        return mov

    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error en transacción: {str(e)}")

# === REGISTRAR SALIDA ===
@router.post("/movimientos/salidas", response_model=schemas.MovimientoStock)
def registrar_salida(
    movimiento: schemas.MovimientoStockCreate,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)):

    _require_module_action(current_user, ["inventario", "operaciones"], "stock_ajustar", "No autorizado: stock_ajustar")
    
    producto = db.query(models.Producto).filter(models.Producto.id == movimiento.producto_id).first()
    if not producto:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    
    # Validar que el producto esté activo (prevenir movimientos zombie)
    if not producto.esta_activo:
        raise HTTPException(
            status_code=400,
            detail="No se pueden registrar movimientos para un producto inactivo"
        )
    _assert_producto_fisico_con_equivalencia(producto)
    
    almacen = db.query(models.Almacen).filter(models.Almacen.id == movimiento.almacen_id).first()
    if not almacen:
        raise HTTPException(status_code=404, detail="Almacén no encontrado")
    assert_almacen_access(db, current_user, movimiento.almacen_id)
    
    stock_reg = db.query(models.Stock).filter(
        models.Stock.producto_id == movimiento.producto_id,
        models.Stock.almacen_id == movimiento.almacen_id
    ).first()
    
    if not stock_reg or stock_reg.cantidad < movimiento.cantidad:
        raise HTTPException(status_code=400, detail="Stock insuficiente")
    
    stock_antes = stock_reg.cantidad
    stock_reg.cantidad -= movimiento.cantidad
    
    mov = models.MovimientoStock(
        tipo='salida',
        producto_id=movimiento.producto_id,
        almacen_id=movimiento.almacen_id,
        cantidad=movimiento.cantidad,
        stock_antes=stock_antes,
        stock_despues=stock_antes - movimiento.cantidad,
        usuario_id=current_user.id,
        nota=movimiento.nota
    )
    db.add(mov)
    db.commit()
    db.refresh(mov)
    return mov

# === BORRADORES / SOLICITUDES DE OPERACIONES ===
@router.post("/operacion-borradores", response_model=schemas.OperacionBorrador, status_code=status.HTTP_201_CREATED)
def crear_operacion_borrador(
    data: schemas.OperacionBorradorCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_perm(current_user, "operaciones", "No autorizado: operaciones")
    estado = data.estado if data.estado in ["borrador", "enviado"] else "borrador"
    _validate_operacion_borrador_payload(db, current_user, data.tipo_operacion, data.payload)
    borrador = models.OperacionBorrador(
        usuario_id=current_user.id,
        tipo_operacion=data.tipo_operacion,
        estado=estado,
        titulo=data.titulo[:160],
        payload=data.payload,
        enviado_en=utc_now() if estado == "enviado" else None,
    )
    db.add(borrador)
    db.commit()
    db.refresh(borrador)
    if estado == "enviado":
        for n in notificar_admins(
            db=db,
            tipo="operacion_solicitud",
            titulo=f"Solicitud de {data.tipo_operacion}",
            mensaje=f"{current_user.nombre_completo or current_user.nombre_usuario} envió una operación para revisión",
            referencia_tipo="operacion_borrador",
            referencia_id=borrador.id,
        ):
            background_tasks.add_task(enviar_notificacion_ws, n)
    return _operacion_borrador_to_dict(db, borrador)


@router.get("/operacion-borradores", response_model=list[schemas.OperacionBorrador])
def listar_operacion_borradores(
    estado: Optional[str] = None,
    tipo_operacion: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_perm(current_user, "operaciones", "No autorizado: operaciones")
    query = db.query(models.OperacionBorrador)
    if not is_admin(current_user):
        query = query.filter(models.OperacionBorrador.usuario_id == current_user.id)
    if estado:
        query = query.filter(models.OperacionBorrador.estado == estado)
    if tipo_operacion:
        query = query.filter(models.OperacionBorrador.tipo_operacion == tipo_operacion)
    borradores = query.order_by(models.OperacionBorrador.actualizado_en.desc()).limit(200).all()
    return [_operacion_borrador_to_dict(db, b) for b in borradores]


@router.get("/operacion-borradores/{borrador_id}", response_model=schemas.OperacionBorrador)
def obtener_operacion_borrador(
    borrador_id: UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_perm(current_user, "operaciones", "No autorizado: operaciones")
    borrador = db.query(models.OperacionBorrador).filter(models.OperacionBorrador.id == borrador_id).first()
    if not borrador:
        raise HTTPException(status_code=404, detail="Borrador no encontrado")
    _assert_operacion_borrador_access(borrador, current_user)
    return _operacion_borrador_to_dict(db, borrador)


@router.put("/operacion-borradores/{borrador_id}", response_model=schemas.OperacionBorrador)
def actualizar_operacion_borrador(
    borrador_id: UUID,
    data: schemas.OperacionBorradorUpdate,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_perm(current_user, "operaciones", "No autorizado: operaciones")
    borrador = db.query(models.OperacionBorrador).filter(models.OperacionBorrador.id == borrador_id).first()
    if not borrador:
        raise HTTPException(status_code=404, detail="Borrador no encontrado")
    if borrador.usuario_id != current_user.id:
        raise HTTPException(status_code=403, detail="Solo puede editar sus propios borradores")
    if borrador.estado not in ["borrador", "enviado"]:
        raise HTTPException(status_code=400, detail="No se puede editar una solicitud cerrada")
    tipo = data.tipo_operacion or borrador.tipo_operacion
    payload = data.payload if data.payload is not None else borrador.payload
    _validate_operacion_borrador_payload(db, current_user, tipo, payload)
    if data.tipo_operacion is not None:
        borrador.tipo_operacion = data.tipo_operacion
    if data.titulo is not None:
        borrador.titulo = data.titulo[:160]
    if data.payload is not None:
        borrador.payload = data.payload
    db.commit()
    db.refresh(borrador)
    return _operacion_borrador_to_dict(db, borrador)


@router.post("/operacion-borradores/{borrador_id}/enviar", response_model=schemas.OperacionBorrador)
def enviar_operacion_borrador(
    borrador_id: UUID,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_perm(current_user, "operaciones", "No autorizado: operaciones")
    borrador = db.query(models.OperacionBorrador).filter(models.OperacionBorrador.id == borrador_id).first()
    if not borrador:
        raise HTTPException(status_code=404, detail="Borrador no encontrado")
    if borrador.usuario_id != current_user.id:
        raise HTTPException(status_code=403, detail="Solo puede enviar sus propios borradores")
    if borrador.estado not in ["borrador", "enviado"]:
        raise HTTPException(status_code=400, detail="La solicitud ya fue cerrada")
    borrador.estado = "enviado"
    borrador.enviado_en = utc_now()
    db.commit()
    db.refresh(borrador)
    for n in notificar_admins(
        db=db,
        tipo="operacion_solicitud",
        titulo=f"Solicitud de {borrador.tipo_operacion}",
        mensaje=f"{current_user.nombre_completo or current_user.nombre_usuario} envió una operación para revisión",
        referencia_tipo="operacion_borrador",
        referencia_id=borrador.id,
    ):
        background_tasks.add_task(enviar_notificacion_ws, n)
    return _operacion_borrador_to_dict(db, borrador)


@router.post("/operacion-borradores/{borrador_id}/aprobar", response_model=schemas.OperacionBorrador)
def aprobar_operacion_borrador(
    borrador_id: UUID,
    data: schemas.OperacionBorradorRevision,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_module_action(current_user, ["operaciones"], "stock_ajustar", "No autorizado: stock_ajustar")
    assert_admin(current_user)
    borrador = db.query(models.OperacionBorrador).filter(models.OperacionBorrador.id == borrador_id).first()
    if not borrador:
        raise HTTPException(status_code=404, detail="Borrador no encontrado")
    if borrador.estado != "enviado":
        raise HTTPException(status_code=400, detail="Solo puede aprobar solicitudes enviadas")
    borrador.estado = "aprobado"
    borrador.respuesta = data.respuesta
    borrador.revisado_por = current_user.id
    borrador.revisado_en = utc_now()
    db.commit()
    db.refresh(borrador)
    return _operacion_borrador_to_dict(db, borrador)


@router.post("/operacion-borradores/{borrador_id}/rechazar", response_model=schemas.OperacionBorrador)
def rechazar_operacion_borrador(
    borrador_id: UUID,
    data: schemas.OperacionBorradorRevision,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_module_action(current_user, ["operaciones"], "stock_ajustar", "No autorizado: stock_ajustar")
    assert_admin(current_user)
    borrador = db.query(models.OperacionBorrador).filter(models.OperacionBorrador.id == borrador_id).first()
    if not borrador:
        raise HTTPException(status_code=404, detail="Borrador no encontrado")
    if borrador.estado not in ["enviado", "borrador"]:
        raise HTTPException(status_code=400, detail="La solicitud ya fue cerrada")
    borrador.estado = "rechazado"
    borrador.respuesta = data.respuesta
    borrador.revisado_por = current_user.id
    borrador.revisado_en = utc_now()
    db.commit()
    db.refresh(borrador)
    return _operacion_borrador_to_dict(db, borrador)


@router.delete("/operacion-borradores/{borrador_id}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_operacion_borrador(
    borrador_id: UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_perm(current_user, "operaciones", "No autorizado: operaciones")
    borrador = db.query(models.OperacionBorrador).filter(models.OperacionBorrador.id == borrador_id).first()
    if not borrador:
        raise HTTPException(status_code=404, detail="Borrador no encontrado")
    if borrador.usuario_id != current_user.id and not is_admin(current_user):
        raise HTTPException(status_code=403, detail="No autorizado: eliminar")
    if borrador.estado not in ["borrador", "rechazado"] and not is_admin(current_user):
        raise HTTPException(status_code=400, detail="No se puede eliminar una solicitud enviada")
    db.delete(borrador)
    db.commit()
    return None


# === TRANSFERENCIAS ===
@router.post("/transferencias", response_model=schemas.Transferencia, status_code=status.HTTP_201_CREATED)
def crear_transferencias(
    transferencia: schemas.TransferenciaCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)):

    _require_perm(current_user, "operaciones", "No autorizado: operaciones")
    assert_almacen_access(db, current_user, transferencia.almacen_origen_id)
    # El usuario no-admin solo puede iniciar transferencias desde su propia sucursal.
    # El destino puede ser otra sucursal para reposicion inter-sucursal.
    almacen_destino = db.query(models.Almacen).filter(
        models.Almacen.id == transferencia.almacen_destino_id,
        models.Almacen.esta_activo == True,
    ).first()
    if not almacen_destino:
        raise HTTPException(status_code=404, detail="Almacén destino no encontrado o inactivo")
    almacen_origen = db.query(models.Almacen).filter(
        models.Almacen.id == transferencia.almacen_origen_id,
        models.Almacen.esta_activo == True,
    ).first()
    if not almacen_origen:
        raise HTTPException(status_code=404, detail="Almacén origen no encontrado o inactivo")
    db_transferencia = models.Transferencia(
        usuario_id=current_user.id,
        almacen_origen_id=transferencia.almacen_origen_id,
        almacen_destino_id=transferencia.almacen_destino_id,
        nota=transferencia.nota
    )
    db.add(db_transferencia)
    db.flush()
    
    seq = db.connection().execute(text("SELECT COALESCE(MAX(CAST(SPLIT_PART(numero_operacion, '-', 2) AS INTEGER)), 0) + 1 AS siguiente FROM transferencias WHERE numero_operacion IS NOT NULL")).fetchone()
    num_trf = f"TRF-{(seq[0] if seq and seq[0] else 1):05d}"
    db_transferencia.numero_operacion = num_trf
    
    for detalle in transferencia.detalles:
        # Validar que el producto esté activo (prevenir movimientos zombie)
        producto = db.query(models.Producto).filter(models.Producto.id == detalle['producto_id']).first()
        if not producto:
            raise HTTPException(status_code=404, detail=f"Producto {detalle['producto_id']} no encontrado")
        if not producto.esta_activo:
            raise HTTPException(
                status_code=400,
                detail=f"No se pueden transferir productos inactivos: {producto.nombre}"
            )
        db_detalle = models.DetalleTransferencia(
            transferencia_id=db_transferencia.id,
            producto_id=detalle['producto_id'],
            cantidad=detalle['cantidad']
        )
        db.add(db_detalle)
    
    db.commit()
    db.refresh(db_transferencia)
    for n in notificar_admins(
        db=db,
        tipo="transferencia",
        titulo=f"Transferencia {num_trf}",
        mensaje=f"Transferencia creada por {current_user.nombre_completo or current_user.nombre_usuario} desde '{almacen_origen.nombre}' hacia '{almacen_destino.nombre}'",
        referencia_tipo="transferencia",
        referencia_id=db_transferencia.id,
    ):
        background_tasks.add_task(enviar_notificacion_ws, n)
    return db_transferencia

@router.get("/transferencias", response_model=list[schemas.Transferencia])
def listar_transferencias(
    estado: str = None,
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)):
    _require_perm(current_user, "operaciones", "No autorizado: operaciones")
    query = db.query(models.Transferencia)
    if not is_admin(current_user):
        allowed_ids = get_allowed_almacen_ids(db, current_user)
        query = query.filter(
            (models.Transferencia.almacen_origen_id.in_(allowed_ids)) |
            (models.Transferencia.almacen_destino_id.in_(allowed_ids))
        )
    if estado:
        query = query.filter(models.Transferencia.estado == estado)
    return query.order_by(models.Transferencia.creado_en.desc()).offset(skip).limit(limit).all()

@router.get("/transferencias/{transferencia_id}", response_model=schemas.Transferencia)
def obtener_transferencias(
    transferencia_id: UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)):
    _require_perm(current_user, "operaciones", "No autorizado: operaciones")
    transferencia = db.query(models.Transferencia).filter(models.Transferencia.id == transferencia_id).first()
    if not transferencia:
        raise HTTPException(status_code=404, detail="Transferencia no encontrada")
    if not is_admin(current_user):
        allowed_ids = get_allowed_almacen_ids(db, current_user)
        if transferencia.almacen_origen_id not in allowed_ids and transferencia.almacen_destino_id not in allowed_ids:
            raise HTTPException(status_code=403, detail="Solo puede consultar transferencias de su sucursal asignada")
    return transferencia

@router.get("/transferencias/{transferencia_id}/detalle")
def obtener_detalle_transferencia(
    transferencia_id: UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)):
    _require_perm(current_user, "operaciones", "No autorizado: operaciones")
    transferencia = db.query(models.Transferencia).filter(models.Transferencia.id == transferencia_id).first()
    if not transferencia:
        raise HTTPException(status_code=404, detail="Transferencia no encontrada")
    if not is_admin(current_user):
        allowed_ids = get_allowed_almacen_ids(db, current_user)
        if transferencia.almacen_origen_id not in allowed_ids and transferencia.almacen_destino_id not in allowed_ids:
            raise HTTPException(status_code=403, detail="Solo puede consultar transferencias de su sucursal asignada")
    detalles = db.query(models.DetalleTransferencia).filter(
        models.DetalleTransferencia.transferencia_id == transferencia_id
    ).all()
    return [{"id": str(d.id), "producto_id": str(d.producto_id), "cantidad": float(d.cantidad)} for d in detalles]

@router.put("/transferencias/{transferencia_id}/confirmar")
def confirmar_transferencias(
    transferencia_id: UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["operaciones"], "stock_ajustar", "No autorizado: stock_ajustar")
    transferencia = assert_transferencia_origin_access(db, current_user, transferencia_id)
    if transferencia.estado != 'pendiente':
        raise HTTPException(status_code=400, detail="Solo se pueden confirmar transferencias pendientes")
    
    detalles = db.query(models.DetalleTransferencia).filter(
        models.DetalleTransferencia.transferencia_id == transferencia_id
    ).all()
    
    for detalle in detalles:
        # Validar que el producto esté activo (prevenir movimientos zombie)
        producto = db.query(models.Producto).filter(models.Producto.id == detalle.producto_id).first()
        if producto and not producto.esta_activo:
            raise HTTPException(
                status_code=400,
                detail=f"No se pueden transferir productos inactivos: {producto.nombre}"
            )
        
        # Stock origen (salida)
        stock_origen = db.query(models.Stock).filter(
            models.Stock.producto_id == detalle.producto_id,
            models.Stock.almacen_id == transferencia.almacen_origen_id
        ).first()
        
        if not stock_origen or stock_origen.cantidad < detalle.cantidad:
            raise HTTPException(status_code=400, detail=f"Stock insuficiente para producto {detalle.producto_id}")
        
        stock_antes_origen = stock_origen.cantidad
        stock_origen.cantidad -= detalle.cantidad
        
        # Registrar movimiento salida
        mov_salida = models.MovimientoStock(
            tipo="transferencia_out",
            ref_id=transferencia.id,
            producto_id=detalle.producto_id,
            almacen_id=transferencia.almacen_origen_id,
            cantidad=-detalle.cantidad,
            stock_antes=stock_antes_origen,
            stock_despues=stock_origen.cantidad,
            usuario_id=current_user.id,
            nota=f"Transferencia a {transferencia.almacen_destino_id}"
        )
        db.add(mov_salida)
        
        # Stock destino (entrada)
        stock_destino = db.query(models.Stock).filter(
            models.Stock.producto_id == detalle.producto_id,
            models.Stock.almacen_id == transferencia.almacen_destino_id
        ).first()
        
        stock_antes_destino = stock_destino.cantidad if stock_destino else 0
        
        if stock_destino:
            stock_destino.cantidad += detalle.cantidad
        else:
            stock_destino = models.Stock(
                producto_id=detalle.producto_id,
                almacen_id=transferencia.almacen_destino_id,
                cantidad=detalle.cantidad
            )
            db.add(stock_destino)
        
        # Registrar movimiento entrada
        mov_entrada = models.MovimientoStock(
            tipo="transferencia_in",
            ref_id=transferencia.id,
            producto_id=detalle.producto_id,
            almacen_id=transferencia.almacen_destino_id,
            cantidad=detalle.cantidad,
            stock_antes=stock_antes_destino,
            stock_despues=stock_destino.cantidad,
            usuario_id=current_user.id,
            nota=f"Transferencia desde {transferencia.almacen_origen_id}"
        )
        db.add(mov_entrada)
    
    transferencia.estado = 'completada'
    db.commit()
    db.refresh(transferencia)
    return transferencia

@router.put("/transferencias/{transferencia_id}/cancelar")
def cancelar_transferencias(
    transferencia_id: UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["operaciones"], "stock_ajustar", "No autorizado: stock_ajustar")
    transferencia = assert_transferencia_origin_access(db, current_user, transferencia_id)
    if transferencia.estado != 'pendiente':
        raise HTTPException(status_code=400, detail="Solo se pueden cancelar transferencias pendientes")
    
    transferencia.estado = 'cancelada'
    db.commit()
    db.refresh(transferencia)
    return transferencia

@router.put("/transferencias/{transferencia_id}/anular")
def anular_transferencia(
    transferencia_id: UUID,
    body: schemas.AnularTransferenciaRequest,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["operaciones"], "stock_ajustar", "No autorizado: stock_ajustar")
    transferencia = assert_transferencia_origin_access(db, current_user, transferencia_id)
    if transferencia.estado != 'completada':
        raise HTTPException(status_code=400, detail="Solo se pueden anular transferencias completadas")

    movimientos = db.query(models.MovimientoStock).filter(
        models.MovimientoStock.ref_id == transferencia_id,
        models.MovimientoStock.anulado == False
    ).all()

    if not movimientos:
        raise HTTPException(status_code=404, detail="No se encontraron movimientos para esta transferencia")

    for mov in movimientos:
        mov.anulado = True
        mov.anulado_en = utc_now()
        mov.anulado_por = current_user.id
        mov.anulado_motivo = body.motivo

        producto_id = mov.producto_id
        cantidad = abs(mov.cantidad)

        if mov.tipo == "transferencia_in":
            stock = db.query(models.Stock).filter(
                models.Stock.producto_id == producto_id,
                models.Stock.almacen_id == mov.almacen_id
            ).first()
            stock_antes = stock.cantidad if stock else Decimal("0")
            if stock:
                stock.cantidad -= cantidad

            mov_reverso = models.MovimientoStock(
                tipo="transferencia_out",
                ref_id=transferencia_id,
                producto_id=producto_id,
                almacen_id=mov.almacen_id,
                cantidad=-cantidad,
                stock_antes=stock_antes,
                stock_despues=stock.cantidad if stock else -cantidad,
                usuario_id=current_user.id,
                nota=f"Anulación: {body.motivo}"
            )
            db.add(mov_reverso)

        elif mov.tipo == "transferencia_out":
            stock = db.query(models.Stock).filter(
                models.Stock.producto_id == producto_id,
                models.Stock.almacen_id == mov.almacen_id
            ).first()
            if stock:
                stock.cantidad += cantidad
            else:
                stock = models.Stock(
                    producto_id=producto_id,
                    almacen_id=mov.almacen_id,
                    cantidad=cantidad
                )
                db.add(stock)

            stock_antes = stock.cantidad - cantidad if stock else 0
            mov_reverso = models.MovimientoStock(
                tipo="transferencia_in",
                ref_id=transferencia_id,
                producto_id=producto_id,
                almacen_id=mov.almacen_id,
                cantidad=cantidad,
                stock_antes=stock_antes,
                stock_despues=stock.cantidad,
                usuario_id=current_user.id,
                nota=f"Anulación: {body.motivo}"
            )
            db.add(mov_reverso)

    transferencia.estado = 'anulada'
    db.commit()
    db.refresh(transferencia)
    return transferencia


# === LOTES / BATCHES ===

@router.get("/productos/{producto_id}/lotes", response_model=list[schemas.Lote])
def listar_lotes_por_producto(
    producto_id: UUID,
    almacen_id: Optional[UUID] = None,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_any_perm(current_user, ["inventario", "ventas", "operaciones"], "No autorizado")
    query = (
        db.query(models.Lote)
        .join(models.LoteItem)
        .filter(
            models.LoteItem.producto_id == producto_id,
            models.Lote.esta_activo == True,
        )
    )
    if almacen_id:
        assert_almacen_access(db, current_user, almacen_id)
        query = query.filter(models.Lote.almacen_id == almacen_id)
    elif not is_admin(current_user):
        query = query.filter(models.Lote.almacen_id.in_(get_allowed_almacen_ids(db, current_user)))
    lotes = query.order_by(models.Lote.creado_en.desc()).all()
    return [_lote_to_schema(l) for l in lotes]


@router.get("/lotes", response_model=list[schemas.Lote])
def listar_lotes(
    producto_id: Optional[UUID] = None,
    almacen_id: Optional[UUID] = None,
    incluir_inactivos: bool = False,
    solo_con_stock: bool = False,
    search: Optional[str] = None,
    fecha_desde: Optional[str] = None,
    fecha_hasta: Optional[str] = None,
    limit: int = 200,
    offset: int = 0,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_any_perm(current_user, ["inventario", "ventas", "operaciones"], "No autorizado")
    query = db.query(models.Lote)
    if not incluir_inactivos:
        query = query.filter(models.Lote.esta_activo == True)
    if solo_con_stock:
        query = query.filter(models.Lote.items.any(models.LoteItem.cantidad_restante > 0))
    if producto_id:
        query = query.join(models.LoteItem).filter(models.LoteItem.producto_id == producto_id)
    if almacen_id:
        assert_almacen_access(db, current_user, almacen_id)
        query = query.filter(models.Lote.almacen_id == almacen_id)
    elif not is_admin(current_user):
        query = query.filter(models.Lote.almacen_id.in_(get_allowed_almacen_ids(db, current_user)))
    if search:
        query = query.filter(models.Lote.numero_lote.ilike(f"%{search}%"))
    if fecha_desde:
        try:
            fd = datetime.fromisoformat(fecha_desde)
            query = query.filter(models.Lote.creado_en >= fd)
        except ValueError:
            pass
    if fecha_hasta:
        try:
            fh = datetime.fromisoformat(fecha_hasta)
            query = query.filter(models.Lote.creado_en <= fh)
        except ValueError:
            pass
    lotes = query.order_by(models.Lote.creado_en.desc()).offset(offset).limit(limit).all()
    return [_lote_to_schema(l) for l in lotes]


@router.get("/lotes/{lote_id}", response_model=schemas.Lote)
def obtener_lote(
    lote_id: UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_any_perm(current_user, ["inventario", "ventas", "operaciones"], "No autorizado")
    lote = db.query(models.Lote).filter(models.Lote.id == lote_id).first()
    if not lote:
        raise HTTPException(status_code=404, detail="Lote no encontrado")
    assert_almacen_access(db, current_user, lote.almacen_id)
    return _lote_to_schema(lote)


@router.get("/lotes/{lote_id}/historial", response_model=schemas.LoteHistorial)
def historial_lote(
    lote_id: UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_any_perm(current_user, ["inventario", "ventas", "operaciones"], "No autorizado")
    lote = db.query(models.Lote).filter(models.Lote.id == lote_id).first()
    if not lote:
        raise HTTPException(status_code=404, detail="Lote no encontrado")
    assert_almacen_access(db, current_user, lote.almacen_id)

    origen = None
    if lote.movimiento_id:
        mov = db.query(models.MovimientoStock).filter(models.MovimientoStock.id == lote.movimiento_id).first()
        if mov:
            usr_nombre = None
            if mov.usuario_id:
                u = db.query(Usuario).filter(Usuario.id == mov.usuario_id).first()
                if u:
                    usr_nombre = u.nombre_completo or u.nombre_usuario
            origen = schemas.LoteOrigen(
                tipo=mov.tipo,
                numero_operacion=mov.numero_operacion,
                usuario_nombre=usr_nombre,
                nota=mov.nota,
                creado_en=mov.creado_en,
            )

    consumo_rows = db.execute(text("""
        SELECT dvl.detalle_venta_id, dvl.lote_item_id, dvl.cantidad, dvl.costo_unitario,
               v.id, v.numero_nota, v.creado_en,
               c.nombre_completo
        FROM detalle_venta_lotes dvl
        JOIN detalle_ventas dv ON dv.id = dvl.detalle_venta_id
        JOIN ventas v ON v.id = dv.venta_id
        LEFT JOIN clientes c ON c.id = v.cliente_id
        JOIN lote_items li ON li.id = dvl.lote_item_id
        WHERE li.lote_id = :lote_id
        ORDER BY v.creado_en DESC
    """), {"lote_id": lote_id}).fetchall()

    consumo = []
    for row in consumo_rows:
        consumo.append(schemas.LoteConsumo(
            detalle_venta_id=row[0],
            lote_item_id=row[1],
            cantidad=row[2],
            costo_unitario=row[3],
            venta_id=row[4],
            numero_nota=row[5],
            creado_en=row[6],
            cliente_nombre=row[7],
        ))

    return schemas.LoteHistorial(
        lote=_lote_to_schema(lote),
        origen=origen,
        consumo=consumo,
    )


@router.put("/lotes/{lote_id}/items/{item_id}", response_model=schemas.LoteItem)
def actualizar_item_lote(
    lote_id: UUID,
    item_id: UUID,
    data: schemas.LoteUpdate,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_module_action(current_user, ["inventario"], "editar", "No autorizado: editar lotes")
    lote = db.query(models.Lote).filter(models.Lote.id == lote_id).first()
    if not lote:
        raise HTTPException(status_code=404, detail="Lote no encontrado")
    assert_almacen_access(db, current_user, lote.almacen_id)
    item = db.query(models.LoteItem).filter(
        models.LoteItem.id == item_id, models.LoteItem.lote_id == lote_id
    ).first()
    if not item:
        raise HTTPException(status_code=404, detail="Item de lote no encontrado")
    update_data = data.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(item, key, value)
    db.commit()
    db.refresh(item)
    return schemas.LoteItem(
        id=item.id,
        lote_id=item.lote_id,
        producto_id=item.producto_id,
        costo_unitario=item.costo_unitario,
        precio_venta=item.precio_venta,
        cantidad_original=item.cantidad_original,
        cantidad_restante=item.cantidad_restante,
        compra_id=item.compra_id,
        fecha_vencimiento=item.fecha_vencimiento,
        producto_nombre=item.producto.nombre if item.producto else None,
        producto_codigo=item.producto.codigo if item.producto else None,
    )


@router.post("/lotes", response_model=schemas.Lote, status_code=status.HTTP_201_CREATED)
def crear_lote_manual(
    lote: schemas.LoteCreate,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_module_action(current_user, ["inventario"], "editar", "No autorizado: crear lotes")
    assert_almacen_access(db, current_user, lote.almacen_id)
    if not lote.items:
        raise HTTPException(status_code=400, detail="Debe incluir al menos un producto")
    db_lote = models.Lote(
        almacen_id=lote.almacen_id,
        numero_lote=lote.numero_lote,
        usuario_id=current_user.id,
    )
    db.add(db_lote)
    db.flush()
    for item in lote.items:
        producto = db.query(models.Producto).filter(models.Producto.id == item.producto_id).first()
        if not producto:
            raise HTTPException(status_code=404, detail=f"Producto {item.producto_id} no encontrado")
        db.add(models.LoteItem(
            lote_id=db_lote.id,
            producto_id=item.producto_id,
            costo_unitario=item.costo_unitario,
            precio_venta=item.precio_venta,
            cantidad_original=item.cantidad,
            cantidad_restante=item.cantidad,
            fecha_vencimiento=item.fecha_vencimiento,
        ))
    db.commit()
    db.refresh(db_lote)
    return _lote_to_schema(db_lote)


@router.post("/conteos", response_model=schemas.ConteoFisicoResponse, status_code=status.HTTP_201_CREATED)
def crear_conteo(
    data: schemas.ConteoFisicoCreate,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    assert_admin(current_user)
    assert_almacen_access(db, current_user, data.almacen_id)

    almacen = db.query(models.Almacen).filter(models.Almacen.id == data.almacen_id).first()
    if not almacen:
        raise HTTPException(status_code=404, detail="Almacén no encontrado")

    conteo = models.ConteoFisico(
        almacen_id=data.almacen_id,
        usuario_id=current_user.id,
        sucursal_id=almacen.sucursal_id,
        estado="borrador",
    )
    db.add(conteo)
    db.commit()
    db.refresh(conteo)
    return _conteo_to_response(conteo)


@router.get("/conteos", response_model=list[schemas.ConteoFisicoResponse])
def listar_conteos(
    almacen_id: Optional[UUID] = None,
    estado: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    assert_admin(current_user)
    query = db.query(models.ConteoFisico)
    if almacen_id:
        query = query.filter(models.ConteoFisico.almacen_id == almacen_id)
    if estado:
        query = query.filter(models.ConteoFisico.estado == estado)
    conteos = query.order_by(models.ConteoFisico.creado_en.desc()).all()
    return [_conteo_to_response(c) for c in conteos]


@router.get("/conteos/{conteo_id}", response_model=schemas.ConteoFisicoResponse)
def obtener_conteo(
    conteo_id: UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    assert_admin(current_user)
    conteo = db.query(models.ConteoFisico).filter(models.ConteoFisico.id == conteo_id).first()
    if not conteo:
        raise HTTPException(status_code=404, detail="Conteo no encontrado")
    return _conteo_to_response(conteo, incluir_detalles=True)


@router.post("/conteos/{conteo_id}/iniciar", response_model=schemas.ConteoFisicoResponse)
def iniciar_conteo(
    conteo_id: UUID,
    data: schemas.ConteoFisicoCreate,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    assert_admin(current_user)
    conteo = db.query(models.ConteoFisico).filter(models.ConteoFisico.id == conteo_id).first()
    if not conteo:
        raise HTTPException(status_code=404, detail="Conteo no encontrado")
    if conteo.estado not in ("borrador",):
        raise HTTPException(status_code=400, detail=f"No se puede iniciar un conteo en estado '{conteo.estado}'")

    stock_query = db.query(
        models.Stock.producto_id,
        func.coalesce(models.Stock.cantidad, 0).label("cantidad")
    ).filter(models.Stock.almacen_id == conteo.almacen_id)

    if not data.incluir_sin_stock:
        stock_query = stock_query.filter(models.Stock.cantidad > 0)

    stocks = stock_query.all()
    stock_map = {s.producto_id: s.cantidad for s in stocks}

    if data.incluir_sin_stock:
        productos_sin_stock = db.query(models.Producto).filter(
            models.Producto.esta_activo == True,
            ~models.Producto.id.in_(list(stock_map.keys()))
        ).all()
        for p in productos_sin_stock:
            stock_map[p.id] = Decimal("0")

    productos_ids = list(stock_map.keys())
    productos = db.query(models.Producto).filter(models.Producto.id.in_(productos_ids)).all()
    prod_map = {p.id: p for p in productos}

    db.query(models.ConteoFisicoDetalle).filter(
        models.ConteoFisicoDetalle.conteo_id == conteo_id
    ).delete()

    detalles = []
    for pid in productos_ids:
        prod = prod_map.get(pid)
        detalle = models.ConteoFisicoDetalle(
            conteo_id=conteo_id,
            producto_id=pid,
            stock_sistema=Decimal(str(stock_map.get(pid, 0))),
            cantidad_contada=Decimal(str(stock_map.get(pid, 0))),
            diferencia=Decimal("0"),
        )
        db.add(detalle)
        detalles.append(detalle)

    seq = db.query(models.OperacionSecuencia).filter(
        models.OperacionSecuencia.tipo == 'conteo'
    ).order_by(models.OperacionSecuencia.creado_en.desc()).first()

    next_num = 1
    if seq and seq.numero:
        try:
            num_str = seq.numero.replace('CON-', '')
            next_num = int(num_str) + 1
        except (ValueError, AttributeError):
            next_num = 1

    conteo_numero = f"CON-{next_num:05d}"
    db.add(models.OperacionSecuencia(
        operacion_id=conteo_id,
        tipo='conteo',
        numero=conteo_numero,
    ))
    conteo.numero = conteo_numero
    conteo.estado = "en_progreso"
    conteo.iniciado_en = utc_now()

    db.commit()
    db.refresh(conteo)
    return _conteo_to_response(conteo, incluir_detalles=True)


@router.put("/conteos/{conteo_id}/lineas", response_model=schemas.ConteoFisicoResponse)
def guardar_lineas_conteo(
    conteo_id: UUID,
    data: schemas.ConteoFisicoGuardarLineas,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    assert_admin(current_user)
    conteo = db.query(models.ConteoFisico).filter(models.ConteoFisico.id == conteo_id).first()
    if not conteo:
        raise HTTPException(status_code=404, detail="Conteo no encontrado")
    if conteo.estado not in ("en_progreso",):
        raise HTTPException(status_code=400, detail=f"No se puede editar un conteo en estado '{conteo.estado}'")

    detalles_db = {d.producto_id: d for d in conteo.detalles}
    for linea in data.lineas:
        detalle = detalles_db.get(linea.producto_id)
        if not detalle:
            continue
        detalle.cantidad_contada = linea.cantidad_contada
        if linea.cantidad_contada is not None:
            detalle.diferencia = Decimal(str(linea.cantidad_contada)) - detalle.stock_sistema
        else:
            detalle.diferencia = None

    conteo.actualizado_en = utc_now()
    db.commit()
    db.refresh(conteo)
    return _conteo_to_response(conteo, incluir_detalles=True)


@router.post("/conteos/{conteo_id}/completar", response_model=schemas.ConteoFisicoResponse)
def completar_conteo(
    conteo_id: UUID,
    data: schemas.ConteoFisicoCompletar,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    assert_admin(current_user)
    conteo = db.query(models.ConteoFisico).filter(models.ConteoFisico.id == conteo_id).first()
    if not conteo:
        raise HTTPException(status_code=404, detail="Conteo no encontrado")
    if conteo.estado not in ("en_progreso",):
        raise HTTPException(status_code=400, detail=f"No se puede completar un conteo en estado '{conteo.estado}'")

    conteo.nota = data.nota
    ajustes_aplicados = 0

    for detalle in conteo.detalles:
        if detalle.cantidad_contada is None or detalle.diferencia == 0:
            continue

        stock = db.query(models.Stock).filter(
            models.Stock.producto_id == detalle.producto_id,
            models.Stock.almacen_id == conteo.almacen_id,
        ).with_for_update().first()

        stock_antes = stock.cantidad if stock else Decimal("0")
        stock_despues = detalle.cantidad_contada
        diferencia = detalle.diferencia

        operacion_id = str(uuid4())
        tipo_mov = "entrada" if diferencia > 0 else "salida"

        if stock:
            stock.cantidad = stock_despues
        else:
            db.add(models.Stock(
                producto_id=detalle.producto_id,
                almacen_id=conteo.almacen_id,
                cantidad=stock_despues,
            ))

        db.add(models.MovimientoStock(
            operacion_id=operacion_id,
            tipo=tipo_mov,
            producto_id=detalle.producto_id,
            almacen_id=conteo.almacen_id,
            cantidad=abs(diferencia),
            stock_antes=stock_antes,
            stock_despues=stock_despues,
            usuario_id=current_user.id,
            nota=f"Conteo físico {conteo.numero}",
            numero_operacion=conteo.numero,
        ))
        ajustes_aplicados += 1

    conteo.estado = "completado"
    conteo.completado_en = utc_now()
    db.commit()
    db.refresh(conteo)

    if ajustes_aplicados > 0:
        background_tasks.add_task(manager.broadcast, "stock_actualizado", {
            "tipo": "conteo_fisico",
            "conteo_id": str(conteo.id),
            "conteo_numero": conteo.numero,
            "almacen_id": str(conteo.almacen_id),
            "ajustes": ajustes_aplicados,
        })

    return _conteo_to_response(conteo, incluir_detalles=True)


@router.post("/conteos/{conteo_id}/anular", response_model=schemas.ConteoFisicoResponse)
def anular_conteo(
    conteo_id: UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    assert_admin(current_user)
    conteo = db.query(models.ConteoFisico).filter(models.ConteoFisico.id == conteo_id).first()
    if not conteo:
        raise HTTPException(status_code=404, detail="Conteo no encontrado")
    if conteo.estado in ("completado", "anulado"):
        raise HTTPException(status_code=400, detail=f"No se puede anular un conteo en estado '{conteo.estado}'")

    conteo.estado = "anulado"
    conteo.anulado_en = utc_now()
    db.commit()
    db.refresh(conteo)
    return _conteo_to_response(conteo, incluir_detalles=True)


def _conteo_to_response(c: models.ConteoFisico, incluir_detalles: bool = False) -> schemas.ConteoFisicoResponse:
    detalles = []
    total_contados = 0
    total_sobrantes = Decimal("0")
    total_faltantes = Decimal("0")

    for d in c.detalles:
        contado = d.cantidad_contada is not None
        if contado:
            total_contados += 1
            if d.diferencia and d.diferencia > 0:
                total_sobrantes += d.diferencia
            elif d.diferencia and d.diferencia < 0:
                total_faltantes += abs(d.diferencia)
        if incluir_detalles:
            detalles.append(schemas.ConteoFisicoDetalleItem(
                id=d.id,
                producto_id=d.producto_id,
                producto_nombre=d.producto.nombre if d.producto else "",
                producto_codigo=d.producto.codigo if d.producto else "",
                producto_unidad=d.producto.unidad if d.producto else "unidad",
                stock_sistema=d.stock_sistema,
                cantidad_contada=d.cantidad_contada,
                diferencia=d.diferencia,
            ))

    return schemas.ConteoFisicoResponse(
        id=c.id,
        almacen_id=c.almacen_id,
        almacen_nombre=c.almacen.nombre if c.almacen else "",
        usuario_id=c.usuario_id,
        usuario_nombre=c.usuario.nombre_completo if c.usuario else "",
        sucursal_id=c.sucursal_id,
        estado=c.estado,
        numero=c.numero,
        nota=c.nota,
        creado_en=c.creado_en,
        actualizado_en=c.actualizado_en,
        iniciado_en=c.iniciado_en,
        completado_en=c.completado_en,
        anulado_en=c.anulado_en,
        total_productos=len(c.detalles),
        total_contados=total_contados,
        total_sobrantes=total_sobrantes,
        total_faltantes=total_faltantes,
        detalles=detalles,
    )


def _lote_to_schema(l: models.Lote) -> schemas.Lote:
    items = []
    for item in l.items:
        items.append(schemas.LoteItem(
            id=item.id,
            lote_id=item.lote_id,
            producto_id=item.producto_id,
            costo_unitario=item.costo_unitario,
            precio_venta=item.precio_venta,
            cantidad_original=item.cantidad_original,
            cantidad_restante=item.cantidad_restante,
            compra_id=item.compra_id,
            fecha_vencimiento=item.fecha_vencimiento,
            producto_nombre=item.producto.nombre if item.producto else None,
            producto_codigo=item.producto.codigo if item.producto else None,
        ))
    return schemas.Lote(
        id=l.id,
        almacen_id=l.almacen_id,
        numero_lote=l.numero_lote,
        movimiento_id=l.movimiento_id,
        usuario_id=l.usuario_id,
        nota=l.nota,
        esta_activo=l.esta_activo,
        creado_en=l.creado_en,
        almacen_nombre=l.almacen.nombre if l.almacen else None,
        items=items,
    )
