from sqlalchemy.orm import Session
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
    db_producto = models.Producto(**producto.model_dump())
    db.add(db_producto)
    db.commit()
    db.refresh(db_producto)
    return db_producto

def actualizar_producto(db: Session, producto_id: UUID, producto: schemas.ProductoUpdate) -> models.Producto | None:
    db_producto = get_producto(db, producto_id)
    if not db_producto:
        return None
    for key, value in producto.model_dump(exclude_unset=True).items():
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

def anular_movimiento(db: Session, movimiento_id: UUID, usuario_id: UUID, motivo: str):
    mov = get_movimiento_stock(db, movimiento_id)
    if not mov:
        return None
    if mov.anulado:
        return None
    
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
            diff = Decimal(str(float(mov.cantidad)))
        else:
            diff = Decimal(str(-float(mov.cantidad)))
    elif mov.tipo == 'ajuste':
        diff = Decimal(str(-float(mov.cantidad)))
    else:
        return None
    
    if stock:
        stock.cantidad += diff
    else:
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
    
    db.commit()
    db.refresh(mov)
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
