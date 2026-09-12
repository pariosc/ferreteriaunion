from uuid import UUID
from decimal import Decimal
from sqlalchemy.orm import Session
from sqlalchemy import text, func
from fastapi import HTTPException
from app.modules.interadmin.models import (
    TransferenciaInteradmin,
    TransferenciaInteradminItem,
    TransferenciaInteradminLoteOrigen,
    ProductoEquivalencia,
)
from app.modules.inventory.models import (
    Almacen, Stock, MovimientoStock, Lote, LoteItem,
    Producto, ProductoPresentacion, Sucursal, SucursalAlmacen, Categoria,
)
from app.modules.inventory import crud as inventory_crud
from app.modules.auth.models import CuentaAdmin
from app.modules.catalog.models import CatalogoProducto
from app.core.timezone import utc_now
from app.core.scope import assert_admin, assert_cuenta_admin_access, is_superadmin, is_admin
from app.modules.interadmin.reservas import reservas_activas_por_lote_item, stock_reservado, capas_fifo_con_disponible


def _generar_numero_tia(db: Session) -> str:
    from sqlalchemy import text
    db.execute(text("""
        CREATE TABLE IF NOT EXISTS interadmin_contador (
            id INTEGER PRIMARY KEY DEFAULT 1,
            valor INTEGER NOT NULL DEFAULT 0,
            CHECK (id = 1)
        )
    """))
    db.execute(text("INSERT INTO interadmin_contador (id, valor) VALUES (1, 0) ON CONFLICT (id) DO NOTHING"))
    result = db.execute(text("SELECT valor FROM interadmin_contador WHERE id = 1 FOR UPDATE"))
    current = result.scalar()
    new_val = current + 1
    db.execute(text("UPDATE interadmin_contador SET valor = :new_val WHERE id = 1"), {"new_val": new_val})
    return f"TIA-{new_val:06d}"


def crear_transferencia(
    db: Session,
    cuenta_destino_id: UUID,
    almacen_origen_id: UUID,
    items_data: list[dict],
    usuario_id: UUID,
    observacion: str = None,
) -> TransferenciaInteradmin:
    if cuenta_destino_id == almacen_origen_id:
        raise HTTPException(status_code=400, detail="No se puede transferir a la misma cuenta/almacén de origen")

    almacen_origen = db.query(Almacen).filter(Almacen.id == almacen_origen_id).first()
    if not almacen_origen:
        raise HTTPException(status_code=404, detail="Almacén origen no encontrado")
    cuenta_origen_id = almacen_origen.cuenta_admin_id

    if cuenta_destino_id == cuenta_origen_id:
        raise HTTPException(status_code=400, detail="No se puede transferir a la misma cuenta administradora; use traslado interno")

    from app.modules.auth.models import CuentaAdmin
    cuenta_destino = db.query(CuentaAdmin).filter(CuentaAdmin.id == cuenta_destino_id).first()
    if not cuenta_destino:
        raise HTTPException(status_code=404, detail="Cuenta destino no encontrada")

    transferencia = TransferenciaInteradmin(
        cuenta_origen_id=cuenta_origen_id,
        cuenta_destino_id=cuenta_destino_id,
        almacen_origen_id=almacen_origen_id,
        estado="borrador",
        creado_por=usuario_id,
        observacion=observacion,
    )
    db.add(transferencia)
    db.flush()

    numero = _generar_numero_tia(db)
    transferencia.numero = numero

    for item_data in items_data:
        producto_origen_id = item_data["producto_origen_id"]
        presentacion_origen_id = item_data.get("presentacion_origen_id")
        cantidad_presentacion = item_data.get("cantidad_presentacion")
        costo_transferencia_presentacion = item_data.get("costo_transferencia_presentacion")

        producto_origen = db.query(Producto).filter(Producto.id == producto_origen_id).first()
        if not producto_origen:
            raise HTTPException(status_code=404, detail=f"Producto origen {producto_origen_id} no encontrado")
        if producto_origen.cuenta_admin_id != cuenta_origen_id:
            raise HTTPException(status_code=400, detail="El producto origen no pertenece a la cuenta de origen")

        if presentacion_origen_id:
            presentacion = db.query(ProductoPresentacion).filter(
                ProductoPresentacion.id == presentacion_origen_id,
                ProductoPresentacion.producto_id == producto_origen_id,
            ).first()
            if not presentacion:
                raise HTTPException(status_code=400, detail="Presentación inválida para el producto origen")
            if cantidad_presentacion is None:
                raise HTTPException(status_code=400, detail="cantidad_presentacion requerida cuando se usa presentación")
            factor = Decimal(str(presentacion.factor_unidad_base))
            cantidad_base = (Decimal(str(cantidad_presentacion)) * factor).quantize(Decimal("0.000001"))
            costo_presentacion_val = costo_transferencia_presentacion or Decimal("0")
            costo_base = (costo_presentacion_val / factor).quantize(Decimal("0.000001")) if factor and factor != 0 else Decimal("0")
            item = TransferenciaInteradminItem(
                transferencia_id=transferencia.id,
                producto_origen_id=producto_origen_id,
                presentacion_origen_id=presentacion_origen_id,
                cantidad_presentacion=cantidad_presentacion,
                factor_unidad_base_snapshot=factor,
                cantidad_base=cantidad_base,
                costo_transferencia_presentacion=costo_transferencia_presentacion,
                costo_transferencia_base=costo_base,
                producto_origen_nombre_snapshot=producto_origen.nombre,
                producto_origen_codigo_snapshot=producto_origen.codigo,
                presentacion_origen_nombre_snapshot=presentacion.nombre if presentacion else None,
            )
        else:
            cantidad_base = Decimal(str(item_data.get("cantidad_base", 0)))
            if cantidad_base <= 0:
                raise HTTPException(status_code=400, detail="Cantidad inválida")
            costo_presentacion_val = costo_transferencia_presentacion or Decimal("0")
            costo_base = costo_presentacion_val
            item = TransferenciaInteradminItem(
                transferencia_id=transferencia.id,
                producto_origen_id=producto_origen_id,
                cantidad_base=cantidad_base,
                costo_transferencia_presentacion=costo_transferencia_presentacion,
                costo_transferencia_base=costo_base,
                producto_origen_nombre_snapshot=producto_origen.nombre,
                producto_origen_codigo_snapshot=producto_origen.codigo,
            )
        db.add(item)

    db.commit()
    db.refresh(transferencia)
    return transferencia


