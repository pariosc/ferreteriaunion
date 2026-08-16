from sqlalchemy.orm import Session
from sqlalchemy import text
from uuid import UUID, uuid4
from decimal import Decimal
from fastapi import HTTPException

from app.modules.sales import models, schemas
from app.modules.inventory.models import Almacen, Stock, MovimientoStock, Sucursal, Lote, LoteItem, ProductoComponenteVenta, ProductoPresentacion, SucursalProducto, SucursalPresentacionPrecio
from app.modules.config.models import ConfiguracionSistema
from app.core.timezone import utc_now


def _consumir_lotes_fifo(db, producto_id: UUID, almacen_id: UUID, cantidad_requerida: Decimal, producto_id_str: str = "") -> list[dict]:
    """
    Consume stock from oldest active lote items (FIFO).
    Returns [{lote_item_id, cantidad, costo_unitario}].
    If existing LoteItems are insufficient, creates synthetic ones to match the required amount.
    """
    items = db.query(LoteItem).join(Lote).filter(
        LoteItem.producto_id == producto_id,
        Lote.almacen_id == almacen_id,
        Lote.esta_activo == True,
        LoteItem.cantidad_restante > 0
    ).order_by(Lote.creado_en.asc(), LoteItem.id.asc()).with_for_update().all()

    required = Decimal(str(cantidad_requerida))
    consumido = []

    for item in items:
        if required <= 0:
            break
        tomar = min(required, item.cantidad_restante)
        consumido.append({
            "lote_item_id": item.id,
            "cantidad": tomar,
            "costo_unitario": item.costo_unitario,
        })
        required -= tomar

    if required > 0:
        # NO se crean lotes sintéticos por diferencias de cobertura: eso generaba
        # un "lote fantasma" por producto en cada venta (cantidad_restante 0 en la
        # misma transacción) que solo ensuciaba la tab de lotes. La venta registra
        # su costo real con el precio_compra del producto en el caller.
        pass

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
    if not precio and presentacion.es_base:
        return producto, presentacion, Decimal(str(producto.precio_venta or 0)), producto.precio_venta_minimo
    if not precio:
        raise HTTPException(status_code=400, detail=f"La presentación '{presentacion.nombre}' no tiene precio para esta tienda")
    return producto, presentacion, Decimal(str(precio.precio_venta)), precio.precio_minimo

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

def cerrar_sesion_caja(db: Session, sesion_id: UUID, monto_real: Decimal, nota: str = None) -> models.SesionCaja | None:
    db_sesion = get_sesion_caja(db, sesion_id)
    if not db_sesion or db_sesion.estado != "abierta":
        return None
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


def _preparar_detalles_autoritativos(db: Session, detalles: list[schemas.DetalleVentaCreate], sucursal_id: UUID) -> tuple[list[schemas.DetalleVentaCreate], Decimal]:
    preparados: list[schemas.DetalleVentaCreate] = []
    total_bruto = Decimal("0")
    for detalle in detalles:
        producto, presentacion, precio_venta, _precio_minimo = _resolver_item_comercial(db, detalle, sucursal_id)
        cantidad_presentacion = Decimal(str(detalle.cantidad_presentacion or detalle.cantidad))
        if cantidad_presentacion <= 0:
            raise HTTPException(status_code=400, detail=f"La cantidad de '{producto.nombre}' debe ser mayor a cero")
        factor = Decimal(str(presentacion.factor_unidad_base))
        cantidad_base = (cantidad_presentacion * factor).quantize(Decimal("0.000001"))
        precio_unitario = Decimal("0") if detalle.es_componente_auto else precio_venta.quantize(Decimal("0.01"))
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
        preparados.append(detalle)
    return preparados, total_bruto.quantize(Decimal("0.01"))

