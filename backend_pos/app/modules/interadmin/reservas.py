from uuid import UUID
from decimal import Decimal
from sqlalchemy.orm import Session
from sqlalchemy import func
from app.modules.inventory.models import LoteItem, Lote
from app.modules.interadmin.models import TransferenciaInteradminLoteOrigen
from app.core.timezone import utc_now


def _sumar_mapas(destino: dict, filas) -> dict:
    for clave, cantidad in filas:
        key = str(clave)
        destino[key] = destino.get(key, Decimal("0")) + Decimal(str(cantidad or 0))
    return destino


def reservas_activas_por_lote_item(db: Session, lote_item_ids: list) -> dict:
    """Returns {lote_item_id: Decimal(reservado)} for active reservations."""
    if not lote_item_ids:
        return {}
    ids_str = [str(i) for i in lote_item_ids]
    rows = db.query(
        TransferenciaInteradminLoteOrigen.lote_item_origen_id,
        func.sum(TransferenciaInteradminLoteOrigen.cantidad_reservada)
    ).filter(
        TransferenciaInteradminLoteOrigen.estado == "reservada",
        TransferenciaInteradminLoteOrigen.lote_item_origen_id.in_(ids_str)
    ).group_by(TransferenciaInteradminLoteOrigen.lote_item_origen_id).all()
    resultado = {str(r[0]): Decimal(str(r[1])) for r in rows}

    # Import local para evitar un ciclo durante el registro de modelos SQLAlchemy.
    from app.modules.sales.models import PosSessionReserva
    pos_rows = db.query(
        PosSessionReserva.lote_item_id,
        func.sum(PosSessionReserva.cantidad_reservada - PosSessionReserva.cantidad_consumida),
    ).filter(
        PosSessionReserva.estado == "reservada",
        PosSessionReserva.expira_en > utc_now(),
        PosSessionReserva.lote_item_id.in_(ids_str),
    ).group_by(PosSessionReserva.lote_item_id).all()
    return _sumar_mapas(resultado, pos_rows)


def stock_reservado(db: Session, producto_id: UUID, almacen_id: UUID) -> Decimal:
    """Total quantity reserved for a product+warehouse via active interadmin transfers."""
    row = db.query(
        func.coalesce(
            func.sum(TransferenciaInteradminLoteOrigen.cantidad_reservada),
            Decimal("0")
        )
    ).join(
        LoteItem, LoteItem.id == TransferenciaInteradminLoteOrigen.lote_item_origen_id
    ).join(
        Lote, Lote.id == LoteItem.lote_id
    ).filter(
        TransferenciaInteradminLoteOrigen.estado == "reservada",
        LoteItem.producto_id == producto_id,
        Lote.almacen_id == almacen_id
    ).first()
    total = Decimal(str(row[0])) if row else Decimal("0")

    from app.modules.sales.models import PosSessionReserva
    pos_row = db.query(
        func.coalesce(
            func.sum(PosSessionReserva.cantidad_reservada - PosSessionReserva.cantidad_consumida),
            Decimal("0"),
        )
    ).join(
        LoteItem, LoteItem.id == PosSessionReserva.lote_item_id
    ).join(
        Lote, Lote.id == LoteItem.lote_id
    ).filter(
        PosSessionReserva.estado == "reservada",
        PosSessionReserva.expira_en > utc_now(),
        LoteItem.producto_id == producto_id,
        Lote.almacen_id == almacen_id,
    ).first()
    return total + (Decimal(str(pos_row[0])) if pos_row else Decimal("0"))


