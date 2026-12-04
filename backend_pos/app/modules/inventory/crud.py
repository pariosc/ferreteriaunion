from sqlalchemy.orm import Session
from fastapi import HTTPException
from uuid import UUID

from app.modules.inventory import models, schemas

def get_sucursal(db: Session, sucursal_id: UUID) -> models.Sucursal | None:
    return db.query(models.Sucursal).filter(models.Sucursal.id == sucursal_id).first()

def get_sucursales(db: Session) -> list[models.Sucursal]:
    return db.query(models.Sucursal).all()

def crear_sucursal(db: Session, sucursal: schemas.SucursalCreate) -> models.Sucursal:
    db_sucursal = models.Sucursal(**sucursal.model_dump())
    db.add(db_sucursal)
    db.commit()
    db.refresh(db_sucursal)
    return db_sucursal

def actualizar_sucursal(db: Session, sucursal_id: UUID, sucursal: schemas.SucursalCreate) -> models.Sucursal | None:
    db_sucursal = get_sucursal(db, sucursal_id)
    if not db_sucursal:
        return None
    for key, value in sucursal.model_dump().items():
        setattr(db_sucursal, key, value)
    db.commit()
    db.refresh(db_sucursal)
    return db_sucursal

def eliminar_sucursal(db: Session, sucursal_id: UUID) -> bool:
    db_sucursal = get_sucursal(db, sucursal_id)
    if not db_sucursal:
        return False
    db.delete(db_sucursal)
    db.commit()
    return True

def get_almacen(db: Session, almacen_id: UUID) -> models.Almacen | None:
    return db.query(models.Almacen).filter(models.Almacen.id == almacen_id).first()

def get_almacenes(db: Session) -> list[models.Almacen]:
    return db.query(models.Almacen).all()

def get_almacenes_by_sucursal(db: Session, sucursal_id: UUID) -> list[models.Almacen]:
    return db.query(models.Almacen).filter(models.Almacen.sucursal_id == sucursal_id).all()

def crear_almacen(db: Session, almacen: schemas.AlmacenCreate) -> models.Almacen:
    db_almacen = models.Almacen(**almacen.model_dump())
    db.add(db_almacen)
    db.commit()
    db.refresh(db_almacen)
    return db_almacen

def get_categoria(db: Session, categoria_id: UUID) -> models.Categoria | None:
    return db.query(models.Categoria).filter(models.Categoria.id == categoria_id).first()

def get_categorias(db: Session) -> list[models.Categoria]:
    return db.query(models.Categoria).all()

def crear_categoria(db: Session, categoria: schemas.CategoriaCreate) -> models.Categoria:
    db_categoria = models.Categoria(**categoria.model_dump())
    db.add(db_categoria)
    db.commit()
    db.refresh(db_categoria)
    return db_categoria

def get_proveedor(db: Session, proveedor_id: UUID) -> models.Proveedor | None:
    return db.query(models.Proveedor).filter(models.Proveedor.id == proveedor_id).first()

def get_proveedores(db: Session) -> list[models.Proveedor]:
    return db.query(models.Proveedor).all()

def crear_proveedor(db: Session, proveedor: schemas.ProveedorCreate) -> models.Proveedor:
    db_proveedor = models.Proveedor(**proveedor.model_dump())
    db.add(db_proveedor)
    db.commit()
    db.refresh(db_proveedor)
    return db_proveedor

def get_producto(db: Session, producto_id: UUID) -> models.Producto | None:
    return db.query(models.Producto).filter(models.Producto.id == producto_id).first()

def get_producto_by_codigo(db: Session, codigo: str) -> models.Producto | None:
    return db.query(models.Producto).filter(models.Producto.codigo == codigo).first()

def get_productos(db: Session, skip: int = 0, limit: int = 100, activos_only: bool = True) -> list[models.Producto]:
    query = db.query(models.Producto)
    if activos_only:
        query = query.filter(models.Producto.esta_activo == True)
    return query.offset(skip).limit(limit).all()

