from sqlalchemy.orm import Session
from sqlalchemy import text, func
from uuid import UUID, uuid4
from decimal import Decimal, InvalidOperation
from fastapi import HTTPException

from app.modules.sales import models, schemas
from app.modules.inventory.models import Almacen, Stock, MovimientoStock, Sucursal, Lote, LoteItem, ProductoComponenteVenta, ProductoPresentacion, SucursalProducto, SucursalPresentacionPrecio
from app.modules.inventory import crud as inventory_crud
from app.modules.config.models import ConfiguracionSistema
from app.modules.interadmin.reservas import reservas_activas_por_lote_item, stock_reservado, stock_reservado_pos_session_producto
from app.core.scope import is_admin
from app.core.timezone import utc_now


def _consumir_lotes_fifo(
    db,
    producto_id: UUID,
    almacen_id: UUID,
    cantidad_requerida: Decimal,
    producto_id_str: str = "",
    reservas_session_id: UUID | None = None,
) -> list[dict]:
    """
    Consume stock from oldest active lote items (FIFO), respecting interadmin reservations.
    Returns [{lote_item_id, cantidad, costo_unitario}].
    """
    if reservas_session_id:
        reservas = db.query(models.PosSessionReserva).join(
            LoteItem, LoteItem.id == models.PosSessionReserva.lote_item_id
        ).join(
            Lote, Lote.id == LoteItem.lote_id
        ).filter(
            models.PosSessionReserva.session_id == reservas_session_id,
            models.PosSessionReserva.estado == "reservada",
            models.PosSessionReserva.expira_en > utc_now(),
            LoteItem.producto_id == producto_id,
            Lote.almacen_id == almacen_id,
        ).order_by(Lote.creado_en.asc(), LoteItem.id.asc()).with_for_update().all()
        required = Decimal(str(cantidad_requerida))
        consumido = []
        for reserva in reservas:
            if required <= 0:
                break
            pendiente = Decimal(str(reserva.cantidad_reservada)) - Decimal(str(reserva.cantidad_consumida or 0))
            if pendiente <= 0:
                continue
            tomar = min(required, pendiente)
            reserva.cantidad_consumida = Decimal(str(reserva.cantidad_consumida or 0)) + tomar
            if reserva.cantidad_consumida >= reserva.cantidad_reservada:
                reserva.estado = "consumida"
            reserva.actualizado_en = utc_now()
            consumido.append({
                "lote_item_id": reserva.lote_item_id,
                "cantidad": tomar,
                "costo_unitario": reserva.costo_unitario_snapshot,
            })
            required -= tomar
        if required > 0:
            raise HTTPException(status_code=409, detail=f"La reserva de stock para '{producto_id_str or producto_id}' ya no está completa")
        return consumido

    from app.modules.interadmin.reservas import reservas_activas_por_lote_item as _reservas_por_lote
    items = db.query(LoteItem).join(Lote).filter(
        LoteItem.producto_id == producto_id,
        Lote.almacen_id == almacen_id,
        Lote.esta_activo == True,
        LoteItem.cantidad_restante > 0
    ).order_by(Lote.creado_en.asc(), LoteItem.id.asc()).with_for_update().all()

    if not items:
        return []
    reservados = _reservas_por_lote(db, [i.id for i in items])
    required = Decimal(str(cantidad_requerida))
    consumido = []

    for item in items:
        if required <= 0:
            break
        disponible = Decimal(str(item.cantidad_restante)) - reservados.get(str(item.id), Decimal("0"))
        if disponible <= 0:
            continue
        tomar = min(required, disponible)
        consumido.append({
            "lote_item_id": item.id,
            "cantidad": tomar,
            "costo_unitario": item.costo_unitario,
        })
        required -= tomar

    return consumido


def _cantidad_stock_desde_venta(producto: models.Producto | None, cantidad_venta: Decimal) -> Decimal:
    if not producto or not producto.controlar_stock:
        return cantidad_venta
    if producto.usa_conversion and producto.factor_conversion and producto.factor_conversion != 1:
        return cantidad_venta / Decimal(str(producto.factor_conversion))
    unidad = (producto.unidad or "unidad").strip().lower()
    if unidad in ("u", "unidades", "envase", "envases", "galon", "galón", "galones", "caja", "cajas", "rollo", "rollos"):
        unidad = "unidad"
    if unidad == "unidad" and producto.equivalencia_litros and producto.equivalencia_litros != 1:
        es_preparado = producto.categoria and producto.categoria.tipo_uso == 'preparado'
        if es_preparado:
            return cantidad_venta / Decimal(str(producto.equivalencia_litros))
    return cantidad_venta


def _get_presentacion_base(db: Session, producto_id: UUID) -> ProductoPresentacion | None:
    return db.query(ProductoPresentacion).filter(
        ProductoPresentacion.producto_id == producto_id,
        ProductoPresentacion.es_base == True,
        ProductoPresentacion.esta_activo == True,
    ).first()


def _resolver_item_comercial(db: Session, detalle: schemas.DetalleVentaCreate, sucursal_id: UUID):
    producto = db.query(models.Producto).filter(models.Producto.id == detalle.producto_id).first()
    if not producto:
        raise HTTPException(status_code=404, detail="Uno o más productos no existen")
    if not producto.esta_activo:
        raise HTTPException(status_code=400, detail=f"El producto '{producto.nombre}' está inactivo")

    presentacion = None
    if detalle.presentacion_id:
        presentacion = db.query(ProductoPresentacion).filter(ProductoPresentacion.id == detalle.presentacion_id).first()
    else:
        presentacion = _get_presentacion_base(db, producto.id)
    if not presentacion or presentacion.producto_id != producto.id or not presentacion.esta_activo or not presentacion.permite_venta:
        raise HTTPException(status_code=400, detail=f"Presentación inválida para '{producto.nombre}'")

    habilitado = db.query(SucursalProducto).filter(
        SucursalProducto.sucursal_id == sucursal_id,
        SucursalProducto.producto_id == producto.id,
        SucursalProducto.cuenta_admin_id == producto.cuenta_admin_id,
        SucursalProducto.esta_habilitado_venta == True,
    ).first()
    if not habilitado:
        raise HTTPException(status_code=400, detail=f"El producto '{producto.nombre}' no está habilitado en esta tienda")

    precio = db.query(SucursalPresentacionPrecio).filter(
        SucursalPresentacionPrecio.sucursal_id == sucursal_id,
        SucursalPresentacionPrecio.presentacion_id == presentacion.id,
        SucursalPresentacionPrecio.cuenta_admin_id == producto.cuenta_admin_id,
        SucursalPresentacionPrecio.esta_activo == True,
    ).first()
    if not precio:
        raise HTTPException(status_code=400, detail=f"La presentación '{presentacion.nombre}' no tiene precio para esta tienda")
    return producto, presentacion, Decimal(str(precio.precio_venta)), precio.precio_minimo


def _resolver_precio_negociado(
    precio_solicitado,
    precio_minimo,
    etiqueta: str,
    *,
    validar_minimo: bool = True,
) -> Decimal:
    """Valida un precio del POS contra los límites comerciales vigentes."""
    try:
        solicitado = Decimal(str(precio_solicitado)).quantize(Decimal("0.01"))
        minimo = Decimal(str(precio_minimo)).quantize(Decimal("0.01")) if precio_minimo is not None else None
    except (InvalidOperation, TypeError, ValueError):
        raise HTTPException(status_code=400, detail=f"El precio de '{etiqueta}' es inválido")

    if not solicitado.is_finite() or solicitado < 0:
        raise HTTPException(status_code=400, detail=f"El precio de '{etiqueta}' debe ser un valor válido mayor o igual a cero")
    if validar_minimo and minimo is not None and solicitado < minimo:
        raise HTTPException(
            status_code=400,
            detail=f"El precio de '{etiqueta}' no puede ser menor a Bs {float(minimo):,.2f}",
        )
    return solicitado

