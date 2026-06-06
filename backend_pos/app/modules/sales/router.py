from fastapi import APIRouter, Depends, HTTPException, status, BackgroundTasks
from sqlalchemy.orm import Session, selectinload
from typing import List, Optional
from uuid import UUID
from decimal import Decimal
from datetime import datetime, date
import json

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.scope import assert_almacen_access, assert_sesion_caja_access, assert_sucursal_access, assert_venta_access, is_admin, require_user_sucursal
from app.core.timezone import local_day_to_utc_range as local_to_utc_range, utc_to_local_date, utc_to_local_iso as to_local_iso
from app.core.websocket_manager import manager
from app.modules.sales import models, schemas
from app.modules.sales.crud import (
    get_sesion_caja, get_ventas_por_sesion, get_movimientos_por_sesion
)
from app.modules.auth.models import Usuario
from app.modules.sales import models, schemas, crud
from app.modules.inventory import models as inv_models
from app.modules.inventory import crud as inventory_crud

router = APIRouter(prefix="/sales", tags=["Sales"])


def _has_any_perm(user: Usuario, required: list[str]) -> bool:
    if user.rol and (user.rol.nombre or '').lower() == 'admin':
        return True
    perms = getattr(getattr(user, 'rol', None), 'permisos', None)
    if not perms:
        return False
    codes = {p.codigo for p in perms}
    return any(c in codes for c in required)


def _require_any_perm(user: Usuario, required: list[str], detail: str):
    if not _has_any_perm(user, required):
        raise HTTPException(status_code=403, detail=detail)


def _require_module_action(user: Usuario, modules: list[str], action: str, detail: str):
    if not _has_any_perm(user, modules) or not _has_any_perm(user, [action]):
        raise HTTPException(status_code=403, detail=detail)

@router.get("/clientes", response_model=List[schemas.Cliente])
def listar_clientes(q: Optional[str] = None, incluir_inactivos: bool = False, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["ventas", "clientes", "personas"], "No autorizado: clientes_leer")
    query = db.query(models.Cliente)
    if not incluir_inactivos:
        query = query.filter(models.Cliente.esta_activo == True)
    if q and q.strip():
        query = query.filter(
            models.Cliente.nombre_completo.ilike(f"%{q.strip()}%")
        )
    return query.order_by(models.Cliente.nombre_completo.asc()).all()

@router.get("/clientes/{cliente_id}", response_model=schemas.Cliente)
def obtener_cliente(cliente_id: UUID, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["ventas", "clientes", "personas"], "No autorizado: clientes_leer")
    cliente = crud.get_cliente(db, cliente_id)
    if not cliente:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")
    return cliente

