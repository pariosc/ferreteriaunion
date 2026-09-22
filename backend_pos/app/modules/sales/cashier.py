from collections import Counter
from datetime import timedelta
from decimal import Decimal
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session, selectinload

from app.core.scope import is_admin
from app.core.timezone import utc_now, utc_to_local_iso
from app.modules.inventory.models import Stock, ProductoComponenteVenta
from app.modules.interadmin.reservas import capas_fifo_con_disponible
from app.modules.sales import crud, models, schemas


RESERVA_MINUTOS = 30
TOMA_MINUTOS = 3
ESTADOS_PENDIENTES = ("pendiente_cobro", "en_cobro")


def _error(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"code": code, "message": message})


def _touch(session: models.PosSession) -> None:
    session.version = (session.version or 0) + 1
    session.actualizado_en = utc_now()


def _check_version(session: models.PosSession, version: int | None) -> None:
    if version is not None and version != session.version:
        raise _error(409, "VERSION_DESACTUALIZADA", "La nota cambió. Actualice e intente nuevamente")


def _total_orden(session: models.PosSession) -> tuple[Decimal, Decimal]:
    total_bruto = sum((Decimal(str(item.subtotal or 0)) for item in session.items), Decimal("0")).quantize(Decimal("0.01"))
    descuento = Decimal(str(session.descuento or 0)).quantize(Decimal("0.01"))
    if descuento < 0:
        raise HTTPException(status_code=400, detail="El descuento no puede ser negativo")
    if session.descuento_tipo == "%":
        total = total_bruto - (total_bruto * descuento / Decimal("100"))
    elif session.descuento_tipo in (None, "bs"):
        total = total_bruto - descuento
    else:
        raise HTTPException(status_code=400, detail="Tipo de descuento inválido")
    return total_bruto, max(Decimal("0"), total.quantize(Decimal("0.01")))


def _validar_pagos_cajero(pagos: list[schemas.PagoVentaCreate], total: Decimal) -> None:
    if total > 0 and not pagos:
        raise HTTPException(status_code=400, detail="Debe indicar al menos un método de pago")
    total_pagos = Decimal("0")
    for pago in pagos:
        monto = pago.monto
        if not monto.is_finite() or monto <= 0 or monto != monto.quantize(Decimal("0.01")):
            raise HTTPException(status_code=400, detail="El monto del pago debe ser positivo y tener como máximo dos decimales")
        if pago.metodo_pago not in ("efectivo", "qr", "transferencia", "tarjeta"):
            raise HTTPException(status_code=400, detail="Método de pago inválido")
        if pago.metodo_pago == "efectivo":
            recibido = pago.monto_recibido
            if recibido is None or not recibido.is_finite() or recibido < monto:
                raise HTTPException(status_code=400, detail="El efectivo recibido es insuficiente")
        elif not (pago.referencia or "").strip():
            raise HTTPException(status_code=400, detail=f"Debe indicar la referencia de {pago.metodo_pago}")
        total_pagos += monto
    if total_pagos != total:
        raise HTTPException(status_code=400, detail=f"La suma de pagos ({total_pagos}) no coincide con el total ({total})")


def _validar_componentes(session: models.PosSession, db: Session) -> None:
    """No permitir que un artículo arbitrario se disfrace de componente gratuito."""
    principales = [item for item in session.items if not item.es_componente_auto]
    rules = db.query(ProductoComponenteVenta).filter(
        ProductoComponenteVenta.producto_principal_id.in_([item.producto_id for item in principales]),
        ProductoComponenteVenta.esta_activo.is_(True),
    ).all() if principales else []
    by_principal = {}
    for rule in rules:
        by_principal.setdefault(rule.producto_principal_id, []).append(rule)
    esperados = Counter()
    for item in principales:
        if item.componente_desemparejado:
            continue
        for rule in by_principal.get(item.producto_id, []):
            qty = (Decimal(str(item.cantidad)) * Decimal(str(rule.cantidad_por_unidad))).quantize(Decimal("0.001"))
            esperados[(rule.producto_componente_id, item.producto_id, qty)] += 1
    recibidos = Counter(
        (item.producto_id, item.producto_principal_id, Decimal(str(item.cantidad)).quantize(Decimal("0.001")))
        for item in session.items if item.es_componente_auto
    )
    if recibidos != esperados:
        raise _error(409, "COMPONENTES_DESACTUALIZADOS", "Los componentes de la nota no coinciden con la configuración actual. Actualice el carrito")