def get_cliente(db: Session, cliente_id: UUID) -> models.Cliente | None:
    return db.query(models.Cliente).filter(models.Cliente.id == cliente_id).first()

def get_clientes(db: Session) -> list[models.Cliente]:
    return db.query(models.Cliente).all()

def crear_cliente(db: Session, cliente: schemas.ClienteCreate) -> models.Cliente:
    db_cliente = models.Cliente(**cliente.model_dump())
    db.add(db_cliente)
    db.commit()
    db.refresh(db_cliente)
    return db_cliente

def get_sesion_caja(db: Session, sesion_id: UUID) -> models.SesionCaja | None:
    return db.query(models.SesionCaja).filter(models.SesionCaja.id == sesion_id).first()

def get_sesion_caja_abierta(db: Session, sucursal_id: UUID, usuario_id: UUID = None) -> models.SesionCaja | None:
    query = db.query(models.SesionCaja).filter(
        models.SesionCaja.sucursal_id == sucursal_id,
        models.SesionCaja.estado == "abierta"
    )
    if usuario_id:
        query = query.filter(models.SesionCaja.usuario_id == usuario_id)
    return query.first()

def get_sesiones_caja_abiertas(db: Session, sucursal_id: UUID) -> list[models.SesionCaja]:
    return db.query(models.SesionCaja).filter(
        models.SesionCaja.sucursal_id == sucursal_id,
        models.SesionCaja.estado == "abierta"
    ).order_by(models.SesionCaja.apertura_en.asc()).all()

def get_sesiones_caja(db: Session, sucursal_id: UUID = None) -> list[models.SesionCaja]:
    query = db.query(models.SesionCaja)
    if sucursal_id:
        query = query.filter(models.SesionCaja.sucursal_id == sucursal_id)
    return query.all()

def get_ventas_por_sesion(db: Session, sesion_id: UUID) -> list[models.Venta]:
    return db.query(models.Venta).filter(
        models.Venta.sesion_caja_id == sesion_id,
        models.Venta.anulada == False
    ).order_by(models.Venta.numero_nota.asc()).all()

def get_movimientos_por_sesion(db: Session, sesion_id: UUID) -> list[models.MovimientoCaja]:
    return db.query(models.MovimientoCaja).filter(
        models.MovimientoCaja.sesion_caja_id == sesion_id
    ).order_by(models.MovimientoCaja.created_at.asc()).all()

def calcular_ingresos_por_metodo(db: Session, sesion_id: UUID) -> dict[str, Decimal]:
    """Suma los pagos (no las ventas) de la sesión, agrupados por método.
    Una venta mixta aporta a cada método solo su porción real — no todo su
    total a un único método. Único punto de cálculo, usado por resumen de
    caja, reporte Z y reversión de venta."""
    filas = db.query(
        models.PagoVenta.metodo_pago,
        func.sum(models.PagoVenta.monto),
    ).join(
        models.Venta, models.Venta.id == models.PagoVenta.venta_id
    ).filter(
        models.Venta.sesion_caja_id == sesion_id,
        models.Venta.anulada == False,
    ).group_by(models.PagoVenta.metodo_pago).all()
    return {metodo: Decimal(str(suma)) for metodo, suma in filas}

def abrir_sesion_caja(db: Session, sesion: schemas.SesionCajaCreate, usuario_id: UUID) -> models.SesionCaja:
    db_sesion = models.SesionCaja(
        usuario_id=usuario_id,
        sucursal_id=sesion.sucursal_id,
        monto_apertura=sesion.monto_apertura
    )
    db.add(db_sesion)
    db.commit()
    db.refresh(db_sesion)
    return db_sesion

DENOMINACIONES_BOLIVIA_CENTAVOS = {
    "billetes": {"200": 20000, "100": 10000, "50": 5000, "20": 2000, "10": 1000},
    "monedas": {"5": 500, "2": 200, "1": 100, "0.50": 50, "0.20": 20, "0.10": 10},
}


def calcular_arqueo_efectivo(desglose: dict) -> tuple[Decimal, Decimal, Decimal]:
    subtotales = {}
    for tipo, permitidas in DENOMINACIONES_BOLIVIA_CENTAVOS.items():
        cantidades = desglose.get(tipo, {})
        desconocidas = set(cantidades) - set(permitidas)
        if desconocidas:
            raise HTTPException(status_code=400, detail=f"Denominaciones no válidas en {tipo}: {', '.join(sorted(desconocidas))}")
        subtotal_centavos = 0
        for denominacion, cantidad in cantidades.items():
            if isinstance(cantidad, bool) or not isinstance(cantidad, int) or cantidad < 0:
                raise HTTPException(status_code=400, detail="Las cantidades del arqueo deben ser números enteros no negativos")
            subtotal_centavos += permitidas[denominacion] * cantidad
        subtotales[tipo] = Decimal(subtotal_centavos) / Decimal("100")
    total = subtotales["billetes"] + subtotales["monedas"]
    return subtotales["billetes"], subtotales["monedas"], total


def cerrar_sesion_caja(
    db: Session,
    sesion_id: UUID,
    monto_real: Decimal,
    nota: str = None,
    arqueo: dict | None = None,
    efectivo_esperado: Decimal | None = None,
    usuario_arqueo_id: UUID | None = None,
) -> models.SesionCaja | None:
    db_sesion = db.query(models.SesionCaja).filter(models.SesionCaja.id == sesion_id).with_for_update().first()
    if not db_sesion or db_sesion.estado != "abierta":
        return None
    if arqueo is not None:
        total_billetes, total_monedas, total_contado = calcular_arqueo_efectivo(arqueo)
        monto_real = Decimal(str(monto_real)).quantize(Decimal("0.01"))
        if total_contado != monto_real:
            raise HTTPException(status_code=400, detail="El total del arqueo no coincide con el monto real declarado")
        esperado = Decimal(str(efectivo_esperado or 0)).quantize(Decimal("0.01"))
        cuenta_admin_id = db_sesion.sucursal.cuenta_admin_id
        db.add(models.ArqueoCaja(
            sesion_caja_id=db_sesion.id,
            cuenta_admin_id=cuenta_admin_id,
            sucursal_id=db_sesion.sucursal_id,
            usuario_id=usuario_arqueo_id or db_sesion.usuario_id,
            desglose=arqueo,
            total_billetes=total_billetes,
            total_monedas=total_monedas,
            total_contado=total_contado,
            efectivo_esperado_snapshot=esperado,
            diferencia=(total_contado - esperado).quantize(Decimal("0.01")),
        ))
    db_sesion.cierre_en = utc_now()
    db_sesion.monto_real = monto_real
    db_sesion.estado = "cerrada"
    if nota:
        db_sesion.nota_cierre = nota
    db.commit()
    db.refresh(db_sesion)
    return db_sesion

def get_venta(db: Session, venta_id: UUID) -> models.Venta | None:
    return db.query(models.Venta).filter(models.Venta.id == venta_id).first()