def crear_producto(db: Session, producto: schemas.ProductoCreate) -> models.Producto:
    from app.modules.catalog.models import CatalogoProducto

    data = producto.model_dump()
    data.pop("componentes_venta", None)
    data.pop("proveedores", None)
    db_producto = models.Producto(**data)
    db.add(db_producto)
    db.flush()
    if not db_producto.catalogo_producto_id:
        catalogo = CatalogoProducto(
            nombre=db_producto.nombre,
            marca=(db_producto.marca or "").strip() or None,
            codigo_barras_global=(db_producto.codigo_barras or "").strip() or None,
            imagen_url=(db_producto.imagen_url or "").strip() or None,
            estado="pendiente",
            creado_por_cuenta_id=db_producto.cuenta_admin_id,
            esta_activo=True,
        )
        db.add(catalogo)
        db.flush()
        db_producto.catalogo_producto_id = catalogo.id
    db.commit()
    db.refresh(db_producto)
    return db_producto

def actualizar_producto(db: Session, producto_id: UUID, producto: schemas.ProductoUpdate) -> models.Producto | None:
    db_producto = get_producto(db, producto_id)
    if not db_producto:
        return None
    data = producto.model_dump(exclude_unset=True)
    data.pop("componentes_venta", None)
    data.pop("proveedores", None)
    for key, value in data.items():
        setattr(db_producto, key, value)
    db.commit()
    db.refresh(db_producto)
    return db_producto

def eliminar_producto(db: Session, producto_id: UUID) -> bool:
    db_producto = get_producto(db, producto_id)
    if not db_producto:
        return False
    db_producto.esta_activo = False
    db.commit()
    return True

def get_stock(db: Session, stock_id: UUID) -> models.Stock | None:
    return db.query(models.Stock).filter(models.Stock.id == stock_id).first()

def get_stocks(db: Session, almacen_id: UUID = None) -> list[models.Stock]:
    query = db.query(models.Stock)
    if almacen_id:
        query = query.filter(models.Stock.almacen_id == almacen_id)
    return query.all()

def get_stock_by_producto_almacen(db: Session, producto_id: UUID, almacen_id: UUID) -> models.Stock | None:
    return db.query(models.Stock).filter(
        models.Stock.producto_id == producto_id,
        models.Stock.almacen_id == almacen_id
    ).first()

def crear_actualizar_stock(db: Session, stock: schemas.StockBase) -> models.Stock:
    existente = get_stock_by_producto_almacen(db, stock.producto_id, stock.almacen_id)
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

def ajustar_stock(db: Session, producto_id: UUID, almacen_id: UUID, cantidad: float) -> models.Stock | None:
    stock = get_stock_by_producto_almacen(db, producto_id, almacen_id)
    if stock:
        stock.cantidad += cantidad
        db.commit()
        db.refresh(stock)
        return stock
    return None

def eliminar_almacen(db: Session, almacen_id: UUID) -> bool:
    db_almacen = get_almacen(db, almacen_id)
    if not db_almacen:
        return False
    db.delete(db_almacen)
    db.commit()
    return True

def eliminar_proveedor(db: Session, proveedor_id: UUID) -> bool:
    db_proveedor = get_proveedor(db, proveedor_id)
    if not db_proveedor:
        return False
    db_proveedor.esta_activo = False
    db.commit()
    return True

def get_movimiento_stock(db: Session, movimiento_id: UUID):
    return db.query(models.MovimientoStock).filter(models.MovimientoStock.id == movimiento_id).first()

from decimal import Decimal
from app.core.timezone import utc_now