def _liberar_reservas(session: models.PosSession, estado: str) -> None:
    for reserva in session.reservas:
        if reserva.estado == "reservada":
            reserva.estado = estado
            reserva.actualizado_en = utc_now()


def _normalizar_estado_toma(session: models.PosSession) -> None:
    ahora = utc_now()
    if session.estado == "en_cobro" and (not session.tomado_hasta or session.tomado_hasta <= ahora):
        session.estado = "pendiente_cobro"
        session.tomado_por_id = None
        session.tomado_en = None
        session.tomado_hasta = None
        _touch(session)


def vencer_ordenes(
    db: Session, sucursal_id: UUID | None = None, usuario_id: UUID | None = None,
) -> list[models.PosSession]:
    ahora = utc_now()
    query = db.query(models.PosSession).options(selectinload(models.PosSession.reservas)).filter(
        models.PosSession.estado.in_(ESTADOS_PENDIENTES),
        models.PosSession.expira_en.is_not(None),
        models.PosSession.expira_en <= ahora,
    )
    if sucursal_id:
        query = query.filter(models.PosSession.sucursal_id == sucursal_id)
    if usuario_id:
        query = query.filter(models.PosSession.usuario_id == usuario_id)
    vencidas = query.with_for_update().populate_existing().all()
    for session in vencidas:
        session.estado = "vencida"
        session.tomado_por_id = None
        session.tomado_hasta = None
        _liberar_reservas(session, "vencida")
        _touch(session)
    if vencidas:
        db.commit()
    return vencidas


def _codigo_cobro(db: Session) -> str:
    # Serializa únicamente la asignación del código; la restricción UNIQUE en
    # pos_sessions es la segunda defensa ante envíos concurrentes. No afecta
    # a la secuencia del número oficial de venta.
    db.execute(text("SELECT pg_advisory_xact_lock(724061)"))
    for digitos in range(6, 13):
        inicio = 100001 if digitos == 6 else 10 ** (digitos - 1)
        fin = 10 ** digitos - 1
        ultimo = db.execute(text("""
            SELECT codigo_cobro FROM pos_sessions
            WHERE codigo_cobro BETWEEN :inicio AND :fin
              AND length(codigo_cobro) = :digitos
              AND codigo_cobro ~ '^[0-9]+$'
            ORDER BY codigo_cobro DESC LIMIT 1
        """), {"inicio": str(inicio), "fin": str(fin), "digitos": digitos}).scalar_one_or_none()
        numero = int(ultimo or inicio - 1) + 1
        if numero <= fin:
            return str(numero)
    raise HTTPException(status_code=503, detail="Se agotaron los códigos de cobro")