def get_ventas(db: Session, almacen_id: UUID = None, skip: int = 0, limit: int = 100) -> list[models.Venta]:
    query = db.query(models.Venta)
    if almacen_id:
        query = query.filter(models.Venta.almacen_id == almacen_id)
    return query.order_by(models.Venta.numero_nota.desc()).offset(skip).limit(limit).all()


def _expandir_componentes_venta(db: Session, detalles: list[schemas.DetalleVentaCreate]) -> list[schemas.DetalleVentaCreate]:
    """Regenera componentes automáticos para que el descuento de stock no dependa del frontend."""
    # Los componentes automáticos enviados por el cliente no son confiables: podrían
    # marcar productos reales como incluidos/precio cero. Siempre se regeneran desde DB.
    principales = [d for d in detalles if not d.es_componente_auto]
    producto_ids = {d.producto_id for d in principales if not d.componente_desemparejado}
    if not producto_ids:
        return principales

    reglas = db.query(ProductoComponenteVenta).filter(
        ProductoComponenteVenta.producto_principal_id.in_(producto_ids),
        ProductoComponenteVenta.esta_activo == True,
    ).all()
    reglas_por_principal: dict[UUID, list[ProductoComponenteVenta]] = {}
    for regla in reglas:
        reglas_por_principal.setdefault(regla.producto_principal_id, []).append(regla)

    presentes = {(d.producto_id, d.producto_principal_id) for d in detalles}

    expandidos = list(principales)
    for detalle in principales:
        if detalle.componente_desemparejado:
            continue
        for regla in reglas_por_principal.get(detalle.producto_id, []):
            if (regla.producto_componente_id, detalle.producto_id) in presentes:
                continue
            cantidad = (Decimal(str(detalle.cantidad)) * Decimal(str(regla.cantidad_por_unidad))).quantize(Decimal("0.001"))
            componente = db.query(models.Producto).filter(models.Producto.id == regla.producto_componente_id).first()
            expandidos.append(schemas.DetalleVentaCreate(
                producto_id=regla.producto_componente_id,
                presentacion_id=None,
                cantidad=cantidad,
                costo_unitario=componente.precio_compra if componente else Decimal("0"),
                precio_unitario=Decimal("0"),
                subtotal=Decimal("0"),
                nota_adicional="Componente incluido",
                es_componente_auto=True,
                producto_principal_id=detalle.producto_id,
            ))
            presentes.add((regla.producto_componente_id, detalle.producto_id))
    return expandidos


def _get_descuento_maximo(db: Session) -> Decimal:
    row = db.query(ConfiguracionSistema).filter(
        ConfiguracionSistema.clave == "DESCUENTO_MAXIMO_PORCENTAJE"
    ).first()
    if row and row.valor:
        return Decimal(str(row.valor))
    return Decimal("0")


def _calcular_total_autoritativo(db: Session, detalles: list[schemas.DetalleVentaCreate], descuento: Decimal, descuento_tipo: str) -> tuple[Decimal, Decimal]:
    if not detalles:
        raise HTTPException(status_code=400, detail="La venta debe tener al menos un producto")

    if descuento_tipo not in ("bs", "%"):
        raise HTTPException(status_code=400, detail="Tipo de descuento inválido")

    total_bruto = Decimal("0")
    for detalle in detalles:
        producto = db.query(models.Producto).filter(models.Producto.id == detalle.producto_id).first()
        if not producto:
            raise HTTPException(status_code=404, detail="Uno o más productos no existen")

        cantidad = Decimal(str(detalle.cantidad))
        if cantidad <= 0:
            raise HTTPException(status_code=400, detail=f"La cantidad de '{producto.nombre}' debe ser mayor a cero")

        precio = Decimal("0") if detalle.es_componente_auto else Decimal(str(producto.precio_venta or 0))
        detalle.precio_unitario = precio.quantize(Decimal("0.01"))
        detalle.subtotal = (cantidad * detalle.precio_unitario).quantize(Decimal("0.01"))
        if not detalle.es_componente_auto:
            total_bruto += detalle.subtotal

    descuento = Decimal(str(descuento or 0)).quantize(Decimal("0.01"))
    if descuento < 0:
        raise HTTPException(status_code=400, detail="El descuento no puede ser negativo")

    max_pct = _get_descuento_maximo(db)
    if max_pct > 0 and descuento > 0 and total_bruto > 0:
        pct = descuento if descuento_tipo == "%" else (descuento / total_bruto * Decimal("100"))
        if pct > max_pct:
            raise HTTPException(status_code=400, detail=f"El descuento máximo permitido es {max_pct}%")

    descuento_bs = Decimal("0")
    if descuento > 0:
        descuento_bs = (total_bruto * descuento / Decimal("100")) if descuento_tipo == "%" else descuento
    total = total_bruto - descuento_bs.quantize(Decimal("0.01"))
    if total < 0:
        total = Decimal("0")
    return total_bruto.quantize(Decimal("0.01")), total.quantize(Decimal("0.01"))


def _preparar_detalles_autoritativos(
    db: Session,
    detalles: list[schemas.DetalleVentaCreate],
    sucursal_id: UUID,
    *,
    validar_minimo: bool = True,
) -> tuple[list[schemas.DetalleVentaCreate], Decimal]:
    detalles_autoritativos: list[schemas.DetalleVentaCreate] = []
    total_bruto = Decimal("0")
    for detalle in detalles:
        producto, presentacion, _precio_venta, precio_minimo = _resolver_item_comercial(db, detalle, sucursal_id)
        cantidad_presentacion = Decimal(str(detalle.cantidad_presentacion or detalle.cantidad))
        if cantidad_presentacion <= 0:
            raise HTTPException(status_code=400, detail=f"La cantidad de '{producto.nombre}' debe ser mayor a cero")
        factor = Decimal(str(presentacion.factor_unidad_base))
        cantidad_base = (cantidad_presentacion * factor).quantize(Decimal("0.000001"))
        precio_unitario = Decimal("0") if detalle.es_componente_auto else _resolver_precio_negociado(
            detalle.precio_unitario,
            precio_minimo,
            f"{producto.nombre} · {presentacion.nombre}",
            validar_minimo=validar_minimo,
        )
        subtotal = (cantidad_presentacion * precio_unitario).quantize(Decimal("0.01"))
        if not detalle.es_componente_auto:
            total_bruto += subtotal
        detalle.presentacion_id = presentacion.id
        detalle.cantidad = cantidad_presentacion
        detalle.cantidad_presentacion = cantidad_presentacion
        detalle.cantidad_base = cantidad_base
        detalle.factor_unidad_base_snapshot = factor
        detalle.unidad_base_snapshot = producto.unidad or "unidad"
        detalle.presentacion_nombre_snapshot = presentacion.nombre
        detalle.producto_nombre_snapshot = producto.nombre
        detalle.producto_codigo_snapshot = producto.codigo
        detalle.precio_unitario = precio_unitario
        detalle.subtotal = subtotal
        detalles_autoritativos.append(detalle)
    return detalles_autoritativos, total_bruto.quantize(Decimal("0.01"))

