from uuid import UUID
from decimal import Decimal
from sqlalchemy.orm import Session
from sqlalchemy import func
from app.modules.inventory.models import LoteItem, Lote
from app.modules.interadmin.models import TransferenciaInteradminLoteOrigen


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
    return {str(r[0]): Decimal(str(r[1])) for r in rows}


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
    return Decimal(str(row[0])) if row else Decimal("0")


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