def enviar_a_caja(db: Session, session_id: UUID, usuario, version: int | None) -> models.PosSession:
    session = db.query(models.PosSession).options(
        selectinload(models.PosSession.items),
        selectinload(models.PosSession.reservas),
        selectinload(models.PosSession.sucursal),
        selectinload(models.PosSession.usuario),
    ).filter(
        models.PosSession.id == session_id,
        models.PosSession.usuario_id == usuario.id,
    ).with_for_update().populate_existing().first()
    if not session:
        raise HTTPException(status_code=404, detail="Sesión POS no encontrada")
    if session.estado != "abierta":
        raise HTTPException(status_code=400, detail="La sesión POS ya no está abierta")
    from app.core.scope import assert_almacen_access, assert_sucursal_record_access
    assert_sucursal_record_access(usuario, session.sucursal)
    assert_almacen_access(db, usuario, session.almacen_id)
    _check_version(session, version)
    if not session.items:
        raise HTTPException(status_code=400, detail="No se puede enviar un carrito vacío")
    _validar_componentes(session, db)

    total_bruto = Decimal("0")
    for item in session.items:
        if not item.producto or item.producto.cuenta_admin_id != session.sucursal.cuenta_admin_id:
            raise HTTPException(status_code=403, detail="Producto ajeno a la cuenta de la nota")
        detalle = schemas.DetalleVentaCreate(
            producto_id=item.producto_id,
            presentacion_id=item.presentacion_id,
            cantidad=item.cantidad,
            precio_unitario=item.precio_unitario,
            subtotal=item.subtotal,
            es_componente_auto=item.es_componente_auto,
        )
        producto, presentacion, _precio, minimo = crud._resolver_item_comercial(db, detalle, session.sucursal_id)
        cantidad = Decimal(str(item.cantidad))
        if cantidad <= 0:
            raise HTTPException(status_code=400, detail=f"La cantidad de '{producto.nombre}' debe ser mayor a cero")
        precio = Decimal("0") if item.es_componente_auto else crud._resolver_precio_negociado(
            item.precio_unitario,
            minimo,
            f"{producto.nombre} · {presentacion.nombre}",
            validar_minimo=not is_admin(usuario),
        )
        item.factor_unidad_base_snapshot = Decimal(str(presentacion.factor_unidad_base))
        item.cantidad_base = (cantidad * item.factor_unidad_base_snapshot).quantize(Decimal("0.000001"))
        item.presentacion_nombre_snapshot = presentacion.nombre
        item.precio_unitario = precio
        item.subtotal = (cantidad * precio).quantize(Decimal("0.01"))
        if not item.es_componente_auto:
            total_bruto += item.subtotal

    descuento = Decimal(str(session.descuento or 0)).quantize(Decimal("0.01"))
    descuento_tipo = session.descuento_tipo or "bs"
    max_pct = crud._get_descuento_maximo(db)
    if descuento < 0:
        raise HTTPException(status_code=400, detail="El descuento no puede ser negativo")
    if descuento_tipo not in ("bs", "%"):
        raise HTTPException(status_code=400, detail="Tipo de descuento inválido")
    if max_pct > 0 and descuento > 0 and total_bruto > 0:
        porcentaje = descuento if descuento_tipo == "%" else descuento / total_bruto * Decimal("100")
        if porcentaje > max_pct:
            raise HTTPException(status_code=400, detail=f"El descuento máximo permitido es {max_pct}%")

    ahora = utc_now()
    expira_en = ahora + timedelta(minutes=RESERVA_MINUTOS)
    for item in session.items:
        producto = item.producto
        if not producto or not producto.controlar_stock:
            continue
        cantidad_requerida = Decimal(str(item.cantidad_base or item.cantidad))
        stock = db.query(Stock).filter(
            Stock.producto_id == item.producto_id,
            Stock.almacen_id == session.almacen_id,
        ).with_for_update().first()
        capas = capas_fifo_con_disponible(db, item.producto_id, session.almacen_id)
        disponible_capas = sum((cantidad for _, cantidad in capas), Decimal("0"))
        disponible_fisico = Decimal(str(stock.cantidad if stock else 0))
        disponible = min(disponible_fisico, disponible_capas)
        if disponible < cantidad_requerida:
            raise _error(
                409,
                "STOCK_RESERVA_INSUFICIENTE",
                f"Stock disponible insuficiente para '{producto.nombre}': requerido {cantidad_requerida}, disponible {disponible}",
            )
        restante = cantidad_requerida
        for lote_item, disponible_capa in capas:
            if restante <= 0:
                break
            tomar = min(restante, disponible_capa)
            db.add(models.PosSessionReserva(
                session_id=session.id,
                session_item_id=item.id,
                lote_item_id=lote_item.id,
                cantidad_reservada=tomar,
                cantidad_consumida=Decimal("0"),
                costo_unitario_snapshot=lote_item.costo_unitario,
                estado="reservada",
                expira_en=expira_en,
            ))
            restante -= tomar
        if restante > 0:
            raise _error(409, "STOCK_RESERVA_INSUFICIENTE", f"No se pudo reservar todo el stock de '{producto.nombre}'")
        db.flush()

    session.codigo_cobro = _codigo_cobro(db)
    session.enviado_caja_en = ahora
    session.expira_en = expira_en
    session.estado = "pendiente_cobro"
    session.metodo_pago = "efectivo"
    _touch(session)
    db.commit()
    db.refresh(session)
    return session