def crear_venta(
    db: Session,
    venta: schemas.VentaCreate,
    usuario_id: UUID,
    commit: bool = True,
    venta_original_id: UUID = None,
    credito_aplicado: Decimal = None,
    cajero_id: UUID | None = None,
    sesion_caja_id: UUID | None = None,
    validar_minimo: bool | None = None,
    reservas_session_id: UUID | None = None,
) -> models.Venta:
    """Crea una venta con protección contra race conditions en stock y link a caja activa.

    Con commit=False permite composición atómica (ej. corrección: reversión + nueva venta).
    `credito_aplicado` resta directamente del total ya calculado (uso interno de
    intercambio: crédito de una devolución, no es un descuento comercial y por
    lo tanto no pasa por la validación de DESCUENTO_MAXIMO_PORCENTAJE).
    """

    cajero_id = cajero_id or usuario_id
    query_sesion = db.query(models.SesionCaja).filter(
        models.SesionCaja.sucursal_id == venta.sucursal_id,
        models.SesionCaja.usuario_id == cajero_id,
        models.SesionCaja.estado == "abierta"
    )
    if sesion_caja_id:
        query_sesion = query_sesion.filter(models.SesionCaja.id == sesion_caja_id)
    sesion = query_sesion.with_for_update().first()

    if not sesion:
        raise HTTPException(
            status_code=400,
            detail="No se puede procesar la venta: Debe abrir la caja (iniciar turno) antes de realizar transacciones."
        )

    # Derivar almacen_id: usar el de la venta si viene, sino el principal de la sucursal.
    almacen_id = venta.almacen_id
    if not almacen_id:
        sucursal = db.query(Sucursal).filter(Sucursal.id == sesion.sucursal_id).first()
        if sucursal and getattr(sucursal, 'almacen_principal_id', None):
            almacen_id = sucursal.almacen_principal_id

    if not almacen_id:
        # Fallback para datos antiguos sin almacén principal configurado.
        almacen = db.query(Almacen).filter(
            Almacen.sucursal_id == sesion.sucursal_id,
            Almacen.esta_activo == True
        ).order_by(Almacen.creado_en.asc(), Almacen.id.asc()).first()
        if almacen:
            almacen_id = almacen.id

    if not almacen_id:
        raise HTTPException(
            status_code=400,
            detail="No se encontró un almacén activo para la sucursal"
        )

    almacen = db.query(Almacen).filter(
        Almacen.id == almacen_id,
        Almacen.sucursal_id == venta.sucursal_id,
        Almacen.esta_activo == True,
    ).first()
    if not almacen:
        raise HTTPException(
            status_code=400,
            detail="El almacén seleccionado no pertenece a la sucursal de la venta o está inactivo"
        )

    vendedor = db.query(models.Usuario).filter(models.Usuario.id == usuario_id).first()
    if not vendedor:
        raise HTTPException(status_code=404, detail="Vendedor no encontrado")
    detalles_autoritativos = _expandir_componentes_venta(db, venta.detalles)
    detalles_autoritativos, total_bruto = _preparar_detalles_autoritativos(
        db,
        detalles_autoritativos,
        venta.sucursal_id,
        validar_minimo=(not is_admin(vendedor)) if validar_minimo is None else validar_minimo,
    )
    descuento = Decimal(str(venta.descuento or 0)).quantize(Decimal("0.01"))
    if descuento < 0:
        raise HTTPException(status_code=400, detail="El descuento no puede ser negativo")
    descuento_tipo = venta.descuento_tipo or "bs"
    if descuento_tipo not in ("bs", "%"):
        raise HTTPException(status_code=400, detail="Tipo de descuento inválido")
    max_pct = _get_descuento_maximo(db)
    if max_pct > 0 and descuento > 0 and total_bruto > 0:
        pct = descuento if descuento_tipo == "%" else (descuento / total_bruto * Decimal("100"))
        if pct > max_pct:
            raise HTTPException(status_code=400, detail=f"El descuento máximo permitido es {max_pct}%")
    descuento_bs = (total_bruto * descuento / Decimal("100")) if descuento_tipo == "%" else descuento
    total = (total_bruto - descuento_bs).quantize(Decimal("0.01"))
    if total < 0:
        total = Decimal("0")

    credito_usado = Decimal("0")
    if credito_aplicado and credito_aplicado > 0:
        credito_usado = min(Decimal(str(credito_aplicado)), total)
        total = (total - credito_usado).quantize(Decimal("0.01"))

    # Si el crédito de intercambio cubre todo el total, no hace falta ningún
    # método de pago (no hay nada que cobrar).
    if total > 0 and not venta.pagos:
        raise HTTPException(status_code=400, detail="Debe indicar al menos un método de pago")
    for pago in venta.pagos:
        if Decimal(str(pago.monto)) <= 0:
            raise HTTPException(status_code=400, detail="El monto de cada pago debe ser mayor a 0")
    suma_pagos = sum((Decimal(str(p.monto)) for p in venta.pagos), Decimal("0")).quantize(Decimal("0.01"))
    if suma_pagos != total:
        raise HTTPException(
            status_code=400,
            detail=f"La suma de los pagos (Bs {suma_pagos}) no coincide con el total a cobrar (Bs {total})"
        )
    if len(venta.pagos) == 0:
        metodo_pago_derivado = "credito_intercambio"
    elif len(venta.pagos) == 1:
        metodo_pago_derivado = venta.pagos[0].metodo_pago
    else:
        metodo_pago_derivado = "mixto"

    result = db.execute(text("SELECT nextval('venta_numero_seq')"))
    numero = result.scalar()

    db_venta = models.Venta(
        numero_nota=numero,
        usuario_id=usuario_id,
        cobrado_por_id=cajero_id,
        sucursal_id=venta.sucursal_id,
        almacen_id=almacen_id,
        cliente_id=venta.cliente_id,
        sesion_caja_id=sesion.id,
        credito_intercambio_aplicado=credito_usado,
        total_bruto=total_bruto,
        total=total,
        descuento=venta.descuento or Decimal("0"),
        descuento_tipo=venta.descuento_tipo or "bs",
        metodo_pago=metodo_pago_derivado,
        venta_original_id=venta_original_id,
    )
    db.add(db_venta)
    db.flush()

    for pago in venta.pagos:
        db.add(models.PagoVenta(
            venta_id=db_venta.id,
            metodo_pago=pago.metodo_pago,
            monto=Decimal(str(pago.monto)).quantize(Decimal("0.01")),
            monto_recibido=Decimal(str(pago.monto_recibido)).quantize(Decimal("0.01")) if pago.monto_recibido is not None else None,
            referencia=(pago.referencia or "").strip() or None,
        ))

    for detalle in detalles_autoritativos:
        # Obtener producto para verificar si controla stock
        producto = db.query(models.Producto).filter(models.Producto.id == detalle.producto_id).first()

        stock_antes = Decimal("0")
        stock_despues = Decimal("0")

        # Solo validar y descontar stock si el producto tiene controlar_stock=True
        costo_unitario_final = detalle.costo_unitario or (producto.precio_compra if producto else Decimal("0"))
        lotes_consumidos = []

        cantidad_stock = Decimal(str(detalle.cantidad_base or detalle.cantidad))

        if producto and producto.controlar_stock:
            stock = db.query(Stock).filter(
                Stock.producto_id == detalle.producto_id,
                Stock.almacen_id == almacen_id
            ).with_for_update().first()

            identificador = f"{producto.codigo} - {producto.nombre}" if producto else str(detalle.producto_id)
            reservado = stock_reservado(db, detalle.producto_id, almacen_id)
            reserva_propia = (
                stock_reservado_pos_session_producto(db, reservas_session_id, detalle.producto_id, almacen_id)
                if reservas_session_id else Decimal("0")
            )
            disponible = Decimal(str(stock.cantidad if stock else 0)) - reservado + reserva_propia

            if disponible < cantidad_stock:
                raise HTTPException(
                    status_code=409,
                    detail=f"Stock insuficiente para '{identificador}': disponible {disponible.quantize(Decimal('0.000001'))}"
                )

            stock_antes = Decimal(str(stock.cantidad))
            stock.cantidad = (stock.cantidad - cantidad_stock).quantize(Decimal("0.0001"))
            stock_despues = Decimal(str(stock.cantidad))
            inventory_crud.sincronizar_stock_ubicacion(db, detalle.producto_id, almacen_id, -cantidad_stock, detalle.ubicacion_id)

            # Consumir de lotes FIFO y calcular costo real ponderado
            lotes_consumidos = _consumir_lotes_fifo(
                db, detalle.producto_id, almacen_id, cantidad_stock, identificador, reservas_session_id
            )

            if lotes_consumidos:
                total_costo = sum(lc["cantidad"] * lc["costo_unitario"] for lc in lotes_consumidos)
                total_cant = sum(lc["cantidad"] for lc in lotes_consumidos)
                costo_unitario_final = (total_costo / total_cant).quantize(Decimal("0.01"))

        db_detalle = models.DetalleVenta(
            venta_id=db_venta.id,
            producto_id=detalle.producto_id,
            presentacion_id=detalle.presentacion_id,
            cantidad=detalle.cantidad,
            cantidad_presentacion=detalle.cantidad_presentacion,
            cantidad_base=cantidad_stock,
            factor_unidad_base_snapshot=detalle.factor_unidad_base_snapshot,
            unidad_base_snapshot=detalle.unidad_base_snapshot,
            presentacion_nombre_snapshot=detalle.presentacion_nombre_snapshot,
            producto_nombre_snapshot=detalle.producto_nombre_snapshot,
            producto_codigo_snapshot=detalle.producto_codigo_snapshot,
            costo_unitario=costo_unitario_final,
            precio_unitario=detalle.precio_unitario,
            subtotal=detalle.subtotal,
            nota_adicional=detalle.nota_adicional,
            es_componente_auto=bool(detalle.es_componente_auto),
            producto_principal_id=detalle.producto_principal_id,
        )
        db.add(db_detalle)
        db.flush()

        # Crear registros DetalleVentaLote para trazabilidad FIFO
        if producto and producto.controlar_stock and lotes_consumidos:
            for lc in lotes_consumidos:
                item = db.query(LoteItem).with_for_update().get(lc["lote_item_id"])
                if item:
                    item.cantidad_restante -= lc["cantidad"]
                db.add(models.DetalleVentaLote(
                    detalle_venta_id=db_detalle.id,
                    lote_item_id=lc["lote_item_id"],
                    cantidad=lc["cantidad"],
                    costo_unitario=lc["costo_unitario"],
                ))

        # Registrar movimiento de salida en el inventario
        movimiento = MovimientoStock(
            id=uuid4(),
            operacion_id=db_venta.id,
            tipo="salida",
            ref_id=db_venta.id,
            producto_id=detalle.producto_id,
            almacen_id=almacen_id,
            cantidad=cantidad_stock,
            precio_venta=detalle.precio_unitario,
            stock_antes=stock_antes,
            stock_despues=stock_despues,
            usuario_id=cajero_id,
            nota=f"Venta POS #{numero}",
            numero_operacion=f"VTA-{numero}"
        )
        db.add(movimiento)

    if commit:
        db.commit()
        db.refresh(db_venta)
    else:
        db.flush()
    return db_venta