def enviar_transferencia(db: Session, transferencia_id: UUID, usuario_id: UUID) -> TransferenciaInteradmin:
    transferencia = db.query(TransferenciaInteradmin).filter(
        TransferenciaInteradmin.id == transferencia_id
    ).with_for_update().first()
    if not transferencia:
        raise HTTPException(status_code=404, detail="Transferencia no encontrada")
    if transferencia.estado != "borrador":
        raise HTTPException(status_code=400, detail="Solo se pueden enviar transferencias en borrador")
    if str(transferencia.creado_por) != str(usuario_id):
        from app.core.scope import is_admin
        if not is_admin(usuario_id):
            pass

    almacen_origen = db.query(Almacen).filter(Almacen.id == transferencia.almacen_origen_id).first()
    assert_cuenta_admin_access_for_transferencia(db, transferencia, usuario_id, "origen")

    for item in transferencia.items:
        cantidad_base = Decimal(str(item.cantidad_base))
        producto_id = item.producto_origen_id
        almacen_id = transferencia.almacen_origen_id

        capas = capas_fifo_con_disponible(db, producto_id, almacen_id)
        if not capas:
            raise HTTPException(status_code=409, detail=f"Sin stock disponible para producto {producto_id}")
        disponible_total = sum(d for _, d in capas)
        if disponible_total < cantidad_base:
            raise HTTPException(
                status_code=409,
                detail=f"Stock disponible insuficiente para '{item.producto_origen_nombre_snapshot}': "
                       f"requerido {cantidad_base}, disponible {disponible_total}"
            )

        restante = cantidad_base
        for lote_item, disponible_capa in capas:
            if restante <= 0:
                break
            tomar = min(restante, disponible_capa)
            reserva = TransferenciaInteradminLoteOrigen(
                item_id=item.id,
                lote_item_origen_id=lote_item.id,
                cantidad_reservada=tomar,
                costo_origen_snapshot=lote_item.costo_unitario,
                estado="reservada",
            )
            db.add(reserva)
            restante = (restante - tomar).quantize(Decimal("0.000001"))
        if restante > 0:
            raise HTTPException(status_code=409, detail="No se pudieron reservar todas las capas necesarias")

    transferencia.estado = "enviada"
    transferencia.enviado_en = utc_now()
    db.commit()
    db.refresh(transferencia)
    return transferencia