def serializar_orden(session: models.PosSession) -> dict:
    total_bruto, total = _total_orden(session)
    vendedor = session.usuario
    cliente = session.cliente
    return {
        "id": session.id,
        "codigo_cobro": session.codigo_cobro,
        "estado": session.estado,
        "version": session.version,
        "sucursal_id": session.sucursal_id,
        "almacen_id": session.almacen_id,
        "vendedor_id": session.usuario_id,
        "vendedor_nombre": (vendedor.nombre_completo or vendedor.nombre_usuario) if vendedor else None,
        "cliente_id": session.cliente_id,
        "cliente_nombre": cliente.nombre_completo if cliente else None,
        "total_bruto": total_bruto,
        "descuento": Decimal(str(session.descuento or 0)),
        "descuento_tipo": session.descuento_tipo or "bs",
        "total": total,
        "enviado_caja_en": utc_to_local_iso(session.enviado_caja_en),
        "expira_en": utc_to_local_iso(session.expira_en),
        "tomado_por_id": session.tomado_por_id,
        "tomado_hasta": utc_to_local_iso(session.tomado_hasta),
        "motivo_rechazo": session.motivo_rechazo,
        "venta_id": session.venta_id,
        "items": [
            {
                "id": item.id,
                "producto_id": item.producto_id,
                "producto_nombre": item.producto.nombre if item.producto else "Producto",
                "producto_codigo": item.producto.codigo if item.producto else None,
                "presentacion_nombre_snapshot": item.presentacion_nombre_snapshot,
                "cantidad": item.cantidad,
                "precio_unitario": item.precio_unitario,
                "subtotal": item.subtotal,
                "nota_adicional": item.nota_adicional,
            }
            for item in session.items
        ],
    }


def _orden_query(db: Session):
    return db.query(models.PosSession).options(
        selectinload(models.PosSession.items).selectinload(models.PosSessionItem.producto),
        selectinload(models.PosSession.reservas),
        selectinload(models.PosSession.usuario),
        selectinload(models.PosSession.cliente),
        selectinload(models.PosSession.sucursal),
    )


def listar_pendientes(db: Session, sucursal_id: UUID) -> list[models.PosSession]:
    vencer_ordenes(db, sucursal_id)
    sesiones = _orden_query(db).filter(
        models.PosSession.sucursal_id == sucursal_id,
        models.PosSession.estado.in_(ESTADOS_PENDIENTES),
    ).order_by(models.PosSession.enviado_caja_en.asc()).all()
    cambios = False
    for session in sesiones:
        estado = session.estado
        _normalizar_estado_toma(session)
        cambios = cambios or estado != session.estado
    if cambios:
        db.commit()
    return sesiones


def obtener_orden(db: Session, orden_id: UUID) -> models.PosSession:
    session = _orden_query(db).filter(models.PosSession.id == orden_id).first()
    if not session:
        raise HTTPException(status_code=404, detail="Orden de cobro no encontrada")
    return session