def get_venta_by_numero_nota(db: Session, numero_nota: int) -> models.Venta | None:
    return db.query(models.Venta).filter(models.Venta.numero_nota == numero_nota).first()


def _sesion_caja_abierta(db: Session, sucursal_id: UUID, usuario_id: UUID) -> models.SesionCaja | None:
    return db.query(models.SesionCaja).filter(
        models.SesionCaja.sucursal_id == sucursal_id,
        models.SesionCaja.usuario_id == usuario_id,
        models.SesionCaja.estado == "abierta",
    ).with_for_update().first()


def _reversion_numero(db: Session) -> int:
    db.execute(text("CREATE SEQUENCE IF NOT EXISTS venta_reversion_numero_seq START 1"))
    db.execute(text("SELECT setval('venta_reversion_numero_seq', GREATEST(COALESCE((SELECT MAX(numero_operacion::int) FROM venta_reversiones WHERE numero_operacion ~ '^[0-9]+$'), 0) + 1, 1), false)"))
    result = db.execute(text("SELECT nextval('venta_reversion_numero_seq')"))
    return result.scalar()


def reversar_venta(
    db: Session,
    venta_id: UUID,
    tipo: str,
    motivo: str,
    usuario_id: UUID,
    solicitud_id: UUID = None,
    observacion: str = None,
    commit: bool = True,
) -> models.VentaReversion:
    """Revierte una venta confirmada de forma idempotente y atómica.

    - Una reversión completa activa por venta (unique venta_id + lock de fila).
    - Restaura stock y los LoteItems exactos consumidos (DetalleVentaLote es la
      fuente de verdad), con guardrail cantidad_restante <= cantidad_original.
    - Registra MovimientoStock compensatorio de entrada.
    - Efecto de caja: si la venta es efectivo y su sesión ya fue cerrada, registra
      un MovimientoCaja egreso compensatorio en la sesión abierta actual del
      aprobador (la sesión cerrada no se reabre ni se altera). Si la sesión aún
      está abierta, el efecto se refleja por exclusión de la venta del resumen.
    - Marca venta.anulada (campo legacy) para compatibilidad con reportes.
    """
    venta = db.query(models.Venta).filter(models.Venta.id == venta_id).with_for_update().first()
    if not venta:
        raise HTTPException(status_code=404, detail="Venta no encontrada")
    if venta.anulada or venta.reversion:
        raise HTTPException(status_code=400, detail="La venta ya fue revertida/anulada")

    monto_efectivo = sum(
        (Decimal(str(p.monto)) for p in venta.pagos if (p.metodo_pago or "").lower() == "efectivo"),
        Decimal("0"),
    )
    sesion_venta = None
    if venta.sesion_caja_id:
        sesion_venta = db.query(models.SesionCaja).filter(models.SesionCaja.id == venta.sesion_caja_id).first()

    # Política de caja: sesión cerrada -> egreso compensatorio (solo la porción
    # en efectivo, no el total de la venta si fue pagada con varios métodos)
    # en sesión abierta actual.
    sesion_compensacion = None
    if monto_efectivo > 0 and sesion_venta and sesion_venta.estado == "cerrada":
        sesion_compensacion = _sesion_caja_abierta(db, venta.sucursal_id, usuario_id)
        if not sesion_compensacion:
            raise HTTPException(
                status_code=400,
                detail="La venta afectó efectivo y su turno de caja ya fue cerrado. Debe abrir la caja (iniciar turno) para registrar la reversión de efectivo."
            )

    numero = _reversion_numero(db)
    db_reversion = models.VentaReversion(
        venta_id=venta.id,
        tipo=tipo,
        estado="completada",
        motivo=motivo,
        observacion=observacion,
        numero_operacion=str(numero),
        usuario_id=usuario_id,
        solicitud_id=solicitud_id,
        completado_en=utc_now(),
    )
    db.add(db_reversion)
    db.flush()

    for detalle in venta.detalles:
        producto = db.query(models.Producto).filter(models.Producto.id == detalle.producto_id).first()
        cantidad_stock = Decimal(str(detalle.cantidad_base)) if getattr(detalle, "cantidad_base", None) is not None else _cantidad_stock_desde_venta(producto, Decimal(str(detalle.cantidad)))
        cantidad_stock = cantidad_stock.quantize(Decimal("0.000001"))

        stock_antes = Decimal("0")
        stock_despues = stock_antes
        if producto and producto.controlar_stock:
            stock = db.query(Stock).filter(
                Stock.producto_id == detalle.producto_id,
                Stock.almacen_id == venta.almacen_id,
            ).with_for_update().first()
            if stock:
                stock_antes = Decimal(str(stock.cantidad))
                stock.cantidad = (stock.cantidad + cantidad_stock).quantize(Decimal("0.0001"))
                stock_despues = Decimal(str(stock.cantidad))
                inventory_crud.sincronizar_stock_ubicacion(db, detalle.producto_id, venta.almacen_id, cantidad_stock)

            # Restaurar exactamente los LoteItems consumidos por esta venta.
            dvls = db.query(models.DetalleVentaLote).filter(
                models.DetalleVentaLote.detalle_venta_id == detalle.id,
            ).order_by(models.DetalleVentaLote.id.asc()).all()
            for dvl in dvls:
                item = db.query(LoteItem).with_for_update().filter(LoteItem.id == dvl.lote_item_id).first()
                if not item:
                    continue
                original = Decimal(str(item.cantidad_original or 0))
                actual = Decimal(str(item.cantidad_restante or 0))
                devolver = min(Decimal(str(dvl.cantidad)), max(Decimal("0"), original - actual))
                if devolver <= Decimal("0"):
                    continue
                item.cantidad_restante = (actual + devolver).quantize(Decimal("0.000001"))
                db.add(models.VentaReversionLote(
                    reversion_id=db_reversion.id,
                    detalle_venta_id=detalle.id,
                    lote_item_id=item.id,
                    cantidad=devolver,
                    costo_unitario=dvl.costo_unitario,
                ))

        db.add(MovimientoStock(
            id=uuid4(),
            operacion_id=db_reversion.id,
            tipo="entrada",
            ref_id=db_reversion.id,
            producto_id=detalle.producto_id,
            almacen_id=venta.almacen_id,
            cantidad=cantidad_stock,
            precio_venta=detalle.precio_unitario,
            precio_compra=detalle.costo_unitario,
            stock_antes=stock_antes,
            stock_despues=stock_despues,
            usuario_id=usuario_id,
            nota=f"Reversión Venta N° {venta.numero_nota} ({tipo})",
            numero_operacion=f"REV-{numero}",
        ))

    if sesion_compensacion:
        db.add(models.MovimientoCaja(
            sesion_caja_id=sesion_compensacion.id,
            tipo="egreso",
            monto=monto_efectivo,
            concepto=f"Reversión Venta #{venta.numero_nota} ({tipo}) — turno cerrado",
            usuario_id=usuario_id,
        ))

    venta.anulada = True
    venta.anulada_en = utc_now()
    venta.anulada_por = usuario_id
    venta.anulada_motivo = motivo

    if commit:
        db.commit()
        db.refresh(db_reversion)
    else:
        db.flush()
    return db_reversion


