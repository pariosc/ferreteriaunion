from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, or_, text
from sqlalchemy.orm import Session

from app.modules.inventory import models


BARCODE_MAX_LENGTH = 50


def normalize_barcode(value: str | None) -> str | None:
    """Normaliza el identificador leído sin alterar mayúsculas ni ceros iniciales."""
    if value is None:
        return None
    normalized = str(value).strip()
    if not normalized:
        return None
    if len(normalized) > BARCODE_MAX_LENGTH:
        raise HTTPException(
            status_code=422,
            detail=f"El código no puede superar {BARCODE_MAX_LENGTH} caracteres",
        )
    if any(ord(char) < 32 for char in normalized):
        raise HTTPException(status_code=422, detail="El código contiene caracteres de control no permitidos")
    return normalized


def lock_barcode(db: Session, cuenta_admin_id: UUID, barcode: str | None) -> None:
    """Serializa asignaciones del mismo código dentro de una cuenta PostgreSQL."""
    if not barcode:
        return
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
        {"key": f"barcode:{cuenta_admin_id}:{barcode}"},
    )


def assert_barcode_available(
    db: Session,
    cuenta_admin_id: UUID,
    barcode: str | None,
    *,
    producto_id: UUID | None = None,
    presentacion_id: UUID | None = None,
    target: str = "product",
) -> str | None:
    """Evita que un código apunte a dos productos distintos en la misma cuenta.

    Se permite que el producto y su propia presentación base compartan código.
    """
    normalized = normalize_barcode(barcode)
    if not normalized:
        return None

    lock_barcode(db, cuenta_admin_id, normalized)

    product_query = db.query(models.Producto.id).filter(
        models.Producto.cuenta_admin_id == cuenta_admin_id,
        or_(
            func.btrim(models.Producto.codigo_barras) == normalized,
            func.lower(func.btrim(models.Producto.codigo)) == normalized.casefold(),
        ),
    )
    if producto_id:
        product_query = product_query.filter(models.Producto.id != producto_id)
    conflicting_product = product_query.first()
    if conflicting_product:
        raise HTTPException(status_code=409, detail="El código ya pertenece a otro producto o coincide con su SKU")

    presentation_query = db.query(models.ProductoPresentacion.producto_id).filter(
        models.ProductoPresentacion.cuenta_admin_id == cuenta_admin_id,
        models.ProductoPresentacion.esta_activo == True,
        func.btrim(models.ProductoPresentacion.codigo_barras) == normalized,
    )
    if presentacion_id:
        presentation_query = presentation_query.filter(models.ProductoPresentacion.id != presentacion_id)
    if target == "product" and producto_id:
        presentation_query = presentation_query.filter(models.ProductoPresentacion.producto_id != producto_id)
    if presentation_query.first():
        raise HTTPException(status_code=409, detail="El código ya pertenece a la presentación de otro producto")

    return normalized


def find_product_ids_by_code(db: Session, cuenta_admin_id: UUID, raw_code: str) -> set[UUID]:
    """Devuelve los productos que coinciden exactamente con barras o SKU."""
    code = normalize_barcode(raw_code)
    if not code:
        return set()

    product_ids = {
        row[0]
        for row in db.query(models.Producto.id).filter(
            models.Producto.cuenta_admin_id == cuenta_admin_id,
            or_(
                func.btrim(models.Producto.codigo_barras) == code,
                func.lower(func.btrim(models.Producto.codigo)) == code.casefold(),
            ),
        ).all()
    }
    product_ids.update(
        row[0]
        for row in db.query(models.ProductoPresentacion.producto_id).filter(
            models.ProductoPresentacion.cuenta_admin_id == cuenta_admin_id,
            models.ProductoPresentacion.esta_activo == True,
            func.btrim(models.ProductoPresentacion.codigo_barras) == code,
        ).all()
    )
    return product_ids
