from sqlalchemy.orm import Session
from sqlalchemy import text
from uuid import UUID, uuid4
from datetime import datetime
from decimal import Decimal
from fastapi import HTTPException

from app.modules.sales import models, schemas
from app.modules.inventory.models import Almacen, Stock, MovimientoStock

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

def get_sesion_caja_abierta(db: Session, sucursal_id: UUID) -> models.SesionCaja | None:
    return db.query(models.SesionCaja).filter(
        models.SesionCaja.sucursal_id == sucursal_id,
        models.SesionCaja.estado == "abierta"
    ).first()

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
    db_sesion.cierre_en = datetime.utcnow()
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

def crear_venta(db: Session, venta: schemas.VentaCreate, usuario_id: UUID) -> models.Venta:
    """Crea una venta con protección contra race conditions en stock y link a caja activa."""

    # Buscar sesión de caja abierta para la sucursal
    sesion = db.query(models.SesionCaja).filter(
        models.SesionCaja.sucursal_id == venta.sucursal_id,
        models.SesionCaja.estado == "abierta"
    ).first()

    if not sesion:
        raise HTTPException(
            status_code=400,
            detail="No se puede procesar la venta: Debe abrir la caja (iniciar turno) antes de realizar transacciones."
        )

    # Derivar almacen_id: usar el de la venta si viene, sino buscar el de la sucursal
    almacen_id = venta.almacen_id
    if not almacen_id:
        # Buscar un almacén activo vinculado a la sucursal de la sesión
        almacen = db.query(Almacen).filter(
            Almacen.sucursal_id == sesion.sucursal_id,
            Almacen.esta_activo == True
        ).first()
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

    db.execute(text("CREATE SEQUENCE IF NOT EXISTS venta_numero_seq START 1"))
    db.execute(text("SELECT setval('venta_numero_seq', GREATEST(COALESCE((SELECT MAX(numero_nota) FROM ventas), 0) + 1, 1), false)"))
    result = db.execute(text("SELECT nextval('venta_numero_seq')"))
    numero = result.scalar()

    db_venta = models.Venta(
        numero_nota=numero,
        usuario_id=usuario_id,
        sucursal_id=venta.sucursal_id,
        almacen_id=almacen_id,
        cliente_id=venta.cliente_id,
        sesion_caja_id=sesion.id,
        total=venta.total,
        descuento=venta.descuento or Decimal("0"),
        descuento_tipo=venta.descuento_tipo or "bs",
        metodo_pago=venta.metodo_pago
    )
    db.add(db_venta)
    db.flush()

    for detalle in venta.detalles:
        # Obtener producto para verificar si controla stock
        producto = db.query(models.Producto).filter(models.Producto.id == detalle.producto_id).first()

        stock_antes = Decimal("0")
        stock_despues = Decimal("0")

        # Solo validar y descontar stock si el producto tiene controlar_stock=True
        if producto and producto.controlar_stock:
            stock = db.query(Stock).filter(
                Stock.producto_id == detalle.producto_id,
                Stock.almacen_id == almacen_id
            ).with_for_update().first()

            if not stock or stock.cantidad < detalle.cantidad:
                db.rollback()
                raise HTTPException(
                    status_code=400,
                    detail=f"Stock insuficiente para producto {detalle.producto_id}"
                )

            stock_antes = Decimal(str(float(stock.cantidad)))
            stock.cantidad = Decimal(str(float(stock.cantidad) - float(detalle.cantidad)))
            stock_despues = Decimal(str(float(stock.cantidad)))

        db_detalle = models.DetalleVenta(
            venta_id=db_venta.id,
            producto_id=detalle.producto_id,
            cantidad=detalle.cantidad,
            costo_unitario=detalle.costo_unitario or (producto.precio_compra if producto else Decimal("0")),
            precio_unitario=detalle.precio_unitario,
            subtotal=detalle.subtotal
        )
        db.add(db_detalle)

        # Registrar movimiento de salida en el inventario
        movimiento = MovimientoStock(
            id=uuid4(),
            operacion_id=db_venta.id,
            tipo="salida",
            ref_id=db_venta.id,
            producto_id=detalle.producto_id,
            almacen_id=almacen_id,
            cantidad=detalle.cantidad,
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