def stock_reservado_pos_session_producto(
    db: Session,
    session_id: UUID,
    producto_id: UUID,
    almacen_id: UUID,
) -> Decimal:
    """Reserva activa propia de una orden; se excluye al consumirla en caja."""
    from app.modules.sales.models import PosSessionReserva
    row = db.query(
        func.coalesce(
            func.sum(PosSessionReserva.cantidad_reservada - PosSessionReserva.cantidad_consumida),
            Decimal("0"),
        )
    ).join(
        LoteItem, LoteItem.id == PosSessionReserva.lote_item_id
    ).join(
        Lote, Lote.id == LoteItem.lote_id
    ).filter(
        PosSessionReserva.session_id == session_id,
        PosSessionReserva.estado == "reservada",
        PosSessionReserva.expira_en > utc_now(),
        LoteItem.producto_id == producto_id,
        Lote.almacen_id == almacen_id,
    ).first()
    return Decimal(str(row[0])) if row else Decimal("0")


def stock_reservado_por_producto_almacen(
    db: Session,
    almacen_ids: list[UUID] | None = None,
    producto_ids: list[UUID] | None = None,
) -> dict[tuple[UUID, UUID], Decimal]:
    """Devuelve las reservas activas agrupadas en una sola consulta."""
    query = db.query(
        LoteItem.producto_id,
        Lote.almacen_id,
        func.sum(TransferenciaInteradminLoteOrigen.cantidad_reservada),
    ).join(
        LoteItem, LoteItem.id == TransferenciaInteradminLoteOrigen.lote_item_origen_id
    ).join(
        Lote, Lote.id == LoteItem.lote_id
    ).filter(
        TransferenciaInteradminLoteOrigen.estado == "reservada",
    )
    if almacen_ids is not None:
        if not almacen_ids:
            return {}
        query = query.filter(Lote.almacen_id.in_(almacen_ids))
    if producto_ids is not None:
        if not producto_ids:
            return {}
        query = query.filter(LoteItem.producto_id.in_(producto_ids))
    rows = query.group_by(LoteItem.producto_id, Lote.almacen_id).all()
    resultado = {(producto_id, almacen_id): Decimal(str(cantidad or 0)) for producto_id, almacen_id, cantidad in rows}

    from app.modules.sales.models import PosSessionReserva
    pos_query = db.query(
        LoteItem.producto_id,
        Lote.almacen_id,
        func.sum(PosSessionReserva.cantidad_reservada - PosSessionReserva.cantidad_consumida),
    ).join(
        PosSessionReserva, PosSessionReserva.lote_item_id == LoteItem.id
    ).join(
        Lote, Lote.id == LoteItem.lote_id
    ).filter(
        PosSessionReserva.estado == "reservada",
        PosSessionReserva.expira_en > utc_now(),
    )
    if almacen_ids is not None:
        pos_query = pos_query.filter(Lote.almacen_id.in_(almacen_ids))
    if producto_ids is not None:
        pos_query = pos_query.filter(LoteItem.producto_id.in_(producto_ids))
    for producto_id, almacen_id, cantidad in pos_query.group_by(LoteItem.producto_id, Lote.almacen_id).all():
        clave = (producto_id, almacen_id)
        resultado[clave] = resultado.get(clave, Decimal("0")) + Decimal(str(cantidad or 0))
    return resultado


def capas_fifo_con_disponible(db: Session, producto_id: UUID, almacen_id: UUID):
    """Returns [(LoteItem, disponible Decimal)] for a product+warehouse, ordered FIFO.
    Each LoteItem is locked with FOR UPDATE.
    Only layers with disponible > 0 are returned.
    """
    items = db.query(LoteItem).join(Lote).filter(
        LoteItem.producto_id == producto_id,
        Lote.almacen_id == almacen_id,
        Lote.esta_activo == True,
        LoteItem.cantidad_restante > 0,
    ).order_by(Lote.creado_en.asc(), LoteItem.id.asc()).with_for_update().all()
    if not items:
        return []
    ids = [i.id for i in items]
    reservados = reservas_activas_por_lote_item(db, ids)
    resultado = []
    for item in items:
        disp = Decimal(str(item.cantidad_restante)) - reservados.get(str(item.id), Decimal("0"))
        if disp > 0:
            resultado.append((item, disp))
    return resultado