def tomar_orden(db: Session, orden_id: UUID, cajero_id: UUID, version: int | None) -> models.PosSession:
    session = _orden_query(db).filter(models.PosSession.id == orden_id).with_for_update().populate_existing().first()
    if not session:
        raise HTTPException(status_code=404, detail="Orden de cobro no encontrada")
    _check_version(session, version)
    _normalizar_estado_toma(session)
    if session.expira_en and session.expira_en <= utc_now():
        session.estado = "vencida"
        _liberar_reservas(session, "vencida")
        _touch(session)
        db.commit()
        raise _error(409, "ORDEN_VENCIDA", "La reserva de esta nota venció")
    if session.estado == "en_cobro" and session.tomado_por_id != cajero_id:
        raise _error(409, "ORDEN_YA_TOMADA", "Otro cajero está atendiendo esta nota")
    if session.estado not in ESTADOS_PENDIENTES:
        raise _error(409, "ORDEN_NO_DISPONIBLE", "La nota ya no está disponible para cobro")
    ahora = utc_now()
    session.estado = "en_cobro"
    session.tomado_por_id = cajero_id
    session.tomado_en = ahora
    session.tomado_hasta = ahora + timedelta(minutes=TOMA_MINUTOS)
    _touch(session)
    db.commit()
    db.refresh(session)
    return session


def liberar_orden(db: Session, orden_id: UUID, cajero_id: UUID, version: int | None, permitir_admin: bool = False) -> models.PosSession:
    session = _orden_query(db).filter(models.PosSession.id == orden_id).with_for_update().populate_existing().first()
    if not session:
        raise HTTPException(status_code=404, detail="Orden de cobro no encontrada")
    _check_version(session, version)
    if session.estado != "en_cobro":
        raise _error(409, "ORDEN_NO_TOMADA", "La nota no está tomada")
    if session.tomado_por_id != cajero_id and not permitir_admin:
        raise _error(403, "CAJERO_NO_AUTORIZADO", "Solo el cajero que tomó la nota puede liberarla")
    session.estado = "pendiente_cobro"
    session.tomado_por_id = None
    session.tomado_en = None
    session.tomado_hasta = None
    _touch(session)
    db.commit()
    db.refresh(session)
    return session


def cancelar_orden(db: Session, orden_id: UUID, usuario, version: int | None) -> models.PosSession:
    session = _orden_query(db).filter(models.PosSession.id == orden_id).with_for_update().populate_existing().first()
    if not session:
        raise HTTPException(status_code=404, detail="Orden de cobro no encontrada")
    _check_version(session, version)
    _normalizar_estado_toma(session)
    if session.usuario_id != usuario.id and not is_admin(usuario):
        raise HTTPException(status_code=403, detail="No autorizado para cancelar esta nota")
    if session.estado != "pendiente_cobro":
        raise _error(409, "ORDEN_NO_CANCELABLE", "La nota ya está siendo atendida o finalizada")
    session.estado = "cancelada"
    _liberar_reservas(session, "liberada")
    _touch(session)
    db.commit()
    db.refresh(session)
    return session


def rechazar_orden(db: Session, orden_id: UUID, cajero, data: schemas.OrdenCobroRechazar) -> models.PosSession:
    motivo = (data.motivo or "").strip()
    if not motivo:
        raise HTTPException(status_code=400, detail="Debe indicar el motivo del rechazo")
    session = _orden_query(db).filter(models.PosSession.id == orden_id).with_for_update().populate_existing().first()
    if not session:
        raise HTTPException(status_code=404, detail="Orden de cobro no encontrada")
    _check_version(session, data.version)
    _normalizar_estado_toma(session)
    if session.estado not in ESTADOS_PENDIENTES:
        raise _error(409, "ORDEN_NO_RECHAZABLE", "La nota ya fue finalizada")
    if session.estado == "en_cobro" and session.tomado_por_id != cajero.id and not is_admin(cajero):
        raise _error(403, "CAJERO_NO_AUTORIZADO", "Otro cajero está atendiendo esta nota")
    session.estado = "rechazada"
    session.rechazado_por_id = cajero.id
    session.rechazado_en = utc_now()
    session.motivo_rechazo = motivo
    session.tomado_hasta = None
    _liberar_reservas(session, "liberada")
    _touch(session)
    db.commit()
    db.refresh(session)
    return session


def cobrar_orden(db: Session, orden_id: UUID, cajero, data: schemas.OrdenCobroCobrar) -> models.Venta:
    venta, _ = cobrar_orden_con_estado(db, orden_id, cajero, data)
    return venta