def corregir_venta(
    db: Session,
    venta_id: UUID,
    motivo: str,
    data: schemas.VentaCreate,
    usuario_id: UUID,
    solicitud_id: UUID = None,
) -> tuple[models.VentaReversion, models.Venta]:
    """Corrección atómica: revierte la venta original y crea la venta corregida vinculada."""
    reversion = reversar_venta(
        db, venta_id, tipo="correccion", motivo=motivo, usuario_id=usuario_id,
        solicitud_id=solicitud_id, commit=False,
    )
    nueva_venta = crear_venta(db, data, usuario_id, commit=False, venta_original_id=venta_id)
    reversion.venta_corregida_id = nueva_venta.id
    db.commit()
    db.refresh(reversion)
    db.refresh(nueva_venta)
    return reversion, nueva_venta


def crear_intercambio(
    db: Session,
    motivo: str,
    devolucion_data: schemas.DevolucionCreate,
    venta_nueva_data: schemas.VentaCreate,
    usuario_id: UUID,
    solicitud_id: UUID = None,
) -> tuple[models.Devolucion, models.Venta, Decimal]:
    """Intercambio atómico: registra la devolución (sin mover caja) y la venta de
    reemplazo en una sola transacción. El crédito de la devolución se descuenta
    del total de la venta nueva; si sobra crédito, se devuelve en efectivo."""
    devolucion_data.tipo_reembolso = "intercambio"
    devolucion_data.solicitud_id = solicitud_id
    devolucion = crear_devolucion(db, devolucion_data, usuario_id, commit=False)

    venta_nueva = crear_venta(db, venta_nueva_data, usuario_id, commit=False, credito_aplicado=devolucion.total)
    devolucion.venta_intercambio_id = venta_nueva.id

    sobrante = (devolucion.total - (venta_nueva.credito_intercambio_aplicado or Decimal("0"))).quantize(Decimal("0.01"))
    if sobrante > Decimal("0"):
        db.add(models.MovimientoCaja(
            sesion_caja_id=venta_nueva.sesion_caja_id,
            tipo="egreso",
            monto=sobrante,
            concepto=f"Diferencia a favor del cliente — Intercambio devolución #{devolucion.numero_nota}",
            usuario_id=usuario_id,
        ))

    db.commit()
    db.refresh(devolucion)
    db.refresh(venta_nueva)
    return devolucion, venta_nueva, sobrante