def crear_venta(db: Session, venta: schemas.VentaCreate, usuario_id: UUID, commit: bool = True, venta_original_id: UUID = None) -> models.Venta:
    """Crea una venta con protección contra race conditions en stock y link a caja activa.

    Con commit=False permite composición atómica (ej. corrección: reversión + nueva venta).
    """

    # Buscar sesión de caja abierta del usuario actual para la sucursal
    sesion = db.query(models.SesionCaja).filter(
        models.SesionCaja.sucursal_id == venta.sucursal_id,
        models.SesionCaja.usuario_id == usuario_id,
        models.SesionCaja.estado == "abierta"
    ).first()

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

    detalles_autoritativos = _expandir_componentes_venta(db, venta.detalles)
    detalles_autoritativos, total_bruto = _preparar_detalles_autoritativos(db, detalles_autoritativos, venta.sucursal_id)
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

    result = db.execute(text("SELECT nextval('venta_numero_seq')"))
    numero = result.scalar()

    db_venta = models.Venta(
        numero_nota=numero,
        usuario_id=usuario_id,
        sucursal_id=venta.sucursal_id,
        almacen_id=almacen_id,
        cliente_id=venta.cliente_id,
        sesion_caja_id=sesion.id,
        total_bruto=total_bruto,
        total=total,
        descuento=venta.descuento or Decimal("0"),
        descuento_tipo=venta.descuento_tipo or "bs",
        metodo_pago=venta.metodo_pago,
        venta_original_id=venta_original_id,
    )
    db.add(db_venta)
    db.flush()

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

            if not stock or stock.cantidad < cantidad_stock:
                db.rollback()
                raise HTTPException(
                    status_code=400,
                    detail=f"Stock insuficiente para '{identificador}'"
                )

            stock_antes = Decimal(str(stock.cantidad))
            stock.cantidad = (stock.cantidad - cantidad_stock).quantize(Decimal("0.0001"))
            stock_despues = Decimal(str(stock.cantidad))

            # Consumir de lotes FIFO y calcular costo real ponderado
            lotes_consumidos = _consumir_lotes_fifo(
                db, detalle.producto_id, almacen_id, cantidad_stock, identificador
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
            usuario_id=usuario_id,
            nota=f"Venta POS #{numero}",
            numero_operacion=f"VTA-{numero}"
        )
        db.add(movimiento)

    db.commit()
    db.refresh(db_venta)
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

    es_efectivo = (venta.metodo_pago or "efectivo").lower() == "efectivo"
    sesion_venta = None
    if venta.sesion_caja_id:
        sesion_venta = db.query(models.SesionCaja).filter(models.SesionCaja.id == venta.sesion_caja_id).first()

    # Política de caja: sesión cerrada -> egreso compensatorio en sesión abierta actual.
    sesion_compensacion = None
    if es_efectivo and sesion_venta and sesion_venta.estado == "cerrada":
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
            monto=venta.total,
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


def crear_devolucion(db: Session, data: schemas.DevolucionCreate, usuario_id: UUID) -> models.Devolucion:
    venta = db.query(models.Venta).filter(models.Venta.id == data.venta_id).with_for_update().first()
    if not venta:
        raise HTTPException(status_code=404, detail="Venta no encontrada")
    if venta.anulada:
        raise HTTPException(status_code=400, detail="No se puede devolver una venta anulada")

    if data.tipo_reembolso == "efectivo":
        sesion = _sesion_caja_abierta(db, data.sucursal_id, usuario_id)
        if not sesion:
            raise HTTPException(
                status_code=400,
                detail="Debe abrir la caja (iniciar turno) antes de procesar una devolución en efectivo."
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
        tipo_reembolso=data.tipo_reembolso,
    )
    db.add(db_devolucion)
    db.flush()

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

            # Criterio determinista: reabrir primero las capas consumidas más
            # recientemente (id DESC). Siempre reabrimos el LoteItem original.
            tracks = db.query(models.DetalleVentaLote).filter(
                models.DetalleVentaLote.detalle_venta_id == detalle_venta.id,
            ).order_by(models.DetalleVentaLote.id.desc()).all()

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

    if data.tipo_reembolso == "efectivo":
        sesion = db.query(models.SesionCaja).filter(
            models.SesionCaja.sucursal_id == data.sucursal_id,
            models.SesionCaja.usuario_id == usuario_id,
            models.SesionCaja.estado == "abierta"
        ).first()
        if sesion:
            mov_caja = models.MovimientoCaja(
                sesion_caja_id=sesion.id,
                tipo="egreso",
                monto=data.total,
                concepto=f"Devolución #{numero} — Venta #{venta.numero_nota}",
                usuario_id=usuario_id,
            )
            db.add(mov_caja)

    db.commit()
    db.refresh(db_devolucion)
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