def cancelar_transferencia(db: Session, transferencia_id: UUID, usuario_id: UUID) -> TransferenciaInteradmin:
    transferencia = db.query(TransferenciaInteradmin).filter(
        TransferenciaInteradmin.id == transferencia_id
    ).with_for_update().first()
    if not transferencia:
        raise HTTPException(status_code=404, detail="Transferencia no encontrada")
    if transferencia.estado not in ("borrador", "enviada"):
        raise HTTPException(status_code=400, detail="Solo se pueden cancelar transferencias en borrador o enviada")
    assert_cuenta_admin_access_for_transferencia(db, transferencia, usuario_id, "origen")

    if transferencia.estado == "enviada":
        for item in transferencia.items:
            for reserva in item.reservas:
                if reserva.estado == "reservada":
                    reserva.estado = "liberada"

    transferencia.estado = "cancelada"
    transferencia.cancelado_en = utc_now()
    db.commit()
    db.refresh(transferencia)
    return transferencia


def rechazar_transferencia(
    db: Session,
    transferencia_id: UUID,
    usuario_id: UUID,
    motivo_rechazo: str,
) -> TransferenciaInteradmin:
    transferencia = db.query(TransferenciaInteradmin).filter(
        TransferenciaInteradmin.id == transferencia_id
    ).with_for_update().first()
    if not transferencia:
        raise HTTPException(status_code=404, detail="Transferencia no encontrada")
    if transferencia.estado != "enviada":
        raise HTTPException(status_code=400, detail="Solo se pueden rechazar transferencias enviadas")
    assert_cuenta_admin_access_for_transferencia(db, transferencia, usuario_id, "destino")

    for item in transferencia.items:
        for reserva in item.reservas:
            if reserva.estado == "reservada":
                reserva.estado = "liberada"

    transferencia.estado = "rechazada"
    transferencia.motivo_rechazo = motivo_rechazo
    transferencia.rechazado_en = utc_now()
    db.commit()
    db.refresh(transferencia)
    return transferencia