def cobrar_orden_con_estado(
    db: Session, orden_id: UUID, cajero, data: schemas.OrdenCobroCobrar,
) -> tuple[models.Venta, bool]:
    """Devuelve la venta y si este intento fue el que confirmó el cobro."""
    session = _orden_query(db).filter(models.PosSession.id == orden_id).with_for_update().populate_existing().first()
    if not session:
        raise HTTPException(status_code=404, detail="Orden de cobro no encontrada")
    if session.estado == "cobrada" and session.venta_id:
        if session.tomado_por_id != cajero.id:
            raise _error(409, "ORDEN_YA_COBRADA", "La nota ya fue cobrada por otro cajero")
        return db.query(models.Venta).filter(models.Venta.id == session.venta_id).first(), False
    _check_version(session, data.version)
    _normalizar_estado_toma(session)
    ahora = utc_now()
    if session.expira_en and session.expira_en <= ahora:
        session.estado = "vencida"
        _liberar_reservas(session, "vencida")
        _touch(session)
        db.commit()
        raise _error(409, "ORDEN_VENCIDA", "La reserva de esta nota venció")
    if session.estado == "en_cobro" and session.tomado_por_id != cajero.id:
        raise _error(409, "ORDEN_YA_TOMADA", "Otro cajero está atendiendo esta nota")
    if session.estado not in ESTADOS_PENDIENTES:
        raise _error(409, "ORDEN_NO_DISPONIBLE", "La nota ya no está disponible para cobro")

    caja = db.query(models.SesionCaja).filter(
        models.SesionCaja.usuario_id == cajero.id,
        models.SesionCaja.sucursal_id == session.sucursal_id,
        models.SesionCaja.estado == "abierta",
    ).with_for_update().first()
    if not caja:
        raise _error(400, "CAJA_NO_ABIERTA", "Debe abrir su caja en esta sucursal antes de cobrar")

    total_bruto, total = _total_orden(session)
    _validar_pagos_cajero(data.pagos, total)

    venta_data = schemas.VentaCreate(
        sucursal_id=session.sucursal_id,
        almacen_id=session.almacen_id,
        cliente_id=session.cliente_id,
        total_bruto=total_bruto,
        total=total,
        descuento=session.descuento or Decimal("0"),
        descuento_tipo=session.descuento_tipo or "bs",
        metodo_pago="mixto" if len(data.pagos) > 1 else (data.pagos[0].metodo_pago if data.pagos else "efectivo"),
        pagos=data.pagos,
        detalles=[
            schemas.DetalleVentaCreate(
                producto_id=item.producto_id,
                presentacion_id=item.presentacion_id,
                cantidad=item.cantidad,
                cantidad_presentacion=item.cantidad,
                cantidad_base=item.cantidad_base,
                factor_unidad_base_snapshot=item.factor_unidad_base_snapshot,
                presentacion_nombre_snapshot=item.presentacion_nombre_snapshot,
                costo_unitario=item.costo_unitario,
                precio_unitario=item.precio_unitario,
                subtotal=item.subtotal,
                nota_adicional=item.nota_adicional or item.codigo_manual,
                es_componente_auto=item.es_componente_auto or False,
                producto_principal_id=item.producto_principal_id,
                componente_desemparejado=item.componente_desemparejado or False,
                ubicacion_id=item.ubicacion_id,
            )
            for item in session.items
        ],
    )
    venta = crud.crear_venta(
        db,
        venta_data,
        session.usuario_id,
        commit=False,
        cajero_id=cajero.id,
        sesion_caja_id=caja.id,
        validar_minimo=False,
        reservas_session_id=session.id,
    )
    activas = [r for r in session.reservas if r.estado == "reservada"]
    if activas:
        raise _error(409, "RESERVA_NO_CONSUMIDA", "No se consumieron todas las reservas de la nota")
    session.estado = "cobrada"
    session.venta_id = venta.id
    session.tomado_por_id = cajero.id
    session.tomado_hasta = None
    _touch(session)
    db.commit()
    db.refresh(venta)
    return venta, True