def crear_devolucion(db: Session, data: schemas.DevolucionCreate, usuario_id: UUID, commit: bool = True) -> models.Devolucion:
    venta = db.query(models.Venta).filter(models.Venta.id == data.venta_id).with_for_update().first()
    if not venta:
        raise HTTPException(status_code=404, detail="Venta no encontrada")
    if venta.anulada:
        raise HTTPException(status_code=400, detail="No se puede devolver una venta anulada")

    splits: list[tuple[str, Decimal]] = []
    if data.tipo_reembolso == "intercambio":
        # Crédito de intercambio: no mueve caja, se reaplica directo a la venta
        # nueva (ver crear_intercambio). No repartir por los métodos originales.
        splits.append(("intercambio", Decimal(str(data.total))))
    else:
        # Reembolso proporcional automático: reparte data.total entre los métodos
        # de la venta original en la misma proporción en que se pagó cada uno.
        total_venta = Decimal(str(venta.total)) if venta.total else Decimal("0")
        factor = (Decimal(str(data.total)) / total_venta) if total_venta > 0 else Decimal("1")
        pagos_originales = list(venta.pagos)
        if pagos_originales:
            acumulado = Decimal("0")
            for i, pago in enumerate(pagos_originales):
                if i == len(pagos_originales) - 1:
                    # Último pago: ajusta por redondeo para que la suma cierre exacto.
                    monto_split = (Decimal(str(data.total)) - acumulado).quantize(Decimal("0.01"))
                else:
                    monto_split = (Decimal(str(pago.monto)) * factor).quantize(Decimal("0.01"))
                if monto_split > 0:
                    splits.append((pago.metodo_pago, monto_split))
                    acumulado += monto_split
        else:
            # Venta histórica sin pagos registrados (no debería pasar tras el backfill).
            splits.append((data.tipo_reembolso or "efectivo", Decimal(str(data.total))))

    tiene_efectivo = data.tipo_reembolso != "intercambio" and any(metodo.lower() == "efectivo" for metodo, _ in splits)
    tipo_reembolso_derivado = splits[0][0] if len(splits) == 1 else "mixto"

    if tiene_efectivo:
        sesion = _sesion_caja_abierta(db, data.sucursal_id, usuario_id)
        if not sesion:
            raise HTTPException(
                status_code=400,
                detail="Debe abrir la caja (iniciar turno) antes de procesar una devolución que incluye efectivo."
            )

    db.execute(text("CREATE SEQUENCE IF NOT EXISTS devolucion_numero_seq START 1"))
    db.execute(text("SELECT setval('devolucion_numero_seq', GREATEST(COALESCE((SELECT MAX(numero_nota) FROM devoluciones), 0) + 1, 1), false)"))
    result = db.execute(text("SELECT nextval('devolucion_numero_seq')"))
    numero = result.scalar()

    db_devolucion = models.Devolucion(
        numero_nota=numero,
        venta_id=data.venta_id,
        sucursal_id=data.sucursal_id,
        usuario_id=usuario_id,
        total=data.total,
        motivo=data.motivo,
        tipo_reembolso=tipo_reembolso_derivado,
    )
    db.add(db_devolucion)
    db.flush()

    for metodo, monto_split in splits:
        db.add(models.DevolucionPago(
            devolucion_id=db_devolucion.id,
            metodo_pago=metodo,
            monto=monto_split,
        ))

    for detalle_data in data.detalles:
        # Lock de fila: evita que dos devoluciones concurrentes excedan el límite.
        detalle_venta = db.query(models.DetalleVenta).filter(
            models.DetalleVenta.id == detalle_data.detalle_venta_id
        ).with_for_update().first()
        if not detalle_venta:
            db.rollback()
            raise HTTPException(status_code=404, detail=f"Detalle de venta {detalle_data.detalle_venta_id} no encontrado")

        disponible = Decimal(str(detalle_venta.cantidad)) - Decimal(str(detalle_venta.cantidad_devuelta or 0))
        cantidad_dev = Decimal(str(detalle_data.cantidad))
        if cantidad_dev <= 0:
            db.rollback()
            raise HTTPException(status_code=400, detail="La cantidad a devolver debe ser mayor a 0")
        if cantidad_dev > disponible:
            db.rollback()
            raise HTTPException(
                status_code=400,
                detail=f"Cantidad a devolver ({cantidad_dev}) supera la cantidad vendida disponible ({disponible})"
            )

        condicion = getattr(detalle_data, "condicion", "bueno") or "bueno"
        if condicion not in ("bueno", "danado"):
            db.rollback()
            raise HTTPException(status_code=400, detail="La condición debe ser 'bueno' o 'danado'")

        detalle_venta.cantidad_devuelta = Decimal(str(detalle_venta.cantidad_devuelta or 0)) + cantidad_dev

        db_detalle_dev = models.DetalleDevolucion(
            devolucion_id=db_devolucion.id,
            detalle_venta_id=detalle_data.detalle_venta_id,
            producto_id=detalle_data.producto_id,
            cantidad=detalle_data.cantidad,
            costo_unitario=detalle_data.costo_unitario,
            precio_unitario=detalle_data.precio_unitario,
            subtotal=detalle_data.subtotal,
            condicion=condicion,
        )
        db.add(db_detalle_dev)
        db.flush()

        producto = db.query(models.Producto).filter(models.Producto.id == detalle_data.producto_id).first()
        stock_antes = Decimal("0")
        stock_despues = Decimal("0")

        if detalle_venta.factor_unidad_base_snapshot is not None:
            cantidad_stock = (cantidad_dev * Decimal(str(detalle_venta.factor_unidad_base_snapshot))).quantize(Decimal("0.000001"))
        else:
            cantidad_stock = _cantidad_stock_desde_venta(producto, cantidad_dev)

        # Producto dañado no vuelve a stock vendible (solución mínima segura).
        es_condicion_buena = condicion == "bueno"

        if producto and producto.controlar_stock and es_condicion_buena:
            stock = db.query(Stock).filter(
                Stock.producto_id == detalle_data.producto_id,
                Stock.almacen_id == venta.almacen_id
            ).with_for_update().first()

            if stock:
                stock_antes = Decimal(str(stock.cantidad))
                stock.cantidad = (stock.cantidad + cantidad_stock).quantize(Decimal("0.0001"))
                stock_despues = Decimal(str(stock.cantidad))
            else:
                stock = Stock(
                    producto_id=detalle_data.producto_id,
                    almacen_id=venta.almacen_id,
                    cantidad=cantidad_stock,
                )
                db.add(stock)
                stock_despues = cantidad_stock
            inventory_crud.sincronizar_stock_ubicacion(db, detalle_data.producto_id, venta.almacen_id, cantidad_stock)

            # Criterio determinista: reabrir primero las capas del lote más nuevo
            # (LIFO respecto del consumo FIFO de la venta). `DetalleVentaLote.id`
            # es un UUID aleatorio, así que se ordena por la fecha del lote.
            tracks = (
                db.query(models.DetalleVentaLote)
                .join(LoteItem, LoteItem.id == models.DetalleVentaLote.lote_item_id)
                .join(Lote, Lote.id == LoteItem.lote_id)
                .filter(models.DetalleVentaLote.detalle_venta_id == detalle_venta.id)
                .order_by(Lote.creado_en.desc(), LoteItem.id.desc())
                .all()
            )

            pendiente = cantidad_stock
            for t in tracks:
                if pendiente <= Decimal("0"):
                    break
                item = db.query(LoteItem).with_for_update().filter(LoteItem.id == t.lote_item_id).first()
                if not item:
                    continue
                original = Decimal(str(item.cantidad_original or 0))
                actual = Decimal(str(item.cantidad_restante or 0))
                tope = max(Decimal("0"), original - actual)
                devuelto = min(pendiente, Decimal(str(t.cantidad)), tope)
                if devuelto <= Decimal("0"):
                    continue
                item.cantidad_restante = (actual + devuelto).quantize(Decimal("0.000001"))
                pendiente -= devuelto
                db.add(models.DevolucionLote(
                    devolucion_id=db_devolucion.id,
                    detalle_devolucion_id=db_detalle_dev.id,
                    detalle_venta_id=detalle_venta.id,
                    lote_item_id=item.id,
                    cantidad=devuelto,
                    costo_unitario=t.costo_unitario,
                ))

            if pendiente > Decimal("0"):
                # Sin trazabilidad de lote en la venta original: crear lote de devolución.
                lote = Lote(
                    almacen_id=venta.almacen_id,
                    nota=f"Devolución #{numero} — Venta #{venta.numero_nota}",
                    esta_activo=True,
                )
                db.add(lote)
                db.flush()

                lote_item = LoteItem(
                    lote_id=lote.id,
                    producto_id=detalle_data.producto_id,
                    costo_unitario=detalle_data.costo_unitario,
                    precio_venta=detalle_data.precio_unitario,
                    cantidad_original=pendiente,
                    cantidad_restante=pendiente,
                )
                db.add(lote_item)
                db.flush()
                db.add(models.DevolucionLote(
                    devolucion_id=db_devolucion.id,
                    detalle_devolucion_id=db_detalle_dev.id,
                    detalle_venta_id=detalle_venta.id,
                    lote_item_id=lote_item.id,
                    cantidad=pendiente,
                    costo_unitario=detalle_data.costo_unitario,
                ))

        movimiento = MovimientoStock(
            id=uuid4(),
            operacion_id=db_devolucion.id,
            tipo="entrada",
            ref_id=db_devolucion.id,
            producto_id=detalle_data.producto_id,
            almacen_id=venta.almacen_id,
            cantidad=cantidad_stock if es_condicion_buena else Decimal("0"),
            precio_venta=detalle_data.precio_unitario,
            precio_compra=detalle_data.costo_unitario,
            stock_antes=stock_antes,
            stock_despues=stock_despues,
            usuario_id=usuario_id,
            nota=f"Devolución #{numero} — Venta #{venta.numero_nota}" + ("" if es_condicion_buena else " (producto dañado)"),
            numero_operacion=f"DEV-{numero}",
        )
        db.add(movimiento)

    monto_efectivo_devuelto = sum((monto for metodo, monto in splits if metodo.lower() == "efectivo"), Decimal("0"))
    if monto_efectivo_devuelto > 0:
        sesion = db.query(models.SesionCaja).filter(
            models.SesionCaja.sucursal_id == data.sucursal_id,
            models.SesionCaja.usuario_id == usuario_id,
            models.SesionCaja.estado == "abierta"
        ).first()
        if sesion:
            mov_caja = models.MovimientoCaja(
                sesion_caja_id=sesion.id,
                tipo="egreso",
                monto=monto_efectivo_devuelto,
                concepto=f"Devolución #{numero} — Venta #{venta.numero_nota}",
                usuario_id=usuario_id,
            )
            db.add(mov_caja)

    if commit:
        db.commit()
        db.refresh(db_devolucion)
    else:
        db.flush()
    return db_devolucion