def mapear_item(
    db: Session,
    transferencia_id: UUID,
    item_id: UUID,
    usuario_id: UUID,
    producto_destino_id: UUID = None,
    crear_producto: bool = False,
) -> TransferenciaInteradminItem:
    transferencia = db.query(TransferenciaInteradmin).filter(
        TransferenciaInteradmin.id == transferencia_id
    ).first()
    if not transferencia:
        raise HTTPException(status_code=404, detail="Transferencia no encontrada")
    if transferencia.estado != "enviada":
        raise HTTPException(status_code=400, detail="Solo se pueden mapear items de transferencias enviadas")
    assert_cuenta_admin_access_for_transferencia(db, transferencia, usuario_id, "destino")

    item = db.query(TransferenciaInteradminItem).filter(
        TransferenciaInteradminItem.id == item_id,
        TransferenciaInteradminItem.transferencia_id == transferencia_id,
    ).first()
    if not item:
        raise HTTPException(status_code=404, detail="Item no encontrado")

    producto_origen = db.query(Producto).filter(Producto.id == item.producto_origen_id).first()

    if crear_producto:
        if producto_destino_id:
            raise HTTPException(status_code=400, detail="No se puede especificar producto_destino_id y crear_producto simultáneamente")
        if not producto_origen:
            raise HTTPException(status_code=404, detail="Producto origen no encontrado")
        if producto_origen.catalogo_producto_id:
            existente_catalogo = db.query(Producto).filter(
                Producto.cuenta_admin_id == transferencia.cuenta_destino_id,
                Producto.catalogo_producto_id == producto_origen.catalogo_producto_id,
            ).first()
            if existente_catalogo:
                raise HTTPException(
                    status_code=409,
                    detail=f"El catálogo común ya está vinculado a '{existente_catalogo.nombre}'. Selecciona ese producto como destino",
                )
        nuevo = Producto(
            cuenta_admin_id=transferencia.cuenta_destino_id,
            catalogo_producto_id=producto_origen.catalogo_producto_id,
            codigo=f"IMP-{producto_origen.codigo[:20]}" + f"-{str(transferencia.id)[:8]}",
            nombre=producto_origen.nombre,
            marca=producto_origen.marca,
            unidad=producto_origen.unidad or "unidad",
            precio_compra=Decimal("0"),
            precio_venta=Decimal("0"),
            esta_activo=False,
        )
        db.add(nuevo)
        db.flush()

        if not nuevo.catalogo_producto_id:
            catalogo = CatalogoProducto(
                nombre=nuevo.nombre,
                marca=(producto_origen.marca or "").strip() or None,
                codigo_barras_global=(producto_origen.codigo_barras or "").strip() or None,
                imagen_url=(producto_origen.imagen_url or "").strip() or None,
                estado="pendiente",
                creado_por_cuenta_id=transferencia.cuenta_destino_id,
                esta_activo=True,
            )
            db.add(catalogo)
            db.flush()
            nuevo.catalogo_producto_id = catalogo.id

        base = ProductoPresentacion(
            producto_id=nuevo.id,
            cuenta_admin_id=transferencia.cuenta_destino_id,
            nombre=nuevo.unidad or "unidad",
            abreviatura=nuevo.unidad or "u",
            factor_unidad_base=Decimal("1"),
            es_base=True,
            permite_compra=True,
            permite_venta=True,
            esta_activo=True,
        )
        db.add(base)
        db.flush()

        item.producto_destino_id = nuevo.id
    else:
        if not producto_destino_id:
            raise HTTPException(status_code=400, detail="producto_destino_id requerido")
        producto_destino = db.query(Producto).filter(Producto.id == producto_destino_id).first()
        if not producto_destino:
            raise HTTPException(status_code=404, detail="Producto destino no encontrado")
        if producto_destino.cuenta_admin_id != transferencia.cuenta_destino_id:
            raise HTTPException(status_code=400, detail="El producto destino debe pertenecer a la cuenta destino")

        unidad_origen = _normalizar_unidad(producto_origen.unidad if producto_origen else "unidad")
        unidad_destino = _normalizar_unidad(producto_destino.unidad or "unidad")
        if unidad_origen != unidad_destino:
            raise HTTPException(
                status_code=400,
                detail=f"Unidad base incompatible: origen '{unidad_origen}', destino '{unidad_destino}'"
            )

        item.producto_destino_id = producto_destino_id

    db.commit()
    db.refresh(item)
    return item