def anular_movimiento(db: Session, movimiento_id: UUID, usuario_id: UUID, motivo: str, *, commit: bool = True):
    mov = db.query(models.MovimientoStock).filter(
        models.MovimientoStock.id == movimiento_id
    ).with_for_update().first()
    if not mov:
        return None
    if mov.anulado:
        return None

    lot_items = []
    if mov.tipo == "entrada":
        if mov.lote_item_id:
            item = db.query(models.LoteItem).filter(
                models.LoteItem.id == mov.lote_item_id
            ).with_for_update().first()
            if item:
                lot_items = [item]
        if not lot_items:
            lot_items = db.query(models.LoteItem).join(models.Lote).filter(
                models.Lote.movimiento_id == mov.id,
                models.LoteItem.producto_id == mov.producto_id,
            ).with_for_update().all()
        for item in lot_items:
            if Decimal(str(item.cantidad_restante or 0)) != Decimal(str(item.cantidad_original or 0)):
                raise HTTPException(
                    status_code=409,
                    detail="No se puede anular esta entrada: el lote ya tuvo consumos o transferencias. Corrija primero esos movimientos.",
                )
    
    stock = db.query(models.Stock).filter(
        models.Stock.producto_id == mov.producto_id,
        models.Stock.almacen_id == mov.almacen_id
    ).with_for_update().first()
    
    if mov.tipo == 'entrada':
        diff = Decimal(str(-float(mov.cantidad)))
    elif mov.tipo == 'salida':
        diff = Decimal(str(float(mov.cantidad)))
    elif mov.tipo in ('transferencia_out', 'transferencia_in'):
        if mov.tipo == 'transferencia_out':
            diff = Decimal(str(-float(mov.cantidad)))
        else:
            diff = Decimal(str(-float(mov.cantidad)))
    elif mov.tipo == 'ajuste':
        diff = Decimal(str(-float(mov.cantidad)))
    else:
        return None
    
    if stock:
        nuevo_stock = Decimal(str(stock.cantidad or 0)) + diff
        if nuevo_stock < 0:
            raise HTTPException(status_code=409, detail="No se puede anular el movimiento porque el stock ya fue consumido")
        stock.cantidad = nuevo_stock
    else:
        if diff < 0:
            raise HTTPException(status_code=409, detail="No se puede anular el movimiento porque no existe stock disponible")
        stock = models.Stock(
            producto_id=mov.producto_id,
            almacen_id=mov.almacen_id,
            cantidad=diff
        )
        db.add(stock)
    
    mov.anulado = True
    mov.anulado_en = utc_now()
    mov.anulado_por = usuario_id
    mov.anulado_motivo = motivo

    for item in lot_items:
        item.cantidad_restante = Decimal("0")
        lote = db.query(models.Lote).filter(models.Lote.id == item.lote_id).with_for_update().first()
        if lote:
            otros_vigentes = db.query(models.LoteItem.id).filter(
                models.LoteItem.lote_id == lote.id,
                models.LoteItem.id != item.id,
                models.LoteItem.cantidad_restante > 0,
            ).all()
            if not otros_vigentes:
                lote.esta_activo = False
            else:
                movimiento_vigente = db.query(models.MovimientoStock.id).filter(
                    models.MovimientoStock.lote_item_id.in_([row[0] for row in otros_vigentes]),
                    models.MovimientoStock.anulado == False,
                ).order_by(models.MovimientoStock.creado_en.asc(), models.MovimientoStock.id.asc()).first()
                if movimiento_vigente:
                    lote.movimiento_id = movimiento_vigente[0]

    if mov.tipo == "entrada":
        # El desglose por ubicación acompaña el stock agregado y no debe quedar
        # positivo cuando la entrada se anula.
        from app.modules.inventory import crud as inventory_crud
        inventory_crud.sincronizar_stock_ubicacion(db, mov.producto_id, mov.almacen_id, diff)

    if commit:
        db.commit()
        db.refresh(mov)
    else:
        db.flush()
    return mov

def get_compra(db: Session, compra_id: UUID) -> models.Compra | None:
    return db.query(models.Compra).filter(models.Compra.id == compra_id).first()

def get_compras(db: Session, skip: int = 0, limit: int = 100) -> list[models.Compra]:
    return db.query(models.Compra).offset(skip).limit(limit).all()

def crear_compra_con_stock(db: Session, compra: schemas.CompraCreate, usuario_id: UUID) -> models.Compra:
    db_compra = models.Compra(
        usuario_id=usuario_id,
        proveedor_id=compra.proveedor_id,
        almacen_id=compra.almacen_id,
        numero_factura=compra.numero_factura,
        total=compra.total
    )
    db.add(db_compra)
    db.flush()
    
    for detalle in compra.detalles:
        stock = db.query(models.Stock).filter(
            models.Stock.producto_id == detalle.producto_id,
            models.Stock.almacen_id == compra.almacen_id
        ).with_for_update().first()
        
        if stock:
            stock.cantidad += detalle.cantidad
        else:
            nuevo_stock = models.Stock(
                producto_id=detalle.producto_id,
                almacen_id=compra.almacen_id,
                cantidad=detalle.cantidad
            )
            db.add(nuevo_stock)

    db.commit()
    db.refresh(db_compra)
    return db_compra