def get_devolucion(db: Session, devolucion_id: UUID) -> models.Devolucion | None:
    return db.query(models.Devolucion).filter(models.Devolucion.id == devolucion_id).first()


def get_devoluciones(
    db: Session,
    sucursal_id: UUID = None,
    fecha_inicio: str = None,
    fecha_fin: str = None,
    skip: int = 0,
    limit: int = 100,
    venta_id: UUID = None,
    cuenta_admin_id: UUID = None,
) -> list[models.Devolucion]:
    from app.core.timezone import local_day_to_utc_range as local_to_utc_range

    query = db.query(models.Devolucion)
    if cuenta_admin_id:
        query = query.join(Sucursal, models.Devolucion.sucursal_id == Sucursal.id).filter(Sucursal.cuenta_admin_id == cuenta_admin_id)
    if sucursal_id:
        query = query.filter(models.Devolucion.sucursal_id == sucursal_id)
    if venta_id:
        query = query.filter(models.Devolucion.venta_id == venta_id)
    if fecha_inicio:
        local_start, _ = local_to_utc_range(fecha_inicio)
        query = query.filter(models.Devolucion.creado_en >= local_start)
    if fecha_fin:
        _, local_end = local_to_utc_range(fecha_fin)
        query = query.filter(models.Devolucion.creado_en < local_end)
    return query.order_by(models.Devolucion.numero_nota.desc()).offset(skip).limit(limit).all()


def anular_devolucion(db: Session, devolucion_id: UUID, usuario_id: UUID, motivo: str) -> models.Devolucion:
    devolucion = db.query(models.Devolucion).filter(models.Devolucion.id == devolucion_id).first()
    if not devolucion:
        raise HTTPException(status_code=404, detail="Devolución no encontrada")
    if devolucion.anulada:
        raise HTTPException(status_code=400, detail="La devolución ya está anulada")

    venta = db.query(models.Venta).filter(models.Venta.id == devolucion.venta_id).first()
    if not venta:
        raise HTTPException(status_code=404, detail="Venta origen no encontrada")

    for detalle_dev in devolucion.detalles:
        detalle_venta = db.query(models.DetalleVenta).filter(
            models.DetalleVenta.id == detalle_dev.detalle_venta_id
        ).first()
        if detalle_venta:
            detalle_venta.cantidad_devuelta = Decimal(str(detalle_venta.cantidad_devuelta or 0)) - Decimal(str(detalle_dev.cantidad))
            if detalle_venta.cantidad_devuelta < 0:
                detalle_venta.cantidad_devuelta = Decimal("0")

        producto = db.query(models.Producto).filter(models.Producto.id == detalle_dev.producto_id).first()
        if detalle_venta and detalle_venta.factor_unidad_base_snapshot is not None:
            cantidad_stock = (Decimal(str(detalle_dev.cantidad)) * Decimal(str(detalle_venta.factor_unidad_base_snapshot))).quantize(Decimal("0.000001"))
        else:
            cantidad_stock = _cantidad_stock_desde_venta(producto, Decimal(str(detalle_dev.cantidad)))

        if producto and producto.controlar_stock:
            stock = db.query(Stock).filter(
                Stock.producto_id == detalle_dev.producto_id,
                Stock.almacen_id == venta.almacen_id
            ).with_for_update().first()

            stock_antes = Decimal(str(stock.cantidad)) if stock else Decimal("0")
            stock_despues = stock_antes

            # Producto dañado no incrementó stock al devolverse: no hay que re-consumirlo.
            condicion = getattr(detalle_dev, "condicion", "bueno") or "bueno"
            es_condicion_buena = condicion == "bueno"

            if stock and es_condicion_buena:
                stock.cantidad = max(Decimal("0"), (stock.cantidad - cantidad_stock).quantize(Decimal("0.0001")))
                stock_despues = Decimal(str(stock.cantidad))
                inventory_crud.sincronizar_stock_ubicacion(db, detalle_dev.producto_id, venta.almacen_id, -cantidad_stock)

            # Re-consumir exactamente los LoteItems que fueron reabiertos en la devolución.
            if es_condicion_buena:
                devueltos = db.query(models.DevolucionLote).filter(
                    models.DevolucionLote.detalle_devolucion_id == detalle_dev.id,
                ).all()
                for dl in devueltos:
                    item = db.query(LoteItem).with_for_update().filter(LoteItem.id == dl.lote_item_id).first()
                    if not item:
                        continue
                    item.cantidad_restante = max(
                        Decimal("0"),
                        (Decimal(str(item.cantidad_restante or 0)) - Decimal(str(dl.cantidad))).quantize(Decimal("0.000001")),
                    )

            movimiento = MovimientoStock(
                id=uuid4(),
                operacion_id=devolucion.id,
                tipo="salida",
                ref_id=devolucion.id,
                producto_id=detalle_dev.producto_id,
                almacen_id=venta.almacen_id,
                cantidad=-cantidad_stock,
                precio_venta=detalle_dev.precio_unitario,
                precio_compra=detalle_dev.costo_unitario,
                stock_antes=stock_antes,
                stock_despues=stock_despues,
                usuario_id=usuario_id,
                nota=f"Anulación Devolución #{devolucion.numero_nota} — Venta #{venta.numero_nota}. Motivo: {motivo}",
                numero_operacion=f"DEV-{devolucion.numero_nota}",
            )
            db.add(movimiento)

    devolucion.anulada = True
    devolucion.anulada_en = utc_now()
    devolucion.anulada_por = usuario_id
    devolucion.anulada_motivo = motivo

    db.commit()
    db.refresh(devolucion)
    return devolucion