def aceptar_transferencia(
    db: Session,
    transferencia_id: UUID,
    usuario_id: UUID,
    almacen_destino_id: UUID,
) -> TransferenciaInteradmin:
    transferencia = db.query(TransferenciaInteradmin).filter(
        TransferenciaInteradmin.id == transferencia_id
    ).with_for_update().first()
    if not transferencia:
        raise HTTPException(status_code=404, detail="Transferencia no encontrada")
    if transferencia.estado != "enviada":
        raise HTTPException(status_code=400, detail="Solo se pueden aceptar transferencias enviadas")
    assert_cuenta_admin_access_for_transferencia(db, transferencia, usuario_id, "destino")

    almacen_destino = db.query(Almacen).filter(Almacen.id == almacen_destino_id).first()
    if not almacen_destino:
        raise HTTPException(status_code=404, detail="Almacén destino no encontrado")
    if almacen_destino.cuenta_admin_id != transferencia.cuenta_destino_id:
        raise HTTPException(status_code=403, detail="El almacén destino debe pertenecer a la cuenta destino")

    for item in transferencia.items:
        if not item.producto_destino_id:
            raise HTTPException(
                status_code=400,
                detail=f"Item para '{item.producto_origen_nombre_snapshot}' aún no tiene producto destino mapeado"
            )
        producto_destino = db.query(Producto).filter(Producto.id == item.producto_destino_id).first()
        if not producto_destino:
            raise HTTPException(status_code=404, detail=f"Producto destino {item.producto_destino_id} no encontrado")

    lote_destino = Lote(
        almacen_id=almacen_destino_id,
        numero_lote=f"TIA-{transferencia.numero or str(transferencia.id)[:8]}",
        nota=f"Transferencia interadmin {transferencia.numero}",
    )
    db.add(lote_destino)
    db.flush()

    for item in transferencia.items:
        item.almacen_destino_id = almacen_destino_id
        cantidad_base = Decimal(str(item.cantidad_base))
        costo_base = Decimal(str(item.costo_transferencia_base))

        reservas = db.query(TransferenciaInteradminLoteOrigen).filter(
            TransferenciaInteradminLoteOrigen.item_id == item.id,
            TransferenciaInteradminLoteOrigen.estado == "reservada",
        ).all()
        if not reservas:
            raise HTTPException(status_code=409, detail=f"No hay reservas activas para item {item.id}")
        suma_reservada = sum(Decimal(str(r.cantidad_reservada)) for r in reservas)
        if suma_reservada < cantidad_base:
            raise HTTPException(status_code=409, detail=f"Reservas insuficientes para item {item.id}")

        stock_origen = db.query(Stock).filter(
            Stock.producto_id == item.producto_origen_id,
            Stock.almacen_id == transferencia.almacen_origen_id,
        ).with_for_update().first()
        stock_origen_antes = Decimal(str(stock_origen.cantidad if stock_origen else 0))

        for reserva in reservas:
            lote_item = db.query(LoteItem).filter(LoteItem.id == reserva.lote_item_origen_id).with_for_update().first()
            if not lote_item:
                raise HTTPException(status_code=404, detail=f"Lote item {reserva.lote_item_origen_id} no encontrado")
            tomar = min(Decimal(str(reserva.cantidad_reservada)), cantidad_base)
            lote_item.cantidad_restante = (Decimal(str(lote_item.cantidad_restante)) - tomar).quantize(Decimal("0.000001"))
            if stock_origen:
                stock_origen.cantidad = (stock_origen.cantidad - tomar).quantize(Decimal("0.000001"))

            mov_salida = MovimientoStock(
                lote_item_id=lote_item.id,
                tipo="interadmin_salida",
                ref_id=transferencia.id,
                producto_id=item.producto_origen_id,
                almacen_id=transferencia.almacen_origen_id,
                cantidad=-tomar,
                precio_compra=reserva.costo_origen_snapshot,
                stock_antes=stock_origen_antes,
                stock_despues=stock_origen.cantidad if stock_origen else Decimal("0"),
                numero_operacion=transferencia.numero,
                nota=f"Transferencia interadmin {transferencia.numero} salida",
            )
            db.add(mov_salida)
            reserva.estado = "consumida"
            cantidad_base = (cantidad_base - tomar).quantize(Decimal("0.000001"))

        if cantidad_base > 0:
            raise HTTPException(status_code=409, detail=f"No se consumió toda la cantidad del item {item.id}")

        inventory_crud.sincronizar_stock_ubicacion(
            db, item.producto_origen_id, transferencia.almacen_origen_id, -Decimal(str(item.cantidad_base))
        )

        stock_destino = db.query(Stock).filter(
            Stock.producto_id == item.producto_destino_id,
            Stock.almacen_id == almacen_destino_id,
        ).with_for_update().first()
        stock_destino_antes = Decimal(str(stock_destino.cantidad if stock_destino else 0))
        if stock_destino:
            stock_destino.cantidad = (stock_destino.cantidad + Decimal(str(item.cantidad_base))).quantize(Decimal("0.000001"))
        else:
            stock_destino = Stock(
                producto_id=item.producto_destino_id,
                almacen_id=almacen_destino_id,
                cantidad=Decimal(str(item.cantidad_base)),
            )
            db.add(stock_destino)
            db.flush()
        inventory_crud.sincronizar_stock_ubicacion(
            db, item.producto_destino_id, almacen_destino_id, Decimal(str(item.cantidad_base))
        )

        destino_item = LoteItem(
            lote_id=lote_destino.id,
            producto_id=item.producto_destino_id,
            costo_unitario=costo_base,
            cantidad_original=Decimal(str(item.cantidad_base)),
            cantidad_restante=Decimal(str(item.cantidad_base)),
        )
        db.add(destino_item)
        db.flush()

        mov_entrada = MovimientoStock(
            lote_item_id=destino_item.id,
            tipo="interadmin_entrada",
            ref_id=transferencia.id,
            producto_id=item.producto_destino_id,
            almacen_id=almacen_destino_id,
            cantidad=Decimal(str(item.cantidad_base)),
            precio_compra=costo_base,
            stock_antes=stock_destino_antes,
            stock_despues=stock_destino.cantidad,
            numero_operacion=transferencia.numero,
            nota=f"Transferencia interadmin {transferencia.numero} entrada",
        )
        db.add(mov_entrada)

        eq = db.query(ProductoEquivalencia).filter(
            ProductoEquivalencia.cuenta_origen_id == transferencia.cuenta_origen_id,
            ProductoEquivalencia.producto_origen_id == item.producto_origen_id,
            ProductoEquivalencia.cuenta_destino_id == transferencia.cuenta_destino_id,
            ProductoEquivalencia.producto_destino_id == item.producto_destino_id,
        ).first()
        if not eq:
            eq = ProductoEquivalencia(
                cuenta_origen_id=transferencia.cuenta_origen_id,
                producto_origen_id=item.producto_origen_id,
                cuenta_destino_id=transferencia.cuenta_destino_id,
                producto_destino_id=item.producto_destino_id,
                creado_por=usuario_id,
            )
            db.add(eq)

    transferencia.estado = "aceptada"
    transferencia.aceptado_en = utc_now()
    db.commit()
    db.refresh(transferencia)
    return transferencia