def get_ubicaciones(db: Session, almacen_id: UUID, incluir_inactivas: bool = False) -> list[models.Ubicacion]:
    query = db.query(models.Ubicacion).filter(models.Ubicacion.almacen_id == almacen_id)
    if not incluir_inactivas:
        query = query.filter(models.Ubicacion.esta_activo == True)
    return query.order_by(models.Ubicacion.prioridad.asc(), models.Ubicacion.nombre.asc()).all()


def get_stock_ubicaciones_producto(db: Session, producto_id: UUID, almacen_id: UUID) -> list[schemas.StockUbicacionOut]:
    filas = (
        db.query(models.StockUbicacion, models.Ubicacion)
        .join(models.Ubicacion, models.StockUbicacion.ubicacion_id == models.Ubicacion.id)
        .filter(
            models.StockUbicacion.producto_id == producto_id,
            models.Ubicacion.almacen_id == almacen_id,
            models.Ubicacion.esta_activo == True,
        )
        .order_by(models.Ubicacion.prioridad.asc(), models.Ubicacion.nombre.asc())
        .all()
    )
    return [
        schemas.StockUbicacionOut(
            ubicacion_id=su.ubicacion_id,
            nombre=ub.nombre,
            prioridad=ub.prioridad,
            cantidad=su.cantidad,
        )
        for su, ub in filas
    ]


def sincronizar_stock_ubicacion(db: Session, producto_id: UUID, almacen_id: UUID, delta: Decimal, ubicacion_id: UUID | None = None) -> None:
    """Mantiene el desglose fisico stock_ubicacion en sincronia con un cambio de stock.cantidad ya aplicado.

    Es una capa de apoyo "best-effort": si el almacen no tiene ubicaciones definidas, no hace nada
    (comportamiento identico al actual). Nunca debe fallar ni bloquear la mutacion real de stock.cantidad,
    que ya ocurrio antes de llamar a esta funcion.
    """
    if not delta:
        return
    ubicaciones = get_ubicaciones(db, almacen_id)
    if not ubicaciones:
        return

    def _fila(ubicacion_id_: UUID) -> models.StockUbicacion:
        fila = (
            db.query(models.StockUbicacion)
            .filter(
                models.StockUbicacion.producto_id == producto_id,
                models.StockUbicacion.ubicacion_id == ubicacion_id_,
            )
            .with_for_update()
            .first()
        )
        if not fila:
            fila = models.StockUbicacion(producto_id=producto_id, ubicacion_id=ubicacion_id_, cantidad=Decimal("0"))
            db.add(fila)
            db.flush()
        return fila

    if ubicacion_id is not None:
        if not any(u.id == ubicacion_id for u in ubicaciones):
            return
        fila = _fila(ubicacion_id)
        fila.cantidad = max(Decimal("0"), fila.cantidad + delta)
        return

    if delta > 0:
        fila = _fila(ubicaciones[0].id)
        fila.cantidad = fila.cantidad + delta
        return

    restante = -delta
    for ub in ubicaciones:
        if restante <= 0:
            break
        fila = _fila(ub.id)
        tomar = min(fila.cantidad, restante)
        fila.cantidad = fila.cantidad - tomar
        restante -= tomar


def aplicar_desglose_ubicaciones_conteo(db: Session, producto_id: UUID, almacen_id: UUID, desglose: dict) -> None:
    """SET autoritativo del desglose por ubicacion, usado por Conteo Fisico para corregir
    cualquier desvio acumulado por la aproximacion de prioridad de sincronizar_stock_ubicacion."""
    if not desglose:
        return
    ids_validos = {u.id for u in get_ubicaciones(db, almacen_id, incluir_inactivas=True)}
    for ubicacion_id, cantidad in desglose.items():
        if ubicacion_id not in ids_validos:
            continue
        fila = (
            db.query(models.StockUbicacion)
            .filter(
                models.StockUbicacion.producto_id == producto_id,
                models.StockUbicacion.ubicacion_id == ubicacion_id,
            )
            .with_for_update()
            .first()
        )
        cantidad = max(Decimal("0"), Decimal(str(cantidad)))
        if fila:
            fila.cantidad = cantidad
        else:
            db.add(models.StockUbicacion(producto_id=producto_id, ubicacion_id=ubicacion_id, cantidad=cantidad))