@router.post("/clientes", response_model=schemas.Cliente, status_code=status.HTTP_201_CREATED)
def crear_cliente(data: schemas.ClienteCreate, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    if not _has_any_perm(current_user, ["ventas"]):
        _require_module_action(current_user, ["clientes", "personas"], "editar", "No autorizado: clientes_crear")
    return crud.crear_cliente(db, data)

@router.put("/clientes/{cliente_id}", response_model=schemas.Cliente)
def actualizar_cliente(cliente_id: UUID, data: schemas.ClienteUpdate, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["clientes", "personas"], "editar", "No autorizado: clientes_editar")
    cliente = crud.get_cliente(db, cliente_id)
    if not cliente:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")
    for key, value in data.model_dump(exclude_unset=True).items():
        setattr(cliente, key, value)
    db.commit()
    db.refresh(cliente)
    return cliente

@router.patch("/clientes/{cliente_id}/toggle-activo", response_model=schemas.Cliente)
def toggle_cliente_activo(cliente_id: UUID, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["clientes", "personas"], "eliminar", "No autorizado: clientes_eliminar")
    cliente = crud.get_cliente(db, cliente_id)
    if not cliente:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")
    cliente.esta_activo = not cliente.esta_activo
    db.commit()
    db.refresh(cliente)
    return cliente

@router.delete("/clientes/{cliente_id}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_cliente(cliente_id: UUID, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["clientes", "personas"], "eliminar", "No autorizado: clientes_eliminar")
    cliente = crud.get_cliente(db, cliente_id)
    if not cliente:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")
    cliente.esta_activo = False
    db.commit()
    return None

@router.post("/ventas", status_code=status.HTTP_201_CREATED)
def crear_venta(data: schemas.VentaCreate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["ventas"], "No autorizado: ventas_crear")
    if not is_admin(current_user):
        data.sucursal_id = require_user_sucursal(current_user)
    else:
        assert_sucursal_access(current_user, data.sucursal_id)
    if data.almacen_id:
        assert_almacen_access(db, current_user, data.almacen_id)
    venta = crud.crear_venta(db, data, current_user.id)
    background_tasks.add_task(manager.broadcast, "venta_creada", {"venta_id": str(venta.id)})
    return {
        'id': str(venta.id),
        'numero_nota': venta.numero_nota,
        'sucursal_id': str(venta.sucursal_id),
        'almacen_id': str(venta.almacen_id) if venta.almacen_id else None,
        'usuario_id': str(venta.usuario_id),
        'sesion_caja_id': str(venta.sesion_caja_id) if venta.sesion_caja_id else None,
        'total': float(venta.total),
        'descuento': float(venta.descuento) if venta.descuento else 0,
        'descuento_tipo': venta.descuento_tipo or 'bs',
        'metodo_pago': venta.metodo_pago,
        'creado_en': to_local_iso(venta.creado_en),
        'anulada': False,
    }


@router.get("/ordenes-espera", response_model=List[schemas.OrdenEnEsperaResponse])
def listar_ordenes_espera(db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["ventas"], "No autorizado: ventas")
    ordenes = db.query(models.OrdenEnEspera).filter(
        models.OrdenEnEspera.usuario_id == current_user.id
    ).order_by(models.OrdenEnEspera.creado_en.desc()).all()

    return [
        schemas.OrdenEnEsperaResponse(
            id=o.id,
            fecha=to_local_iso(o.creado_en) or "",
            cliente=json.loads(o.cliente_payload) if o.cliente_payload else None,
            items=json.loads(o.items_payload),
            total=o.total,
            descuento=o.descuento,
            descuento_tipo=o.descuento_tipo or "bs",
            metodo_pago=o.metodo_pago or "efectivo",
            sucursal_id=o.sucursal_id,
        )
        for o in ordenes
    ]


@router.post("/ordenes-espera", response_model=schemas.OrdenEnEsperaResponse, status_code=status.HTTP_201_CREATED)
def crear_orden_espera(data: schemas.OrdenEnEsperaCreate, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["ventas"], "No autorizado: ventas")

    orden = models.OrdenEnEspera(
        usuario_id=current_user.id,
        sucursal_id=data.sucursal_id,
        cliente_payload=json.dumps(data.cliente) if data.cliente else None,
        items_payload=json.dumps(data.items, default=str),
        total=data.total,
        descuento=data.descuento,
        descuento_tipo=data.descuento_tipo,
        metodo_pago=data.metodo_pago,
    )
    db.add(orden)
    db.commit()
    db.refresh(orden)

    return schemas.OrdenEnEsperaResponse(
        id=orden.id,
        fecha=to_local_iso(orden.creado_en) or "",
        cliente=data.cliente,
        items=data.items,
        total=orden.total,
        descuento=orden.descuento,
        descuento_tipo=orden.descuento_tipo or "bs",
        metodo_pago=orden.metodo_pago or "efectivo",
        sucursal_id=orden.sucursal_id,
    )


@router.delete("/ordenes-espera/{orden_id}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_orden_espera(orden_id: UUID, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["ventas"], "No autorizado: ventas")
    orden = db.query(models.OrdenEnEspera).filter(
        models.OrdenEnEspera.id == orden_id,
        models.OrdenEnEspera.usuario_id == current_user.id,
    ).first()
    if not orden:
        raise HTTPException(status_code=404, detail="Orden en espera no encontrada")
    db.delete(orden)
    db.commit()
    return None


@router.get("/ventas")
def listar_ventas(
    skip: int = 0, 
    limit: int = 100000, 
    sucursal_id: Optional[UUID] = None,
    fecha_inicio: str = None,
    fecha_fin: str = None,
    search: str = None,
    db: Session = Depends(get_db), 
    current_user: Usuario = Depends(get_current_user)
):
    _require_any_perm(current_user, ["ventas"], "No autorizado: ventas_leer")
    es_admin = bool(current_user.rol and (current_user.rol.nombre or '').lower() == 'admin')
    if not es_admin:
        if sucursal_id and sucursal_id != current_user.sucursal_id:
            raise HTTPException(status_code=403, detail="Solo puede consultar ventas de su sucursal asignada")
        sucursal_id = require_user_sucursal(current_user)
    query = db.query(models.Venta).options(
        selectinload(models.Venta.cliente),
        selectinload(models.Venta.usuario),
    )
    if sucursal_id:
        query = query.filter(models.Venta.sucursal_id == sucursal_id)
    if fecha_inicio:
        local_start, _ = local_to_utc_range(fecha_inicio)
        query = query.filter(models.Venta.creado_en >= local_start)
    if fecha_fin:
        _, local_end = local_to_utc_range(fecha_fin)
        query = query.filter(models.Venta.creado_en < local_end)
    if search and search.strip():
        search_pattern = f"%{search.strip()}%"
        try:
            num_search = int(search.strip())
            query = query.filter(models.Venta.numero_nota == num_search)
        except ValueError:
            query = query.outerjoin(models.Cliente).filter(
                models.Cliente.nombre_completo.ilike(search_pattern)
            )
    else:
        query = query.outerjoin(models.Cliente)
    
    total = query.count()
    ventas_raw = query.order_by(models.Venta.numero_nota.desc()).offset(skip).limit(limit).all()
    
    result_ventas = []
    for v in ventas_raw:
        item = {
            'id': str(v.id),
            'numero_nota': v.numero_nota,
            'total': float(v.total),
            'metodo_pago': v.metodo_pago,
            'descuento': float(v.descuento) if v.descuento else 0,
            'descuento_tipo': v.descuento_tipo or 'bs',
            'anulada': v.anulada or False,
            'creado_en': to_local_iso(v.creado_en),
            'sucursal_id': str(v.sucursal_id) if v.sucursal_id else None,
        }
        if v.cliente:
            item['cliente_nombre'] = v.cliente.nombre_completo
            item['cliente_nit'] = v.cliente.nit or ''
        if v.usuario:
            item['usuario_nombre'] = v.usuario.nombre_usuario
            item['usuario_nombre_completo'] = getattr(v.usuario, 'nombre_completo', None) or v.usuario.nombre_usuario
        result_ventas.append(item)
    
    return {
        'ventas': result_ventas,
        'total': total,
        'total_ventas': sum(float(v.total) for v in ventas_raw)
    }

@router.get("/ventas/{venta_id}/detalles", response_model=List[schemas.DetalleVenta])
def obtener_detalles_venta(venta_id: UUID, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["ventas"], "No autorizado: ventas_leer")
    assert_venta_access(db, current_user, venta_id)
    return db.query(models.DetalleVenta).filter(models.DetalleVenta.venta_id == venta_id).all()

@router.get("/ventas/{venta_id}", response_model=schemas.VentaConDetalles)
def obtener_venta(venta_id: UUID, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["ventas"], "No autorizado: ventas_leer")
    venta = db.query(models.Venta).options(
        selectinload(models.Venta.detalles).selectinload(models.DetalleVenta.producto),
        selectinload(models.Venta.cliente),
        selectinload(models.Venta.usuario),
    ).filter(models.Venta.id == venta_id).first()
    if not venta:
        raise HTTPException(status_code=404, detail="Venta no encontrada")
    assert_sucursal_access(current_user, venta.sucursal_id)
    
    result = {
        **schemas.Venta.model_validate(venta).model_dump(),
        'creado_en': to_local_iso(venta.creado_en),
        'detalles': [],
    }
    
    # Enrich detalles with product info
    for d in venta.detalles:
        detalle_dict = schemas.DetalleVenta.model_validate(d).model_dump()
        if d.producto:
            detalle_dict['producto_nombre'] = d.producto.nombre
            detalle_dict['producto_codigo'] = d.producto.codigo
        result['detalles'].append(detalle_dict)
    
    if venta.cliente:
        result['cliente_nombre'] = venta.cliente.nombre_completo
        result['cliente_nit'] = venta.cliente.nit
    
    if venta.usuario:
        result['usuario_nombre'] = venta.usuario.nombre_usuario
        result['usuario_nombre_completo'] = getattr(venta.usuario, 'nombre_completo', None) or venta.usuario.nombre_usuario
    
    result['subtotal'] = float(venta.total) + float(venta.descuento or 0)
    
    return result

@router.post("/ventas/{venta_id}/anular")
def anular_venta(
    venta_id: UUID,
    body: schemas.AnularVentaRequest,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_module_action(current_user, ["ventas"], "ventas_anular", "No autorizado: ventas_anular")
    venta = assert_venta_access(db, current_user, venta_id)
    
    if venta.anulada:
        raise HTTPException(status_code=400, detail="La venta ya está anulada")
    
    if venta.sesion_caja_id:
        sesion = db.query(models.SesionCaja).filter(models.SesionCaja.id == venta.sesion_caja_id).first()
        if sesion and sesion.estado == "cerrada":
            raise HTTPException(status_code=400, detail="No se puede anular esta venta porque el turno de caja donde se realizó ya fue cerrado. Debe procesar una Devolución.")
    
    # Revertir stock: crear movimiento de entrada por cada producto
    for detalle in venta.detalles:
        producto = db.query(inv_models.Producto).filter(inv_models.Producto.id == detalle.producto_id).first()
        # Buscar stock
        stock = db.query(inv_models.Stock).filter(
            inv_models.Stock.producto_id == detalle.producto_id,
            inv_models.Stock.almacen_id == venta.almacen_id
        ).first()
        
        stock_antes = float(stock.cantidad) if stock else 0
        
        if producto and producto.controlar_stock and stock:
            stock.cantidad = Decimal(str(stock_antes + float(detalle.cantidad)))
        stock_despues = float(stock.cantidad) if stock else stock_antes
        
        # Crear movimiento de entrada en inventario
        mov = inv_models.MovimientoStock(
            producto_id=detalle.producto_id,
            almacen_id=venta.almacen_id,
            cantidad=detalle.cantidad,
            tipo="entrada",
            nota=f"Anulación Venta N° {venta.numero_nota}",
            numero_operacion=f"VTA-{venta.numero_nota}",
            usuario_id=current_user.id,
            stock_antes=stock_antes,
            stock_despues=stock_despues,
        )
        db.add(mov)
    
    # Marcar venta como anulada
    venta.anulada = True
    venta.anulada_en = datetime.utcnow()
    venta.anulada_por = current_user.id
    venta.anulada_motivo = body.motivo
    
    db.commit()
    
    return {"success": True, "mensaje": f"Venta #{venta.numero_nota} anulada correctamente"}

# === SESIONES DE CAJA ===
@router.post("/sesiones-caja", response_model=schemas.SesionCajaSchema, status_code=status.HTTP_201_CREATED)
def abrir_caja(data: schemas.SesionCajaCreate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["caja"], "caja_abrir", "No autorizado: caja_abrir")
    es_admin = bool(current_user.rol and (current_user.rol.nombre or '').lower() == 'admin')
    if not es_admin:
        if not current_user.sucursal_id:
            raise HTTPException(status_code=403, detail="El usuario no tiene sucursal asignada")
        if current_user.sucursal_id != data.sucursal_id:
            raise HTTPException(status_code=403, detail="Solo puede abrir caja en su sucursal asignada")
    existe = crud.get_sesion_caja_abierta(db, data.sucursal_id)
    if existe:
        raise HTTPException(status_code=400, detail="Ya existe una sesión de caja abierta para esta sucursal")
    
    sesion = crud.abrir_sesion_caja(db, data, current_user.id)
    background_tasks.add_task(manager.broadcast, "caja_abierta", {"sesion_id": str(sesion.id), "sucursal_id": str(sesion.sucursal_id)})
    return {
        "id": sesion.id,
        "usuario_id": sesion.usuario_id,
        "sucursal_id": sesion.sucursal_id,
        "apertura_en": to_local_iso(sesion.apertura_en),
        "cierre_en": None,
        "monto_apertura": float(sesion.monto_apertura),
        "monto_real": None,
        "estado": sesion.estado,
        "nota_cierre": None,
        "sucursal_nombre": None,
        "usuario_nombre": current_user.nombre_usuario
    }

@router.get("/sesiones-caja/activa", response_model=schemas.SesionCajaSchema | None)
def sesion_activa(sucursal_id: UUID, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["caja"], "No autorizado: caja")
    assert_sucursal_access(current_user, sucursal_id)
    sesion = crud.get_sesion_caja_abierta(db, sucursal_id)
    if not sesion:
        return None
    return {
        "id": sesion.id,
        "usuario_id": sesion.usuario_id,
        "sucursal_id": sesion.sucursal_id,
        "apertura_en": to_local_iso(sesion.apertura_en),
        "cierre_en": None,
        "monto_apertura": float(sesion.monto_apertura),
        "monto_real": None,
        "estado": sesion.estado,
        "nota_cierre": None,
        "sucursal_nombre": sesion.sucursal.nombre if sesion.sucursal else None,
        "usuario_nombre": sesion.usuario.nombre_usuario if sesion.usuario else None,
        "usuario_nombre_completo": getattr(sesion.usuario, 'nombre_completo', None) or (sesion.usuario.nombre_usuario if sesion.usuario else None),
    }

@router.post("/sesiones-caja/{sesion_id}/cerrar", response_model=schemas.SesionCajaSchema)
def cerrar_caja(sesion_id: UUID, data: schemas.CierreCajaSchema, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["caja"], "caja_cerrar", "No autorizado: caja_cerrar")
    assert_sesion_caja_access(db, current_user, sesion_id)
    sesion = crud.cerrar_sesion_caja(db, sesion_id, Decimal(str(data.monto_real)), data.nota)
    if not sesion:
        raise HTTPException(status_code=400, detail="Sesión de caja no encontrada o ya está cerrada")
    
    background_tasks.add_task(manager.broadcast, "caja_cerrada", {"sesion_id": str(sesion.id), "sucursal_id": str(sesion.sucursal_id)})
    return {
        "id": sesion.id,
        "usuario_id": sesion.usuario_id,
        "sucursal_id": sesion.sucursal_id,
        "apertura_en": to_local_iso(sesion.apertura_en),
        "cierre_en": to_local_iso(sesion.cierre_en),
        "monto_apertura": float(sesion.monto_apertura),
        "monto_real": float(sesion.monto_real) if sesion.monto_real else None,
        "estado": sesion.estado,
        "nota_cierre": sesion.nota_cierre,
        "sucursal_nombre": sesion.sucursal.nombre if sesion.sucursal else None,
        "usuario_nombre": sesion.usuario.nombre_usuario if sesion.usuario else None,
        "usuario_nombre_completo": getattr(sesion.usuario, 'nombre_completo', None) or (sesion.usuario.nombre_usuario if sesion.usuario else None),
    }

# === MOVIMIENTOS DE CAJA ===
@router.post("/movimientos-caja", response_model=schemas.MovimientoCaja, status_code=status.HTTP_201_CREATED)
def crear_movimiento(data: schemas.MovimientoCajaCreate, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["caja"], "caja_abrir", "No autorizado: caja_abrir")
    sesion = db.query(models.SesionCaja).filter(
        models.SesionCaja.id == data.sesion_caja_id,
        models.SesionCaja.estado == "abierta"
    ).first()
    if not sesion:
        raise HTTPException(status_code=400, detail="Sesión de caja no encontrada o cerrada")
    assert_sucursal_access(current_user, sesion.sucursal_id)
    
    movimiento = models.MovimientoCaja(
        sesion_caja_id=data.sesion_caja_id,
        tipo=data.tipo,
        monto=data.monto,
        concepto=data.concepto,
        comprobante=data.comprobante,
        usuario_id=current_user.id
    )
    db.add(movimiento)
    db.commit()
    db.refresh(movimiento)
    return movimiento

@router.get("/movimientos-caja/{sesion_id}", response_model=List[schemas.MovimientoCaja])
def listar_movimientos(sesion_id: UUID, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["caja"], "No autorizado: caja")
    assert_sesion_caja_access(db, current_user, sesion_id)
    return db.query(models.MovimientoCaja).filter(
        models.MovimientoCaja.sesion_caja_id == sesion_id
    ).order_by(models.MovimientoCaja.created_at.desc()).all()

# === REPORTE Z / CIERRE DE CAJA ===
@router.get("/sesiones-caja/{sesion_id}/reporte-z", response_model=schemas.ReporteZResponse)
def obtener_reporte_z(sesion_id: UUID, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["caja"], "No autorizado: caja")
    sesion = assert_sesion_caja_access(db, current_user, sesion_id)

    # Obtener ventas de la sesión con detalles
    ventas = db.query(models.Venta).options(
        selectinload(models.Venta.detalles).selectinload(models.DetalleVenta.producto),
    ).filter(
        models.Venta.sesion_caja_id == sesion_id,
        models.Venta.anulada == False
    ).order_by(models.Venta.numero_nota.asc()).all()

    # Obtener movimientos manuales
    movimientos = db.query(models.MovimientoCaja).options(
        selectinload(models.MovimientoCaja.usuario),
    ).filter(
        models.MovimientoCaja.sesion_caja_id == sesion_id
    ).order_by(models.MovimientoCaja.created_at.asc()).all()

    # Calcular resumen de ventas
    ingresos_efectivo = sum(v.total for v in ventas if v.metodo_pago == 'efectivo')
    ingresos_qr = sum(v.total for v in ventas if v.metodo_pago == 'qr')
    ingresos_transferencia = sum(v.total for v in ventas if v.metodo_pago == 'transferencia')
    ingresos_tarjeta = sum(v.total for v in ventas if v.metodo_pago == 'tarjeta')
    total_general = sum(v.total for v in ventas)

    # Consolidado GROUP BY producto
    from sqlalchemy import func as sql_func
    productos_vendidos = db.query(
        models.DetalleVenta.producto_id,
        models.Producto.nombre,
        sql_func.sum(models.DetalleVenta.cantidad).label('cantidad_total'),
        sql_func.sum(models.DetalleVenta.subtotal).label('subtotal_total')
    ).join(
        models.Producto, models.DetalleVenta.producto_id == models.Producto.id
    ).join(
        models.Venta, models.DetalleVenta.venta_id == models.Venta.id
    ).filter(
        models.Venta.sesion_caja_id == sesion_id,
        models.Venta.anulada == False
    ).group_by(
        models.DetalleVenta.producto_id,
        models.Producto.nombre
    ).order_by(
        sql_func.sum(models.DetalleVenta.subtotal).desc()
    ).all()

    productos_consolidados = [
        schemas.ProductoConsolidadoSchema(
            producto_nombre=p.nombre,
            cantidad_total=float(p.cantidad_total),
            subtotal_total=float(p.subtotal_total)
        )
        for p in productos_vendidos
    ]

    # Convertir ventas a tickets CON detalles anidados
    tickets = []
    for v in ventas:
        ticket_detalles = [
            schemas.DetalleTicketVenta(
                producto_nombre=d.producto.nombre if d.producto else 'N/A',
                nota_adicional=d.nota_adicional,
                cantidad=float(d.cantidad),
                subtotal=float(d.subtotal)
            )
            for d in v.detalles
        ]

        tickets.append(schemas.TicketVentaSchema(
            numero_nota=v.numero_nota,
            creado_en=to_local_iso(v.creado_en),
            metodo_pago=v.metodo_pago,
            total=float(v.total),
            detalles=ticket_detalles
        ))

    # Convertir movimientos
    movs = [
        schemas.MovimientoCajaSchema(
            id=m.id,
            tipo=m.tipo,
            monto=float(m.monto),
            concepto=m.concepto,
            comprobante=m.comprobante,
            usuario_nombre=m.usuario.nombre_usuario if m.usuario else None,
            created_at=to_local_iso(m.created_at)
        )
        for m in movimientos
    ]
    print(f"[REPORTE-Z] sesion={sesion_id} ventas={len(ventas)} movimientos={len(movs)}")

    return schemas.ReporteZResponse(
        sesion_id=sesion.id,
        apertura_en=to_local_iso(sesion.apertura_en),
        cierre_en=to_local_iso(sesion.cierre_en) if sesion.cierre_en else None,
        monto_apertura=float(sesion.monto_apertura),
        monto_real=float(sesion.monto_real) if sesion.monto_real else None,
        estado=sesion.estado,
        usuario_apertura=sesion.usuario.nombre_usuario if sesion.usuario else None,
        resumen_ventas={
            "efectivo": float(ingresos_efectivo),
            "qr": float(ingresos_qr),
            "transferencia": float(ingresos_transferencia),
            "tarjeta": float(ingresos_tarjeta),
            "total_general": float(total_general),
            "total_ventas": len(ventas)
        },
        productos_vendidos=productos_consolidados,
        ventas=tickets,
        movimientos=movs
    )

# === RESUMEN DE CAJA ===
@router.get("/caja/{sesion_id}/resumen", response_model=schemas.ResumenCaja)
def obtener_resumen_caja(sesion_id: UUID, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["caja"], "No autorizado: caja")
    sesion = assert_sesion_caja_access(db, current_user, sesion_id)
    
    # Ventas NO anuladas de la sesión
    ventas = db.query(models.Venta).filter(
        models.Venta.sesion_caja_id == sesion_id,
        models.Venta.anulada == False
    ).all()
    
    ingresos_efectivo = sum(v.total for v in ventas if v.metodo_pago == 'efectivo')
    ingresos_transferencia = sum(v.total for v in ventas if v.metodo_pago == 'transferencia')
    ingresos_qr = sum(v.total for v in ventas if v.metodo_pago == 'qr')
    ingresos_tarjeta = sum(v.total for v in ventas if v.metodo_pago == 'tarjeta')
    
    # Egresos e ingresos de movimientos manuales
    movimientos = db.query(models.MovimientoCaja).filter(
        models.MovimientoCaja.sesion_caja_id == sesion_id
    ).all()
    
    total_egresos = sum(m.monto for m in movimientos if m.tipo == 'egreso')
    ingresos_manuales = sum(m.monto for m in movimientos if m.tipo == 'ingreso')
    
    return schemas.ResumenCaja(
        monto_apertura=float(sesion.monto_apertura),
        ingresos_efectivo=float(ingresos_efectivo + ingresos_manuales),
        ingresos_transferencia=float(ingresos_transferencia),
        ingresos_qr=float(ingresos_qr),
        ingresos_tarjeta=float(ingresos_tarjeta),
        egresos=float(total_egresos),
        efectivo_esperado=float(sesion.monto_apertura + ingresos_efectivo + ingresos_manuales - total_egresos),
        total_ventas=len(ventas)
    )

# === HISTORIAL DE SESIONES (PARA ADMIN) ===
@router.get("/reportes/ventas-diarias", response_model=List[schemas.ReporteVentasDiarias])
def obtener_reporte_ventas_diarias(
    fecha_inicio: date,
    fecha_fin: date,
    sucursal_id: Optional[UUID] = None,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_any_perm(current_user, ["reportes", "ventas"], "No autorizado: reportes")
    if not is_admin(current_user):
        if sucursal_id and sucursal_id != current_user.sucursal_id:
            raise HTTPException(status_code=403, detail="Solo puede consultar reportes de su sucursal asignada")
        sucursal_id = require_user_sucursal(current_user)
    # Validate date range
    if fecha_inicio > fecha_fin:
        raise HTTPException(status_code=400, detail="La fecha de inicio no puede ser mayor que la fecha de fin")
    
    # Build base query joining necessary tables
    query = db.query(
        models.Venta,
        models.DetalleVenta,
        models.Producto,
        models.Almacen,
        models.Sucursal
    ).join(
        models.DetalleVenta, models.Venta.id == models.DetalleVenta.venta_id
    ).join(
        models.Producto, models.DetalleVenta.producto_id == models.Producto.id
    ).join(
        models.Almacen, models.Venta.almacen_id == models.Almacen.id
    ).join(
        models.Sucursal, models.Almacen.sucursal_id == models.Sucursal.id
    ).filter(
        models.Venta.anulada == False  # Exclude anulled sales
    )
    
    # Apply timezone-aware date filters
    local_start, _ = local_to_utc_range(fecha_inicio.isoformat())
    query = query.filter(models.Venta.creado_en >= local_start)
    _, local_end = local_to_utc_range(fecha_fin.isoformat())
    query = query.filter(models.Venta.creado_en < local_end)
    
    # Apply sucursal filter if provided
    if sucursal_id:
        query = query.filter(models.Sucursal.id == sucursal_id)
    
    # Execute query and get results
    results = query.all()
    
    # Group results by date and sucursal
    grouped_data = {}
    for venta, detalle, producto, almacen, sucursal in results:
        fecha_key = utc_to_local_date(venta.creado_en)
        sucursal_key = sucursal.id
        group_key = (fecha_key, sucursal_key)
        
        if group_key not in grouped_data:
            grouped_data[group_key] = {
                'fecha': fecha_key,
                'sucursal_id': sucursal.id,
                'sucursal_nombre': sucursal.nombre,
                'ventas': {},
                'total_ventas': 0,
                'monto_total': Decimal("0")
            }
        
        # Initialize venta data if not exists
        if venta.id not in grouped_data[group_key]['ventas']:
            grouped_data[group_key]['ventas'][venta.id] = {
                'venta_id': venta.id,
                'numero_nota': venta.numero_nota,
                'creado_en': to_local_iso(venta.creado_en),
                'cliente_nombre': venta.cliente.nombre_completo if venta.cliente else None,
                'cliente_nit': venta.cliente.nit if venta.cliente else None,
                'metodo_pago': venta.metodo_pago,
                'total': venta.total,
                'productos': []
            }
            grouped_data[group_key]['total_ventas'] += 1
            grouped_data[group_key]['monto_total'] += venta.total
        
        # Add product to venta
        grouped_data[group_key]['ventas'][venta.id]['productos'].append({
            'producto_id': producto.id,
            'producto_codigo': producto.codigo,
            'producto_nombre': producto.nombre,
            'cantidad': detalle.cantidad,
            'precio_unitario': detalle.precio_unitario,
            'subtotal': detalle.subtotal
        })
    
    # Convert grouped data to response format
    response = []
    for group_key, group_data in grouped_data.items():
        ventas_detalladas = []
        for venta_data in group_data['ventas'].values():
            productos_detalle = [
                schemas.ProductoVentaDetalle(**producto) 
                for producto in venta_data['productos']
            ]
            venta_detallada = schemas.VentaDetallada(
                venta_id=venta_data['venta_id'],
                numero_nota=venta_data['numero_nota'],
                creado_en=venta_data['creado_en'],
                cliente_nombre=venta_data['cliente_nombre'],
                cliente_nit=venta_data['cliente_nit'],
                metodo_pago=venta_data['metodo_pago'],
                total=venta_data['total'],
                productos=productos_detalle
            )
            ventas_detalladas.append(venta_detallada)
        
        reporte_diario = schemas.ReporteVentasDiarias(
            fecha=group_data['fecha'],
            sucursal_id=group_data['sucursal_id'],
            sucursal_nombre=group_data['sucursal_nombre'],
            ventas=ventas_detalladas,
            total_ventas=group_data['total_ventas'],
            monto_total=group_data['monto_total']
        )
        response.append(reporte_diario)
    
    # Sort by date and sucursal name for consistent output
    response.sort(key=lambda x: (x.fecha, x.sucursal_nombre))
    
    return response

@router.get("/historial-caja", response_model=List[schemas.SesionCajaCompleta])
def historial_cajas(skip: int = 0, limit: int = 100000, sucursal_id: Optional[UUID] = None,
    fecha_desde: str = None, fecha_hasta: str = None,
    db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    from app.modules.inventory.models import Sucursal

    es_admin = bool(current_user.rol and (current_user.rol.nombre or '').lower() == 'admin')
    if not es_admin:
        if sucursal_id and sucursal_id != current_user.sucursal_id:
            raise HTTPException(status_code=403, detail="Solo puede consultar historial de caja de su sucursal asignada")
        sucursal_id = require_user_sucursal(current_user)
    
    query = db.query(models.SesionCaja).outerjoin(Usuario, models.SesionCaja.usuario_id == Usuario.id).outerjoin(Sucursal, models.SesionCaja.sucursal_id == Sucursal.id)
    if sucursal_id:
        query = query.filter(models.SesionCaja.sucursal_id == sucursal_id)
    if fecha_desde:
        s, _ = local_to_utc_range(fecha_desde)
        query = query.filter(models.SesionCaja.apertura_en >= s)
    if fecha_hasta:
        _, e = local_to_utc_range(fecha_hasta)
        query = query.filter(models.SesionCaja.apertura_en < e)
    
    sesiones = query.order_by(models.SesionCaja.apertura_en.desc()).offset(skip).limit(limit).all()
    
    resultado = []
    for sesion in sesiones:
        resultado.append({
            "id": sesion.id,
            "usuario_id": sesion.usuario_id,
            "sucursal_id": sesion.sucursal_id,
            "apertura_en": to_local_iso(sesion.apertura_en),
            "cierre_en": to_local_iso(sesion.cierre_en),
            "monto_apertura": sesion.monto_apertura,
            "monto_real": sesion.monto_real,
            "estado": sesion.estado,
            "nota_cierre": sesion.nota_cierre,
            "sucursal_nombre": sesion.sucursal.nombre if sesion.sucursal else None,
            "usuario_nombre": sesion.usuario.nombre_usuario if sesion.usuario else None
        })
    return resultado