def assert_cuenta_admin_access_for_transferencia(db: Session, transferencia: TransferenciaInteradmin, usuario_id: UUID, rol: str):
    from app.modules.auth.models import Usuario
    user = db.query(Usuario).filter(Usuario.id == usuario_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    if is_superadmin(user):
        return
    user_cuenta = user.cuenta_admin_id
    if rol == "origen":
        if user_cuenta != transferencia.cuenta_origen_id:
            raise HTTPException(status_code=403, detail="No autorizado para esta transferencia como origen")
    elif rol == "destino":
        if user_cuenta != transferencia.cuenta_destino_id:
            raise HTTPException(status_code=403, detail="No autorizado para esta transferencia como destino")


def _normalizar_unidad(unidad: str) -> str:
    if not unidad:
        return "unidad"
    u = unidad.strip().lower()
    for alias in ["u", "unidades", "envase", "envases", "galon", "galón", "galones", "caja", "cajas", "rollo", "rollos"]:
        if u == alias:
            return "unidad"
    return u


def stock_disponible_interadmin(db: Session, producto_id: UUID, almacen_id: UUID) -> dict:
    stock = db.query(Stock).filter(
        Stock.producto_id == producto_id,
        Stock.almacen_id == almacen_id,
    ).first()
    stock_fisico = Decimal(str(stock.cantidad if stock else 0))
    reservado = stock_reservado(db, producto_id, almacen_id)
    disponible = stock_fisico - reservado
    return {
        "stock_fisico": float(stock_fisico),
        "reservado": float(reservado),
        "disponible": float(disponible),
    }


def stock_cuenta_ajena(db: Session, cuenta_admin_id: UUID) -> list[dict]:
    """Stock de solo lectura de OTRA cuenta admin, para decidir que pedir por
    transferencia interadmin. No expone costos/precios: solo cantidades."""
    rows = (
        db.query(Stock, Producto, Almacen, Sucursal, Categoria)
        .join(Producto, Producto.id == Stock.producto_id)
        .join(Almacen, Almacen.id == Stock.almacen_id)
        .join(Sucursal, Sucursal.id == Almacen.sucursal_id)
        .outerjoin(Categoria, Categoria.id == Producto.categoria_id)
        .filter(Almacen.cuenta_admin_id == cuenta_admin_id)
        .filter(Almacen.esta_activo == True)
        .filter(Producto.esta_activo == True)
        .filter(Stock.cantidad > 0)
        .all()
    )
    resultado = []
    for stock, producto, almacen, sucursal, categoria in rows:
        reservado = stock_reservado(db, producto.id, almacen.id)
        fisico = Decimal(str(stock.cantidad or 0))
        resultado.append({
            "producto_id": str(producto.id),
            "producto_nombre": producto.nombre,
            "producto_codigo": producto.codigo,
            "categoria_nombre": categoria.nombre if categoria else None,
            "unidad": producto.unidad,
            "almacen_id": str(almacen.id),
            "almacen_nombre": almacen.nombre,
            "sucursal_nombre": sucursal.nombre,
            "stock_fisico": float(fisico),
            "reservado": float(reservado),
            "disponible": float(fisico - reservado),
        })
    return resultado
