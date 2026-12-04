from fastapi import APIRouter, Depends, HTTPException, status, UploadFile, File, BackgroundTasks, Query
from fastapi.responses import StreamingResponse
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, Alignment, PatternFill
from openpyxl.comments import Comment
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from sqlalchemy.orm import Session, joinedload, object_session, selectinload
from sqlalchemy import text, func, or_, and_
from typing import List, Optional
from uuid import UUID, uuid4
from decimal import Decimal, InvalidOperation, ROUND_CEILING
from datetime import datetime, time as dt_time, timedelta

from app.core.timezone import local_day_to_utc_range as local_to_utc_range, utc_now, utc_to_local_iso as to_local_iso

import io
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.scope import assert_admin, assert_almacen_access, assert_catalog_entity_access, assert_cuenta_admin_access, assert_sucursal_access, assert_sucursal_record_access, assert_transferencia_origin_access, filter_query_by_cuenta, get_allowed_almacen_ids, get_target_cuenta_admin_id, is_admin, is_superadmin, require_user_cuenta_admin, require_user_sucursal
from app.core.websocket_manager import manager
from app.core.search import contains_text_without_accents, search_relevance, search_terms
from app.modules.inventory import models, schemas, crud
from app.modules.inventory.barcodes import assert_barcode_available
from app.modules.inventory.image_storage import (
    ALLOWED_IMAGE_TYPES,
    IMAGE_MAX_BYTES,
    cleanup_unreferenced_images,
    content_addressed_image_url,
    detect_image_extension,
    lock_image_urls,
    is_reusable_product_image_url,
    normalize_product_image,
    store_product_image,
)
from app.modules.inventory.product_state import programar_eventos_estado_producto, set_producto_activo
from app.modules.inventory.schemas import StockConProducto
from app.modules.interadmin.reservas import reservas_activas_por_lote_item, stock_reservado, stock_reservado_por_producto_almacen, capas_fifo_con_disponible
from app.modules.auth.models import Usuario
from app.modules.catalog.models import CatalogoProducto
from app.modules.config.models import ConfiguracionSistema
from app.modules.notifications.helpers import notificar_admins, enviar_notificacion_ws

router = APIRouter(prefix="/inventory", tags=["Inventory"])

EXCEL_MAX_BYTES = 10 * 1024 * 1024


def _has_any_perm(user: Usuario, required: list[str]) -> bool:
    if user.rol and (user.rol.nombre or '').lower() in {'admin', 'superadmin'}:
        return True
    perms = getattr(getattr(user, 'rol', None), 'permisos', None)
    if not perms:
        return False
    codes = {p.codigo for p in perms}
    return any(c in codes for c in required)


def _has_perm(user: Usuario, required: str) -> bool:
    return _has_any_perm(user, [required])


def _require_any_perm(user: Usuario, required: list[str], detail: str):
    if not _has_any_perm(user, required):
        raise HTTPException(status_code=403, detail=detail)


def _require_perm(user: Usuario, required: str, detail: str):
    if not _has_perm(user, required):
        raise HTTPException(status_code=403, detail=detail)


def _require_module_action(user: Usuario, modules: list[str], action: str, detail: str):
    if not _has_any_perm(user, modules) or not _has_perm(user, action):
        raise HTTPException(status_code=403, detail=detail)


def _validate_equivalencia_litros(value):
    if value is None:
        return None
    try:
        equivalencia = Decimal(str(value))
    except Exception:
        raise HTTPException(status_code=400, detail="Litros por unidad/envase debe ser un número válido")
    if equivalencia <= 0:
        raise HTTPException(status_code=400, detail="Litros por unidad/envase debe ser mayor a 0")
    return equivalencia


def _apply_categoria_stock_default(db: Session, data: dict):
    categoria_id = data.get('categoria_id')
    if categoria_id:
        categoria = db.query(models.Categoria).filter(models.Categoria.id == categoria_id).first()
        if categoria:
            data['controlar_stock'] = categoria.controlar_stock_default
            return
    data['controlar_stock'] = True


def _apply_categoria_producto_rules(db: Session, data: dict, producto_actual: models.Producto | None = None):
    categoria_id = data.get('categoria_id') if 'categoria_id' in data else (producto_actual.categoria_id if producto_actual else None)
    categoria = None
    if categoria_id:
        categoria = db.query(models.Categoria).filter(models.Categoria.id == categoria_id).first()
        cuenta_admin_id = data.get('cuenta_admin_id') or (producto_actual.cuenta_admin_id if producto_actual else None)
        if categoria and cuenta_admin_id and categoria.cuenta_admin_id != cuenta_admin_id:
            raise HTTPException(status_code=400, detail="La categoría no pertenece a la cuenta administradora del producto")

    tipo_uso = categoria.tipo_uso if categoria else None
    if tipo_uso == 'catalizador':
        data['controlar_stock'] = True
        return

    if categoria and 'categoria_id' in data:
        data['controlar_stock'] = categoria.controlar_stock_default
    elif not producto_actual:
        data['controlar_stock'] = True


def _validate_factor_conversion(value):
    try:
        factor = Decimal(str(value if value is not None else 1))
    except Exception:
        raise HTTPException(status_code=400, detail="Factor de conversión debe ser un número válido")
    if factor <= 0:
        raise HTTPException(status_code=400, detail="Factor de conversión debe ser mayor a 0")
    return factor


def _normalizar_unidad(value):
    unidad = str(value or "unidad").strip().lower()
    if unidad in ("u", "unidades", "envase", "envases", "galon", "galón", "galones", "caja", "cajas", "rollo", "rollos"):
        return "unidad"
    if unidad in ("l", "litros"):
        return "litro"
    if unidad in ("kg", "kilogramos"):
        return "kilogramo"
    if unidad in ("m", "mt", "mts", "mtr", "mtrs", "metros"):
        return "metro"
    if unidad in ("unidad", "litro", "kilogramo", "metro"):
        return unidad
    raise HTTPException(status_code=400, detail="Unidad inválida. Usa unidad, litro, kilogramo o metro")


def _parse_bool_optional(value):
    if value is None or str(value).strip() == "":
        return None
    raw = str(value).strip().lower()
    if raw in ('true', '1', 'si', 'sí', 'y', 'yes'):
        return True
    if raw in ('false', '0', 'no', 'n'):
        return False
    raise HTTPException(status_code=400, detail="Valor booleano inválido")


# Columnas de la plantilla de importación de productos.
# 'obligatoria' marca las que no pueden faltar ni venir vacías.
IMPORT_COLUMNS = [
    {'key': 'codigo', 'obligatoria': True, 'tipo': 'Texto (máx. 50)', 'desc': 'Código interno único dentro de la cuenta. Determina si se crea o actualiza.'},
    {'key': 'nombre', 'obligatoria': True, 'tipo': 'Texto (máx. 200)', 'desc': 'Nombre del producto. En productos vinculados, el nombre común se conserva desde Superadmin.'},
    {'key': 'categoria', 'obligatoria': False, 'tipo': 'Texto / BORRAR', 'desc': 'Categoría raíz existente de la cuenta. Vacío conserva el valor al actualizar; BORRAR quita categoría y subcategoría.'},
    {'key': 'proveedor', 'obligatoria': False, 'tipo': 'Texto / BORRAR', 'desc': 'Proveedor activo de la cuenta. Vacío conserva el valor al actualizar; BORRAR quita el proveedor.'},
    {'key': 'subcategoria', 'obligatoria': False, 'tipo': 'Texto / BORRAR', 'desc': 'Subcategoría perteneciente a la categoría indicada. BORRAR deja el producto asignado directamente a la categoría raíz.'},
    {'key': 'marca', 'obligatoria': False, 'tipo': 'Texto (máx. 120)', 'desc': 'Marca del producto. En productos vinculados, la marca común se conserva desde el catálogo maestro.'},
    {'key': 'precio_compra', 'obligatoria': False, 'tipo': 'Número ≥ 0', 'desc': 'Costo unitario. Vacío conserva el valor existente; para nuevos usa 0.'},
    {'key': 'precio_venta', 'obligatoria': False, 'tipo': 'Número ≥ 0', 'desc': 'Precio de venta. Vacío conserva el valor existente; para nuevos usa 0.'},
    {'key': 'stock_minimo', 'obligatoria': False, 'tipo': 'Número ≥ 0', 'desc': 'Cantidad mínima para alertas. No representa stock físico.'},
    {'key': 'controlar_stock', 'obligatoria': False, 'tipo': 'true / false', 'desc': 'Indica si el producto controla existencias. Catalizadores siempre controlan stock.'},
    {'key': 'unidad', 'obligatoria': False, 'tipo': 'Lista', 'desc': 'Unidad base: unidad, litro, kilogramo o metro.'},
    {'key': 'equivalencia_litros', 'obligatoria': False, 'tipo': 'Número > 0 / BORRAR', 'desc': 'Litros por envase. Vacío conserva; BORRAR elimina la equivalencia.'},
    {'key': 'usa_conversion', 'obligatoria': False, 'tipo': 'true / false', 'desc': 'true cuando se vende en una unidad distinta de la unidad base.'},
    {'key': 'unidad_venta', 'obligatoria': False, 'tipo': 'Lista', 'desc': 'Unidad de venta cuando usa_conversion=true.'},
    {'key': 'factor_conversion', 'obligatoria': False, 'tipo': 'Número > 0', 'desc': 'Cantidad de unidades de venta contenidas en una unidad base.'},
    {'key': 'color', 'obligatoria': False, 'tipo': 'Color hexadecimal', 'desc': 'Color para el POS, por ejemplo #2563EB.'},
    {'key': 'precio_venta_minimo', 'obligatoria': False, 'tipo': 'Número ≥ 0 / BORRAR', 'desc': 'Piso de venta. Vacío conserva; BORRAR elimina el piso.'},
    {'key': 'margen_minimo_porcentaje', 'obligatoria': False, 'tipo': 'Número ≥ 0', 'desc': 'Margen mínimo permitido en porcentaje.'},
    {'key': 'esta_activo', 'obligatoria': False, 'tipo': 'true / false', 'desc': 'Estado operativo. Vacío conserva el existente; productos nuevos quedan activos.'},
]
IMPORT_HEADERS = [c['key'] for c in IMPORT_COLUMNS]
SIMPLE_IMPORT_KEYS = (
    'codigo',
    'nombre',
    'categoria',
    'proveedor',
    'subcategoria',
    'marca',
    'precio_compra',
    'precio_venta',
    'stock_minimo',
    'controlar_stock',
    'unidad',
    'esta_activo',
)
SIMPLE_IMPORT_COLUMNS = [meta for meta in IMPORT_COLUMNS if meta['key'] in SIMPLE_IMPORT_KEYS]

_HEADER_ALIASES = {
    'código': 'codigo',
    'codigo_producto': 'codigo',
    'cod': 'codigo',
    'descripcion': 'nombre',
    'descripción': 'nombre',
    'categoría': 'categoria',
    'subcategoría': 'subcategoria',
    'subcategoria': 'subcategoria',
    'activo': 'esta_activo',
    'esta activo': 'esta_activo',
}


def _normalizar_header_import(value):
    if value is None:
        return ''
    raw = str(value).strip().lower()
    return _HEADER_ALIASES.get(raw, raw)


def _sync_componentes_venta(db: Session, producto_id: UUID, componentes: list | None):
    if componentes is None:
        return
    producto_principal = db.query(models.Producto).filter(models.Producto.id == producto_id).first()
    if not producto_principal:
        raise HTTPException(status_code=404, detail="Producto principal no encontrado")
    db.query(models.ProductoComponenteVenta).filter(
        models.ProductoComponenteVenta.producto_principal_id == producto_id
    ).delete(synchronize_session=False)
    for item in componentes:
        componente_id = item.get('producto_componente_id') if isinstance(item, dict) else item.producto_componente_id
        if componente_id == producto_id:
            raise HTTPException(status_code=400, detail="Un producto no puede ser componente de sí mismo")
        componente = db.query(models.Producto).filter(
            models.Producto.id == componente_id,
            models.Producto.esta_activo == True,
        ).first()
        if not componente:
            raise HTTPException(status_code=400, detail="Componente asociado no encontrado o inactivo")
        if componente.cuenta_admin_id != producto_principal.cuenta_admin_id:
            raise HTTPException(status_code=400, detail="El componente asociado no pertenece a la misma cuenta administradora")
        cantidad_raw = item.get('cantidad_por_unidad') if isinstance(item, dict) else item.cantidad_por_unidad
        cantidad = Decimal(str(cantidad_raw or 0))
        if cantidad <= 0:
            raise HTTPException(status_code=400, detail="La cantidad del componente debe ser mayor a 0")
        esta_activo = item.get('esta_activo', True) if isinstance(item, dict) else item.esta_activo
        db.add(models.ProductoComponenteVenta(
            producto_principal_id=producto_id,
            producto_componente_id=componente_id,
            cantidad_por_unidad=cantidad,
            esta_activo=esta_activo,
        ))


def _create_catalogo_for_producto(
    db: Session,
    producto: models.Producto,
    current_user: Usuario | None = None,
) -> CatalogoProducto | None:
    """Vincula un maestro existente; solo superadmin puede crear identidades globales."""
    if producto.catalogo_producto_id:
        catalogo = db.query(CatalogoProducto).filter(CatalogoProducto.id == producto.catalogo_producto_id).first()
        if not catalogo or not catalogo.esta_activo or catalogo.estado == "inactivo":
            raise HTTPException(status_code=400, detail="Producto maestro no encontrado o inactivo")
        duplicado = db.query(models.Producto.id).filter(
            models.Producto.cuenta_admin_id == producto.cuenta_admin_id,
            models.Producto.catalogo_producto_id == catalogo.id,
            models.Producto.id != producto.id,
        ).first()
        if duplicado:
            raise HTTPException(status_code=409, detail="La cuenta ya tiene un producto vinculado a este catálogo")
        producto.nombre = catalogo.nombre
        producto.marca = catalogo.marca
        producto.imagen_url = catalogo.imagen_url
        return catalogo

    if not current_user or not is_superadmin(current_user):
        return None

    catalogo = CatalogoProducto(
        nombre=producto.nombre.strip(),
        marca=(producto.marca or "").strip() or None,
        codigo_barras_global=(producto.codigo_barras or "").strip() or None,
        imagen_url=(producto.imagen_url or "").strip() or None,
        estado="pendiente",
        esta_activo=True,
        creado_por_cuenta_id=producto.cuenta_admin_id,
        creado_por_usuario_id=current_user.id if current_user else None,
    )
    db.add(catalogo)
    db.flush()
    producto.catalogo_producto_id = catalogo.id
    return catalogo


def _validate_categoria_tipo_uso(value):
    if value in (None, ""):
        return None
    if value != "catalizador":
        raise HTTPException(status_code=400, detail="Tipo de uso de categoría inválido. Usa catalizador o vacío")
    return value


def _assert_producto_relaciones_cuenta(db: Session, cuenta_admin_id: UUID, data: dict):
    categoria_id = data.get('categoria_id')
    if categoria_id:
        categoria = db.query(models.Categoria).filter(models.Categoria.id == categoria_id).first()
        if not categoria or categoria.cuenta_admin_id != cuenta_admin_id:
            raise HTTPException(status_code=400, detail="Categoría no encontrada para esta cuenta")
    proveedor_id = data.get('proveedor_id')
    if proveedor_id:
        proveedor = db.query(models.Proveedor).filter(models.Proveedor.id == proveedor_id).first()
        if not proveedor or proveedor.cuenta_admin_id != cuenta_admin_id:
            raise HTTPException(status_code=400, detail="Proveedor no encontrado para esta cuenta")


def _sync_producto_proveedores(
    db: Session,
    producto: models.Producto,
    asignaciones: list[dict],
    proveedor_principal_id: UUID | None = None,
) -> None:
    """Reemplaza la configuración comercial preservando proveedor_id como principal legacy."""
    normalizadas: list[dict] = []
    vistos: set[UUID] = set()
    for raw in asignaciones or []:
        proveedor_id = UUID(str(raw.get("proveedor_id")))
        if proveedor_id in vistos:
            raise HTTPException(status_code=400, detail="Un proveedor no puede repetirse en el mismo producto")
        vistos.add(proveedor_id)
        normalizadas.append({
            "proveedor_id": proveedor_id,
            "es_principal": bool(raw.get("es_principal")),
            "codigo_proveedor": (str(raw.get("codigo_proveedor") or "").strip() or None),
            "costo_referencial": raw.get("costo_referencial"),
            "esta_activo": raw.get("esta_activo") is not False,
        })

    if proveedor_principal_id:
        proveedor_principal_id = UUID(str(proveedor_principal_id))
        if proveedor_principal_id not in vistos:
            normalizadas.insert(0, {
                "proveedor_id": proveedor_principal_id,
                "es_principal": True,
                "codigo_proveedor": None,
                "costo_referencial": None,
                "esta_activo": True,
            })
            vistos.add(proveedor_principal_id)

    proveedores = {
        row.id: row
        for row in db.query(models.Proveedor).filter(
            models.Proveedor.id.in_(vistos) if vistos else False,
        ).all()
    }
    for proveedor_id in vistos:
        proveedor = proveedores.get(proveedor_id)
        if not proveedor or proveedor.cuenta_admin_id != producto.cuenta_admin_id:
            raise HTTPException(status_code=400, detail="Proveedor no encontrado para esta cuenta")
        if not proveedor.esta_activo:
            raise HTTPException(status_code=400, detail=f"El proveedor '{proveedor.nombre}' está inactivo")

    principales = [item for item in normalizadas if item["es_principal"] and item["esta_activo"]]
    if len(principales) > 1:
        raise HTTPException(status_code=400, detail="Seleccione un solo proveedor principal")
    if normalizadas and not principales:
        elegido = next(
            (item for item in normalizadas if item["proveedor_id"] == proveedor_principal_id and item["esta_activo"]),
            next((item for item in normalizadas if item["esta_activo"]), None),
        )
        if elegido:
            elegido["es_principal"] = True
            principales = [elegido]

    # Primero desmarca el principal anterior para no chocar con el índice único
    # parcial al cambiarlo dentro de la misma transacción.
    db.query(models.ProductoProveedor).filter(
        models.ProductoProveedor.producto_id == producto.id,
    ).update({models.ProductoProveedor.es_principal: False}, synchronize_session="fetch")
    db.flush()

    existentes = {
        row.proveedor_id: row
        for row in db.query(models.ProductoProveedor).filter(
            models.ProductoProveedor.producto_id == producto.id,
        ).all()
    }
    seleccionados = {item["proveedor_id"] for item in normalizadas}
    for proveedor_id, relacion in existentes.items():
        if proveedor_id not in seleccionados:
            db.delete(relacion)
    for item in normalizadas:
        relacion = existentes.get(item["proveedor_id"])
        if relacion is None:
            relacion = models.ProductoProveedor(
                cuenta_admin_id=producto.cuenta_admin_id,
                producto_id=producto.id,
                proveedor_id=item["proveedor_id"],
            )
            db.add(relacion)
        relacion.es_principal = item["es_principal"]
        relacion.codigo_proveedor = item["codigo_proveedor"]
        relacion.costo_referencial = item["costo_referencial"]
        relacion.esta_activo = item["esta_activo"]

    producto.proveedor_id = principales[0]["proveedor_id"] if principales else None
    db.flush()


def _asegurar_producto_proveedor(
    db: Session,
    producto: models.Producto,
    proveedor_id: UUID | None,
    costo_referencial: Decimal | None = None,
) -> None:
    """Registra un proveedor usado en compras sin sustituir al principal existente."""
    if not proveedor_id:
        return
    proveedor = db.query(models.Proveedor).filter(models.Proveedor.id == proveedor_id).first()
    if not proveedor or proveedor.cuenta_admin_id != producto.cuenta_admin_id:
        raise HTTPException(status_code=400, detail="Proveedor no encontrado para esta cuenta")
    relacion = db.query(models.ProductoProveedor).filter(
        models.ProductoProveedor.producto_id == producto.id,
        models.ProductoProveedor.proveedor_id == proveedor_id,
    ).first()
    if relacion is None:
        relacion = models.ProductoProveedor(
            cuenta_admin_id=producto.cuenta_admin_id,
            producto_id=producto.id,
            proveedor_id=proveedor_id,
            es_principal=producto.proveedor_id is None,
            esta_activo=True,
        )
        db.add(relacion)
    else:
        relacion.esta_activo = True
    if costo_referencial is not None:
        relacion.costo_referencial = costo_referencial
    if producto.proveedor_id is None:
        producto.proveedor_id = proveedor_id


def _assert_producto_almacen_cuenta(producto: models.Producto | None, almacen: models.Almacen | None) -> None:
    if not producto or not almacen or producto.cuenta_admin_id != almacen.cuenta_admin_id:
        raise HTTPException(status_code=400, detail="Producto y almacén deben pertenecer a la misma cuenta administradora")


def _resolver_presentacion_compra(db: Session, producto: models.Producto, presentacion_id: UUID | None):
    if presentacion_id:
        presentacion = db.query(models.ProductoPresentacion).filter(models.ProductoPresentacion.id == presentacion_id).first()
    else:
        presentacion = db.query(models.ProductoPresentacion).filter(
            models.ProductoPresentacion.producto_id == producto.id,
            models.ProductoPresentacion.es_base == True,
            models.ProductoPresentacion.esta_activo == True,
        ).first()
    if not presentacion or presentacion.producto_id != producto.id or presentacion.cuenta_admin_id != producto.cuenta_admin_id:
        raise HTTPException(status_code=400, detail="Presentación inválida para el producto")
    if not presentacion.esta_activo or not presentacion.permite_compra:
        raise HTTPException(status_code=400, detail="Presentación no habilitada para compra")
    return presentacion


def _cantidades_base_compra(cantidad: Decimal, factor: Decimal) -> tuple[Decimal, Decimal]:
    cantidad_presentacion = Decimal(str(cantidad))
    if cantidad_presentacion <= 0:
        raise HTTPException(status_code=400, detail="La cantidad debe ser mayor a cero")
    cantidad_base = (cantidad_presentacion * Decimal(str(factor))).quantize(Decimal("0.000001"))
    return cantidad_presentacion, cantidad_base


def _resolver_presentacion_transferencia(db: Session, producto: models.Producto, presentacion_id: UUID | None):
    if not presentacion_id:
        return None
    presentacion = db.query(models.ProductoPresentacion).filter(models.ProductoPresentacion.id == presentacion_id).first()
    if not presentacion or presentacion.producto_id != producto.id or presentacion.cuenta_admin_id != producto.cuenta_admin_id:
        raise HTTPException(status_code=400, detail="Presentación inválida para el producto")
    if not presentacion.esta_activo or Decimal(str(presentacion.factor_unidad_base or 0)) <= 0:
        raise HTTPException(status_code=400, detail="Presentación no habilitada para traslado")
    return presentacion


def _normalizar_detalle_transferencia(db: Session, producto: models.Producto, detalle: dict) -> dict:
    presentacion_id = detalle.get("presentacion_id")
    presentacion = _resolver_presentacion_transferencia(db, producto, UUID(str(presentacion_id)) if presentacion_id else None)
    if presentacion:
        cantidad_presentacion = Decimal(str(detalle.get("cantidad_presentacion") or detalle.get("cantidad") or 0))
        if cantidad_presentacion <= 0:
            raise HTTPException(status_code=400, detail="La cantidad debe ser mayor a cero")
        factor = Decimal(str(presentacion.factor_unidad_base))
        cantidad_base = (cantidad_presentacion * factor).quantize(Decimal("0.000001"))
        return {
            "cantidad_base": cantidad_base,
            "presentacion_id": presentacion.id,
            "presentacion_nombre_snapshot": presentacion.nombre,
            "cantidad_presentacion": cantidad_presentacion,
            "factor_unidad_base_snapshot": factor,
        }
    cantidad_base = Decimal(str(detalle.get("cantidad") or detalle.get("cantidad_base") or 0)).quantize(Decimal("0.000001"))
    if cantidad_base <= 0:
        raise HTTPException(status_code=400, detail="La cantidad debe ser mayor a cero")
    return {
        "cantidad_base": cantidad_base,
        "presentacion_id": None,
        "presentacion_nombre_snapshot": None,
        "cantidad_presentacion": None,
        "factor_unidad_base_snapshot": None,
    }


def _capas_fifo_transferencia(db: Session, producto_id: UUID, almacen_id: UUID, cantidad_base: Decimal) -> list[tuple]:
    items = db.query(models.LoteItem).join(models.Lote).filter(
        models.LoteItem.producto_id == producto_id,
        models.Lote.almacen_id == almacen_id,
        models.Lote.esta_activo == True,
        models.LoteItem.cantidad_restante > 0,
    ).order_by(models.Lote.creado_en.asc(), models.LoteItem.id.asc()).with_for_update().all()
    if not items:
        return []
    reservados = reservas_activas_por_lote_item(db, [i.id for i in items])
    disponible_total = Decimal("0")
    resultado = []
    for item in items:
        disp = Decimal(str(item.cantidad_restante)) - reservados.get(str(item.id), Decimal("0"))
        if disp > 0:
            resultado.append((item, disp))
            disponible_total += disp
    if disponible_total < cantidad_base:
        raise HTTPException(status_code=409, detail="Inventario inconsistente: los lotes no cubren la cantidad a trasladar")
    return resultado


def _consumir_fifo_salida(db: Session, producto_id: UUID, almacen_id: UUID, cantidad: Decimal):
    """Descuenta `cantidad` de las capas FIFO (más antiguas primero) respetando reservas.

    Aplica el descuento sobre `LoteItem.cantidad_restante`. Lanza 409 si los lotes
    activos no cubren la cantidad (sin lotes sintéticos). Devuelve
    [(lote_item, consumido)] con el detalle por capa (para trazabilidad ligera).
    """
    cantidad = Decimal(str(cantidad))
    if cantidad <= 0:
        return []
    items = db.query(models.LoteItem).join(models.Lote).filter(
        models.LoteItem.producto_id == producto_id,
        models.Lote.almacen_id == almacen_id,
        models.Lote.esta_activo == True,
        models.LoteItem.cantidad_restante > 0,
    ).order_by(models.Lote.creado_en.asc(), models.LoteItem.id.asc()).with_for_update().all()
    reservados = reservas_activas_por_lote_item(db, [i.id for i in items]) if items else {}
    disponibles = []
    total_disp = Decimal("0")
    for item in items:
        disp = Decimal(str(item.cantidad_restante)) - reservados.get(str(item.id), Decimal("0"))
        if disp > 0:
            disponibles.append((item, disp))
            total_disp += disp
    if total_disp < cantidad:
        raise HTTPException(
            status_code=409,
            detail="Inventario inconsistente: los lotes disponibles no cubren la salida solicitada",
        )
    restante = cantidad
    consumo = []
    for item, disp in disponibles:
        if restante <= 0:
            break
        tomar = min(restante, disp)
        item.cantidad_restante = (Decimal(str(item.cantidad_restante)) - tomar).quantize(Decimal("0.000001"))
        consumo.append((item, tomar))
        restante -= tomar
    return consumo


def _distribuir_cantidad_conversion(cantidad_resultado: Decimal, cantidades_origen: list[Decimal], total_origen: Decimal) -> list[Decimal]:
    """Distribuye el rendimiento entre las capas FIFO y conserva el total a seis decimales."""
    asignadas: list[Decimal] = []
    acumulado = Decimal("0")
    for index, cantidad_origen in enumerate(cantidades_origen):
        cantidad_resultado_capa = (
            cantidad_resultado - acumulado
            if index == len(cantidades_origen) - 1
            else (cantidad_resultado * cantidad_origen / total_origen).quantize(Decimal("0.000001"))
        )
        if cantidad_resultado_capa <= 0:
            raise HTTPException(status_code=400, detail="La cantidad resultante es demasiado pequeña para conservar la trazabilidad FIFO")
        asignadas.append(cantidad_resultado_capa)
        acumulado += cantidad_resultado_capa
    return asignadas


def _normalizar_cantidad_conversion(cantidad: Decimal) -> Decimal:
    if not cantidad.is_finite():
        raise HTTPException(status_code=400, detail="Las cantidades deben ser valores finitos")
    try:
        normalizada = cantidad.quantize(Decimal("0.000001"))
    except InvalidOperation:
        raise HTTPException(status_code=400, detail="Las cantidades superan el rango admitido")
    if normalizada <= 0 or normalizada >= Decimal("1000000000000"):
        raise HTTPException(status_code=400, detail="Las cantidades deben ser positivas y representables en stock")
    return normalizada


def _capas_fifo_ajuste(db: Session, producto_id: UUID, almacen_id: UUID, cantidad_base: Decimal) -> list[tuple]:
    items = db.query(models.LoteItem).join(models.Lote).filter(
        models.LoteItem.producto_id == producto_id,
        models.Lote.almacen_id == almacen_id,
        models.Lote.esta_activo == True,
        models.LoteItem.cantidad_restante > 0,
    ).order_by(models.Lote.creado_en.asc(), models.LoteItem.id.asc()).with_for_update().all()
    if not items:
        return []
    reservados = reservas_activas_por_lote_item(db, [i.id for i in items])
    disponible_total = Decimal("0")
    resultado = []
    for item in items:
        disp = Decimal(str(item.cantidad_restante)) - reservados.get(str(item.id), Decimal("0"))
        if disp > 0:
            resultado.append((item, disp))
            disponible_total += disp
    if disponible_total < cantidad_base:
        raise HTTPException(status_code=409, detail="Inventario inconsistente: los lotes no cubren la cantidad a ajustar")
    return resultado


MOTIVOS_AJUSTE = [
    "merma",
    "rotura",
    "pérdida",
    "error de registro",
    "sobrante físico",
    "corrección administrativa",
    "otro",
]


def _validar_motivo_ajuste(motivo: str, observacion: Optional[str], tipo_origen: str = "manual") -> None:
    if not motivo:
        raise HTTPException(status_code=400, detail="El motivo es obligatorio")
    if tipo_origen == "conteo" and motivo == "conteo físico":
        return
    if motivo not in MOTIVOS_AJUSTE:
        raise HTTPException(status_code=400, detail="Motivo no válido. Valores: merma, rotura, pérdida, error de registro, sobrante físico, corrección administrativa, otro")
    if motivo == "otro" and not (observacion or "").strip():
        raise HTTPException(status_code=400, detail="El motivo 'otro' requiere una observación")


def _generar_numero_ajuste(db: Session, operacion_id: UUID) -> str:
    seq = db.connection().execute(text(
        "SELECT COALESCE(MAX(CAST(SPLIT_PART(numero, '-', 2) AS INTEGER)), 0) + 1 AS siguiente "
        "FROM operaciones_secuencia WHERE tipo = 'ajuste'"
    )).fetchone()
    num = f"AJU-{seq[0]:05d}" if seq else f"AJU-{1:05d}"
    db.add(models.OperacionSecuencia(
        operacion_id=operacion_id,
        tipo='ajuste',
        numero=num,
    ))
    return num


def _aplicar_ajuste_inventario(
    db: Session,
    current_user: Usuario,
    almacen: models.Almacen,
    motivo: str,
    observacion: Optional[str],
    items: list[dict],
    tipo_origen: str = "manual",
    conteo: Optional[models.ConteoFisico] = None,
    commit_transaction: bool = True,
) -> models.AjusteInventario:
    """Motor único y seguro de ajustes de inventario.

    - Positivo (cantidad_base > 0): requiere costo_unitario explícito, crea Lote/LoteItem origen AJUSTE_INVENTARIO.
    - Negativo (cantidad_base < 0): consumo FIFO estricto con trazabilidad; bloquea si cobertura insuficiente.
    - Todo atómico: valida todos los items antes de aplicar ninguno.
    """
    if not items:
        raise HTTPException(status_code=400, detail="No hay items para ajustar")
    if len(items) > 500:
        raise HTTPException(status_code=400, detail="Un ajuste no puede contener más de 500 productos")

    _validar_motivo_ajuste(motivo, observacion, tipo_origen)

    ajuste = models.AjusteInventario(
        cuenta_admin_id=almacen.cuenta_admin_id,
        almacen_id=almacen.id,
        usuario_id=current_user.id,
        sucursal_id=almacen.sucursal_id,
        conteo_id=conteo.id if conteo else None,
        tipo_origen=tipo_origen,
        motivo=motivo,
        observacion=observacion,
        estado="confirmado",
        confirmado_en=utc_now(),
    )
    db.add(ajuste)
    db.flush()
    num_ajuste = _generar_numero_ajuste(db, ajuste.id)
    ajuste.numero_operacion = num_ajuste

    validados: list[dict] = []
    productos_vistos: set[UUID] = set()
    for item in items:
        producto_id = item["producto_id"]
        if producto_id in productos_vistos:
            raise HTTPException(status_code=400, detail=f"El producto {producto_id} está repetido en el ajuste")
        productos_vistos.add(producto_id)

        try:
            cantidad_base = Decimal(str(item.get("cantidad_base", 0)))
            if not cantidad_base.is_finite() or abs(cantidad_base) >= Decimal("1000000000000"):
                raise InvalidOperation
            cantidad_base = cantidad_base.quantize(Decimal("0.000001"))
        except (InvalidOperation, ValueError):
            raise HTTPException(status_code=400, detail=f"La cantidad del producto {producto_id} no es válida")
        if cantidad_base == 0:
            continue
        costo_unitario = None
        if item.get("costo_unitario") is not None:
            try:
                costo_unitario = Decimal(str(item["costo_unitario"]))
                if not costo_unitario.is_finite() or abs(costo_unitario) >= Decimal("10000000000"):
                    raise InvalidOperation
                costo_unitario = costo_unitario.quantize(Decimal("0.01"))
            except (InvalidOperation, ValueError):
                raise HTTPException(status_code=400, detail=f"El costo del producto {producto_id} no es válido")

        producto = db.query(models.Producto).filter(models.Producto.id == producto_id).with_for_update().first()
        if not producto:
            raise HTTPException(status_code=404, detail=f"Producto {producto_id} no encontrado")
        # Conteos y ajustes autorizados deben poder regularizar stock existente
        # de productos que ya no se ofrecen comercialmente.
        _assert_producto_fisico_con_equivalencia(producto)
        _assert_producto_almacen_cuenta(producto, almacen)

        stock = db.query(models.Stock).filter(
            models.Stock.producto_id == producto_id,
            models.Stock.almacen_id == almacen.id,
        ).with_for_update().first()
        stock_actual = Decimal(str(stock.cantidad if stock else 0))

        if cantidad_base > 0:
            if costo_unitario is None or costo_unitario <= 0:
                raise HTTPException(status_code=400, detail=f"Ajuste positivo de '{producto.nombre}' requiere un costo unitario explícito mayor a cero")
        else:
            _capas_fifo_ajuste(db, producto_id, almacen.id, abs(cantidad_base))

        validados.append({
            "producto": producto,
            "stock": stock,
            "stock_actual": stock_actual,
            "cantidad_base": cantidad_base,
            "costo_unitario": costo_unitario,
            "presentacion_id": item.get("presentacion_id"),
            "presentacion_nombre_snapshot": item.get("presentacion_nombre_snapshot"),
            "cantidad_presentacion": item.get("cantidad_presentacion"),
            "factor_unidad_base_snapshot": item.get("factor_unidad_base_snapshot"),
            "ubicacion_id": item.get("ubicacion_id"),
        })

    if not validados:
        raise HTTPException(status_code=400, detail="No hay cambios de stock para aplicar")

    for v in validados:
        producto = v["producto"]
        stock = v["stock"]
        stock_actual = v["stock_actual"]
        cantidad_base = v["cantidad_base"]
        costo_unitario = v["costo_unitario"]
        ubicacion_id = v.get("ubicacion_id")

        item_ajuste = models.AjusteInventarioItem(
            ajuste_id=ajuste.id,
            producto_id=producto.id,
            presentacion_id=v["presentacion_id"],
            presentacion_nombre_snapshot=v["presentacion_nombre_snapshot"],
            cantidad_presentacion=v["cantidad_presentacion"],
            factor_unidad_base_snapshot=v["factor_unidad_base_snapshot"],
            cantidad_base=cantidad_base,
            costo_unitario=costo_unitario,
            stock_sistema_snapshot=stock_actual,
            stock_antes=stock_actual,
        )
        db.add(item_ajuste)
        db.flush()

        if cantidad_base > 0:
            nuevo_lote = models.Lote(
                almacen_id=almacen.id,
                numero_lote=num_ajuste,
                usuario_id=current_user.id,
                nota=f"Ajuste de inventario: {motivo}",
            )
            db.add(nuevo_lote)
            db.flush()
            nuevo_item = models.LoteItem(
                lote_id=nuevo_lote.id,
                producto_id=producto.id,
                costo_unitario=costo_unitario,
                cantidad_original=cantidad_base,
                cantidad_restante=cantidad_base,
            )
            db.add(nuevo_item)
            db.flush()

            stock_despues = (stock_actual + cantidad_base).quantize(Decimal("0.000001"))
            if stock:
                stock.cantidad = stock_despues
            else:
                db.add(models.Stock(
                    producto_id=producto.id,
                    almacen_id=almacen.id,
                    cantidad=stock_despues,
                ))
                db.flush()

            mov = models.MovimientoStock(
                lote_item_id=nuevo_item.id,
                operacion_id=ajuste.id,
                tipo="ajuste_entrada",
                ref_id=ajuste.id,
                producto_id=producto.id,
                almacen_id=almacen.id,
                cantidad=cantidad_base,
                precio_compra=costo_unitario,
                stock_antes=stock_actual,
                stock_despues=stock_despues,
                usuario_id=current_user.id,
                nota=f"Ajuste {num_ajuste}: {motivo}",
                numero_operacion=num_ajuste,
            )
            db.add(mov)
            db.flush()
            nuevo_lote.movimiento_id = mov.id

            db.add(models.AjusteInventarioLote(
                ajuste_detalle_id=item_ajuste.id,
                lote_item_id=nuevo_item.id,
                cantidad_base=cantidad_base,
                costo_unitario=costo_unitario,
            ))
            item_ajuste.stock_despues = stock_despues
            crud.sincronizar_stock_ubicacion(db, producto.id, almacen.id, cantidad_base, ubicacion_id)
        else:
            restante = abs(cantidad_base)
            fifo_items = _capas_fifo_ajuste(db, producto.id, almacen.id, restante)
            for lote_item, disponible_capa in fifo_items:
                if restante <= 0:
                    break
                tomar = min(restante, disponible_capa)
                stock_antes_capa = Decimal(str(stock.cantidad if stock else 0))
                if stock:
                    stock.cantidad = (stock_antes_capa - tomar).quantize(Decimal("0.000001"))
                else:
                    db.add(models.Stock(producto_id=producto.id, almacen_id=almacen.id, cantidad=Decimal("0")))
                    db.flush()
                lote_item.cantidad_restante = (Decimal(str(lote_item.cantidad_restante)) - tomar).quantize(Decimal("0.000001"))

                mov = models.MovimientoStock(
                    lote_item_id=lote_item.id,
                    operacion_id=ajuste.id,
                    tipo="ajuste_salida",
                    ref_id=ajuste.id,
                    producto_id=producto.id,
                    almacen_id=almacen.id,
                    cantidad=-tomar,
                    precio_compra=lote_item.costo_unitario,
                    stock_antes=stock_antes_capa,
                    stock_despues=stock.cantidad if stock else Decimal("0"),
                    usuario_id=current_user.id,
                    nota=f"Ajuste {num_ajuste}: {motivo}",
                    numero_operacion=num_ajuste,
                )
                db.add(mov)
                db.flush()

                db.add(models.AjusteInventarioLote(
                    ajuste_detalle_id=item_ajuste.id,
                    lote_item_id=lote_item.id,
                    cantidad_base=tomar,
                    costo_unitario=lote_item.costo_unitario,
                ))
                restante = (restante - tomar).quantize(Decimal("0.000001"))

            if restante > 0:
                raise HTTPException(status_code=409, detail="Inventario inconsistente: los lotes no cubren la cantidad a ajustar")
            item_ajuste.stock_despues = stock.cantidad if stock else Decimal("0")
            crud.sincronizar_stock_ubicacion(db, producto.id, almacen.id, cantidad_base, ubicacion_id)

    if commit_transaction:
        db.commit()
        db.refresh(ajuste)
    else:
        db.flush()
    return ajuste


def _ensure_producto_comercial_defaults(db: Session, producto: models.Producto) -> None:
    base = db.query(models.ProductoPresentacion).filter(
        models.ProductoPresentacion.producto_id == producto.id,
        models.ProductoPresentacion.es_base == True,
        models.ProductoPresentacion.esta_activo == True,
    ).first()
    if not base:
        base = models.ProductoPresentacion(
            producto_id=producto.id,
            cuenta_admin_id=producto.cuenta_admin_id,
            nombre=producto.unidad or "unidad",
            abreviatura=producto.unidad or "unidad",
            factor_unidad_base=Decimal("1"),
            codigo_barras=producto.codigo_barras or None,
            permite_compra=True,
            permite_venta=True,
            es_base=True,
            esta_activo=True,
        )
        db.add(base)
        db.flush()
    sucursales = db.query(models.Sucursal).filter(
        models.Sucursal.cuenta_admin_id == producto.cuenta_admin_id,
        models.Sucursal.esta_activo == True,
    ).all()
    for sucursal in sucursales:
        rel = db.query(models.SucursalProducto).filter(
            models.SucursalProducto.sucursal_id == sucursal.id,
            models.SucursalProducto.producto_id == producto.id,
        ).first()
        if not rel:
            db.add(models.SucursalProducto(
                sucursal_id=sucursal.id,
                producto_id=producto.id,
                cuenta_admin_id=producto.cuenta_admin_id,
                esta_habilitado_venta=True,
            ))
        precio = db.query(models.SucursalPresentacionPrecio).filter(
            models.SucursalPresentacionPrecio.sucursal_id == sucursal.id,
            models.SucursalPresentacionPrecio.presentacion_id == base.id,
        ).first()
        if not precio:
            db.add(models.SucursalPresentacionPrecio(
                sucursal_id=sucursal.id,
                presentacion_id=base.id,
                cuenta_admin_id=producto.cuenta_admin_id,
                precio_venta=producto.precio_venta or Decimal("0"),
                precio_minimo=producto.precio_venta_minimo,
                esta_activo=Decimal(str(producto.precio_venta or 0)) > 0,
            ))


def _assert_producto_access(current_user: Usuario, producto: models.Producto) -> None:
    assert_catalog_entity_access(current_user, producto, "producto")


def _filter_productos_for_user(query, current_user: Usuario):
    return filter_query_by_cuenta(query, models.Producto, current_user)


def _apply_categoria_rules(data: dict):
    data['controlar_stock_default'] = True


def _assert_producto_fisico_con_equivalencia(producto: models.Producto):
    if producto.controlar_stock == False:
        raise HTTPException(status_code=400, detail=f"El producto '{producto.nombre}' es libre stock y no puede procesarse en movimientos físicos")
    _validate_equivalencia_litros(producto.equivalencia_litros)


def _validar_almacen_principal(db: Session, sucursal_id: UUID, almacen_id: UUID | None):
    if not almacen_id:
        return
    almacen = db.query(models.Almacen).filter(
        models.Almacen.id == almacen_id,
        models.Almacen.sucursal_id == sucursal_id,
        models.Almacen.esta_activo == True,
    ).first()
    if not almacen:
        raise HTTPException(status_code=400, detail="El almacén principal debe pertenecer a la sucursal y estar activo")


def _limpiar_almacen_principal_si_corresponde(db: Session, almacen_id: UUID) -> models.Sucursal | None:
    sucursal = db.query(models.Sucursal).filter(models.Sucursal.almacen_principal_id == almacen_id).first()
    if not sucursal:
        return None
    sucursal.almacen_principal_id = None
    return sucursal


def _operacion_borrador_to_dict(db: Session, borrador: models.OperacionBorrador):
    usuarios = db.query(Usuario).filter(Usuario.id.in_([uid for uid in [borrador.usuario_id, borrador.revisado_por] if uid])).all()
    nombres = {u.id: (u.nombre_completo or u.nombre_usuario) for u in usuarios}
    return {
        "id": borrador.id,
        "usuario_id": borrador.usuario_id,
        "cuenta_admin_id": borrador.cuenta_admin_id,
        "sucursal_id": borrador.sucursal_id,
        "usuario_nombre": nombres.get(borrador.usuario_id),
        "revisado_por": borrador.revisado_por,
        "revisor_nombre": nombres.get(borrador.revisado_por),
        "almacen_destino_id": borrador.almacen_destino_id,
        "operacion_generada_id": borrador.operacion_generada_id,
        "tipo_operacion": borrador.tipo_operacion,
        "estado": borrador.estado,
        "titulo": borrador.titulo,
        "payload": borrador.payload,
        "respuesta": borrador.respuesta,
        "creado_en": borrador.creado_en,
        "actualizado_en": borrador.actualizado_en,
        "enviado_en": borrador.enviado_en,
        "revisado_en": borrador.revisado_en,
        "confirmado_en": borrador.confirmado_en,
    }


def _assert_operacion_borrador_access(db: Session, borrador: models.OperacionBorrador, current_user: Usuario):
    if is_superadmin(current_user) or borrador.usuario_id == current_user.id:
        return
    if is_admin(current_user):
        cuenta_id = require_user_cuenta_admin(current_user)
        if borrador.cuenta_admin_id == cuenta_id:
            return
        if borrador.cuenta_admin_id is None:
            autor_cuenta = db.query(Usuario.cuenta_admin_id).filter(Usuario.id == borrador.usuario_id).scalar()
            if autor_cuenta == cuenta_id:
                return
    raise HTTPException(status_code=403, detail="No autorizado: solicitud de operación")


def _validate_operacion_borrador_payload(db: Session, current_user: Usuario, tipo_operacion: str, payload: dict):
    if tipo_operacion not in ["entrada", "salida", "transferencia"]:
        raise HTTPException(status_code=400, detail="Tipo de operación inválido")
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Payload inválido")

    if tipo_operacion == "entrada" and not is_admin(current_user) and payload.get("almacen_id"):
        raise HTTPException(status_code=400, detail="El vendedor no puede seleccionar almacén destino para entradas preliminares")

    almacen_ids = []
    if tipo_operacion in ["entrada", "salida"] and payload.get("almacen_id"):
        almacen_ids.append(payload.get("almacen_id"))
    if tipo_operacion == "transferencia":
        if payload.get("almacen_origen_id"):
            almacen_ids.append(payload.get("almacen_origen_id"))
    for almacen_id in almacen_ids:
        try:
            assert_almacen_access(db, current_user, UUID(str(almacen_id)))
        except ValueError:
            raise HTTPException(status_code=400, detail="Almacén inválido")


def _confirmar_entrada_borrador(db: Session, borrador: models.OperacionBorrador, current_user: Usuario, almacen_destino_id: UUID, payload_confirmado: dict | None = None):
    compra_existente = db.query(models.Compra).filter(models.Compra.origen_borrador_id == borrador.id).first()
    if compra_existente:
        borrador.estado = "aprobado"
        borrador.operacion_generada_id = compra_existente.id
        borrador.almacen_destino_id = compra_existente.almacen_id
        borrador.confirmado_en = borrador.confirmado_en or utc_now()
        return compra_existente

    payload = payload_confirmado or borrador.payload or {}
    items = payload.get("items") or []
    if not items:
        raise HTTPException(status_code=400, detail="La entrada preliminar no tiene items")
    solicitante = db.query(Usuario).filter(Usuario.id == borrador.usuario_id).first() or current_user
    _validate_operacion_borrador_payload(db, solicitante, "entrada", {**payload, "almacen_id": None})

    almacen = db.query(models.Almacen).filter(
        models.Almacen.id == almacen_destino_id,
        models.Almacen.esta_activo == True,
    ).first()
    if not almacen:
        raise HTTPException(status_code=404, detail="Almacén destino no encontrado o inactivo")
    assert_almacen_access(db, current_user, almacen.id)
    if borrador.cuenta_admin_id and almacen.cuenta_admin_id != borrador.cuenta_admin_id:
        raise HTTPException(status_code=400, detail="El almacén destino no pertenece a la cuenta de la solicitud")

    proveedor_id = payload.get("proveedor_id")
    proveedor = None
    if proveedor_id:
        proveedor = db.query(models.Proveedor).filter(models.Proveedor.id == UUID(str(proveedor_id))).first()
        if not proveedor or proveedor.cuenta_admin_id != almacen.cuenta_admin_id:
            raise HTTPException(status_code=400, detail="Proveedor inválido para esta cuenta")
    else:
        raise HTTPException(status_code=400, detail="Proveedor requerido para confirmar entrada")

    operacion_id = uuid4()
    seq = db.connection().execute(text(
        "SELECT COALESCE(MAX(CAST(SPLIT_PART(numero, '-', 2) AS INTEGER)), 0) + 1 AS siguiente "
        "FROM operaciones_secuencia WHERE tipo = 'entrada'"
    )).fetchone()
    num_entrada = f"ENT-{seq[0]:05d}" if seq else "ENT-00001"
    db.add(models.OperacionSecuencia(operacion_id=operacion_id, tipo="entrada", numero=num_entrada))

    compra = models.Compra(
        usuario_id=current_user.id,
        cuenta_admin_id=almacen.cuenta_admin_id,
        sucursal_id=almacen.sucursal_id,
        proveedor_id=proveedor.id,
        almacen_id=almacen.id,
        origen_borrador_id=borrador.id,
        numero_factura=payload.get("numero_factura") or None,
        total=Decimal("0"),
    )
    db.add(compra)
    db.flush()

    nota = payload.get("observaciones") or payload.get("nota") or f"Confirmada desde solicitud {borrador.id}"
    actualizar_precios = bool(payload.get("actualizar_precios"))
    crear_lote = payload.get("crear_lote", True)
    lote_header = None
    total = Decimal("0")

    for raw_item in items:
        producto_id = UUID(str(raw_item.get("producto_id")))
        producto = db.query(models.Producto).filter(models.Producto.id == producto_id).with_for_update().first()
        if not producto:
            raise HTTPException(status_code=404, detail=f"Producto {producto_id} no encontrado")
        if not producto.esta_activo:
            raise HTTPException(status_code=400, detail=f"El producto '{producto.nombre}' está inactivo")
        _assert_producto_fisico_con_equivalencia(producto)
        _assert_producto_almacen_cuenta(producto, almacen)
        _asegurar_producto_proveedor(
            db,
            producto,
            proveedor.id,
            Decimal(str(raw_item.get("precio_compra") or 0)),
        )

        presentacion_id = raw_item.get("presentacion_id")
        presentacion = _resolver_presentacion_compra(db, producto, UUID(str(presentacion_id)) if presentacion_id else None)
        factor_actual = Decimal(str(presentacion.factor_unidad_base))
        factor_snapshot = raw_item.get("factor_unidad_base") or raw_item.get("factor_unidad_base_snapshot")
        if factor_snapshot is not None and Decimal(str(factor_snapshot)) != factor_actual:
            raise HTTPException(status_code=409, detail=f"La presentación de '{producto.nombre}' cambió desde el envío; revalide la solicitud")

        cantidad_presentacion, cantidad_base = _cantidades_base_compra(
            Decimal(str(raw_item.get("cantidad_presentacion") or raw_item.get("cantidad") or 0)),
            factor_actual,
        )
        costo_presentacion = Decimal(str(raw_item.get("precio_compra") or 0))
        precio_venta_solicitado = raw_item.get("precio_venta")
        precio_venta = Decimal(str(precio_venta_solicitado if precio_venta_solicitado is not None else producto.precio_venta or 0))
        costo_unitario_base = (costo_presentacion / factor_actual).quantize(Decimal("0.01")) if costo_presentacion else Decimal(str(producto.precio_compra or 0))
        subtotal = (cantidad_presentacion * costo_presentacion).quantize(Decimal("0.01"))
        total += subtotal

        stock_reg = db.query(models.Stock).filter(
            models.Stock.producto_id == producto.id,
            models.Stock.almacen_id == almacen.id,
        ).with_for_update().first()
        stock_antes = stock_reg.cantidad if stock_reg else Decimal("0")
        if stock_reg:
            stock_reg.cantidad += cantidad_base
        else:
            db.add(models.Stock(producto_id=producto.id, almacen_id=almacen.id, cantidad=cantidad_base))
        raw_ubicacion_id = raw_item.get("ubicacion_id")
        crud.sincronizar_stock_ubicacion(db, producto.id, almacen.id, cantidad_base, UUID(str(raw_ubicacion_id)) if raw_ubicacion_id else None)

        if actualizar_precios:
            old_compra = Decimal(str(producto.precio_compra or 0))
            old_venta = Decimal(str(producto.precio_venta or 0))
            if costo_presentacion:
                producto.precio_compra = _recalcular_precio_compra_promedio_global(db, producto.id, old_compra, cantidad_base, costo_unitario_base)
            if precio_venta_solicitado is not None:
                _actualizar_precio_venta_desde_operacion(
                    db,
                    almacen=almacen,
                    presentacion=presentacion,
                    precio_venta=precio_venta_solicitado,
                    usuario_id=current_user.id,
                    origen="entrada_revision",
                )
            _registrar_historial_precio_si_cambia(db, producto, old_compra, old_venta, current_user.id)

        mov = models.MovimientoStock(
            operacion_id=operacion_id,
            tipo="entrada",
            producto_id=producto.id,
            almacen_id=almacen.id,
            cantidad=cantidad_base,
            precio_compra=costo_unitario_base,
            precio_venta=precio_venta,
            stock_antes=stock_antes,
            stock_despues=stock_antes + cantidad_base,
            usuario_id=current_user.id,
            nota=nota,
            numero_operacion=num_entrada,
            proveedor_id=proveedor.id,
            numero_factura=payload.get("numero_factura") or None,
        )
        db.add(mov)
        db.flush()

        lote_item = None
        if crear_lote:
            if lote_header is None:
                lote_next_num = db.execute(text(
                    "SELECT COALESCE(MAX(CAST(SUBSTRING(numero_lote FROM 6) AS INTEGER)), 0) + 1 "
                    "FROM lotes WHERE numero_lote ~ '^LOTE-[0-9]+$'"
                )).scalar()
                lote_header = models.Lote(
                    almacen_id=almacen.id,
                    numero_lote=f"LOTE-{lote_next_num:05d}",
                    movimiento_id=mov.id,
                    usuario_id=current_user.id,
                    nota=nota,
                )
                db.add(lote_header)
                db.flush()
            lote_item = models.LoteItem(
                lote_id=lote_header.id,
                producto_id=producto.id,
                costo_unitario=costo_unitario_base,
                precio_venta=precio_venta,
                cantidad_original=cantidad_base,
                cantidad_restante=cantidad_base,
                compra_id=compra.id,
                presentacion_compra_id=presentacion.id,
                presentacion_nombre_snapshot=presentacion.nombre,
                cantidad_presentacion_original=cantidad_presentacion,
                factor_unidad_base_snapshot=factor_actual,
                costo_presentacion_original=costo_presentacion,
            )
            db.add(lote_item)
            db.flush()
            mov.lote_item_id = lote_item.id

        db.add(models.DetalleCompra(
            compra_id=compra.id,
            producto_id=producto.id,
            presentacion_id=presentacion.id,
            presentacion_nombre_snapshot=presentacion.nombre,
            cantidad=cantidad_base,
            cantidad_presentacion=cantidad_presentacion,
            factor_unidad_base_snapshot=factor_actual,
            costo_presentacion_original=costo_presentacion,
            precio_unitario=costo_unitario_base,
            subtotal=subtotal,
            lote_item_id=lote_item.id if lote_item else None,
        ))

    compra.total = total
    borrador.estado = "aprobado"
    borrador.revisado_por = current_user.id
    borrador.revisado_en = utc_now()
    borrador.confirmado_en = borrador.revisado_en
    borrador.almacen_destino_id = almacen.id
    borrador.operacion_generada_id = compra.id
    return compra

# --- Utilidades de precios (costo promedio ponderado + trazabilidad) ---

def _weighted_average_cost(stock_actual: Decimal, costo_actual: Decimal, qty_in: Decimal, cost_in: Decimal) -> Decimal:
    denom = stock_actual + qty_in
    if denom <= 0:
        return cost_in
    return ((stock_actual * costo_actual) + (qty_in * cost_in)) / denom


def _recalcular_precio_compra_promedio_global(db: Session, producto_id: UUID, costo_actual: Decimal, qty_in: Decimal, cost_in: Decimal) -> Decimal:
    # Stock global actual antes de aplicar la entrada (suma de todos los almacenes)
    # Endurecimiento: bloqueamos filas stock del producto para evitar carreras.
    stock_rows = db.query(models.Stock.cantidad).filter(
        models.Stock.producto_id == producto_id
    ).with_for_update().all()
    stock_actual = sum((Decimal(str(r[0] or 0)) for r in stock_rows), Decimal("0"))
    new_cost = _weighted_average_cost(
        stock_actual=stock_actual,
        costo_actual=Decimal(str(costo_actual or 0)),
        qty_in=Decimal(str(qty_in or 0)),
        cost_in=Decimal(str(cost_in or 0)),
    )
    return new_cost.quantize(Decimal("0.01"))


def _registrar_historial_precio_si_cambia(db: Session, producto: models.Producto, old_compra: Decimal, old_venta: Decimal, usuario_id: UUID):
    if Decimal(str(producto.precio_compra)) != Decimal(str(old_compra)) or Decimal(str(producto.precio_venta)) != Decimal(str(old_venta)):
        db.add(models.HistorialPrecio(
            producto_id=producto.id,
            precio_compra=producto.precio_compra,
            precio_venta=producto.precio_venta,
            usuario_id=usuario_id,
        ))

@router.post("/sucursales", response_model=schemas.Sucursal, status_code=status.HTTP_201_CREATED)
def crear_sucursal(sucursal: schemas.SucursalCreate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["sucursales"], "editar", "No autorizado: sucursales")
    assert_admin(current_user)
    data = sucursal.model_dump()
    data.pop('almacen_principal_id', None)
    if not is_superadmin(current_user):
        data['cuenta_admin_id'] = require_user_cuenta_admin(current_user)
    elif not data.get('cuenta_admin_id'):
        raise HTTPException(status_code=400, detail="cuenta_admin_id requerido para superadmin")
    db_sucursal = models.Sucursal(**data)
    db.add(db_sucursal)
    db.flush()
    # Una sucursal nueva no debe heredar disponibilidad implícita. Se crean
    # relaciones explícitas y deshabilitadas para que el Centro de precios
    # muestre qué falta configurar sin publicar productos accidentalmente.
    productos = db.query(models.Producto).filter(
        models.Producto.cuenta_admin_id == db_sucursal.cuenta_admin_id,
        models.Producto.esta_activo == True,
    ).all()
    db.add_all([
        models.SucursalProducto(
            sucursal_id=db_sucursal.id,
            producto_id=producto.id,
            cuenta_admin_id=db_sucursal.cuenta_admin_id,
            esta_habilitado_venta=False,
        )
        for producto in productos
    ])
    db.commit()
    db.refresh(db_sucursal)
    background_tasks.add_task(manager.broadcast, "sucursal_creada", {"sucursal_id": str(db_sucursal.id), "usuario_id": str(current_user.id)})
    return db_sucursal

@router.get("/sucursales", response_model=List[schemas.Sucursal])
def listar_sucursales(incluir_inactivos: bool = False, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["sucursales", "inventario", "ventas"], "No autorizado: sucursales")
    query = db.query(models.Sucursal)
    if is_superadmin(current_user):
        pass
    elif is_admin(current_user):
        query = query.filter(models.Sucursal.cuenta_admin_id == require_user_cuenta_admin(current_user))
    else:
        query = query.filter(models.Sucursal.id == require_user_sucursal(current_user))
    if not incluir_inactivos:
        query = query.filter(models.Sucursal.esta_activo == True)
    return query.all()

@router.get("/sucursales/{sucursal_id}", response_model=schemas.Sucursal)
def obtener_sucursal(sucursal_id: UUID, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["sucursales", "inventario"], "No autorizado: sucursales")
    sucursal = db.query(models.Sucursal).filter(models.Sucursal.id == sucursal_id).first()
    if not sucursal:
        raise HTTPException(status_code=404, detail="Sucursal no encontrada")
    assert_sucursal_record_access(current_user, sucursal)
    return sucursal

@router.put("/sucursales/{sucursal_id}", response_model=schemas.Sucursal)
def actualizar_sucursal(sucursal_id: UUID, sucursal: schemas.SucursalUpdate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["sucursales"], "editar", "No autorizado: editar")
    assert_admin(current_user)
    db_sucursal = db.query(models.Sucursal).filter(models.Sucursal.id == sucursal_id).first()
    if not db_sucursal:
        raise HTTPException(status_code=404, detail="Sucursal no encontrada")
    assert_sucursal_record_access(current_user, db_sucursal)
    data = sucursal.model_dump(exclude_unset=True)
    if 'almacen_principal_id' in data:
        _validar_almacen_principal(db, sucursal_id, data['almacen_principal_id'])
    for key, value in data.items():
        setattr(db_sucursal, key, value)
    db.commit()
    db.refresh(db_sucursal)
    background_tasks.add_task(manager.broadcast, "sucursal_actualizada", {"sucursal_id": str(db_sucursal.id), "usuario_id": str(current_user.id)})
    return db_sucursal

@router.delete("/sucursales/{sucursal_id}", status_code=status.HTTP_204_NO_CONTENT)
def desactivar_sucursal(sucursal_id: UUID, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["sucursales"], "eliminar", "No autorizado: eliminar")
    assert_admin(current_user)
    db_sucursal = db.query(models.Sucursal).filter(models.Sucursal.id == sucursal_id).first()
    if not db_sucursal:
        raise HTTPException(status_code=404, detail="Sucursal no encontrada")
    assert_sucursal_record_access(current_user, db_sucursal)
    db_sucursal.esta_activo = False
    db.commit()
    background_tasks.add_task(manager.broadcast, "sucursal_eliminada", {"sucursal_id": str(sucursal_id), "usuario_id": str(current_user.id)})
    return None

@router.post("/almacenes", response_model=schemas.Almacen, status_code=status.HTTP_201_CREATED)
def crear_almacen(almacen: schemas.AlmacenCreate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["sucursales"], "editar", "No autorizado: sucursales")
    # Validar que la sucursal esté activa
    sucursal = db.query(models.Sucursal).filter(
        models.Sucursal.id == almacen.sucursal_id,
        models.Sucursal.esta_activo == True
    ).first()
    
    if not sucursal:
        raise HTTPException(status_code=400, detail="La sucursal seleccionada no está activa")
    assert_sucursal_record_access(current_user, sucursal)
    
    data = almacen.model_dump()
    data['cuenta_admin_id'] = sucursal.cuenta_admin_id
    db_almacen = models.Almacen(**data)
    db.add(db_almacen)
    db.flush()
    db.add(models.SucursalAlmacen(
        sucursal_id=sucursal.id,
        almacen_id=db_almacen.id,
        cuenta_admin_id=sucursal.cuenta_admin_id,
        es_principal=not bool(sucursal.almacen_principal_id),
    ))
    db.commit()
    db.refresh(db_almacen)
    if not sucursal.almacen_principal_id:
        sucursal.almacen_principal_id = db_almacen.id
        db.commit()
        background_tasks.add_task(manager.broadcast, "sucursal_actualizada", {"sucursal_id": str(sucursal.id), "usuario_id": str(current_user.id)})
    background_tasks.add_task(manager.broadcast, "almacen_creado", {"almacen_id": str(db_almacen.id), "sucursal_id": str(db_almacen.sucursal_id), "usuario_id": str(current_user.id)})
    return db_almacen

@router.get("/almacenes", response_model=List[schemas.AlmacenConSucursal])
def listar_almacenes(incluir_inactivos: bool = False, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["sucursales", "inventario", "ventas"], "No autorizado: sucursales")
    query = db.query(models.Almacen)
    if is_superadmin(current_user):
        pass
    elif is_admin(current_user):
        query = query.filter(models.Almacen.cuenta_admin_id == require_user_cuenta_admin(current_user))
    else:
        allowed_ids = get_allowed_almacen_ids(db, current_user)
        query = query.filter(models.Almacen.id.in_(allowed_ids))
    if not incluir_inactivos:
        query = query.filter(models.Almacen.esta_activo == True)
    return query.all()

@router.get("/almacenes/{almacen_id}", response_model=schemas.Almacen)
def obtener_almacen(almacen_id: UUID, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["sucursales", "inventario"], "No autorizado: sucursales")
    assert_almacen_access(db, current_user, almacen_id)
    almacen = db.query(models.Almacen).filter(models.Almacen.id == almacen_id).first()
    if not almacen:
        raise HTTPException(status_code=404, detail="Almacén no encontrado")
    return almacen

@router.delete("/almacenes/{almacen_id}", status_code=status.HTTP_204_NO_CONTENT)
def desactivar_almacen(almacen_id: UUID, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["sucursales"], "eliminar", "No autorizado: eliminar")
    db_almacen = db.query(models.Almacen).filter(models.Almacen.id == almacen_id).first()
    if not db_almacen:
        raise HTTPException(status_code=404, detail="Almacén no encontrado")
    assert_almacen_access(db, current_user, almacen_id)
    principal = db.query(models.Sucursal).filter(
        models.Sucursal.id == db_almacen.sucursal_id,
        models.Sucursal.almacen_principal_id == almacen_id,
    ).first()
    if principal:
        principal.almacen_principal_id = None
    db_almacen.esta_activo = False
    db.commit()
    if principal:
        background_tasks.add_task(manager.broadcast, "sucursal_actualizada", {"sucursal_id": str(principal.id), "usuario_id": str(current_user.id)})
    background_tasks.add_task(manager.broadcast, "almacen_eliminado", {"almacen_id": str(almacen_id), "sucursal_id": str(db_almacen.sucursal_id), "usuario_id": str(current_user.id)})
    return None

@router.put("/almacenes/{almacen_id}", response_model=schemas.Almacen)
def actualizar_almacen(almacen_id: UUID, almacen: schemas.AlmacenUpdate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["sucursales"], "editar", "No autorizado: editar")
    db_almacen = db.query(models.Almacen).filter(models.Almacen.id == almacen_id).first()
    if not db_almacen:
        raise HTTPException(status_code=404, detail="Almacén no encontrado")
    assert_almacen_access(db, current_user, almacen_id)

    data = almacen.model_dump(exclude_unset=True)
    limpiar_principal = data.get('esta_activo') is False or (data.get('sucursal_id') and data['sucursal_id'] != db_almacen.sucursal_id)
    principal_actualizada = _limpiar_almacen_principal_si_corresponde(db, almacen_id) if limpiar_principal else None
    
    # Si se está actualizando la sucursal, validar que esté activa
    if almacen.sucursal_id is not None:
        assert_sucursal_access(current_user, almacen.sucursal_id)
        sucursal = db.query(models.Sucursal).filter(
            models.Sucursal.id == almacen.sucursal_id,
            models.Sucursal.esta_activo == True
        ).first()
        
        if not sucursal:
            raise HTTPException(status_code=400, detail="La sucursal seleccionada no está activa")
        assert_sucursal_record_access(current_user, sucursal)
        data['cuenta_admin_id'] = sucursal.cuenta_admin_id
    
    for key, value in data.items():
        setattr(db_almacen, key, value)
    db.commit()
    db.refresh(db_almacen)
    if principal_actualizada:
        background_tasks.add_task(manager.broadcast, "sucursal_actualizada", {"sucursal_id": str(principal_actualizada.id), "usuario_id": str(current_user.id)})
    background_tasks.add_task(manager.broadcast, "almacen_actualizado", {"almacen_id": str(db_almacen.id), "sucursal_id": str(db_almacen.sucursal_id), "usuario_id": str(current_user.id)})
    return db_almacen


@router.post("/sucursal-almacenes", response_model=schemas.SucursalAlmacen, status_code=status.HTTP_201_CREATED)
def relacionar_sucursal_almacen(relacion: schemas.SucursalAlmacenCreate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["sucursales"], "editar", "No autorizado: sucursales")
    assert_admin(current_user)
    sucursal = db.query(models.Sucursal).filter(models.Sucursal.id == relacion.sucursal_id).first()
    if not sucursal:
        raise HTTPException(status_code=404, detail="Sucursal no encontrada")
    almacen = db.query(models.Almacen).filter(models.Almacen.id == relacion.almacen_id).first()
    if not almacen:
        raise HTTPException(status_code=404, detail="Almacén no encontrado")
    assert_sucursal_record_access(current_user, sucursal)
    assert_almacen_access(db, current_user, almacen.id)
    if sucursal.cuenta_admin_id != almacen.cuenta_admin_id:
        raise HTTPException(status_code=400, detail="Sucursal y almacén deben pertenecer a la misma cuenta administradora")
    if relacion.es_principal:
        principal_sucursal = db.query(models.SucursalAlmacen.id).filter(
            models.SucursalAlmacen.sucursal_id == sucursal.id,
            models.SucursalAlmacen.es_principal == True,
        ).first()
        if principal_sucursal:
            raise HTTPException(status_code=400, detail="La sucursal ya tiene un almacén principal")
        principal_almacen = db.query(models.SucursalAlmacen.id).filter(
            models.SucursalAlmacen.almacen_id == almacen.id,
            models.SucursalAlmacen.es_principal == True,
        ).first()
        if principal_almacen:
            raise HTTPException(status_code=400, detail="El almacén ya es principal de otra sucursal")

    db_relacion = models.SucursalAlmacen(
        sucursal_id=sucursal.id,
        almacen_id=almacen.id,
        cuenta_admin_id=sucursal.cuenta_admin_id,
        es_principal=relacion.es_principal,
    )
    db.add(db_relacion)
    if relacion.es_principal:
        sucursal.almacen_principal_id = almacen.id
    db.commit()
    db.refresh(db_relacion)
    background_tasks.add_task(manager.broadcast, "sucursal_almacen_relacionado", {"sucursal_id": str(sucursal.id), "almacen_id": str(almacen.id), "usuario_id": str(current_user.id)})
    return db_relacion


def _validate_categoria_parent(
    db: Session,
    cuenta_admin_id: UUID,
    padre_id: UUID | None,
    categoria_id: UUID | None = None,
    nombre: str | None = None,
) -> None:
    if nombre is not None:
        nombre_limpio = str(nombre).strip()
        if not nombre_limpio:
            raise HTTPException(status_code=400, detail="El nombre de la categoría es requerido")

        duplicada = db.query(models.Categoria.id).filter(
            models.Categoria.cuenta_admin_id == cuenta_admin_id,
            func.lower(func.trim(models.Categoria.nombre)) == nombre_limpio.lower(),
            models.Categoria.padre_id == padre_id,
        )
        if categoria_id:
            duplicada = duplicada.filter(models.Categoria.id != categoria_id)
        if duplicada.first():
            raise HTTPException(status_code=400, detail="Ya existe una categoría con ese nombre en el mismo nivel")

    if not padre_id:
        return
    if categoria_id and padre_id == categoria_id:
        raise HTTPException(status_code=400, detail="Una categoría no puede ser su propio padre")

    padre = db.query(models.Categoria).filter(
        models.Categoria.id == padre_id,
        models.Categoria.cuenta_admin_id == cuenta_admin_id,
    ).first()
    if not padre:
        raise HTTPException(status_code=400, detail="La categoría padre no pertenece a la cuenta administradora")
    if padre.padre_id is not None:
        raise HTTPException(status_code=400, detail="Solo se permiten categorías y subcategorías de un nivel")

    categoria_actual = db.query(models.Categoria).filter(models.Categoria.id == categoria_id).first() if categoria_id else None
    if categoria_actual and categoria_actual.padre_id is None and db.query(models.Categoria.id).filter(
        models.Categoria.padre_id == categoria_id,
    ).first():
        raise HTTPException(status_code=400, detail="Una categoría con subcategorías no puede convertirse en subcategoría")


@router.post("/categorias", response_model=schemas.Categoria, status_code=status.HTTP_201_CREATED)
def crear_categoria(categoria: schemas.CategoriaCreate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["inventario"], "editar", "No autorizado: editar")
    data = categoria.model_dump()
    data['cuenta_admin_id'] = get_target_cuenta_admin_id(current_user, data.get('cuenta_admin_id'))
    data['nombre'] = str(data.get('nombre') or '').strip()
    _validate_categoria_parent(db, data['cuenta_admin_id'], data.get('padre_id'), nombre=data['nombre'])
    data['tipo_uso'] = _validate_categoria_tipo_uso(data.get('tipo_uso'))
    _apply_categoria_rules(data)
    db_categoria = models.Categoria(**data)
    db.add(db_categoria)
    db.commit()
    db.refresh(db_categoria)
    background_tasks.add_task(manager.broadcast, "categoria_creada", {"categoria_id": str(db_categoria.id), "padre_id": str(db_categoria.padre_id) if db_categoria.padre_id else None, "cuenta_admin_id": str(db_categoria.cuenta_admin_id), "usuario_id": str(current_user.id)})
    return db_categoria

@router.delete("/categorias/{categoria_id}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_categoria(categoria_id: UUID, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["inventario"], "eliminar", "No autorizado: eliminar")
    db_categoria = db.query(models.Categoria).filter(models.Categoria.id == categoria_id).first()
    if not db_categoria:
        raise HTTPException(status_code=404, detail="Categoría no encontrada")
    assert_catalog_entity_access(current_user, db_categoria, "categoría")
    
    # Check for associated products
    productos = db.query(models.Producto).filter(models.Producto.categoria_id == categoria_id).first()
    if productos:
        raise HTTPException(status_code=400, detail="No se puede eliminar esta categoría porque tiene productos asociados. Reasigne los productos a otra categoría primero.")
    if db.query(models.Categoria.id).filter(models.Categoria.padre_id == categoria_id).first():
        raise HTTPException(status_code=400, detail="No se puede eliminar una categoría que tiene subcategorías")
    
    db.delete(db_categoria)
    db.commit()
    background_tasks.add_task(manager.broadcast, "categoria_eliminada", {"categoria_id": str(categoria_id), "padre_id": str(db_categoria.padre_id) if db_categoria.padre_id else None, "cuenta_admin_id": str(db_categoria.cuenta_admin_id), "usuario_id": str(current_user.id)})
    return None

@router.get("/categorias", response_model=List[schemas.Categoria])
def listar_categorias(db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["inventario", "ventas"], "No autorizado: inventario")
    return filter_query_by_cuenta(db.query(models.Categoria), models.Categoria, current_user).all()

@router.get("/categorias/{categoria_id}", response_model=schemas.Categoria)
def obtener_categoria(categoria_id: UUID, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["inventario"], "No autorizado: inventario")
    categoria = db.query(models.Categoria).filter(models.Categoria.id == categoria_id).first()
    if not categoria:
        raise HTTPException(status_code=404, detail="Categoría no encontrada")
    assert_catalog_entity_access(current_user, categoria, "categoría")
    return categoria

@router.put("/categorias/{categoria_id}", response_model=schemas.Categoria)
def actualizar_categoria(categoria_id: UUID, categoria: schemas.CategoriaBase, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["inventario"], "editar", "No autorizado: editar")
    db_categoria = db.query(models.Categoria).filter(models.Categoria.id == categoria_id).first()
    if not db_categoria:
        raise HTTPException(status_code=404, detail="Categoría no encontrada")
    assert_catalog_entity_access(current_user, db_categoria, "categoría")
    
    data = categoria.model_dump(exclude_unset=True)
    data.pop('cuenta_admin_id', None)
    if 'nombre' in data:
        data['nombre'] = str(data.get('nombre') or '').strip()
    _validate_categoria_parent(
        db,
        db_categoria.cuenta_admin_id,
        data.get('padre_id', db_categoria.padre_id),
        categoria_id=categoria_id,
        nombre=data.get('nombre', db_categoria.nombre),
    )
    if 'tipo_uso' in data:
        data['tipo_uso'] = _validate_categoria_tipo_uso(data.get('tipo_uso'))
    else:
        data['tipo_uso'] = db_categoria.tipo_uso
    _apply_categoria_rules(data)
    for key, value in data.items():
        setattr(db_categoria, key, value)
    
    db.commit()
    db.refresh(db_categoria)
    background_tasks.add_task(manager.broadcast, "categoria_actualizada", {"categoria_id": str(db_categoria.id), "padre_id": str(db_categoria.padre_id) if db_categoria.padre_id else None, "cuenta_admin_id": str(db_categoria.cuenta_admin_id), "usuario_id": str(current_user.id)})
    return db_categoria

@router.post("/proveedores", response_model=schemas.Proveedor, status_code=status.HTTP_201_CREATED)
def crear_proveedor(proveedor: schemas.ProveedorCreate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["personas", "inventario"], "editar", "No autorizado: editar")
    data = proveedor.model_dump()
    data['cuenta_admin_id'] = get_target_cuenta_admin_id(current_user, data.get('cuenta_admin_id'))
    db_proveedor = models.Proveedor(**data)
    db.add(db_proveedor)
    db.commit()
    db.refresh(db_proveedor)
    background_tasks.add_task(manager.broadcast, "proveedor_creado", {"proveedor_id": str(db_proveedor.id), "usuario_id": str(current_user.id)})
    return db_proveedor

@router.get("/proveedores", response_model=List[schemas.Proveedor])
def listar_proveedores(incluir_inactivos: bool = False, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["personas", "inventario"], "No autorizado: inventario")
    query = db.query(models.Proveedor)
    query = filter_query_by_cuenta(query, models.Proveedor, current_user)
    if not incluir_inactivos:
        query = query.filter(models.Proveedor.esta_activo == True)
    return query.all()

@router.get("/proveedores/{proveedor_id}", response_model=schemas.Proveedor)
def obtener_proveedor(proveedor_id: UUID, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["personas", "inventario"], "No autorizado: inventario")
    proveedor = db.query(models.Proveedor).filter(models.Proveedor.id == proveedor_id).first()
    if not proveedor:
        raise HTTPException(status_code=404, detail="Proveedor no encontrado")
    assert_catalog_entity_access(current_user, proveedor, "proveedor")
    return proveedor

@router.put("/proveedores/{proveedor_id}", response_model=schemas.Proveedor)
def actualizar_proveedor(proveedor_id: UUID, proveedor: schemas.ProveedorUpdate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["personas", "inventario"], "editar", "No autorizado: editar")
    db_proveedor = db.query(models.Proveedor).filter(models.Proveedor.id == proveedor_id).first()
    if not db_proveedor:
        raise HTTPException(status_code=404, detail="Proveedor no encontrado")
    assert_catalog_entity_access(current_user, db_proveedor, "proveedor")

    data = proveedor.model_dump(exclude_unset=True)
    data.pop('cuenta_admin_id', None)
    for key, value in data.items():
        setattr(db_proveedor, key, value)

    db.commit()
    db.refresh(db_proveedor)
    background_tasks.add_task(manager.broadcast, "proveedor_actualizado", {"proveedor_id": str(db_proveedor.id), "usuario_id": str(current_user.id)})
    return db_proveedor

@router.delete("/proveedores/{proveedor_id}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_proveedor(proveedor_id: UUID, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["personas", "inventario"], "eliminar", "No autorizado: eliminar")
    db_proveedor = db.query(models.Proveedor).filter(models.Proveedor.id == proveedor_id).first()
    if not db_proveedor:
        raise HTTPException(status_code=404, detail="Proveedor no encontrado")
    assert_catalog_entity_access(current_user, db_proveedor, "proveedor")

    tiene_productos = db.query(models.Producto).filter(
        models.Producto.esta_activo == True,
        or_(
            models.Producto.proveedor_id == proveedor_id,
            models.Producto.proveedores_asignados.any(and_(
                models.ProductoProveedor.proveedor_id == proveedor_id,
                models.ProductoProveedor.esta_activo == True,
            )),
        ),
    ).first()
    if tiene_productos:
        raise HTTPException(status_code=400, detail="No se puede eliminar un proveedor con productos activos asociados")

    db_proveedor.esta_activo = False
    db.commit()
    background_tasks.add_task(manager.broadcast, "proveedor_eliminado", {"proveedor_id": str(proveedor_id), "usuario_id": str(current_user.id)})
    return None


@router.patch("/proveedores/{proveedor_id}/toggle-activo", response_model=schemas.Proveedor)
def toggle_activo_proveedor(proveedor_id: UUID, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["personas", "inventario"], "editar", "No autorizado: editar")
    db_proveedor = db.query(models.Proveedor).filter(models.Proveedor.id == proveedor_id).first()
    if not db_proveedor:
        raise HTTPException(status_code=404, detail="Proveedor no encontrado")
    assert_catalog_entity_access(current_user, db_proveedor, "proveedor")

    if db_proveedor.esta_activo:
        tiene_productos = db.query(models.Producto).filter(
            models.Producto.esta_activo == True,
            or_(
                models.Producto.proveedor_id == proveedor_id,
                models.Producto.proveedores_asignados.any(and_(
                    models.ProductoProveedor.proveedor_id == proveedor_id,
                    models.ProductoProveedor.esta_activo == True,
                )),
            ),
        ).first()
        if tiene_productos:
            raise HTTPException(status_code=400, detail="No se puede desactivar un proveedor con productos activos asociados")

    db_proveedor.esta_activo = not db_proveedor.esta_activo
    db.commit()
    db.refresh(db_proveedor)
    background_tasks.add_task(manager.broadcast, "proveedor_actualizado", {"proveedor_id": str(db_proveedor.id), "esta_activo": db_proveedor.esta_activo, "usuario_id": str(current_user.id)})
    return db_proveedor

@router.post("/productos", response_model=schemas.Producto, status_code=status.HTTP_201_CREATED)
def crear_producto(producto: schemas.ProductoCreate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["inventario"], "editar", "No autorizado: inventario")
    cuenta_admin_id = get_target_cuenta_admin_id(current_user, producto.cuenta_admin_id)
    existente = db.query(models.Producto).filter(models.Producto.cuenta_admin_id == cuenta_admin_id, models.Producto.codigo == producto.codigo).first()
    if existente:
        raise HTTPException(status_code=400, detail="Código de producto ya existe")
    
    data = producto.model_dump()
    componentes = data.pop('componentes_venta', [])
    proveedores = data.pop('proveedores', [])
    data['cuenta_admin_id'] = cuenta_admin_id
    assert_barcode_available(db, cuenta_admin_id, data.get('codigo'))
    _assert_producto_relaciones_cuenta(db, cuenta_admin_id, data)
    data['unidad'] = _normalizar_unidad(data.get('unidad'))
    data['unidad_venta'] = _normalizar_unidad(data.get('unidad_venta'))
    data['equivalencia_litros'] = _validate_equivalencia_litros(data.get('equivalencia_litros'))
    data['factor_conversion'] = _validate_factor_conversion(data.get('factor_conversion')) if data.get('usa_conversion') else Decimal('1')
    data['codigo_barras'] = assert_barcode_available(
        db, cuenta_admin_id, data.get('codigo_barras')
    )
    _apply_categoria_producto_rules(db, data)
    
    db_producto = models.Producto(**data)
    db.add(db_producto)
    db.flush()
    if proveedores or db_producto.proveedor_id:
        _sync_producto_proveedores(
            db,
            db_producto,
            proveedores,
            db_producto.proveedor_id,
        )
    _create_catalogo_for_producto(db, db_producto, current_user)
    _sync_componentes_venta(db, db_producto.id, componentes)
    _ensure_producto_comercial_defaults(db, db_producto)
    db.commit()
    db.refresh(db_producto)
    background_tasks.add_task(manager.broadcast, "producto_creado", {"producto_id": str(db_producto.id), "usuario_id": str(current_user.id)})
    background_tasks.add_task(manager.broadcast, "catalogo_actualizado", {"producto_id": str(db_producto.id), "usuario_id": str(current_user.id)})
    return db_producto

@router.post("/productos/importar")
def importar_productos_excel(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)):

    _require_module_action(current_user, ["inventario"], "editar", "No autorizado: editar")
    cuenta_admin_id = get_target_cuenta_admin_id(current_user, None)

    if not (file.filename or '').lower().endswith('.xlsx'):
        raise HTTPException(status_code=400, detail="El archivo debe ser .xlsx")
    if file.size and file.size > EXCEL_MAX_BYTES:
        raise HTTPException(status_code=413, detail="El Excel es demasiado grande (máx. 10 MB)")

    try:
        contents = file.file.read()
        if len(contents) > EXCEL_MAX_BYTES:
            raise HTTPException(status_code=413, detail="El Excel es demasiado grande (máx. 10 MB)")
        try:
            workbook = load_workbook(io.BytesIO(contents), data_only=True)
        except Exception:
            raise HTTPException(status_code=400, detail="No se pudo leer el archivo. Debe ser un Excel .xlsx válido.")
        # La plantilla oficial siempre importa la hoja Productos, aunque el
        # usuario haya guardado el archivo dejando otra pestaña seleccionada.
        # El fallback conserva compatibilidad con archivos antiguos de una hoja.
        sheet = workbook['Productos'] if 'Productos' in workbook.sheetnames else workbook.active

        headers = [_normalizar_header_import(cell.value) for cell in sheet[1]]
        headers_presentes = [header for header in headers if header]
        duplicados = sorted({header for header in headers_presentes if headers_presentes.count(header) > 1})
        if duplicados:
            raise HTTPException(status_code=400, detail=f"Columnas duplicadas: {', '.join(duplicados)}")
        required = ['codigo', 'nombre']
        for req in required:
            if req not in headers:
                raise HTTPException(status_code=400, detail=f"Falta la columna obligatoria: {req}")
        if sheet.max_row > 10001:
            raise HTTPException(status_code=400, detail="La plantilla admite como máximo 10.000 productos por archivo")

        resultados = []
        actualizados = []
        productos_estado_cambiado = []
        errores = []
        columnas_desconocidas = sorted(set(headers_presentes) - set(IMPORT_HEADERS))
        advertencias = ([f"Se ignoraron columnas no reconocidas: {', '.join(columnas_desconocidas)}"]
                         if columnas_desconocidas else [])
        codigos_archivo = set()

        def valor_fila(row, key):
            if key not in headers:
                return None
            idx = headers.index(key)
            if idx >= len(row) or row[idx] is None or str(row[idx]).strip() == '':
                return None
            return row[idx]

        def es_borrar(value):
            return isinstance(value, str) and value.strip().upper() == 'BORRAR'

        def numero(value, campo, *, mayor_cero=False):
            try:
                parsed = Decimal(str(value))
            except Exception:
                raise HTTPException(status_code=400, detail=f"{campo} debe ser un número válido")
            if not parsed.is_finite() or (parsed <= 0 if mayor_cero else parsed < 0):
                operador = "mayor a 0" if mayor_cero else "mayor o igual a 0"
                raise HTTPException(status_code=400, detail=f"{campo} debe ser {operador}")
            return parsed

        for row_num, row in enumerate(sheet.iter_rows(min_row=2, values_only=True), start=2):
            if not any(value is not None and str(value).strip() for value in row):
                continue

            codigo = str(valor_fila(row, 'codigo') or '').strip()
            nombre = str(valor_fila(row, 'nombre') or '').strip()
            if not codigo or not nombre:
                errores.append(f"Fila {row_num}: código o nombre vacío")
                continue
            if len(codigo) > 50 or len(nombre) > 200:
                errores.append(f"Fila {row_num}: código (máx. 50) o nombre (máx. 200) demasiado largo")
                continue
            codigo_normalizado = codigo.casefold()
            if codigo_normalizado in codigos_archivo:
                errores.append(f"Fila {row_num}: código '{codigo}' repetido en el archivo")
                continue
            codigos_archivo.add(codigo_normalizado)

            existente = db.query(models.Producto).filter(
                models.Producto.cuenta_admin_id == cuenta_admin_id,
                models.Producto.codigo == codigo,
            ).first()
            try:
                data = {'cuenta_admin_id': cuenta_admin_id}
                assert_barcode_available(
                    db,
                    cuenta_admin_id,
                    codigo,
                    producto_id=existente.id if existente else None,
                )

                categoria_valor = valor_fila(row, 'categoria')
                subcategoria_valor = valor_fila(row, 'subcategoria')
                if subcategoria_valor is not None and categoria_valor is None:
                    raise HTTPException(status_code=400, detail="subcategoría requiere una categoría")
                if categoria_valor is not None:
                    if es_borrar(categoria_valor):
                        if subcategoria_valor is not None and not es_borrar(subcategoria_valor):
                            raise HTTPException(status_code=400, detail="No se puede informar subcategoría cuando categoría es BORRAR")
                        data['categoria_id'] = None
                    else:
                        categoria_nombre = str(categoria_valor).strip()
                        categoria = db.query(models.Categoria).filter(
                            models.Categoria.cuenta_admin_id == cuenta_admin_id,
                            func.lower(func.trim(models.Categoria.nombre)) == categoria_nombre.lower(),
                            models.Categoria.padre_id.is_(None),
                        ).first()
                        if not categoria:
                            # Compatibilidad con archivos antiguos que exportaban
                            # directamente el nombre de una subcategoría.
                            categoria = db.query(models.Categoria).filter(
                                models.Categoria.cuenta_admin_id == cuenta_admin_id,
                                func.lower(func.trim(models.Categoria.nombre)) == categoria_nombre.lower(),
                            ).first()
                        if not categoria:
                            raise HTTPException(status_code=400, detail=f"categoría '{categoria_nombre}' no existe en esta cuenta")
                        data['categoria_id'] = categoria.id
                        if subcategoria_valor is not None and not es_borrar(subcategoria_valor):
                            subcategoria_nombre = str(subcategoria_valor).strip()
                            if categoria.padre_id is not None:
                                raise HTTPException(status_code=400, detail="La categoría indicada debe ser una categoría raíz")
                            subcategoria = db.query(models.Categoria).filter(
                                models.Categoria.cuenta_admin_id == cuenta_admin_id,
                                models.Categoria.padre_id == categoria.id,
                                func.lower(func.trim(models.Categoria.nombre)) == subcategoria_nombre.lower(),
                            ).first()
                            if not subcategoria:
                                raise HTTPException(status_code=400, detail=f"subcategoría '{subcategoria_nombre}' no pertenece a la categoría '{categoria_nombre}'")
                            data['categoria_id'] = subcategoria.id

                proveedor_valor = valor_fila(row, 'proveedor')
                if proveedor_valor is not None:
                    if es_borrar(proveedor_valor):
                        data['proveedor_id'] = None
                    else:
                        proveedor_nombre = str(proveedor_valor).strip()
                        proveedor = db.query(models.Proveedor).filter(
                            models.Proveedor.cuenta_admin_id == cuenta_admin_id,
                            models.Proveedor.esta_activo == True,
                            func.lower(models.Proveedor.nombre) == proveedor_nombre.lower(),
                        ).first()
                        if not proveedor:
                            raise HTTPException(status_code=400, detail=f"proveedor activo '{proveedor_nombre}' no existe en esta cuenta")
                        data['proveedor_id'] = proveedor.id

                marca_valor = valor_fila(row, 'marca')
                if marca_valor is not None:
                    marca = str(marca_valor).strip()
                    if len(marca) > 120:
                        raise HTTPException(status_code=400, detail="marca no puede superar 120 caracteres")
                    data['marca'] = marca or None

                for campo in ('precio_compra', 'precio_venta', 'stock_minimo', 'margen_minimo_porcentaje'):
                    value = valor_fila(row, campo)
                    if value is not None:
                        data[campo] = numero(value, campo)

                for campo in ('equivalencia_litros', 'precio_venta_minimo'):
                    value = valor_fila(row, campo)
                    if value is not None:
                        data[campo] = None if es_borrar(value) else numero(
                            value, campo, mayor_cero=(campo == 'equivalencia_litros')
                        )

                for campo in ('controlar_stock', 'usa_conversion', 'esta_activo'):
                    value = valor_fila(row, campo)
                    if value is not None:
                        try:
                            data[campo] = bool(_parse_bool_optional(value))
                        except HTTPException as exc:
                            raise HTTPException(status_code=400, detail=f"{campo}: {exc.detail}")

                for campo in ('unidad', 'unidad_venta'):
                    value = valor_fila(row, campo)
                    if value is not None:
                        data[campo] = _normalizar_unidad(value)

                factor = valor_fila(row, 'factor_conversion')
                if factor is not None:
                    data['factor_conversion'] = numero(factor, 'factor_conversion', mayor_cero=True)

                color = valor_fila(row, 'color')
                if color is not None:
                    color = str(color).strip().upper()
                    if len(color) != 7 or not color.startswith('#') or any(c not in '0123456789ABCDEF' for c in color[1:]):
                        raise HTTPException(status_code=400, detail="color debe usar el formato hexadecimal #RRGGBB")
                    data['color'] = color

                _assert_producto_relaciones_cuenta(db, cuenta_admin_id, data)
                controlar_stock_solicitado = data.get('controlar_stock') if 'controlar_stock' in data else None
                controlar_stock_explicito = 'controlar_stock' in data
                _apply_categoria_producto_rules(db, data, existente)
                categoria_final_id = data.get('categoria_id', existente.categoria_id if existente else None)
                categoria_final = db.query(models.Categoria).filter(models.Categoria.id == categoria_final_id).first() if categoria_final_id else None
                if controlar_stock_explicito and (not categoria_final or categoria_final.tipo_uso != 'catalizador'):
                    data['controlar_stock'] = controlar_stock_solicitado

                if 'equivalencia_litros' in data and data['equivalencia_litros'] is not None:
                    data['equivalencia_litros'] = _validate_equivalencia_litros(data['equivalencia_litros'])
                if 'factor_conversion' in data:
                    data['factor_conversion'] = _validate_factor_conversion(data['factor_conversion'])
            except HTTPException as exc:
                errores.append(f"Fila {row_num}: {exc.detail}")
                continue

            if existente:
                precio_compra_anterior = float(existente.precio_compra or 0)
                precio_venta_anterior = float(existente.precio_venta or 0)

                precios_venta_ignorados = [campo for campo in ('precio_venta', 'precio_venta_minimo') if campo in data]
                for campo in precios_venta_ignorados:
                    data.pop(campo, None)
                if precios_venta_ignorados:
                    advertencias.append(
                        f"Fila {row_num}: el precio de venta de '{codigo}' se conservó; actualícelo por sucursal y presentación desde el Centro de precios"
                    )

                if existente.catalogo_producto_id and existente.nombre != nombre:
                    advertencias.append(
                        f"Fila {row_num}: se conservó el nombre común de '{existente.codigo}'; corrígelo desde el catálogo maestro"
                    )
                else:
                    existente.nombre = nombre

                if existente.catalogo_producto_id and 'marca' in data:
                    catalogo = db.query(CatalogoProducto).filter(CatalogoProducto.id == existente.catalogo_producto_id).first()
                    if catalogo and (data['marca'] or None) != (catalogo.marca or None):
                        advertencias.append(
                            f"Fila {row_num}: se conservó la marca común de '{existente.codigo}'; corrígela desde el catálogo maestro"
                        )
                    data.pop('marca', None)

                estado_solicitado = data.pop('esta_activo', None) if 'esta_activo' in data else None
                proveedor_importado = data.get('proveedor_id') if 'proveedor_id' in data else None
                proveedor_informado = 'proveedor_id' in data
                data.pop('cuenta_admin_id', None)
                for key, value in data.items():
                    setattr(existente, key, value)
                if proveedor_informado:
                    _sync_producto_proveedores(
                        db,
                        existente,
                        ([{"proveedor_id": proveedor_importado, "es_principal": True}]
                         if proveedor_importado else []),
                        proveedor_importado,
                    )

                usa_conversion_final = bool(existente.usa_conversion)
                if not usa_conversion_final:
                    existente.unidad_venta = 'unidad'
                    existente.factor_conversion = Decimal('1')
                if estado_solicitado is not None:
                    if set_producto_activo(existente, estado_solicitado):
                        productos_estado_cambiado.append(existente)

                if precio_compra_anterior != float(existente.precio_compra or 0):
                    db.add(models.HistorialPrecio(
                        producto_id=existente.id,
                        precio_compra=existente.precio_compra,
                        precio_venta=existente.precio_venta,
                        usuario_id=current_user.id,
                    ))
                actualizados.append(codigo)
            else:
                data.setdefault('categoria_id', None)
                data.setdefault('proveedor_id', None)
                data.setdefault('precio_compra', Decimal('0'))
                data.setdefault('precio_venta', Decimal('0'))
                data.setdefault('stock_minimo', Decimal('0'))
                data.setdefault('unidad', 'unidad')
                data.setdefault('equivalencia_litros', None)
                data.setdefault('usa_conversion', False)
                data.setdefault('unidad_venta', 'unidad')
                data.setdefault('factor_conversion', Decimal('1'))
                data.setdefault('controlar_stock', True)
                data.setdefault('color', '#E8000E')
                data.setdefault('precio_venta_minimo', None)
                data.setdefault('margen_minimo_porcentaje', Decimal('0'))
                esta_activo = data.pop('esta_activo', True)
                if not data['usa_conversion']:
                    data['unidad_venta'] = 'unidad'
                    data['factor_conversion'] = Decimal('1')
                nuevo = models.Producto(
                    codigo=codigo,
                    nombre=nombre,
                    esta_activo=esta_activo,
                    **data,
                )
                db.add(nuevo)
                db.flush()
                if nuevo.proveedor_id:
                    _sync_producto_proveedores(
                        db,
                        nuevo,
                        [{"proveedor_id": nuevo.proveedor_id, "es_principal": True}],
                        nuevo.proveedor_id,
                    )
                _create_catalogo_for_producto(db, nuevo, current_user)
                _ensure_producto_comercial_defaults(db, nuevo)

                if (nuevo.precio_compra != 0) or (nuevo.precio_venta != 0):
                    db.add(models.HistorialPrecio(
                        producto_id=nuevo.id,
                        precio_compra=nuevo.precio_compra,
                        precio_venta=nuevo.precio_venta,
                        usuario_id=current_user.id,
                    ))
                resultados.append(codigo)
        
        db.commit()
        background_tasks.add_task(manager.broadcast, "productos_importados", {"creados": len(resultados), "actualizados": len(actualizados), "usuario_id": str(current_user.id)})
        for target in (False, True):
            cambiados = [p for p in productos_estado_cambiado if bool(p.esta_activo) is target]
            if cambiados:
                programar_eventos_estado_producto(background_tasks, cambiados, target, current_user.id)
        if actualizados:
            background_tasks.add_task(manager.broadcast, "precios_actualizados", {"tipo": "importacion", "usuario_id": str(current_user.id)})

        return {
            "success": True,
            "creados": len(resultados),
            "actualizados": len(actualizados),
            "errores": errores[:50],
            "advertencias": advertencias[:50],
            "total_errores": len(errores),
            "total_advertencias": len(advertencias),
        }

    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error procesando archivo: {str(e)}")

def _escribir_encabezados_import(ws, columns=None):
    """Fila 1 con las columnas de IMPORT_COLUMNS.

    Las obligatorias van en rojo, las opcionales en azul; cada celda lleva un
    comentario que explica qué poner y si es obligatoria u opcional.
    """
    columns = columns or IMPORT_COLUMNS
    header_font = Font(bold=True, color="FFFFFF")
    fill_obligatoria = PatternFill(start_color="DC2626", end_color="DC2626", fill_type="solid")
    fill_opcional = PatternFill(start_color="2563EB", end_color="2563EB", fill_type="solid")
    header_align = Alignment(horizontal="center", vertical="center")

    for col, meta in enumerate(columns, 1):
        cell = ws.cell(row=1, column=col, value=meta['key'])
        cell.font = header_font
        cell.fill = fill_obligatoria if meta['obligatoria'] else fill_opcional
        cell.alignment = header_align
        etiqueta = "OBLIGATORIA" if meta['obligatoria'] else "OPCIONAL"
        cell.comment = Comment(f"[{etiqueta}] {meta['tipo']}. {meta['desc']}", "Ferretería Unión")
        ws.column_dimensions[get_column_letter(col)].width = 22

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(columns))}1"
    ws.row_dimensions[1].height = 30
    ws.sheet_properties.tabColor = "2563EB"
    _agregar_validaciones_import(ws, columns)


def _agregar_validaciones_import(ws, columns=None):
    """Agrega controles de Excel sin sustituir las validaciones del backend."""
    columns = columns or IMPORT_COLUMNS
    posiciones = {meta['key']: idx for idx, meta in enumerate(columns, 1)}

    def agregar(keys, validation):
        keys = [key for key in keys if key in posiciones]
        if not keys:
            return
        ws.add_data_validation(validation)
        for key in keys:
            letra = get_column_letter(posiciones[key])
            validation.add(f"{letra}2:{letra}10001")

    booleanos = DataValidation(type="list", formula1='"true,false"', allow_blank=True)
    booleanos.error = "Use true o false"
    booleanos.errorTitle = "Valor inválido"
    booleanos.showErrorMessage = True
    agregar(('controlar_stock', 'usa_conversion', 'esta_activo'), booleanos)

    unidades = DataValidation(type="list", formula1='"unidad,litro,kilogramo,metro"', allow_blank=True)
    unidades.error = "Use unidad, litro, kilogramo o metro"
    unidades.errorTitle = "Unidad inválida"
    unidades.showErrorMessage = True
    agregar(('unidad', 'unidad_venta'), unidades)

    no_negativos = DataValidation(
        type="decimal", operator="greaterThanOrEqual", formula1="0", allow_blank=True
    )
    no_negativos.error = "Ingrese un número mayor o igual a 0"
    no_negativos.errorTitle = "Número inválido"
    no_negativos.showErrorMessage = True
    agregar(('precio_compra', 'precio_venta', 'stock_minimo', 'margen_minimo_porcentaje'), no_negativos)

    factor_positivo = DataValidation(type="decimal", operator="greaterThan", formula1="0", allow_blank=True)
    factor_positivo.error = "Ingrese un número mayor a 0"
    factor_positivo.errorTitle = "Factor inválido"
    factor_positivo.showErrorMessage = True
    agregar(('factor_conversion',), factor_positivo)


def _agregar_hoja_instrucciones(wb, columns=None):
    columns = columns or IMPORT_COLUMNS
    ws = wb.create_sheet("Instrucciones")
    ws.column_dimensions['A'].width = 26
    ws.column_dimensions['B'].width = 14
    ws.column_dimensions['C'].width = 24
    ws.column_dimensions['D'].width = 90
    titulo = ws.cell(row=1, column=1, value="Cómo llenar la plantilla de productos")
    titulo.font = Font(bold=True, size=13)
    for col, texto in enumerate(["Columna", "Requerida", "Tipo de dato", "Regla"], 1):
        c = ws.cell(row=3, column=col, value=texto)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill(start_color="111827", end_color="111827", fill_type="solid")
    for i, meta in enumerate(columns, start=4):
        ws.cell(row=i, column=1, value=meta['key'])
        tipo = ws.cell(row=i, column=2, value="Sí" if meta['obligatoria'] else "No")
        if meta['obligatoria']:
            tipo.font = Font(bold=True, color="DC2626")
        ws.cell(row=i, column=3, value=meta['tipo'])
        ws.cell(row=i, column=4, value=meta['desc'])
    campos_borrables = [
        key for key in ('categoria', 'subcategoria', 'proveedor', 'equivalencia_litros', 'precio_venta_minimo')
        if any(meta['key'] == key for meta in columns)
    ]
    nota_row = len(columns) + 6
    for j, linea in enumerate([
        "REGLAS GENERALES",
        "• Encabezado ROJO = obligatorio. Encabezado AZUL = opcional.",
        "• Llene únicamente la hoja 'Productos'. Las demás hojas son informativas.",
        "• codigo y nombre deben existir en cada fila. El código identifica al producto dentro de la cuenta.",
        "• Si el código ya existe, se actualiza; si no existe, se crea.",
        "• En actualizaciones, toda celda opcional vacía conserva el valor actual.",
        f"• Para quitar {', '.join(campos_borrables)} escriba BORRAR.",
        "• categoria debe ser una raíz existente; subcategoria debe pertenecer a esa categoría. Un valor desconocido rechaza solamente esa fila.",
        "• Los números inválidos o negativos rechazan la fila; nunca se convierten silenciosamente en 0.",
        "• No incluya stock físico: las existencias se cargan mediante compras, entradas, ajustes o conteos para preservar FIFO y trazabilidad.",
        "• esta_activo=false desactiva el producto sin borrar stock ni historial.",
        "• Las filas con error no se importan. Las demás filas válidas sí se guardan.",
        "• Máximo 10.000 productos y 10 MB por archivo .xlsx.",
    ]):
        celda = ws.cell(row=nota_row + j, column=1, value=linea)
        if j == 0:
            celda.font = Font(bold=True, color="FFFFFF")
            celda.fill = PatternFill(start_color="111827", end_color="111827", fill_type="solid")


def _agregar_hoja_listas(wb, categorias, subcategorias=None, proveedores=None):
    # Conserva la firma antigua (categorias, proveedores) para plantillas y
    # consumidores internos que todavía no conocen la columna subcategoria.
    formato_legacy = proveedores is None
    if formato_legacy:
        proveedores = subcategorias or []
        subcategorias = []
    ws = wb.create_sheet("Listas de la cuenta")
    encabezados = (
        ("Categorías disponibles", "Proveedores activos", "Booleanos", "Unidades")
        if formato_legacy else
        ("Categorías disponibles", "Proveedores activos", "Subcategorías disponibles (Categoría / Subcategoría)", "Booleanos", "Unidades")
    )
    for col, texto in enumerate(encabezados, 1):
        celda = ws.cell(row=1, column=col, value=texto)
        celda.font = Font(bold=True, color="FFFFFF")
        celda.fill = PatternFill(start_color="374151", end_color="374151", fill_type="solid")
        ws.column_dimensions[get_column_letter(col)].width = 32
    for row, nombre in enumerate(categorias, 2):
        ws.cell(row=row, column=1, value=nombre)
    for row, nombre in enumerate(proveedores, 2):
        ws.cell(row=row, column=2, value=nombre)
    if not formato_legacy:
        for row, nombre in enumerate(subcategorias, 2):
            ws.cell(row=row, column=3, value=nombre)
    for row, value in enumerate(("true", "false"), 2):
        ws.cell(row=row, column=3 if formato_legacy else 4, value=value)
    for row, value in enumerate(("unidad", "litro", "kilogramo", "metro"), 2):
        ws.cell(row=row, column=4 if formato_legacy else 5, value=value)
    ws.freeze_panes = "A2"


def _listas_plantilla_productos(db: Session, current_user: Usuario):
    categorias = filter_query_by_cuenta(
        db.query(models.Categoria), models.Categoria, current_user
    ).order_by(models.Categoria.nombre.asc()).all()
    proveedores = filter_query_by_cuenta(
        db.query(models.Proveedor), models.Proveedor, current_user
    ).filter(models.Proveedor.esta_activo == True).order_by(models.Proveedor.nombre.asc()).all()
    raices = [item.nombre for item in categorias if item.padre_id is None]
    subcategorias = [f"{item.padre.nombre} / {item.nombre}" for item in categorias if item.padre_id and item.padre]
    return raices, subcategorias, [item.nombre for item in proveedores]


@router.get("/productos/plantilla")
def descargar_plantilla(db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_perm(current_user, "inventario", "No autorizado: inventario")
    wb = Workbook()
    ws = wb.active
    ws.title = "Productos"

    _escribir_encabezados_import(ws, SIMPLE_IMPORT_COLUMNS)
    _agregar_hoja_instrucciones(wb, SIMPLE_IMPORT_COLUMNS)
    categorias, subcategorias, proveedores = _listas_plantilla_productos(db, current_user)
    _agregar_hoja_listas(wb, categorias, subcategorias, proveedores)

    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)

    return StreamingResponse(
        buffer,
        media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        headers={'Content-Disposition': 'attachment; filename=plantilla_productos.xlsx'}
    )


@router.post("/productos/{producto_id}/generar-barras")
def generar_codigo_barras(producto_id: UUID, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["inventario"], "editar", "No autorizado: editar")

    producto = db.query(models.Producto).filter(models.Producto.id == producto_id).first()
    if not producto:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    _assert_producto_access(current_user, producto)
    if not producto.codigo:
        raise HTTPException(status_code=400, detail="El producto no tiene código interno asignado")

    if producto.codigo_barras:
        return {"codigo_barras": producto.codigo_barras}

    producto.codigo_barras = assert_barcode_available(
        db,
        producto.cuenta_admin_id,
        producto.codigo,
        producto_id=producto.id,
    )
    db.commit()
    background_tasks.add_task(manager.broadcast, "producto_actualizado", {"producto_id": str(producto.id), "usuario_id": str(current_user.id)})
    return {"codigo_barras": producto.codigo_barras}


@router.get("/productos/exportar")
def exportar_productos_excel(db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["inventario", "ventas"], "No autorizado: inventario")

    wb = Workbook()
    ws = wb.active
    ws.title = "Productos"

    _escribir_encabezados_import(ws)

    productos_query = db.query(models.Producto).options(
        joinedload(models.Producto.categoria),
        joinedload(models.Producto.proveedor),
        joinedload(models.Producto.catalogo_producto),
    )
    productos = _filter_productos_for_user(productos_query, current_user).order_by(models.Producto.nombre.asc()).all()

    for row_idx, p in enumerate(productos, 2):
        values = [
            p.codigo,
            p.nombre,
            p.proveedor.nombre if getattr(p, 'proveedor', None) else '',
            p.categoria.padre.nombre if p.categoria and p.categoria.padre else (p.categoria.nombre if p.categoria else ''),
            p.categoria.nombre if p.categoria and p.categoria.padre else '',
            p.marca or (p.catalogo_producto.marca if p.catalogo_producto else ''),
            float(p.precio_compra or 0),
            float(p.precio_venta or 0),
            float(p.stock_minimo or 0),
            bool(p.controlar_stock),
            p.unidad or '',
            float(p.equivalencia_litros) if p.equivalencia_litros is not None else '',
            bool(p.usa_conversion),
            p.unidad_venta or 'unidad',
            float(p.factor_conversion or 1),
            p.color or '#E8000E',
            float(p.precio_venta_minimo) if p.precio_venta_minimo is not None else '',
            float(p.margen_minimo_porcentaje or 0),
            bool(p.esta_activo),
        ]
        for col_idx, value in enumerate(values, 1):
            ws.cell(row=row_idx, column=col_idx, value=value)

    _agregar_hoja_instrucciones(wb)
    categorias, subcategorias, proveedores = _listas_plantilla_productos(db, current_user)
    _agregar_hoja_listas(wb, categorias, subcategorias, proveedores)

    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)

    return StreamingResponse(
        buffer,
        media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        headers={'Content-Disposition': 'attachment; filename=productos.xlsx'}
    )

@router.get("/productos", response_model=List[schemas.Producto])
def listar_productos(
    skip: int = Query(0, ge=0),
    limit: int = Query(500, ge=1, le=500),
    incluir_inactivos: bool = False,
    solo_inactivos: bool = False,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["inventario", "ventas"], "No autorizado: inventario")
    query = db.query(models.Producto).options(
        joinedload(models.Producto.catalogo_producto),
        joinedload(models.Producto.categoria),
        joinedload(models.Producto.proveedores_asignados).joinedload(models.ProductoProveedor.proveedor),
        joinedload(models.Producto.componentes_venta).joinedload(models.ProductoComponenteVenta.producto_componente),
    )
    if solo_inactivos:
        query = query.filter(models.Producto.esta_activo == False)
    elif not incluir_inactivos:
        query = query.filter(models.Producto.esta_activo == True)
    return _filter_productos_for_user(query, current_user).order_by(
        models.Producto.creado_en.desc(), models.Producto.id.desc()
    ).offset(skip).limit(limit).all()

@router.get("/productos/{producto_id}", response_model=schemas.Producto)
def obtener_producto(producto_id: UUID, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["inventario"], "No autorizado: inventario")
    producto = db.query(models.Producto).options(
        joinedload(models.Producto.catalogo_producto),
        joinedload(models.Producto.proveedores_asignados).joinedload(models.ProductoProveedor.proveedor),
        joinedload(models.Producto.componentes_venta).joinedload(models.ProductoComponenteVenta.producto_componente)
    ).filter(models.Producto.id == producto_id).first()
    if not producto:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    _assert_producto_access(current_user, producto)
    return producto

@router.post("/productos/{producto_id}/imagen")
def subir_imagen_producto(
    producto_id: UUID,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_module_action(current_user, ["inventario"], "editar", "No autorizado: editar")
    producto = db.query(models.Producto).filter(models.Producto.id == producto_id).first()
    if not producto:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    _assert_producto_access(current_user, producto)
    catalogo = None
    if producto.catalogo_producto_id:
        catalogo = db.query(CatalogoProducto).filter(CatalogoProducto.id == producto.catalogo_producto_id).first()
        if not is_superadmin(current_user):
            raise HTTPException(status_code=403, detail="La imagen pertenece al catálogo común y solo la administra superadmin")
    
    if file.content_type not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(status_code=400, detail="Solo se permiten imágenes JPG, PNG o WebP")

    header = file.file.read(32)
    file.file.seek(0)
    ext = detect_image_extension(header, file.content_type)
    if ext not in ALLOWED_IMAGE_TYPES.values():
        raise HTTPException(status_code=400, detail="El archivo no parece ser una imagen válida")

    # Guardado atómico y URL versionada: evita archivos parcialmente escritos y
    # que el navegador sirva una imagen antigua desde caché.
    payload = file.file.read(IMAGE_MAX_BYTES + 1)
    if len(payload) > IMAGE_MAX_BYTES:
        raise HTTPException(status_code=413, detail="La imagen es demasiado grande (máx. 5 MB)")
    payload, ext = normalize_product_image(payload)
    imagen_url = content_addressed_image_url(payload, ext)
    previous_urls = {producto.imagen_url}
    if catalogo:
        previous_urls.update(
            row.imagen_url for row in db.query(models.Producto.imagen_url).filter(
                models.Producto.catalogo_producto_id == catalogo.id
            ).all()
        )
        previous_urls.add(catalogo.imagen_url)
    lock_image_urls(db, [imagen_url, *previous_urls])
    store_product_image(payload, ext)
    producto.imagen_url = imagen_url
    if catalogo:
        catalogo.imagen_url = imagen_url
        vinculados = db.query(models.Producto).filter(
            models.Producto.catalogo_producto_id == producto.catalogo_producto_id,
            models.Producto.id != producto.id,
        ).all()
        for vinculado in vinculados:
            vinculado.imagen_url = imagen_url
    db.commit()
    # Una versión previa sólo se elimina si ningún producto ni catálogo la usa.
    try:
        cleanup_unreferenced_images(db, previous_urls - {imagen_url})
        db.commit()
    except Exception:
        db.rollback()
    background_tasks.add_task(manager.broadcast, "producto_actualizado", {"producto_id": str(producto.id), "usuario_id": str(current_user.id)})
    
    return {"imagen_url": imagen_url}


@router.put("/productos/{producto_id}/imagen-existente")
def asignar_imagen_existente_producto(
    producto_id: UUID,
    payload: schemas.ProductoImagenExistenteRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    """Reutiliza una imagen de la biblioteca aplicando las reglas del catálogo común."""
    _require_module_action(current_user, ["inventario"], "editar", "No autorizado: editar")
    producto = db.query(models.Producto).filter(models.Producto.id == producto_id).first()
    if not producto:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    _assert_producto_access(current_user, producto)

    catalogo = None
    if producto.catalogo_producto_id:
        catalogo = db.query(CatalogoProducto).filter(
            CatalogoProducto.id == producto.catalogo_producto_id
        ).first()
        puede_editar_pendiente = bool(
            catalogo
            and catalogo.estado == "pendiente"
            and catalogo.creado_por_cuenta_id == producto.cuenta_admin_id
        )
        if not is_superadmin(current_user) and not puede_editar_pendiente:
            raise HTTPException(
                status_code=403,
                detail="La imagen pertenece al catálogo común y requiere revisión del superadmin",
            )

    image_url = (payload.imagen_url or "").strip() or None
    if image_url:
        if not is_reusable_product_image_url(image_url):
            raise HTTPException(status_code=400, detail="La imagen ya no está disponible en la biblioteca")
        catalog_reference = db.query(CatalogoProducto.id).filter(
            CatalogoProducto.imagen_url == image_url,
            CatalogoProducto.esta_activo == True,
            CatalogoProducto.estado != "inactivo",
        ).first()
        product_reference_query = db.query(models.Producto.id).filter(
            models.Producto.imagen_url == image_url
        )
        if not is_superadmin(current_user):
            product_reference_query = product_reference_query.filter(
                models.Producto.cuenta_admin_id == require_user_cuenta_admin(current_user)
            )
        if not catalog_reference and not product_reference_query.first():
            raise HTTPException(status_code=404, detail="La imagen no está disponible en tu biblioteca")

    previous_urls = {producto.imagen_url}
    if catalogo:
        previous_urls.update(
            row.imagen_url for row in db.query(models.Producto.imagen_url).filter(
                models.Producto.catalogo_producto_id == catalogo.id
            ).all()
        )
        previous_urls.add(catalogo.imagen_url)
    lock_image_urls(db, [image_url, *previous_urls])
    producto.imagen_url = image_url
    if catalogo:
        catalogo.imagen_url = image_url
        db.query(models.Producto).filter(
            models.Producto.catalogo_producto_id == catalogo.id,
            models.Producto.id != producto.id,
        ).update({models.Producto.imagen_url: image_url}, synchronize_session=False)
    db.commit()
    try:
        cleanup_unreferenced_images(db, previous_urls - {image_url})
        db.commit()
    except Exception:
        db.rollback()
    background_tasks.add_task(
        manager.broadcast,
        "producto_actualizado",
        {"producto_id": str(producto.id), "usuario_id": str(current_user.id)},
    )
    return {"imagen_url": image_url}

@router.put("/productos/{producto_id}", response_model=schemas.Producto)
def actualizar_producto(producto_id: UUID, producto: schemas.ProductoUpdate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["inventario"], "editar", "No autorizado: editar")
    db_producto = db.query(models.Producto).filter(models.Producto.id == producto_id).first()
    if not db_producto:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    _assert_producto_access(current_user, db_producto)
    
    # Guardar en historial si cambia precio
    data = producto.model_dump(exclude_unset=True)
    componentes = data.pop('componentes_venta', None)
    proveedores = data.pop('proveedores', None)
    proveedor_principal_informado = 'proveedor_id' in data
    proveedor_principal_id = data.pop('proveedor_id', None) if proveedor_principal_informado else db_producto.proveedor_id
    estado_solicitado = data.pop('esta_activo', None)
    data.pop('cuenta_admin_id', None)
    campos_precio_legacy = [campo for campo in ('precio_venta', 'precio_venta_minimo') if campo in data]
    if campos_precio_legacy:
        raise HTTPException(
            status_code=409,
            detail="El precio de venta se administra por sucursal y presentación desde el Centro de precios",
        )
    if db_producto.catalogo_producto_id:
        if 'nombre' in data and data['nombre'] != db_producto.nombre:
            raise HTTPException(status_code=409, detail="El nombre es común. Solicita la corrección desde el catálogo maestro")
        if 'marca' in data:
            catalogo = db.query(CatalogoProducto).filter(CatalogoProducto.id == db_producto.catalogo_producto_id).first()
            if catalogo and (data['marca'] or None) != (catalogo.marca or None):
                raise HTTPException(status_code=409, detail="La marca es común. Actualízala desde el catálogo maestro")
            data.pop('marca', None)
        if 'imagen_url' in data and data['imagen_url'] != db_producto.imagen_url:
            raise HTTPException(status_code=409, detail="La imagen es común. Actualízala desde el catálogo maestro")
        data.pop('nombre', None)
        data.pop('imagen_url', None)
    if 'codigo' in data:
        existente = db.query(models.Producto).filter(
            models.Producto.cuenta_admin_id == db_producto.cuenta_admin_id,
            models.Producto.codigo == data['codigo'],
            models.Producto.id != producto_id,
        ).first()
        if existente:
            raise HTTPException(status_code=400, detail="Código de producto ya existe")
        assert_barcode_available(
            db,
            db_producto.cuenta_admin_id,
            data['codigo'],
            producto_id=db_producto.id,
        )
    if 'codigo_barras' in data:
        data['codigo_barras'] = assert_barcode_available(
            db,
            db_producto.cuenta_admin_id,
            data.get('codigo_barras'),
            producto_id=db_producto.id,
        )
    relation_data = {
        'categoria_id': data.get('categoria_id', db_producto.categoria_id),
        'proveedor_id': proveedor_principal_id,
    }
    _assert_producto_relaciones_cuenta(db, db_producto.cuenta_admin_id, relation_data)
    if 'unidad' in data:
        data['unidad'] = _normalizar_unidad(data.get('unidad'))
    if 'unidad_venta' in data:
        data['unidad_venta'] = _normalizar_unidad(data.get('unidad_venta'))
    if 'equivalencia_litros' in data:
        data['equivalencia_litros'] = _validate_equivalencia_litros(data.get('equivalencia_litros'))
    if 'factor_conversion' in data:
        data['factor_conversion'] = _validate_factor_conversion(data.get('factor_conversion'))

    _apply_categoria_producto_rules(db, data, db_producto)
    if 'precio_venta' in data and data['precio_venta'] != db_producto.precio_venta:
        historial = models.HistorialPrecio(
            producto_id=producto_id,
            precio_venta=data['precio_venta'],
            precio_compra=data.get('precio_compra', db_producto.precio_compra),
            usuario_id=current_user.id
        )
        db.add(historial)
    elif 'precio_compra' in data and data['precio_compra'] != db_producto.precio_compra:
        historial = models.HistorialPrecio(
            producto_id=producto_id,
            precio_venta=db_producto.precio_venta,
            precio_compra=data['precio_compra'],
            usuario_id=current_user.id
        )
        db.add(historial)
    
    for key, value in data.items():
        setattr(db_producto, key, value)
    if proveedores is not None or proveedor_principal_informado:
        asignaciones = proveedores
        if asignaciones is None:
            asignaciones = ([{"proveedor_id": proveedor_principal_id, "es_principal": True}]
                            if proveedor_principal_id else [])
        _sync_producto_proveedores(
            db,
            db_producto,
            asignaciones,
            proveedor_principal_id,
        )
    estado_cambiado = (
        estado_solicitado is not None
        and set_producto_activo(db_producto, estado_solicitado)
    )
    _sync_componentes_venta(db, producto_id, componentes)
    db.commit()
    db.refresh(db_producto)
    background_tasks.add_task(manager.broadcast, "producto_actualizado", {"producto_id": str(db_producto.id), "usuario_id": str(current_user.id)})
    if estado_cambiado:
        programar_eventos_estado_producto(
            background_tasks, [db_producto], bool(db_producto.esta_activo), current_user.id
        )
    if 'precio_venta' in data or 'precio_compra' in data or 'precio_venta_minimo' in data or 'margen_minimo_porcentaje' in data:
        background_tasks.add_task(manager.broadcast, "precios_actualizados", {"tipo": "producto", "producto_id": str(db_producto.id), "usuario_id": str(current_user.id)})
    return db_producto

@router.patch("/productos/estado", response_model=schemas.ProductoEstadoBulkResponse)
def cambiar_estado_productos(
    payload: schemas.ProductoEstadoBulkRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    """Activa o desactiva productos sin alterar su stock ni historial."""
    _require_module_action(current_user, ["inventario"], "editar", "No autorizado: editar")

    ids = list(dict.fromkeys(payload.producto_ids))
    if not ids:
        raise HTTPException(status_code=400, detail="No se enviaron productos")
    if len(ids) > 1000:
        raise HTTPException(status_code=400, detail="Máximo 1000 productos por operación")

    target = payload.esta_activo
    productos = _filter_productos_for_user(
        db.query(models.Producto).filter(models.Producto.id.in_(ids)), current_user
    ).all()
    encontrados = {p.id: p for p in productos}

    omitidos: list[dict] = []
    productos_cambiados: list[models.Producto] = []

    for pid in ids:
        producto = encontrados.get(pid)
        if not producto:
            omitidos.append({"id": pid, "codigo": None, "nombre": None, "motivo": "No encontrado en esta cuenta"})
            continue
        if set_producto_activo(producto, target):
            productos_cambiados.append(producto)

    if productos_cambiados:
        db.commit()
        programar_eventos_estado_producto(
            background_tasks, productos_cambiados, target, current_user.id
        )
    else:
        db.rollback()

    return {"actualizados": len(productos_cambiados), "esta_activo": target, "omitidos": omitidos}


@router.get("/sugerencia-pedido", response_model=schemas.SugerenciaPedidoResponse)
def sugerencia_pedido(
    almacen_id: Optional[UUID] = None,
    proveedor_ids: List[UUID] = Query(default=[]),
    factor: float = 2.0,
    incluir_sin_proveedor: bool = True,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    """Sugerencia de pedido a proveedores en base a las alertas de stock.

    Toma los productos cuyo stock disponible está en o por debajo del mínimo y
    propone una cantidad a pedir para reponer hasta `stock_minimo * factor`,
    agrupando por proveedor asignado al producto.
    """
    _require_any_perm(current_user, ["inventario"], "No autorizado: inventario")
    cuenta_admin_id = get_target_cuenta_admin_id(current_user, None)

    allowed = get_allowed_almacen_ids(db, current_user)
    if almacen_id:
        assert_almacen_access(db, current_user, almacen_id)
        almacen_ids = [almacen_id]
    else:
        almacen_ids = list(allowed)

    factor = max(1.0, min(float(factor or 2.0), 10.0))

    if not almacen_ids:
        return schemas.SugerenciaPedidoResponse(
            generado_en=utc_now(), almacen_id=almacen_id, factor=factor,
            total_general_bs=0.0, grupos=[],
        )

    # Conservamos el stock por almacén: el mínimo se evalúa por ubicación física,
    # no contra una suma que pueda ocultar faltantes de otro almacén.
    stock_rows = (
        db.query(models.Stock.producto_id, models.Stock.almacen_id, models.Stock.cantidad)
        .filter(models.Stock.almacen_id.in_(almacen_ids))
        .all()
    )
    stock_por_almacen = {
        (pid, aid): Decimal(str(cant or 0)) for pid, aid, cant in stock_rows
    }
    almacenes_con_stock: dict[UUID, list[UUID]] = {}
    for pid, aid, _ in stock_rows:
        almacenes_con_stock.setdefault(pid, []).append(aid)

    prod_q = (
        db.query(models.Producto)
        .options(
            joinedload(models.Producto.proveedor),
            joinedload(models.Producto.categoria),
            joinedload(models.Producto.catalogo_producto),
        )
        .filter(models.Producto.cuenta_admin_id == cuenta_admin_id)
        .filter(models.Producto.esta_activo == True)
        .filter(models.Producto.controlar_stock == True)
        .filter(models.Producto.stock_minimo > 0)
    )
    if proveedor_ids:
        prod_q = prod_q.filter(models.Producto.proveedor_id.in_(proveedor_ids))
    elif not incluir_sin_proveedor:
        prod_q = prod_q.filter(models.Producto.proveedor_id.isnot(None))
    productos = prod_q.all()
    producto_ids = [p.id for p in productos]
    reservas_por_almacen = stock_reservado_por_producto_almacen(
        db,
        almacen_ids=almacen_ids,
        producto_ids=producto_ids,
    )

    # Último precio de compra conocido por producto (movimiento de entrada más reciente).
    ultimos_precios: dict = {}
    prod_ids = producto_ids
    if prod_ids:
        rows = db.execute(text(
            "SELECT DISTINCT ON (producto_id) producto_id, precio_compra "
            "FROM movimientos_stock "
            "WHERE tipo = 'entrada' AND precio_compra IS NOT NULL AND producto_id = ANY(:ids) "
            "ORDER BY producto_id, creado_en DESC"
        ), {"ids": prod_ids}).fetchall()
        ultimos_precios = {r[0]: Decimal(str(r[1])) for r in rows}

    grupos_map: dict = {}
    for p in productos:
        minimo = Decimal(str(p.stock_minimo or 0))
        objetivo = minimo * Decimal(str(factor))
        # En vista global evaluamos los almacenes donde el producto realmente
        # tiene un registro. Si aún no existe en ninguno, lo sugerimos una sola vez.
        scopes = [almacen_id] if almacen_id else list(dict.fromkeys(almacenes_con_stock.get(p.id) or almacen_ids[:1]))
        stock_actual = sum((stock_por_almacen.get((p.id, aid), Decimal("0")) for aid in scopes), Decimal("0"))
        reservado = sum((reservas_por_almacen.get((p.id, aid), Decimal("0")) for aid in scopes), Decimal("0"))
        disponible = stock_actual - reservado
        sugerida = Decimal("0")
        faltante = Decimal("0")
        for aid in scopes:
            fisico_almacen = stock_por_almacen.get((p.id, aid), Decimal("0"))
            reservado_almacen = reservas_por_almacen.get((p.id, aid), Decimal("0"))
            disponible_almacen = fisico_almacen - reservado_almacen
            if disponible_almacen <= minimo:
                sugerida += max(objetivo - disponible_almacen, Decimal("0"))
                faltante += max(minimo - disponible_almacen, Decimal("0"))
        if sugerida <= 0:
            continue
        sugerida = sugerida.quantize(Decimal("1"), rounding=ROUND_CEILING)  # redondear hacia arriba
        precio = ultimos_precios.get(p.id) or Decimal(str(p.precio_compra or 0))
        subtotal = (sugerida * precio).quantize(Decimal("0.01"))

        key = str(p.proveedor_id) if p.proveedor_id else "__sin__"
        grp = grupos_map.get(key)
        if grp is None:
            grp = {
                "proveedor_id": p.proveedor_id,
                "proveedor_nombre": p.proveedor.nombre if p.proveedor else "Sin proveedor",
                "items": [],
            }
            grupos_map[key] = grp
        grp["items"].append(schemas.SugerenciaPedidoItem(
            producto_id=p.id,
            producto_codigo=p.codigo,
            producto_nombre=p.catalogo_producto.nombre if p.catalogo_producto else p.nombre,
            categoria_id=p.categoria_id,
            categoria_nombre=p.categoria.nombre if p.categoria else None,
            categoria_padre_id=p.categoria.padre_id if p.categoria and p.categoria.padre else None,
            categoria_padre_nombre=p.categoria.padre.nombre if p.categoria and p.categoria.padre else None,
            marca=(p.catalogo_producto.marca if p.catalogo_producto and p.catalogo_producto.marca else p.marca),
            unidad=p.unidad or "unidad",
            stock_actual=float(stock_actual),
            reservado=float(round(reservado, 6)),
            disponible=float(round(disponible, 6)),
            stock_minimo=float(minimo),
            faltante=float(round(faltante, 3)),
            cantidad_sugerida=float(sugerida),
            precio_estimado=float(precio),
            subtotal_estimado=float(subtotal),
        ))

    grupos = []
    total_general = 0.0
    for grp in grupos_map.values():
        if not grp["items"]:
            continue
        total_grp = round(sum(i.subtotal_estimado for i in grp["items"]), 2)
        total_general += total_grp
        grupos.append(schemas.SugerenciaPedidoGrupo(
            proveedor_id=grp["proveedor_id"],
            proveedor_nombre=grp["proveedor_nombre"],
            total_items=len(grp["items"]),
            total_estimado_bs=total_grp,
            items=sorted(grp["items"], key=lambda i: i.producto_nombre.lower()),
        ))
    grupos.sort(key=lambda g: (g.proveedor_id is None, g.proveedor_nombre.lower()))

    return schemas.SugerenciaPedidoResponse(
        generado_en=utc_now(),
        almacen_id=almacen_id,
        factor=factor,
        total_general_bs=round(total_general, 2),
        grupos=grupos,
    )


@router.delete("/productos/{producto_id}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_producto(producto_id: UUID, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["inventario"], "eliminar", "No autorizado: eliminar")
    db_producto = db.query(models.Producto).filter(models.Producto.id == producto_id).first()
    if not db_producto:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    _assert_producto_access(current_user, db_producto)

    # Validación 1: Verificar stock existente (bloqueo duro)
    stocks = db.query(models.Stock).filter(models.Stock.producto_id == producto_id).all()
    stock_total = sum(float(s.cantidad) for s in stocks)
    if stock_total > 0:
        raise HTTPException(
            status_code=400,
            detail="No se puede desactivar un producto con stock existente. Ajuste el stock a 0 antes de proceder."
        )

    # Validación 2: Verificar si hay historial
    tiene_movimientos = db.query(models.MovimientoStock).filter(models.MovimientoStock.producto_id == producto_id).first()
    tiene_transferencias = db.query(models.DetalleTransferencia).filter(models.DetalleTransferencia.producto_id == producto_id).first()
    tiene_historial_precios = db.query(models.HistorialPrecio).filter(models.HistorialPrecio.producto_id == producto_id).first()

    # Si hay cualquier tipo de historial → Soft Delete
    if tiene_movimientos or tiene_transferencias or tiene_historial_precios:
        set_producto_activo(db_producto, False)
        db.commit()
        programar_eventos_estado_producto(background_tasks, [db_producto], False, current_user.id)
        background_tasks.add_task(manager.broadcast, "producto_eliminado", {"producto_id": str(producto_id), "usuario_id": str(current_user.id)})
        return None

    # Si no hay historial → Hard Delete (producto creado por error)
    for stock in stocks:
        db.delete(stock)
    db.delete(db_producto)
    db.commit()
    background_tasks.add_task(manager.broadcast, "producto_eliminado", {"producto_id": str(producto_id), "usuario_id": str(current_user.id)})
    return None


@router.post("/productos/{producto_id}/presentaciones", response_model=schemas.ProductoPresentacion, status_code=status.HTTP_201_CREATED)
def crear_presentacion_producto(producto_id: UUID, data: schemas.ProductoPresentacionCreate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["inventario"], "editar", "No autorizado: presentaciones")
    producto = db.query(models.Producto).filter(models.Producto.id == producto_id).first()
    if not producto:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    _assert_producto_access(current_user, producto)
    factor = Decimal(str(data.factor_unidad_base))
    if factor <= 0:
        raise HTTPException(status_code=400, detail="factor_unidad_base debe ser mayor a cero")
    if data.es_base and factor != Decimal("1"):
        raise HTTPException(status_code=400, detail="La presentación base debe tener factor_unidad_base = 1")
    values = data.model_dump()
    values["producto_id"] = producto.id
    values["cuenta_admin_id"] = producto.cuenta_admin_id
    values["codigo_barras"] = assert_barcode_available(
        db,
        producto.cuenta_admin_id,
        values.get("codigo_barras"),
        producto_id=producto.id,
        target="presentation",
    )
    presentacion = models.ProductoPresentacion(**values)
    db.add(presentacion)
    db.commit()
    db.refresh(presentacion)
    background_tasks.add_task(
        manager.broadcast_cuenta,
        str(producto.cuenta_admin_id),
        "catalogo_actualizado",
        {"producto_id": str(producto.id), "presentacion_id": str(presentacion.id), "usuario_id": str(current_user.id)},
    )
    return presentacion


@router.get("/productos/{producto_id}/presentaciones", response_model=list[schemas.ProductoPresentacion])
def listar_presentaciones_producto(producto_id: UUID, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_perm(current_user, "inventario", "No autorizado: inventario")
    producto = db.query(models.Producto).filter(models.Producto.id == producto_id).first()
    if not producto:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    _assert_producto_access(current_user, producto)
    return db.query(models.ProductoPresentacion).filter(models.ProductoPresentacion.producto_id == producto_id).order_by(models.ProductoPresentacion.orden_visual.asc(), models.ProductoPresentacion.nombre.asc()).all()


@router.put("/productos/{producto_id}/presentaciones/{presentacion_id}", response_model=schemas.ProductoPresentacion)
def actualizar_presentacion_producto(producto_id: UUID, presentacion_id: UUID, data: schemas.ProductoPresentacionUpdate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["inventario"], "editar", "No autorizado: presentaciones")
    producto = db.query(models.Producto).filter(models.Producto.id == producto_id).first()
    presentacion = db.query(models.ProductoPresentacion).filter(models.ProductoPresentacion.id == presentacion_id, models.ProductoPresentacion.producto_id == producto_id).first()
    if not producto or not presentacion:
        raise HTTPException(status_code=404, detail="Presentación no encontrada")
    _assert_producto_access(current_user, producto)
    values = data.model_dump(exclude_unset=True)
    if "factor_unidad_base" in values:
        factor = Decimal(str(values["factor_unidad_base"]))
        if factor <= 0:
            raise HTTPException(status_code=400, detail="factor_unidad_base debe ser mayor a cero")
        values["factor_unidad_base"] = factor
    next_es_base = values.get("es_base", presentacion.es_base)
    next_activa = values.get("esta_activo", presentacion.esta_activo)
    next_factor = Decimal(str(values.get("factor_unidad_base", presentacion.factor_unidad_base)))
    if next_es_base and next_factor != Decimal("1"):
        raise HTTPException(status_code=400, detail="La presentación base debe tener factor_unidad_base = 1")
    if presentacion.es_base and presentacion.esta_activo and next_activa is False:
        otra_base = db.query(models.ProductoPresentacion).filter(
            models.ProductoPresentacion.producto_id == producto_id,
            models.ProductoPresentacion.id != presentacion_id,
            models.ProductoPresentacion.es_base == True,
            models.ProductoPresentacion.esta_activo == True,
        ).first()
        if not otra_base:
            raise HTTPException(status_code=400, detail="El producto debe conservar una presentación base activa")
    if "codigo_barras" in values or (not presentacion.esta_activo and next_activa):
        values["codigo_barras"] = assert_barcode_available(
            db,
            producto.cuenta_admin_id,
            values.get("codigo_barras", presentacion.codigo_barras),
            producto_id=producto.id,
            presentacion_id=presentacion.id,
            target="presentation",
        )
    for key, value in values.items():
        setattr(presentacion, key, value)
    db.commit()
    db.refresh(presentacion)
    background_tasks.add_task(
        manager.broadcast_cuenta,
        str(producto.cuenta_admin_id),
        "catalogo_actualizado",
        {"producto_id": str(producto.id), "presentacion_id": str(presentacion.id), "usuario_id": str(current_user.id)},
    )
    return presentacion


@router.get("/productos/{producto_id}/comercial")
def obtener_configuracion_comercial_producto(producto_id: UUID, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_perm(current_user, "inventario", "No autorizado: inventario")
    producto = db.query(models.Producto).filter(models.Producto.id == producto_id).first()
    if not producto:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    _assert_producto_access(current_user, producto)
    sucursales = db.query(models.Sucursal).filter(models.Sucursal.cuenta_admin_id == producto.cuenta_admin_id, models.Sucursal.esta_activo == True).order_by(models.Sucursal.nombre.asc()).all()
    presentaciones = db.query(models.ProductoPresentacion).filter(models.ProductoPresentacion.producto_id == producto_id).order_by(models.ProductoPresentacion.orden_visual.asc(), models.ProductoPresentacion.nombre.asc()).all()
    rels = db.query(models.SucursalProducto).filter(models.SucursalProducto.producto_id == producto_id).all()
    precios = db.query(models.SucursalPresentacionPrecio).filter(models.SucursalPresentacionPrecio.presentacion_id.in_([p.id for p in presentaciones] or [uuid4()])).all()
    return {
        "producto_id": str(producto.id),
        "unidad_base": producto.unidad or "unidad",
        "sucursales": [{"id": str(s.id), "nombre": s.nombre, "esta_activo": s.esta_activo} for s in sucursales],
        "presentaciones": [schemas.ProductoPresentacion.model_validate(p).model_dump(mode="json") for p in presentaciones],
        "sucursal_productos": [schemas.SucursalProducto.model_validate(r).model_dump(mode="json") for r in rels],
        "precios": [schemas.SucursalPresentacionPrecio.model_validate(p).model_dump(mode="json") for p in precios],
    }


@router.post("/sucursal-productos", response_model=schemas.SucursalProducto, status_code=status.HTTP_201_CREATED)
def configurar_sucursal_producto(data: schemas.SucursalProductoCreate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["inventario"], "editar", "No autorizado: sucursal productos")
    sucursal = db.query(models.Sucursal).filter(models.Sucursal.id == data.sucursal_id).first()
    producto = db.query(models.Producto).filter(models.Producto.id == data.producto_id).first()
    if not sucursal or not producto or sucursal.cuenta_admin_id != producto.cuenta_admin_id:
        raise HTTPException(status_code=400, detail="Sucursal y producto deben pertenecer a la misma cuenta")
    assert_sucursal_access(current_user, sucursal.id)
    _assert_producto_access(current_user, producto)
    rel = db.query(models.SucursalProducto).filter(models.SucursalProducto.sucursal_id == sucursal.id, models.SucursalProducto.producto_id == producto.id).first()
    if not rel:
        rel = models.SucursalProducto(sucursal_id=sucursal.id, producto_id=producto.id, cuenta_admin_id=producto.cuenta_admin_id)
        db.add(rel)
    rel.esta_habilitado_venta = data.esta_habilitado_venta
    db.commit()
    db.refresh(rel)
    background_tasks.add_task(
        manager.broadcast_cuenta,
        str(producto.cuenta_admin_id),
        "catalogo_actualizado",
        {"producto_id": str(producto.id), "sucursal_id": str(sucursal.id), "usuario_id": str(current_user.id)},
    )
    return rel


@router.post("/sucursal-presentacion-precios", response_model=schemas.SucursalPresentacionPrecio, status_code=status.HTTP_201_CREATED)
def configurar_precio_presentacion(data: schemas.SucursalPresentacionPrecioCreate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["inventario"], "editar", "No autorizado: precios")
    sucursal = db.query(models.Sucursal).filter(models.Sucursal.id == data.sucursal_id).first()
    presentacion = db.query(models.ProductoPresentacion).filter(models.ProductoPresentacion.id == data.presentacion_id).first()
    if not sucursal or not presentacion or sucursal.cuenta_admin_id != presentacion.cuenta_admin_id:
        raise HTTPException(status_code=400, detail="Sucursal y presentación deben pertenecer a la misma cuenta")
    assert_sucursal_access(current_user, sucursal.id)
    assert_cuenta_admin_access(current_user, presentacion.cuenta_admin_id)
    if not presentacion.esta_activo or not presentacion.permite_venta:
        raise HTTPException(status_code=409, detail="La presentación no está disponible para venta")
    precio, _ = _guardar_precio_presentacion(
        db,
        sucursal=sucursal,
        presentacion=presentacion,
        precio_venta=data.precio_venta,
        precio_minimo=data.precio_minimo,
        esta_activo=data.esta_activo,
        usuario_id=current_user.id,
        origen="presentaciones",
    )
    db.commit()
    db.refresh(precio)
    evento = {"tipo": "presentacion", "presentacion_ids": [str(presentacion.id)], "sucursal_ids": [str(sucursal.id)], "usuario_id": str(current_user.id)}
    background_tasks.add_task(manager.broadcast_cuenta, str(presentacion.cuenta_admin_id), "precios_actualizados", evento)
    background_tasks.add_task(manager.broadcast_cuenta, str(presentacion.cuenta_admin_id), "catalogo_actualizado", evento)
    return precio


@router.post("/productos/actualizar-precios")
def actualizar_precios_batch(
    data: schemas.ActualizarPreciosRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_module_action(current_user, ["inventario"], "editar", "No autorizado: editar")
    pct = Decimal(str(data.aplicar_porcentaje or 0))
    actualizados = 0
    errores = []

    if not data.items:
        raise HTTPException(status_code=400, detail="No hay precios para actualizar")
    if len(data.items) > 500:
        raise HTTPException(status_code=400, detail="No se pueden actualizar más de 500 productos por operación")
    producto_ids = [item.producto_id for item in data.items]
    if len(set(producto_ids)) != len(producto_ids):
        raise HTTPException(status_code=400, detail="Hay productos repetidos en la operación")
    productos_query = db.query(models.Producto).filter(models.Producto.id.in_(producto_ids)).with_for_update()
    productos = _filter_productos_for_user(productos_query, current_user).all()
    productos_map = {p.id: p for p in productos}

    for item in data.items:
        p = productos_map.get(item.producto_id)
        if not p:
            errores.append(f"Producto {item.producto_id} no encontrado")
            continue

        old_compra = Decimal(str(p.precio_compra or 0))
        old_venta = Decimal(str(p.precio_venta or 0))
        if item.precio_compra is not None:
            p.precio_compra = _centro_precio_decimal(item.precio_compra, "Precio de compra")
        if item.margen_minimo_porcentaje is not None:
            margen = Decimal(str(item.margen_minimo_porcentaje))
            if margen < 0:
                raise HTTPException(status_code=400, detail="El margen mínimo no puede ser negativo")
            p.margen_minimo_porcentaje = margen.quantize(Decimal("0.01"))

        actualizar_venta = item.precio_venta is not None or pct != 0
        actualizar_minimo = 'precio_venta_minimo' in item.model_fields_set
        if actualizar_venta or actualizar_minimo:
            base = db.query(models.ProductoPresentacion).filter(
                models.ProductoPresentacion.producto_id == p.id,
                models.ProductoPresentacion.es_base == True,
                models.ProductoPresentacion.esta_activo == True,
            ).first()
            if not base:
                raise HTTPException(status_code=409, detail=f"'{p.nombre}' no tiene una presentación base activa")
            sucursales = db.query(models.Sucursal).filter(
                models.Sucursal.cuenta_admin_id == p.cuenta_admin_id,
                models.Sucursal.esta_activo == True,
            ).all()
            factor_porcentaje = Decimal("1") + pct / Decimal("100")
            if factor_porcentaje < 0:
                raise HTTPException(status_code=400, detail="El porcentaje no puede reducir el precio por debajo de cero")
            for sucursal in sucursales:
                actual = db.query(models.SucursalPresentacionPrecio).filter(
                    models.SucursalPresentacionPrecio.sucursal_id == sucursal.id,
                    models.SucursalPresentacionPrecio.presentacion_id == base.id,
                ).first()
                venta_base = Decimal(str(item.precio_venta if item.precio_venta is not None else (actual.precio_venta if actual else p.precio_venta or 0)))
                venta = (venta_base * factor_porcentaje).quantize(Decimal("0.01")) if pct != 0 else venta_base
                minimo = actual.precio_minimo if actual else None
                if actualizar_minimo:
                    minimo = item.precio_venta_minimo
                    if minimo is not None and pct != 0:
                        minimo = (Decimal(str(minimo)) * factor_porcentaje).quantize(Decimal("0.01"))
                _guardar_precio_presentacion(
                    db,
                    sucursal=sucursal,
                    presentacion=base,
                    precio_venta=venta,
                    precio_minimo=minimo,
                    esta_activo=bool(actual.esta_activo) if actual else venta > 0,
                    usuario_id=current_user.id,
                    origen="batch_legacy",
                )

        if Decimal(str(p.precio_compra or 0)) != old_compra:
            db.add(models.HistorialPrecio(
                producto_id=p.id,
                precio_compra=p.precio_compra,
                precio_venta=old_venta,
                usuario_id=current_user.id,
            ))
        actualizados += 1

    db.commit()
    cuenta_ids = sorted({str(p.cuenta_admin_id) for p in productos})
    evento = {"tipo": "batch", "actualizados": actualizados, "usuario_id": str(current_user.id)}
    for cuenta_id in cuenta_ids:
        background_tasks.add_task(manager.broadcast_cuenta, cuenta_id, "precios_actualizados", evento)
        background_tasks.add_task(manager.broadcast_cuenta, cuenta_id, "producto_actualizado", evento)
    return {"actualizados": actualizados, "errores": errores}


def _centro_precio_decimal(value, label: str, *, nullable: bool = False) -> Decimal | None:
    if value is None and nullable:
        return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise HTTPException(status_code=400, detail=f"{label} no es válido")
    if not number.is_finite() or number < 0 or number >= Decimal("10000000000"):
        raise HTTPException(status_code=400, detail=f"{label} debe estar entre 0 y 9.999.999.999,99")
    return number.quantize(Decimal("0.01"))


def _guardar_precio_presentacion(
    db: Session,
    *,
    sucursal: models.Sucursal,
    presentacion: models.ProductoPresentacion,
    precio_venta,
    precio_minimo,
    esta_activo: bool,
    usuario_id: UUID | None,
    origen: str,
) -> tuple[models.SucursalPresentacionPrecio, bool]:
    """Único punto de escritura del precio comercial canónico."""
    venta = _centro_precio_decimal(precio_venta, "Precio de venta")
    minimo = _centro_precio_decimal(precio_minimo, "Precio mínimo", nullable=True)
    activo = bool(esta_activo)
    if activo and venta <= 0:
        raise HTTPException(status_code=400, detail="Un precio activo debe ser mayor a cero")
    if minimo is not None and minimo > venta:
        raise HTTPException(status_code=400, detail="El precio mínimo no puede superar el precio de venta")

    precio = db.query(models.SucursalPresentacionPrecio).filter(
        models.SucursalPresentacionPrecio.sucursal_id == sucursal.id,
        models.SucursalPresentacionPrecio.presentacion_id == presentacion.id,
    ).with_for_update().first()
    anterior_venta = Decimal(str(precio.precio_venta)) if precio else None
    anterior_minimo = Decimal(str(precio.precio_minimo)) if precio and precio.precio_minimo is not None else None
    anterior_activo = bool(precio.esta_activo) if precio else None
    cambiado = (
        precio is None
        or anterior_venta != venta
        or anterior_minimo != minimo
        or anterior_activo != activo
    )
    if not precio:
        precio = models.SucursalPresentacionPrecio(
            sucursal_id=sucursal.id,
            presentacion_id=presentacion.id,
            cuenta_admin_id=presentacion.cuenta_admin_id,
        )
        db.add(precio)
    precio.precio_venta = venta
    precio.precio_minimo = minimo
    precio.esta_activo = activo
    if cambiado:
        db.add(models.HistorialPrecioPresentacion(
            cuenta_admin_id=presentacion.cuenta_admin_id,
            sucursal_id=sucursal.id,
            presentacion_id=presentacion.id,
            precio_venta_anterior=anterior_venta,
            precio_venta_nuevo=venta,
            precio_minimo_anterior=anterior_minimo,
            precio_minimo_nuevo=minimo,
            activo_anterior=anterior_activo,
            activo_nuevo=activo,
            origen=(origen or "manual")[:30],
            usuario_id=usuario_id,
        ))
    return precio, cambiado


def _actualizar_precio_venta_desde_operacion(
    db: Session,
    *,
    almacen: models.Almacen,
    presentacion: models.ProductoPresentacion,
    precio_venta,
    precio_minimo=None,
    actualizar_minimo: bool = False,
    usuario_id: UUID | None,
    origen: str,
) -> bool:
    sucursal = db.query(models.Sucursal).filter(models.Sucursal.id == almacen.sucursal_id).first()
    if not sucursal:
        raise HTTPException(status_code=409, detail="El almacén no tiene una sucursal válida")
    actual = db.query(models.SucursalPresentacionPrecio).filter(
        models.SucursalPresentacionPrecio.sucursal_id == sucursal.id,
        models.SucursalPresentacionPrecio.presentacion_id == presentacion.id,
    ).first()
    _, cambiado = _guardar_precio_presentacion(
        db,
        sucursal=sucursal,
        presentacion=presentacion,
        precio_venta=precio_venta,
        precio_minimo=precio_minimo if actualizar_minimo else (actual.precio_minimo if actual else None),
        esta_activo=Decimal(str(precio_venta or 0)) > 0,
        usuario_id=usuario_id,
        origen=origen,
    )
    return cambiado


def _costos_vigentes_sucursal(
    db: Session,
    sucursal: models.Sucursal,
    producto_ids: set[UUID],
) -> dict[UUID, dict[str, Decimal | None]]:
    """Calcula costos vivos desde las capas FIFO que pertenecen a la sucursal."""
    if not producto_ids:
        return {}

    capas = (
        db.query(
            models.LoteItem.producto_id,
            models.LoteItem.cantidad_restante,
            models.LoteItem.costo_unitario,
            models.Lote.creado_en,
            models.LoteItem.id,
        )
        .join(models.Lote, models.Lote.id == models.LoteItem.lote_id)
        .join(models.Almacen, models.Almacen.id == models.Lote.almacen_id)
        .outerjoin(models.MovimientoStock, models.MovimientoStock.id == models.Lote.movimiento_id)
        .filter(
            models.LoteItem.producto_id.in_(producto_ids),
            models.Almacen.sucursal_id == sucursal.id,
            models.Almacen.cuenta_admin_id == sucursal.cuenta_admin_id,
            models.Lote.esta_activo == True,
            or_(models.Lote.movimiento_id.is_(None), models.MovimientoStock.id.is_(None), models.MovimientoStock.anulado == False),
        )
        .order_by(
            models.LoteItem.producto_id.asc(),
            models.Lote.creado_en.asc(),
            models.LoteItem.id.asc(),
        )
        .all()
    )

    acumulados: dict[UUID, dict[str, Decimal | None]] = {}
    for producto_id, cantidad_restante, costo_unitario, _, _ in capas:
        cantidad = Decimal(str(cantidad_restante or 0))
        costo = Decimal(str(costo_unitario or 0))
        datos = acumulados.setdefault(producto_id, {
            "cantidad": Decimal("0"),
            "valor": Decimal("0"),
            "fifo": None,
            "ultimo": None,
            "maximo": None,
        })
        # La consulta está ordenada cronológicamente: siempre conservamos el
        # último costo histórico, aunque la capa ya se haya agotado.
        datos["ultimo"] = costo
        if cantidad <= 0:
            continue
        datos["cantidad"] = Decimal(str(datos["cantidad"] or 0)) + cantidad
        datos["valor"] = Decimal(str(datos["valor"] or 0)) + cantidad * costo
        if datos["fifo"] is None:
            datos["fifo"] = costo
        if datos["maximo"] is None or costo > Decimal(str(datos["maximo"])):
            datos["maximo"] = costo

    resultado: dict[UUID, dict[str, Decimal | None]] = {}
    for producto_id, datos in acumulados.items():
        cantidad = Decimal(str(datos["cantidad"] or 0))
        valor = Decimal(str(datos["valor"] or 0))
        promedio = (valor / cantidad).quantize(Decimal("0.01")) if cantidad > 0 else None
        resultado[producto_id] = {
            "promedio": promedio,
            "fifo": datos["fifo"],
            "ultimo": datos["ultimo"],
            "maximo": datos["maximo"],
        }
    return resultado


def _politica_precio_sugerido(db: Session) -> tuple[Decimal, Decimal, str]:
    claves = {
        "MARGEN_MINIMO_GLOBAL_PORCENTAJE",
        "MARGEN_OBJETIVO_GLOBAL_PORCENTAJE",
        "REDONDEO_PRECIO_SUGERIDO",
    }
    valores = {
        row.clave: row.valor or ""
        for row in db.query(ConfiguracionSistema).filter(ConfiguracionSistema.clave.in_(claves)).all()
    }
    try:
        margen_minimo = max(Decimal("0"), Decimal(valores.get("MARGEN_MINIMO_GLOBAL_PORCENTAJE") or "0"))
    except InvalidOperation:
        margen_minimo = Decimal("0")
    try:
        margen_objetivo = max(Decimal("0"), Decimal(valores.get("MARGEN_OBJETIVO_GLOBAL_PORCENTAJE") or "0"))
    except InvalidOperation:
        margen_objetivo = Decimal("0")
    redondeo = valores.get("REDONDEO_PRECIO_SUGERIDO") or "centavos"
    if redondeo not in {"centavos", "entero", "cincuenta", "noventa"}:
        redondeo = "centavos"
    return margen_minimo, margen_objetivo, redondeo


def _redondear_precio_sugerido(value: Decimal, regla: str) -> Decimal:
    if regla == "entero":
        return value.quantize(Decimal("1"), rounding=ROUND_CEILING).quantize(Decimal("0.01"))
    if regla == "cincuenta":
        return ((value * Decimal("2")).quantize(Decimal("1"), rounding=ROUND_CEILING) / Decimal("2")).quantize(Decimal("0.01"))
    if regla == "noventa":
        return ((value - Decimal("0.90")).quantize(Decimal("1"), rounding=ROUND_CEILING) + Decimal("0.90")).quantize(Decimal("0.01"))
    return value.quantize(Decimal("0.01"), rounding=ROUND_CEILING)


@router.get("/precios/centro")
def listar_centro_precios(
    sucursal_id: UUID,
    q: str | None = None,
    categoria_id: UUID | None = None,
    proveedor_id: UUID | None = None,
    marca: str | None = None,
    estado: str = "todos",
    grupo_id: UUID | None = None,
    ordenar_por: str = "producto",
    orden: str = "asc",
    pagina: int = Query(1, ge=1),
    por_pagina: int = Query(50, ge=10, le=200),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_perm(current_user, "inventario", "No autorizado: precios")
    sucursal = db.query(models.Sucursal).filter(models.Sucursal.id == sucursal_id).first()
    if not sucursal:
        raise HTTPException(status_code=404, detail="Sucursal no encontrada")
    assert_sucursal_record_access(current_user, sucursal)

    grupo_activo = None
    presentacion_ids_grupo: list[UUID] | None = None
    if grupo_id is not None:
        grupo_activo = db.query(models.GrupoPrecio).filter(
            models.GrupoPrecio.id == grupo_id, models.GrupoPrecio.cuenta_admin_id == sucursal.cuenta_admin_id
        ).first()
        if not grupo_activo:
            raise HTTPException(status_code=404, detail="Grupo no encontrado")
        presentacion_ids_grupo = [
            row[0] for row in db.query(models.GrupoPrecioItem.presentacion_id).filter(
                models.GrupoPrecioItem.grupo_id == grupo_activo.id
            ).all()
        ]

    query = db.query(
        models.Producto,
        models.ProductoPresentacion,
        models.SucursalPresentacionPrecio,
        models.SucursalProducto,
    ).options(
        joinedload(models.Producto.catalogo_producto),
        joinedload(models.Producto.proveedor),
        joinedload(models.Producto.categoria),
    ).join(
        models.ProductoPresentacion,
        models.ProductoPresentacion.producto_id == models.Producto.id,
    ).outerjoin(
        models.SucursalPresentacionPrecio,
        (models.SucursalPresentacionPrecio.presentacion_id == models.ProductoPresentacion.id)
        & (models.SucursalPresentacionPrecio.sucursal_id == sucursal.id),
    ).outerjoin(
        models.SucursalProducto,
        (models.SucursalProducto.producto_id == models.Producto.id)
        & (models.SucursalProducto.sucursal_id == sucursal.id),
    ).filter(
        models.Producto.cuenta_admin_id == sucursal.cuenta_admin_id,
        models.Producto.esta_activo == True,
        models.ProductoPresentacion.esta_activo == True,
        models.ProductoPresentacion.permite_venta == True,
    )
    search = (q or "").strip()
    if grupo_activo is not None:
        # Un grupo es una lista curada a propósito -- se ve completo, sin
        # mezclarse con filtros de categoría/proveedor/marca/búsqueda/estado
        # que podrían dejar fuera a algún miembro.
        query = query.filter(models.ProductoPresentacion.id.in_(presentacion_ids_grupo or []))
    else:
        if categoria_id:
            query = query.filter(models.Producto.categoria_id == categoria_id)
        if proveedor_id:
            query = query.filter(or_(
                models.Producto.proveedor_id == proveedor_id,
                models.Producto.proveedores_asignados.any(and_(
                    models.ProductoProveedor.proveedor_id == proveedor_id,
                    models.ProductoProveedor.esta_activo == True,
                )),
            ))
        marca_filter = (marca or "").strip()
        if marca_filter:
            query = query.filter(or_(
                func.unaccent(func.lower(models.Producto.marca)) == func.unaccent(func.lower(marca_filter)),
                models.Producto.catalogo_producto.has(
                    func.unaccent(func.lower(CatalogoProducto.marca)) == func.unaccent(func.lower(marca_filter))
                ),
            ))
        if search:
            terminos = search_terms(search)
            if terminos:
                query = query.filter(and_(*[
                    or_(
                        contains_text_without_accents(models.Producto.nombre, termino),
                        contains_text_without_accents(models.Producto.codigo, termino),
                        contains_text_without_accents(models.Producto.marca, termino),
                        models.Producto.catalogo_producto.has(or_(
                            contains_text_without_accents(CatalogoProducto.nombre, termino),
                            contains_text_without_accents(CatalogoProducto.marca, termino),
                        )),
                        contains_text_without_accents(models.ProductoPresentacion.nombre, termino),
                        contains_text_without_accents(models.ProductoPresentacion.codigo_barras, termino),
                    )
                    for termino in terminos
                ]))

    resultados = query.all()
    costos_sucursal = _costos_vigentes_sucursal(
        db,
        sucursal,
        {producto.id for producto, _, _, _ in resultados},
    )
    margen_minimo_global, margen_objetivo_global, redondeo_sugerido = _politica_precio_sugerido(db)

    rows = []
    for producto, presentacion, precio, sucursal_producto in resultados:
        costo_promedio_global_base = Decimal(str(producto.precio_compra or 0))
        costos_base = costos_sucursal.get(producto.id, {})
        costo_promedio_base = costos_base.get("promedio")
        costo_fifo_base = costos_base.get("fifo")
        costo_ultimo_base = costos_base.get("ultimo")
        costo_maximo_base = costos_base.get("maximo")
        candidatos_referencia = [
            Decimal(str(valor))
            for valor in (costo_promedio_base, costo_ultimo_base)
            if valor is not None
        ]
        costo_referencia_base = max(candidatos_referencia) if candidatos_referencia else costo_promedio_global_base
        if costo_promedio_base is not None:
            costo_referencia_origen = "mayor_promedio_ultimo"
        elif costo_ultimo_base is not None:
            costo_referencia_origen = "ultimo_historico"
        else:
            costo_referencia_origen = "promedio_global"
        factor = Decimal(str(presentacion.factor_unidad_base or 1))
        convertir = lambda valor: (Decimal(str(valor)) * factor).quantize(Decimal("0.01")) if valor is not None else None
        costo = convertir(costo_referencia_base) or Decimal("0")
        costo_promedio_global = convertir(costo_promedio_global_base) or Decimal("0")
        costo_promedio_sucursal = convertir(costo_promedio_base)
        costo_fifo = convertir(costo_fifo_base)
        costo_ultimo = convertir(costo_ultimo_base)
        costo_maximo = convertir(costo_maximo_base)
        venta = Decimal(str(precio.precio_venta if precio else 0))
        minimo = Decimal(str(precio.precio_minimo)) if precio and precio.precio_minimo is not None else None
        margen = ((venta - costo) / costo * Decimal("100")).quantize(Decimal("0.01")) if costo > 0 else None
        margen_producto = Decimal(str(producto.margen_minimo_porcentaje or 0))
        margen_minimo = margen_producto if margen_producto > 0 else margen_minimo_global
        margen_objetivo = max(margen_objetivo_global, margen_minimo)
        minimo_margen = (costo * (Decimal("1") + margen_minimo / Decimal("100"))).quantize(Decimal("0.01")) if margen_minimo > 0 else Decimal("0")
        precio_sugerido_sin_redondeo = costo * (Decimal("1") + margen_objetivo / Decimal("100"))
        precio_sugerido = _redondear_precio_sugerido(
            max(precio_sugerido_sin_redondeo, minimo or Decimal("0")),
            redondeo_sugerido,
        )
        habilitado = bool(sucursal_producto and sucursal_producto.esta_habilitado_venta)
        activo = bool(precio and precio.esta_activo)
        sin_precio = precio is None or venta <= 0
        bajo_costo = venta > 0 and costo > 0 and venta < costo
        margen_bajo = venta > 0 and costo > 0 and margen_minimo > 0 and margen is not None and margen < margen_minimo
        rows.append({
            "producto_id": str(producto.id),
            "producto_codigo": producto.codigo,
            "producto_nombre": producto.catalogo_producto.nombre if producto.catalogo_producto else producto.nombre,
            "categoria_id": str(producto.categoria_id) if producto.categoria_id else None,
            "categoria_nombre": producto.categoria.nombre if producto.categoria else None,
            "categoria_padre_id": str(producto.categoria.padre_id) if producto.categoria and producto.categoria.padre_id else None,
            "categoria_padre_nombre": producto.categoria.padre.nombre if producto.categoria and producto.categoria.padre else None,
            "proveedor_id": str(producto.proveedor_id) if producto.proveedor_id else None,
            "proveedor_nombre": producto.proveedor.nombre if producto.proveedor else None,
            "marca": producto.catalogo_producto.marca if producto.catalogo_producto and producto.catalogo_producto.marca else producto.marca,
            "presentacion_id": str(presentacion.id),
            "presentacion_nombre": presentacion.nombre,
            "presentacion_factor": float(factor),
            "es_base": bool(presentacion.es_base),
            "costo": float(costo),
            "costo_promedio_global": float(costo_promedio_global),
            "costo_promedio_sucursal": float(costo_promedio_sucursal) if costo_promedio_sucursal is not None else None,
            "costo_fifo": float(costo_fifo) if costo_fifo is not None else None,
            "costo_ultimo": float(costo_ultimo) if costo_ultimo is not None else None,
            "costo_maximo_vigente": float(costo_maximo) if costo_maximo is not None else None,
            "costo_referencia_origen": costo_referencia_origen,
            "precio_venta": float(venta),
            "precio_minimo": float(minimo) if minimo is not None else None,
            "margen_actual": float(margen) if margen is not None else None,
            "margen_minimo": float(margen_minimo),
            "margen_objetivo": float(margen_objetivo),
            "redondeo_sugerido": redondeo_sugerido,
            "precio_sugerido_venta": float(precio_sugerido),
            "precio_sugerido_minimo": float(max(minimo_margen, minimo or Decimal("0"))),
            "esta_activo": activo,
            "producto_habilitado": habilitado,
            "tiene_precio": precio is not None,
            "actualizado_en": to_local_iso(precio.actualizado_en) if precio and precio.actualizado_en else None,
            "sin_precio": sin_precio,
            "bajo_costo": bajo_costo,
            "margen_bajo": margen_bajo,
        })

    resumen = {
        "total": len(rows),
        "sin_precio": sum(1 for row in rows if row["sin_precio"]),
        "bajo_costo": sum(1 for row in rows if row["bajo_costo"]),
        "margen_bajo": sum(1 for row in rows if row["margen_bajo"]),
        "no_disponibles": sum(1 for row in rows if not row["esta_activo"] or not row["producto_habilitado"]),
    }
    filtros_estado = {
        "sin_precio": lambda row: row["sin_precio"],
        "bajo_costo": lambda row: row["bajo_costo"],
        "margen_bajo": lambda row: row["margen_bajo"],
        "no_disponibles": lambda row: not row["esta_activo"] or not row["producto_habilitado"],
    }
    if estado not in {"todos", *filtros_estado.keys()}:
        raise HTTPException(status_code=400, detail="Filtro de estado no válido")
    if estado != "todos" and grupo_activo is None:
        rows = [row for row in rows if filtros_estado[estado](row)]

    sort_keys = {
        "producto": lambda row: (row["producto_nombre"].lower(), row["presentacion_nombre"].lower()),
        "costo": lambda row: row["costo"],
        "precio": lambda row: row["precio_venta"],
        "margen": lambda row: row["margen_actual"] if row["margen_actual"] is not None else -10**12,
    }
    if ordenar_por not in sort_keys:
        raise HTTPException(status_code=400, detail="Orden no válido")
    rows.sort(key=sort_keys[ordenar_por], reverse=orden.lower() == "desc")
    if search and grupo_activo is None and ordenar_por == "producto":
        # Mantener paginación server-side y priorizar resultados relevantes antes
        # del orden alfabético estable de productos/presentaciones.
        rows.sort(key=lambda row: search_relevance(search, [
            [row["producto_codigo"]],
            [row["producto_nombre"], row["presentacion_nombre"]],
            [row["marca"], row["proveedor_nombre"]],
        ]))
    total_filtrado = len(rows)
    # Un grupo es una lista chica y curada a propósito -- se devuelve completo,
    # sin paginar, para que "aplicar a todo el grupo" no deje afuera a nadie.
    items = rows if grupo_activo is not None else rows[(pagina - 1) * por_pagina:(pagina - 1) * por_pagina + por_pagina]
    return {
        "sucursal": {"id": str(sucursal.id), "nombre": sucursal.nombre},
        "politica_sugerencia": {
            "margen_minimo_global": float(margen_minimo_global),
            "margen_objetivo_global": float(margen_objetivo_global),
            "redondeo": redondeo_sugerido,
        },
        "resumen": resumen,
        "total": total_filtrado,
        "pagina": pagina,
        "por_pagina": por_pagina,
        "grupo_activo": {"id": str(grupo_activo.id), "nombre": grupo_activo.nombre} if grupo_activo is not None else None,
        "items": items,
    }


@router.get("/precios/centro/lotes")
def listar_lotes_centro_precios(
    sucursal_id: UUID,
    producto_id: UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    """Expone las capas de costo del producto en los almacenes de una sucursal."""
    _require_perm(current_user, "inventario", "No autorizado: precios")
    sucursal = db.query(models.Sucursal).filter(models.Sucursal.id == sucursal_id).first()
    if not sucursal:
        raise HTTPException(status_code=404, detail="Sucursal no encontrada")
    assert_sucursal_record_access(current_user, sucursal)

    producto = db.query(models.Producto).filter(models.Producto.id == producto_id).first()
    if not producto:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    assert_cuenta_admin_access(current_user, producto.cuenta_admin_id)
    if producto.cuenta_admin_id != sucursal.cuenta_admin_id:
        raise HTTPException(status_code=403, detail="El producto no pertenece a la cuenta de la sucursal")

    capas = (
        db.query(
            models.LoteItem,
            models.Lote,
            models.Almacen,
            models.Compra,
            models.Proveedor,
        )
        .join(models.Lote, models.Lote.id == models.LoteItem.lote_id)
        .join(models.Almacen, models.Almacen.id == models.Lote.almacen_id)
        .outerjoin(models.MovimientoStock, models.MovimientoStock.id == models.Lote.movimiento_id)
        .outerjoin(models.Compra, models.Compra.id == models.LoteItem.compra_id)
        .outerjoin(models.Proveedor, models.Proveedor.id == models.Compra.proveedor_id)
        .filter(
            models.LoteItem.producto_id == producto.id,
            models.Almacen.sucursal_id == sucursal.id,
            models.Almacen.cuenta_admin_id == sucursal.cuenta_admin_id,
            models.Lote.esta_activo == True,
            or_(models.Lote.movimiento_id.is_(None), models.MovimientoStock.id.is_(None), models.MovimientoStock.anulado == False),
        )
        .order_by(models.Lote.creado_en.asc(), models.LoteItem.id.asc())
        .all()
    )

    vigentes = [row for row in capas if Decimal(str(row[0].cantidad_restante or 0)) > 0]
    stock_lotes = sum((Decimal(str(row[0].cantidad_restante or 0)) for row in vigentes), Decimal("0"))
    valor_lotes = sum((
        Decimal(str(row[0].cantidad_restante or 0)) * Decimal(str(row[0].costo_unitario or 0))
        for row in vigentes
    ), Decimal("0"))
    promedio_sucursal = (valor_lotes / stock_lotes).quantize(Decimal("0.01")) if stock_lotes > 0 else None
    proximo_fifo = Decimal(str(vigentes[0][0].costo_unitario)) if vigentes else None
    ultimo_costo = Decimal(str(capas[-1][0].costo_unitario)) if capas else None
    costo_maximo = max((Decimal(str(row[0].costo_unitario)) for row in vigentes), default=None)

    return {
        "producto": {
            "id": str(producto.id),
            "codigo": producto.codigo,
            "nombre": producto.catalogo_producto.nombre if producto.catalogo_producto else producto.nombre,
            "unidad": producto.unidad,
        },
        "sucursal": {"id": str(sucursal.id), "nombre": sucursal.nombre},
        "resumen": {
            "costo_promedio_global": float(producto.precio_compra or 0),
            "costo_promedio_sucursal": float(promedio_sucursal) if promedio_sucursal is not None else None,
            "proximo_costo_fifo": float(proximo_fifo) if proximo_fifo is not None else None,
            "ultimo_costo": float(ultimo_costo) if ultimo_costo is not None else None,
            "costo_maximo_vigente": float(costo_maximo) if costo_maximo is not None else None,
            "costo_referencia": float(max(
                [valor for valor in (promedio_sucursal, ultimo_costo) if valor is not None],
                default=Decimal(str(producto.precio_compra or 0)),
            )),
            "stock_en_lotes": float(stock_lotes),
            "lotes_vigentes": len(vigentes),
            "lotes_totales": len(capas),
        },
        "items": [{
            "lote_id": str(lote.id),
            "lote_item_id": str(item.id),
            "numero_lote": lote.numero_lote,
            "almacen_id": str(almacen.id),
            "almacen_nombre": almacen.nombre,
            "proveedor_id": str(proveedor.id) if proveedor else None,
            "proveedor_nombre": proveedor.nombre if proveedor else None,
            "compra_id": str(compra.id) if compra else None,
            "numero_factura": compra.numero_factura if compra else None,
            "creado_en": to_local_iso(lote.creado_en),
            "costo_unitario": float(item.costo_unitario),
            "cantidad_original": float(item.cantidad_original),
            "cantidad_restante": float(item.cantidad_restante),
            "presentacion_nombre": item.presentacion_nombre_snapshot,
            "cantidad_presentacion_original": float(item.cantidad_presentacion_original) if item.cantidad_presentacion_original is not None else None,
            "costo_presentacion_original": float(item.costo_presentacion_original) if item.costo_presentacion_original is not None else None,
            "fecha_vencimiento": to_local_iso(item.fecha_vencimiento) if item.fecha_vencimiento else None,
            "vigente": Decimal(str(item.cantidad_restante or 0)) > 0,
        } for item, lote, almacen, compra, proveedor in capas],
    }


@router.get("/grupos-precio")
def listar_grupos_precio(
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    """Grupos curados de presentaciones para aplicar un precio fijo a todas de
    una vez (ej. "Sintéticos Monopol 0.9L") -- los filtros normales mezclan
    tamaños/variantes y no pueden aislar un conjunto así."""
    _require_perm(current_user, "inventario", "No autorizado: precios")
    cuenta_admin_id = require_user_cuenta_admin(current_user)
    filas = (
        db.query(models.GrupoPrecio, func.count(models.GrupoPrecioItem.id))
        .outerjoin(models.GrupoPrecioItem, models.GrupoPrecioItem.grupo_id == models.GrupoPrecio.id)
        .filter(models.GrupoPrecio.cuenta_admin_id == cuenta_admin_id)
        .group_by(models.GrupoPrecio.id)
        .order_by(models.GrupoPrecio.nombre.asc())
        .all()
    )
    return [{
        "id": str(grupo.id),
        "nombre": grupo.nombre,
        "total_items": int(total),
        "creado_en": to_local_iso(grupo.creado_en),
    } for grupo, total in filas]


def _presentaciones_de_la_cuenta(db: Session, cuenta_admin_id, presentacion_ids: list[UUID]) -> list:
    presentaciones = db.query(models.ProductoPresentacion).filter(
        models.ProductoPresentacion.cuenta_admin_id == cuenta_admin_id,
        models.ProductoPresentacion.id.in_(presentacion_ids),
    ).all()
    encontrados = {p.id for p in presentaciones}
    faltantes = set(presentacion_ids) - encontrados
    if faltantes:
        raise HTTPException(status_code=400, detail="Alguna presentación seleccionada no pertenece a tu cuenta")
    return presentaciones


@router.post("/grupos-precio", status_code=status.HTTP_201_CREATED)
def crear_grupo_precio(
    data: schemas.GrupoPrecioRequest,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_perm(current_user, "inventario", "No autorizado: precios")
    cuenta_admin_id = require_user_cuenta_admin(current_user)
    nombre = data.nombre.strip()
    if not nombre:
        raise HTTPException(status_code=400, detail="El nombre del grupo es obligatorio")
    if not data.presentacion_ids:
        raise HTTPException(status_code=400, detail="Selecciona al menos una presentación")
    ids = list(dict.fromkeys(data.presentacion_ids))
    _presentaciones_de_la_cuenta(db, cuenta_admin_id, ids)

    grupo = models.GrupoPrecio(cuenta_admin_id=cuenta_admin_id, nombre=nombre)
    db.add(grupo)
    db.flush()
    for presentacion_id in ids:
        db.add(models.GrupoPrecioItem(grupo_id=grupo.id, presentacion_id=presentacion_id))
    db.commit()
    return {"id": str(grupo.id), "nombre": grupo.nombre, "total_items": len(ids), "creado_en": to_local_iso(grupo.creado_en)}


@router.put("/grupos-precio/{grupo_id}")
def actualizar_grupo_precio(
    grupo_id: UUID,
    data: schemas.GrupoPrecioUpdateRequest,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_perm(current_user, "inventario", "No autorizado: precios")
    cuenta_admin_id = require_user_cuenta_admin(current_user)
    grupo = db.query(models.GrupoPrecio).filter(
        models.GrupoPrecio.id == grupo_id, models.GrupoPrecio.cuenta_admin_id == cuenta_admin_id
    ).first()
    if not grupo:
        raise HTTPException(status_code=404, detail="Grupo no encontrado")
    if data.nombre is not None:
        nombre = data.nombre.strip()
        if not nombre:
            raise HTTPException(status_code=400, detail="El nombre del grupo es obligatorio")
        grupo.nombre = nombre
    if data.presentacion_ids is not None:
        if not data.presentacion_ids:
            raise HTTPException(status_code=400, detail="Selecciona al menos una presentación")
        ids = list(dict.fromkeys(data.presentacion_ids))
        _presentaciones_de_la_cuenta(db, cuenta_admin_id, ids)
        db.query(models.GrupoPrecioItem).filter(models.GrupoPrecioItem.grupo_id == grupo.id).delete()
        for presentacion_id in ids:
            db.add(models.GrupoPrecioItem(grupo_id=grupo.id, presentacion_id=presentacion_id))
    db.commit()
    total = db.query(func.count(models.GrupoPrecioItem.id)).filter(models.GrupoPrecioItem.grupo_id == grupo.id).scalar() or 0
    return {"id": str(grupo.id), "nombre": grupo.nombre, "total_items": int(total), "creado_en": to_local_iso(grupo.creado_en)}


@router.delete("/grupos-precio/{grupo_id}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_grupo_precio(
    grupo_id: UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_perm(current_user, "inventario", "No autorizado: precios")
    cuenta_admin_id = require_user_cuenta_admin(current_user)
    grupo = db.query(models.GrupoPrecio).filter(
        models.GrupoPrecio.id == grupo_id, models.GrupoPrecio.cuenta_admin_id == cuenta_admin_id
    ).first()
    if not grupo:
        raise HTTPException(status_code=404, detail="Grupo no encontrado")
    db.delete(grupo)
    db.commit()


@router.post("/precios/centro/actualizar")
def actualizar_centro_precios(
    data: schemas.CentroPreciosUpdateRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_module_action(current_user, ["inventario"], "editar", "No autorizado: editar precios")
    if not data.items:
        raise HTTPException(status_code=400, detail="No hay precios para actualizar")
    if len(data.items) > 500:
        raise HTTPException(status_code=400, detail="No se pueden actualizar más de 500 precios por operación")
    keys = [(item.sucursal_id, item.presentacion_id) for item in data.items]
    if len(set(keys)) != len(keys):
        raise HTTPException(status_code=400, detail="Hay presentaciones repetidas en la operación")

    validados = []
    for item in data.items:
        sucursal = db.query(models.Sucursal).filter(models.Sucursal.id == item.sucursal_id).first()
        presentacion = db.query(models.ProductoPresentacion).options(
            joinedload(models.ProductoPresentacion.producto)
        ).filter(models.ProductoPresentacion.id == item.presentacion_id).first()
        if not sucursal or not presentacion:
            raise HTTPException(status_code=404, detail="Sucursal o presentación no encontrada")
        assert_sucursal_record_access(current_user, sucursal)
        assert_cuenta_admin_access(current_user, presentacion.cuenta_admin_id)
        if sucursal.cuenta_admin_id != presentacion.cuenta_admin_id:
            raise HTTPException(status_code=400, detail="Sucursal y presentación deben pertenecer a la misma cuenta")
        if not presentacion.esta_activo or not presentacion.permite_venta or not presentacion.producto.esta_activo:
            raise HTTPException(status_code=409, detail=f"La presentación '{presentacion.nombre}' ya no está disponible para venta")
        venta = _centro_precio_decimal(item.precio_venta, "Precio de venta")
        minimo = _centro_precio_decimal(item.precio_minimo, "Precio mínimo", nullable=True)
        if item.esta_activo and venta <= 0:
            raise HTTPException(status_code=400, detail=f"El precio activo de '{presentacion.producto.nombre} · {presentacion.nombre}' debe ser mayor a cero")
        if minimo is not None and venta is not None and minimo > venta:
            raise HTTPException(status_code=400, detail=f"El precio mínimo de '{presentacion.producto.nombre} · {presentacion.nombre}' no puede superar el precio de venta")
        validados.append((item, sucursal, presentacion, venta, minimo))

    actualizados = 0
    for item, sucursal, presentacion, venta, minimo in validados:
        _guardar_precio_presentacion(
            db,
            sucursal=sucursal,
            presentacion=presentacion,
            precio_venta=venta,
            precio_minimo=minimo,
            esta_activo=item.esta_activo,
            usuario_id=current_user.id,
            origen="centro_precios",
        )
        actualizados += 1

    db.commit()
    sucursal_ids = sorted({str(item.sucursal_id) for item in data.items})
    cuenta_ids = sorted({str(presentacion.cuenta_admin_id) for _, _, presentacion, _, _ in validados})
    evento = {"tipo": "centro", "actualizados": actualizados, "sucursal_ids": sucursal_ids, "usuario_id": str(current_user.id)}
    for cuenta_id in cuenta_ids:
        background_tasks.add_task(manager.broadcast_cuenta, cuenta_id, "precios_actualizados", evento)
        background_tasks.add_task(manager.broadcast_cuenta, cuenta_id, "catalogo_actualizado", evento)
    return {"actualizados": actualizados}


@router.get("/stock", response_model=List[schemas.Stock])
def listar_stock(almacen_id: UUID = None, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["inventario"], "No autorizado: inventario")
    query = db.query(models.Stock)
    if almacen_id:
        assert_almacen_access(db, current_user, almacen_id)
        query = query.filter(models.Stock.almacen_id == almacen_id)
    elif not (is_admin(current_user) or is_superadmin(current_user)):
        query = query.filter(models.Stock.almacen_id.in_(get_allowed_almacen_ids(db, current_user)))
    elif not is_superadmin(current_user):
        query = query.filter(models.Stock.almacen_id.in_(get_allowed_almacen_ids(db, current_user)))
    return query.all()

@router.get("/stock/detallado")
def listar_stock_detallado(almacen_id: UUID = None, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["inventario", "ventas"], "No autorizado: inventario")
    q = (
        db.query(models.Stock, models.Producto, models.Almacen, models.Sucursal, models.Categoria)
        .join(models.Producto, models.Producto.id == models.Stock.producto_id)
        .join(models.Almacen, models.Almacen.id == models.Stock.almacen_id)
        .join(models.Sucursal, models.Sucursal.id == models.Almacen.sucursal_id)
        .outerjoin(models.Categoria, models.Categoria.id == models.Producto.categoria_id)
    )
    if almacen_id:
        assert_almacen_access(db, current_user, almacen_id)
        q = q.filter(models.Stock.almacen_id == almacen_id)
    elif not (is_admin(current_user) or is_superadmin(current_user)):
        q = q.filter(models.Stock.almacen_id.in_(get_allowed_almacen_ids(db, current_user)))
    elif not is_superadmin(current_user):
        q = q.filter(models.Stock.almacen_id.in_(get_allowed_almacen_ids(db, current_user)))

    filas_stock = q.all()
    almacen_ids_stock = list({stock.almacen_id for stock, *_ in filas_stock})
    producto_ids_stock = list({stock.producto_id for stock, *_ in filas_stock})
    ult_mov_rows = []
    if almacen_ids_stock and producto_ids_stock:
        ult_mov_rows = db.query(
            models.MovimientoStock.producto_id,
            models.MovimientoStock.almacen_id,
            func.max(models.MovimientoStock.creado_en).label("ultimo_en"),
        ).filter(
            models.MovimientoStock.anulado == False,
            models.MovimientoStock.almacen_id.in_(almacen_ids_stock),
            models.MovimientoStock.producto_id.in_(producto_ids_stock),
        ).group_by(
            models.MovimientoStock.producto_id,
            models.MovimientoStock.almacen_id,
        ).all()
    ult_mov_map = {(r.producto_id, r.almacen_id): r.ultimo_en for r in ult_mov_rows}
    reservas_map = stock_reservado_por_producto_almacen(
        db,
        almacen_ids=almacen_ids_stock,
        producto_ids=producto_ids_stock,
    )
    resultados = []
    for stock, producto, almacen, sucursal, categoria in filas_stock:
        ultimo_en = ult_mov_map.get((stock.producto_id, stock.almacen_id))
        ignorada = bool(stock.alerta_ignorada)
        oculta_efectiva = ignorada and (stock.alerta_ignorada_en is not None) and (
            ultimo_en is None or stock.alerta_ignorada_en >= ultimo_en
        )
        cantidad_fisica = Decimal(str(stock.cantidad or 0))
        reservado = reservas_map.get((stock.producto_id, stock.almacen_id), Decimal("0"))
        disponible = cantidad_fisica - reservado
        resultados.append({
            "id": str(stock.id),
            "producto_id": str(stock.producto_id),
            "producto": producto.nombre if producto else "Sin nombre",
            "codigo": producto.codigo if producto else "",
            "codigo_barras": producto.codigo_barras if producto else "",
            "producto_esta_activo": bool(producto.esta_activo) if producto else False,
            "imagen_url": producto.imagen_url if producto else None,
            "categoria": categoria.nombre if categoria else "(Sin categoría)",
            "categoria_id": str(producto.categoria_id) if producto and producto.categoria_id else None,
            "color": getattr(producto, 'color', None) if producto else None,
            "almacen_id": str(stock.almacen_id),
            "almacen": almacen.nombre if almacen else "Sin almacén",
            "sucursal": sucursal.nombre if sucursal else "Sin sucursal",
            "ubicacion": stock.ubicacion or None,
            "cantidad": float(cantidad_fisica),
            "reservado": float(reservado),
            "disponible": float(disponible),
            "stock_minimo": float(producto.stock_minimo) if producto and producto.stock_minimo else 0,
            "unidad": producto.unidad if producto else "unidad",
            "precio_venta": float(producto.precio_venta) if producto else 0,
            "precio_compra": float(producto.precio_compra) if producto and producto.precio_compra else 0,
            "alerta_ignorada": ignorada,
            "alerta_ignorada_en": stock.alerta_ignorada_en.isoformat() if stock.alerta_ignorada_en else None,
            "alerta_oculta_efectiva": oculta_efectiva,
        })

    # Orden estable por categoria -> producto -> almacen
    resultados.sort(key=lambda r: ((r.get('categoria') or ''), (r.get('producto') or ''), (r.get('almacen') or '')))
    return resultados


@router.get("/stock/exportar")
def exportar_stock_excel(almacen_id: UUID = None, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_perm(current_user, "inventario", "No autorizado: inventario")
    if almacen_id:
        assert_almacen_access(db, current_user, almacen_id)
    # Usa el endpoint /stock/detallado para obtener datos enriquecidos
    data = listar_stock_detallado(almacen_id=almacen_id, db=db, current_user=current_user)

    wb = Workbook()
    ws = wb.active
    ws.title = "Stock"

    headers = ['categoria', 'producto', 'codigo', 'sucursal', 'almacen', 'ubicacion', 'cantidad', 'unidad', 'stock_minimo', 'precio_venta']
    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="111827", end_color="111827", fill_type="solid")
    header_align = Alignment(horizontal="center")

    for col, header in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col, value=header)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = header_align

    for row_idx, r in enumerate(data, 2):
        ws.cell(row=row_idx, column=1, value=r.get('categoria') or '')
        ws.cell(row=row_idx, column=2, value=r.get('producto') or '')
        ws.cell(row=row_idx, column=3, value=r.get('codigo') or '')
        ws.cell(row=row_idx, column=4, value=r.get('sucursal') or '')
        ws.cell(row=row_idx, column=5, value=r.get('almacen') or '')
        ws.cell(row=row_idx, column=6, value=r.get('ubicacion') or '')
        ws.cell(row=row_idx, column=7, value=float(r.get('cantidad') or 0))
        ws.cell(row=row_idx, column=8, value=r.get('unidad') or '')
        ws.cell(row=row_idx, column=9, value=float(r.get('stock_minimo') or 0))
        ws.cell(row=row_idx, column=10, value=float(r.get('precio_venta') or 0))

    for col in ws.columns:
        max_length = 0
        column = col[0].column_letter
        for cell in col:
            if cell.value is None:
                continue
            max_length = max(max_length, len(str(cell.value)))
        ws.column_dimensions[column].width = min(max_length + 2, 42)

    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)

    from fastapi.responses import Response
    return Response(
        content=buffer.getvalue(),
        media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        headers={'Content-Disposition': 'attachment; filename=stock.xlsx'}
    )

@router.post("/stock", response_model=schemas.Stock, status_code=status.HTTP_201_CREATED)
def crear_actualizar_stock(stock: schemas.StockBase, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["inventario", "operaciones"], "stock_ajustar", "No autorizado: stock")
    assert_almacen_access(db, current_user, stock.almacen_id)
    existente = db.query(models.Stock).filter(
        models.Stock.producto_id == stock.producto_id,
        models.Stock.almacen_id == stock.almacen_id
    ).first()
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

@router.put("/stock/{stock_id}", response_model=schemas.Stock)
def actualizar_stock(stock_id: UUID, stock: schemas.StockUpdate, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["inventario", "operaciones"], "stock_ajustar", "No autorizado: stock")
    db_stock = db.query(models.Stock).filter(models.Stock.id == stock_id).first()
    if not db_stock:
        raise HTTPException(status_code=404, detail="Stock no encontrado")
    assert_almacen_access(db, current_user, db_stock.almacen_id)
    db_stock.cantidad = stock.cantidad
    db.commit()
    db.refresh(db_stock)
    return db_stock

@router.put("/productos/{producto_id}/ubicacion", response_model=schemas.Stock)
def actualizar_ubicacion_producto(
    producto_id: UUID,
    payload: schemas.StockUbicacionUpdate,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    """Fija la ubicacion fisica (estante/pasillo) del producto dentro de un almacen.

    No es un ajuste de stock: si aun no existe fila de stock para ese
    producto+almacen se crea con cantidad 0 solo para guardar la ubicacion.
    """
    _require_module_action(current_user, ["inventario"], "editar", "No autorizado: stock")
    assert_almacen_access(db, current_user, payload.almacen_id)

    producto = db.query(models.Producto).filter(models.Producto.id == producto_id).first()
    if not producto:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    assert_cuenta_admin_access(current_user, producto.cuenta_admin_id)

    ubicacion = (payload.ubicacion or "").strip()[:50] or None

    db_stock = db.query(models.Stock).filter(
        models.Stock.producto_id == producto_id,
        models.Stock.almacen_id == payload.almacen_id,
    ).first()
    if db_stock:
        db_stock.ubicacion = ubicacion
    else:
        db_stock = models.Stock(
            producto_id=producto_id,
            almacen_id=payload.almacen_id,
            cantidad=0,
            ubicacion=ubicacion,
        )
        db.add(db_stock)
    db.commit()
    db.refresh(db_stock)
    return db_stock


@router.post("/almacenes/{almacen_id}/ubicaciones", response_model=schemas.Ubicacion, status_code=status.HTTP_201_CREATED)
def crear_ubicacion(almacen_id: UUID, payload: schemas.UbicacionCreate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["inventario"], "editar", "No autorizado: stock")
    assert_almacen_access(db, current_user, almacen_id)
    db_ubicacion = models.Ubicacion(almacen_id=almacen_id, **payload.model_dump())
    db.add(db_ubicacion)
    db.commit()
    db.refresh(db_ubicacion)
    background_tasks.add_task(manager.broadcast, "ubicacion_creada", {"ubicacion_id": str(db_ubicacion.id), "almacen_id": str(almacen_id), "usuario_id": str(current_user.id)})
    return db_ubicacion


@router.get("/almacenes/{almacen_id}/ubicaciones", response_model=List[schemas.Ubicacion])
def listar_ubicaciones(almacen_id: UUID, incluir_inactivas: bool = False, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["inventario"], "No autorizado: inventario")
    assert_almacen_access(db, current_user, almacen_id)
    return crud.get_ubicaciones(db, almacen_id, incluir_inactivas=incluir_inactivas)


@router.put("/ubicaciones/{ubicacion_id}", response_model=schemas.Ubicacion)
def actualizar_ubicacion(ubicacion_id: UUID, payload: schemas.UbicacionUpdate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["inventario"], "editar", "No autorizado: stock")
    db_ubicacion = db.query(models.Ubicacion).filter(models.Ubicacion.id == ubicacion_id).first()
    if not db_ubicacion:
        raise HTTPException(status_code=404, detail="Ubicacion no encontrada")
    assert_almacen_access(db, current_user, db_ubicacion.almacen_id)

    data = payload.model_dump(exclude_unset=True)
    for key, value in data.items():
        setattr(db_ubicacion, key, value)

    db.commit()
    db.refresh(db_ubicacion)
    background_tasks.add_task(manager.broadcast, "ubicacion_actualizada", {"ubicacion_id": str(db_ubicacion.id), "usuario_id": str(current_user.id)})
    return db_ubicacion


@router.delete("/ubicaciones/{ubicacion_id}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_ubicacion(ubicacion_id: UUID, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["inventario"], "eliminar", "No autorizado: eliminar")
    db_ubicacion = db.query(models.Ubicacion).filter(models.Ubicacion.id == ubicacion_id).first()
    if not db_ubicacion:
        raise HTTPException(status_code=404, detail="Ubicacion no encontrada")
    assert_almacen_access(db, current_user, db_ubicacion.almacen_id)

    tiene_stock = db.query(models.StockUbicacion).filter(
        models.StockUbicacion.ubicacion_id == ubicacion_id,
        models.StockUbicacion.cantidad > 0,
    ).first()
    if tiene_stock:
        raise HTTPException(status_code=400, detail="No se puede eliminar una ubicacion con stock asignado")

    db_ubicacion.esta_activo = False
    db.commit()
    background_tasks.add_task(manager.broadcast, "ubicacion_eliminada", {"ubicacion_id": str(ubicacion_id), "usuario_id": str(current_user.id)})
    return None


@router.patch("/ubicaciones/{ubicacion_id}/toggle-activo", response_model=schemas.Ubicacion)
def toggle_activo_ubicacion(ubicacion_id: UUID, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["inventario"], "editar", "No autorizado: stock")
    db_ubicacion = db.query(models.Ubicacion).filter(models.Ubicacion.id == ubicacion_id).first()
    if not db_ubicacion:
        raise HTTPException(status_code=404, detail="Ubicacion no encontrada")
    assert_almacen_access(db, current_user, db_ubicacion.almacen_id)

    if db_ubicacion.esta_activo:
        tiene_stock = db.query(models.StockUbicacion).filter(
            models.StockUbicacion.ubicacion_id == ubicacion_id,
            models.StockUbicacion.cantidad > 0,
        ).first()
        if tiene_stock:
            raise HTTPException(status_code=400, detail="No se puede desactivar una ubicacion con stock asignado")

    db_ubicacion.esta_activo = not db_ubicacion.esta_activo
    db.commit()
    db.refresh(db_ubicacion)
    background_tasks.add_task(manager.broadcast, "ubicacion_actualizada", {"ubicacion_id": str(db_ubicacion.id), "esta_activo": db_ubicacion.esta_activo, "usuario_id": str(current_user.id)})
    return db_ubicacion


@router.get("/productos/{producto_id}/stock-ubicaciones", response_model=List[schemas.StockUbicacionOut])
def obtener_stock_ubicaciones_producto(producto_id: UUID, almacen_id: UUID, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["inventario"], "No autorizado: inventario")
    assert_almacen_access(db, current_user, almacen_id)
    return crud.get_stock_ubicaciones_producto(db, producto_id, almacen_id)


@router.post("/stock/{stock_id}/ignorar-alerta")
def ignorar_alerta_stock(stock_id: UUID, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["inventario"], "editar", "No autorizado: stock")
    db_stock = db.query(models.Stock).filter(models.Stock.id == stock_id).first()
    if not db_stock:
        raise HTTPException(status_code=404, detail="Stock no encontrado")
    assert_almacen_access(db, current_user, db_stock.almacen_id)
    db_stock.alerta_ignorada = True
    db_stock.alerta_ignorada_en = utc_now()
    db.commit()
    background_tasks.add_task(manager.broadcast, "stock_actualizado", {"stock_id": str(db_stock.id)})
    return {"ignorada": True, "stock_id": str(db_stock.id)}

@router.post("/stock/{stock_id}/restaurar-alerta")
def restaurar_alerta_stock(stock_id: UUID, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["inventario"], "editar", "No autorizado: stock")
    db_stock = db.query(models.Stock).filter(models.Stock.id == stock_id).first()
    if not db_stock:
        raise HTTPException(status_code=404, detail="Stock no encontrado")
    assert_almacen_access(db, current_user, db_stock.almacen_id)
    db_stock.alerta_ignorada = False
    db_stock.alerta_ignorada_en = None
    db.commit()
    background_tasks.add_task(manager.broadcast, "stock_actualizado", {"stock_id": str(db_stock.id)})
    return {"ignorada": False, "stock_id": str(db_stock.id)}

@router.post("/stock/alertas/restaurar-todas")
def restaurar_todas_alertas(background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["inventario"], "editar", "No autorizado: stock")
    q = db.query(models.Stock).filter(models.Stock.alerta_ignorada == True)
    if not is_superadmin(current_user):
        q = q.filter(models.Stock.almacen_id.in_(get_allowed_almacen_ids(db, current_user)))
    for s in q.all():
        s.alerta_ignorada = False
        s.alerta_ignorada_en = None
    db.commit()
    background_tasks.add_task(manager.broadcast, "stock_actualizado", {"restauradas": "todas"})
    return {"restauradas": True}

@router.post("/compras", response_model=schemas.Compra, status_code=status.HTTP_201_CREATED)
def crear_compra(compra: schemas.CompraCreate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["inventario"], "editar", "No autorizado: compras")
    assert_almacen_access(db, current_user, compra.almacen_id)
    almacen = db.query(models.Almacen).filter(models.Almacen.id == compra.almacen_id).first()
    proveedor = db.query(models.Proveedor).filter(models.Proveedor.id == compra.proveedor_id).first()
    if not proveedor or proveedor.cuenta_admin_id != almacen.cuenta_admin_id:
        raise HTTPException(status_code=400, detail="Proveedor no pertenece a la cuenta del almacén")
    db_compra = models.Compra(
        usuario_id=current_user.id,
        proveedor_id=compra.proveedor_id,
        almacen_id=compra.almacen_id,
        numero_factura=compra.numero_factura,
        total=compra.total
    )
    db.add(db_compra)
    db.flush()
    
    for detalle in compra.detalles:
        producto = db.query(models.Producto).filter(models.Producto.id == detalle.producto_id).first()
        _assert_producto_almacen_cuenta(producto, almacen)
        _asegurar_producto_proveedor(
            db,
            producto,
            compra.proveedor_id,
            Decimal(str(detalle.precio_unitario)),
        )
        presentacion = _resolver_presentacion_compra(db, producto, detalle.presentacion_id)
        cantidad_presentacion, cantidad_base = _cantidades_base_compra(detalle.cantidad_presentacion or detalle.cantidad, presentacion.factor_unidad_base)
        costo_unitario_base = (Decimal(str(detalle.precio_unitario)) / Decimal(str(presentacion.factor_unidad_base))).quantize(Decimal("0.01"))
        subtotal = cantidad_presentacion * detalle.precio_unitario
        db_detalle = models.DetalleCompra(
            compra_id=db_compra.id,
            producto_id=detalle.producto_id,
            presentacion_id=presentacion.id,
            cantidad=cantidad_base,
            cantidad_presentacion=cantidad_presentacion,
            factor_unidad_base_snapshot=presentacion.factor_unidad_base,
            precio_unitario=detalle.precio_unitario,
            subtotal=subtotal
        )
        db.add(db_detalle)

        if producto:
            # Promedio ponderado global por producto (producto.precio_compra es global, no por almacen)
            stock_actual = db.query(func.coalesce(func.sum(models.Stock.cantidad), 0)).filter(
                models.Stock.producto_id == detalle.producto_id
            ).scalar() or Decimal("0")
            stock_actual = Decimal(stock_actual)
            qty_in = Decimal(cantidad_base)
            cost_in = Decimal(costo_unitario_base)
            denom = stock_actual + qty_in
            if denom > 0:
                new_cost = (stock_actual * Decimal(producto.precio_compra) + qty_in * cost_in) / denom
                producto.precio_compra = new_cost.quantize(Decimal("0.01"))
            else:
                producto.precio_compra = cost_in

        db_stock_detalle = models.Stock(
            producto_id=detalle.producto_id,
            almacen_id=compra.almacen_id,
            cantidad=cantidad_base
        )
        existente = db.query(models.Stock).filter(
            models.Stock.producto_id == detalle.producto_id,
            models.Stock.almacen_id == compra.almacen_id
        ).first()
        if existente:
            existente.cantidad += cantidad_base
        else:
            db.add(db_stock_detalle)
        crud.sincronizar_stock_ubicacion(db, detalle.producto_id, compra.almacen_id, cantidad_base, detalle.ubicacion_id)

    db.commit()
    db.refresh(db_compra)
    background_tasks.add_task(manager.broadcast, "stock_actualizado", {"tipo": "compra", "compra_id": str(db_compra.id)})
    return db_compra

@router.get("/compras", response_model=list[schemas.Compra])
def listar_compras(skip: int = 0, limit: int = 100, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_perm(current_user, "inventario", "No autorizado: inventario")
    query = db.query(models.Compra)
    if not is_superadmin(current_user):
        query = query.filter(models.Compra.almacen_id.in_(get_allowed_almacen_ids(db, current_user)))
    return query.offset(skip).limit(limit).all()

# === REGISTRAR ENTRADAS BULK ===
@router.post("/movimientos/entradas-bulk", response_model=schemas.OperacionBulkResponse)
def registrar_entradas_bulk(
    data: schemas.EntradaBulkCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)):

    _require_module_action(current_user, ["inventario", "operaciones"], "stock_ajustar", "No autorizado: stock_ajustar")

    exitosos = 0
    fallidos = 0
    mensajes = []
    detalles = []
    precios_cambiados = False

    try:
        almacen = db.query(models.Almacen).filter(models.Almacen.id == data.almacen_id).first()
        if not almacen:
            raise HTTPException(status_code=404, detail="Almacén no encontrado")
        assert_almacen_access(db, current_user, data.almacen_id)
        operacion_id = uuid4()

        seq = db.connection().execute(text(
            "SELECT COALESCE(MAX(CAST(SPLIT_PART(numero, '-', 2) AS INTEGER)), 0) + 1 AS siguiente "
            "FROM operaciones_secuencia WHERE tipo = 'entrada'"
        )).fetchone()
        num_entrada = f"ENT-{seq[0]:05d}" if seq else f"ENT-{1:05d}"

        db.add(models.OperacionSecuencia(
            operacion_id=operacion_id,
            tipo='entrada',
            numero=num_entrada
        ))

        nota = f"Factura: {data.numero_factura}" if data.numero_factura and data.numero_factura.strip() else None
        lote_next_num = None
        lote_header = None
        compra = None
        total_compra = Decimal("0")
        if data.proveedor_id:
            proveedor = db.query(models.Proveedor).filter(models.Proveedor.id == data.proveedor_id).first()
            if not proveedor or proveedor.cuenta_admin_id != almacen.cuenta_admin_id:
                raise HTTPException(status_code=400, detail="Proveedor inválido para esta cuenta")
            compra = models.Compra(
                usuario_id=current_user.id,
                cuenta_admin_id=almacen.cuenta_admin_id,
                sucursal_id=almacen.sucursal_id,
                proveedor_id=data.proveedor_id,
                almacen_id=data.almacen_id,
                origen_borrador_id=None,
                numero_factura=data.numero_factura if data.numero_factura else None,
                total=Decimal("0"),
            )
            db.add(compra)
            db.flush()

        for item in data.items:
            producto = db.query(models.Producto).filter(models.Producto.id == item.producto_id).with_for_update().first()
            if not producto:
                mensajes.append(f"Producto {item.producto_id} no encontrado")
                fallidos += 1
                continue
            _assert_producto_almacen_cuenta(producto, almacen)

            if not producto.esta_activo:
                mensajes.append(f"El producto '{producto.nombre}' está inactivo y no puede procesarse")
                fallidos += 1
                continue

            if producto.controlar_stock == False:
                mensajes.append(f"El producto '{producto.nombre}' es libre stock y no puede procesarse en movimientos físicos")
                fallidos += 1
                continue
            try:
                presentacion = _resolver_presentacion_compra(db, producto, item.presentacion_id)
                cantidad_presentacion, cantidad_base = _cantidades_base_compra(item.cantidad_presentacion or item.cantidad, presentacion.factor_unidad_base)
                costo_unitario_base = None
                if item.precio_compra is not None:
                    costo_unitario_base = (Decimal(str(item.precio_compra)) / Decimal(str(presentacion.factor_unidad_base))).quantize(Decimal("0.01"))
                _asegurar_producto_proveedor(db, producto, data.proveedor_id, costo_unitario_base)
            except HTTPException as exc:
                mensajes.append(f"{producto.nombre}: {exc.detail}")
                fallidos += 1
                continue
            try:
                _validate_equivalencia_litros(producto.equivalencia_litros)
            except HTTPException as exc:
                mensajes.append(f"{producto.nombre}: {exc.detail}")
                fallidos += 1
                continue

            stock_reg = db.query(models.Stock).filter(
                models.Stock.producto_id == item.producto_id,
                models.Stock.almacen_id == data.almacen_id
            ).with_for_update().first()

            stock_antes = stock_reg.cantidad if stock_reg else 0

            # Precios: promedio ponderado global + historial (si aplica)
            if item.actualizar_precios:
                old_compra = Decimal(str(producto.precio_compra or 0))
                old_venta = Decimal(str(producto.precio_venta or 0))
                if item.precio_compra is not None:
                    producto.precio_compra = _recalcular_precio_compra_promedio_global(
                        db=db,
                        producto_id=producto.id,
                        costo_actual=old_compra,
                        qty_in=cantidad_base,
                        cost_in=costo_unitario_base or item.precio_compra,
                    )
                actualizar_minimo = "precio_venta_minimo" in item.model_fields_set
                if item.precio_venta is not None or actualizar_minimo:
                    precio_actual = db.query(models.SucursalPresentacionPrecio).filter(
                        models.SucursalPresentacionPrecio.sucursal_id == almacen.sucursal_id,
                        models.SucursalPresentacionPrecio.presentacion_id == presentacion.id,
                    ).first()
                    precios_cambiados = _actualizar_precio_venta_desde_operacion(
                        db,
                        almacen=almacen,
                        presentacion=presentacion,
                        precio_venta=item.precio_venta if item.precio_venta is not None else (
                            precio_actual.precio_venta if precio_actual else producto.precio_venta
                        ),
                        precio_minimo=item.precio_venta_minimo,
                        actualizar_minimo=actualizar_minimo,
                        usuario_id=current_user.id,
                        origen="entrada_bulk",
                    ) or precios_cambiados
                _registrar_historial_precio_si_cambia(db, producto, old_compra, old_venta, current_user.id)

            if stock_reg:
                stock_reg.cantidad += cantidad_base
            else:
                db.add(models.Stock(
                    producto_id=item.producto_id,
                    almacen_id=data.almacen_id,
                    cantidad=cantidad_base
                ))
            crud.sincronizar_stock_ubicacion(db, item.producto_id, data.almacen_id, cantidad_base, item.ubicacion_id)

            item_nota = nota or item.nota or ""

            mov = models.MovimientoStock(
                operacion_id=operacion_id,
                tipo='entrada',
                producto_id=item.producto_id,
                almacen_id=data.almacen_id,
                cantidad=cantidad_base,
                precio_compra=costo_unitario_base or item.precio_compra,
                precio_venta=item.precio_venta,
                stock_antes=stock_antes,
                stock_despues=stock_antes + cantidad_base,
                usuario_id=current_user.id,
                nota=item_nota,
                numero_operacion=num_entrada,
                proveedor_id=data.proveedor_id if data.proveedor_id else None,
                numero_factura=data.numero_factura if data.numero_factura else None
            )
            db.add(mov)
            db.flush()
            if lote_header is None:
                if lote_next_num is None:
                    lote_next_num = db.execute(text(
                        "SELECT COALESCE(MAX(CAST(SUBSTRING(numero_lote FROM 6) AS INTEGER)), 0) + 1 "
                        "FROM lotes WHERE numero_lote ~ '^LOTE-[0-9]+$'"
                    )).scalar()
                else:
                    lote_next_num += 1
                lote_header = models.Lote(
                    almacen_id=data.almacen_id,
                    numero_lote=f"LOTE-{lote_next_num:05d}",
                    movimiento_id=mov.id,
                    usuario_id=current_user.id,
                )
                db.add(lote_header)
                db.flush()
            costo = costo_unitario_base or producto.precio_compra or Decimal('0')
            lote_item = models.LoteItem(
                lote_id=lote_header.id,
                producto_id=item.producto_id,
                costo_unitario=costo,
                precio_venta=item.precio_venta,
                cantidad_original=cantidad_base,
                cantidad_restante=cantidad_base,
                compra_id=compra.id if compra else None,
                presentacion_compra_id=presentacion.id,
                presentacion_nombre_snapshot=presentacion.nombre,
                cantidad_presentacion_original=cantidad_presentacion,
                factor_unidad_base_snapshot=presentacion.factor_unidad_base,
                costo_presentacion_original=item.precio_compra,
            )
            db.add(lote_item)
            db.flush()
            mov.lote_item_id = lote_item.id
            if compra:
                subtotal = (cantidad_presentacion * Decimal(str(item.precio_compra or 0))).quantize(Decimal("0.01"))
                total_compra += subtotal
                db.add(models.DetalleCompra(
                    compra_id=compra.id,
                    producto_id=item.producto_id,
                    presentacion_id=presentacion.id,
                    presentacion_nombre_snapshot=presentacion.nombre,
                    cantidad=cantidad_base,
                    cantidad_presentacion=cantidad_presentacion,
                    factor_unidad_base_snapshot=presentacion.factor_unidad_base,
                    costo_presentacion_original=item.precio_compra,
                    precio_unitario=costo,
                    subtotal=subtotal,
                    lote_item_id=lote_item.id,
                ))
            detalles.append(mov)
            exitosos += 1

        if compra:
            compra.total = total_compra

        db.commit()
        for mov in detalles:
            db.refresh(mov)

        background_tasks.add_task(manager.broadcast, "stock_actualizado", {"tipo": "entrada_bulk", "operacion_id": str(operacion_id)})
        if precios_cambiados:
            evento = {"tipo": "entrada", "sucursal_ids": [str(almacen.sucursal_id)], "usuario_id": str(current_user.id)}
            background_tasks.add_task(manager.broadcast_cuenta, str(almacen.cuenta_admin_id), "precios_actualizados", evento)
            background_tasks.add_task(manager.broadcast_cuenta, str(almacen.cuenta_admin_id), "catalogo_actualizado", evento)
        if exitosos > 0:
            for n in notificar_admins(
                db=db,
                tipo="entrada",
                titulo=f"Entrada {num_entrada}",
                mensaje=f"{exitosos} producto(s) ingresado(s) al almacén '{almacen.nombre}' por {current_user.nombre_completo or current_user.nombre_usuario}",
                referencia_tipo="operacion",
                referencia_id=operacion_id,
            ):
                background_tasks.add_task(enviar_notificacion_ws, n)
        return schemas.OperacionBulkResponse(
            operacion_id=operacion_id,
            numero_operacion=num_entrada,
            exitosos=exitosos,
            fallidos=fallidos,
            mensajes=mensajes,
            detalles=detalles
        )

    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error en transacción: {str(e)}")

# === REGISTRAR SALIDAS BULK ===
@router.post("/movimientos/salidas-bulk", response_model=schemas.OperacionBulkResponse)
def registrar_salidas_bulk(
    data: schemas.SalidaBulkCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)):

    _require_module_action(current_user, ["inventario", "operaciones"], "stock_ajustar", "No autorizado: stock_ajustar")
    
    exitosos = 0
    fallidos = 0
    mensajes = []
    detalles = []
    
    try:
        almacen = db.query(models.Almacen).filter(models.Almacen.id == data.almacen_id).first()
        if not almacen:
            raise HTTPException(status_code=404, detail="Almacén no encontrado")
        assert_almacen_access(db, current_user, data.almacen_id)
        proveedor_salida = None
        if data.proveedor_id:
            proveedor_salida = db.query(models.Proveedor).filter(
                models.Proveedor.id == data.proveedor_id,
                models.Proveedor.cuenta_admin_id == almacen.cuenta_admin_id,
                models.Proveedor.esta_activo == True,
            ).first()
            if not proveedor_salida:
                raise HTTPException(status_code=400, detail="Proveedor inválido para esta cuenta")
        
        operacion_id = uuid4()
        
        seq = db.connection().execute(text("SELECT COALESCE(MAX(CAST(SPLIT_PART(numero, '-', 2) AS INTEGER)), 0) + 1 AS siguiente FROM operaciones_secuencia WHERE tipo = 'salida'")).fetchone()
        num_salida = f"SAL-{seq[0]:05d}" if seq else f"SAL-{1:05d}"
        
        seq_operacion = models.OperacionSecuencia(
            operacion_id=operacion_id,
            tipo='salida',
            numero=num_salida
        )
        db.add(seq_operacion)
        
        for item in data.items:
            producto = db.query(models.Producto).filter(models.Producto.id == item.producto_id).first()
            if not producto:
                mensajes.append(f"Producto {item.producto_id} no encontrado")
                fallidos += 1
                continue
            
            # Una salida administrativa puede regularizar el remanente de un
            # producto inactivo. Ventas y transferencias siguen bloqueándolo.
            
            # Validar que sea un producto físico con control de stock.
            try:
                _assert_producto_fisico_con_equivalencia(producto)
            except HTTPException as exc:
                mensajes.append(str(exc.detail))
                fallidos += 1
                continue
            
            stock_reg = db.query(models.Stock).filter(
                models.Stock.producto_id == item.producto_id,
                models.Stock.almacen_id == data.almacen_id
            ).with_for_update().first()
            
            if not stock_reg or stock_reg.cantidad < item.cantidad:
                stock_actual = stock_reg.cantidad if stock_reg else 0
                mensajes.append(f"Stock insuficiente para {producto.nombre}: disponible {stock_actual}, solicitado {item.cantidad}")
                fallidos += 1
                continue

            # Consumo FIFO real sobre los lotes (mantiene coherente la valorización).
            try:
                consumo_fifo = _consumir_fifo_salida(db, item.producto_id, data.almacen_id, item.cantidad)
            except HTTPException as exc:
                mensajes.append(f"{producto.nombre}: {exc.detail}")
                fallidos += 1
                continue

            stock_antes = stock_reg.cantidad
            stock_reg.cantidad -= item.cantidad
            crud.sincronizar_stock_ubicacion(db, item.producto_id, data.almacen_id, -item.cantidad, item.ubicacion_id)

            nota = f"{data.motivo}: {item.razon}" + (f" - {data.observaciones}" if data.observaciones else "")

            mov = models.MovimientoStock(
                operacion_id=operacion_id,
                tipo='salida',
                producto_id=item.producto_id,
                almacen_id=data.almacen_id,
                cantidad=item.cantidad,
                lote_item_id=consumo_fifo[0][0].id if consumo_fifo else None,
                stock_antes=stock_antes,
                stock_despues=stock_antes - item.cantidad,
                usuario_id=current_user.id,
                nota=nota,
                numero_operacion=num_salida
            )
            db.add(mov)
            _asegurar_producto_proveedor(
                db,
                producto,
                proveedor_salida.id if proveedor_salida else None,
            )
            detalles.append(mov)
            exitosos += 1

        db.commit()
        for mov in detalles:
            db.refresh(mov)
        
        background_tasks.add_task(manager.broadcast, "stock_actualizado", {"tipo": "salida_bulk", "operacion_id": str(operacion_id)})
        return schemas.OperacionBulkResponse(
            operacion_id=operacion_id,
            numero_operacion=num_salida,
            exitosos=exitosos,
            fallidos=fallidos,
            mensajes=mensajes,
            detalles=detalles
        )
        
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error en transacción: {str(e)}")


@router.post("/conversiones", response_model=schemas.ConversionInventarioResponse, status_code=status.HTTP_201_CREATED)
def crear_conversion_inventario(
    data: schemas.ConversionInventarioCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    """Consume producto origen por FIFO y registra el rendimiento como lote nuevo, atómicamente."""
    _require_module_action(current_user, ["inventario", "operaciones"], "stock_ajustar", "No autorizado: stock_ajustar")
    if data.producto_origen_id == data.producto_resultado_id:
        raise HTTPException(status_code=400, detail="El producto de origen y el resultante deben ser distintos")
    cantidad_origen = _normalizar_cantidad_conversion(data.cantidad_origen)
    cantidad_resultado = _normalizar_cantidad_conversion(data.cantidad_resultado)

    almacen = db.query(models.Almacen).filter(models.Almacen.id == data.almacen_id).with_for_update().first()
    if not almacen:
        raise HTTPException(status_code=404, detail="Almacén no encontrado")
    assert_almacen_access(db, current_user, data.almacen_id)

    try:
        productos = db.query(models.Producto).filter(
            models.Producto.id.in_([data.producto_origen_id, data.producto_resultado_id])
        ).order_by(models.Producto.id.asc()).with_for_update().all()
        por_id = {p.id: p for p in productos}
        origen = por_id.get(data.producto_origen_id)
        resultado = por_id.get(data.producto_resultado_id)
        if not origen or not resultado:
            raise HTTPException(status_code=404, detail="No se encontró uno de los productos")
        _assert_producto_almacen_cuenta(origen, almacen)
        _assert_producto_almacen_cuenta(resultado, almacen)
        if origen.esta_activo is False or resultado.esta_activo is False:
            raise HTTPException(status_code=400, detail="Los productos de una conversión deben estar activos")
        _assert_producto_fisico_con_equivalencia(origen)
        _assert_producto_fisico_con_equivalencia(resultado)

        stock_origen = db.query(models.Stock).filter(
            models.Stock.producto_id == origen.id,
            models.Stock.almacen_id == almacen.id,
        ).with_for_update().first()
        if not stock_origen or Decimal(str(stock_origen.cantidad or 0)) < cantidad_origen:
            disponible = Decimal(str(stock_origen.cantidad or 0)) if stock_origen else Decimal("0")
            raise HTTPException(status_code=409, detail=f"Stock insuficiente de {origen.nombre}: disponible {disponible}")

        capas_origen = _consumir_fifo_salida(db, origen.id, almacen.id, cantidad_origen)
        costo_total = sum(
            (Decimal(str(item.costo_unitario)) * cantidad for item, cantidad in capas_origen),
            Decimal("0"),
        ).quantize(Decimal("0.01"))
        costo_unitario_resultado = (costo_total / cantidad_resultado).quantize(Decimal("0.01"))
        if costo_total >= Decimal("10000000000000000") or costo_unitario_resultado >= Decimal("10000000000"):
            raise HTTPException(status_code=400, detail="El costo calculado supera el rango admitido para lotes")

        base_resultado = db.query(models.ProductoPresentacion).filter(
            models.ProductoPresentacion.producto_id == resultado.id,
            models.ProductoPresentacion.es_base == True,
            models.ProductoPresentacion.esta_activo == True,
        ).with_for_update().first()
        if not base_resultado:
            raise HTTPException(status_code=409, detail="El producto resultante no tiene una presentación base activa")

        if data.actualizar_precios:
            if "precio_venta" not in data.model_fields_set:
                raise HTTPException(status_code=400, detail="Ingrese el precio de venta o desactive la actualización de precios")
            _actualizar_precio_venta_desde_operacion(
                db,
                almacen=almacen,
                presentacion=base_resultado,
                precio_venta=data.precio_venta,
                precio_minimo=data.precio_minimo,
                actualizar_minimo="precio_minimo" in data.model_fields_set,
                usuario_id=current_user.id,
                origen="conversion_inventario",
            )

        db.connection().execute(text("SELECT pg_advisory_xact_lock(hashtext('operacion_conversion_inventario'))"))
        siguiente = db.connection().execute(text(
            "SELECT COALESCE(MAX(CAST(SPLIT_PART(numero, '-', 2) AS INTEGER)), 0) + 1 "
            "FROM operaciones_secuencia WHERE tipo = 'conversion'"
        )).scalar()
        numero = f"CON-{int(siguiente or 1):05d}"
        conversion = models.ConversionInventario(
            cuenta_admin_id=almacen.cuenta_admin_id,
            almacen_id=almacen.id,
            producto_origen_id=origen.id,
            producto_resultado_id=resultado.id,
            cantidad_origen=cantidad_origen,
            cantidad_resultado=cantidad_resultado,
            costo_total=costo_total,
            precio_venta_aplicado=data.precio_venta if data.actualizar_precios else None,
            precio_minimo_aplicado=data.precio_minimo if data.actualizar_precios and "precio_minimo" in data.model_fields_set else None,
            precios_actualizados=data.actualizar_precios,
            usuario_id=current_user.id,
            numero_operacion=numero,
            nota=(data.nota or "").strip() or None,
        )
        db.add(conversion)
        db.flush()
        db.add(models.OperacionSecuencia(operacion_id=conversion.id, tipo="conversion", numero=numero))

        stock_destino = db.query(models.Stock).filter(
            models.Stock.producto_id == resultado.id,
            models.Stock.almacen_id == almacen.id,
        ).with_for_update().first()
        if not stock_destino:
            stock_destino = models.Stock(producto_id=resultado.id, almacen_id=almacen.id, cantidad=Decimal("0"))
            db.add(stock_destino)
            db.flush()

        stock_origen_antes = Decimal(str(stock_origen.cantidad))
        stock_destino_antes = Decimal(str(stock_destino.cantidad))
        stock_origen.cantidad = (stock_origen_antes - cantidad_origen).quantize(Decimal("0.000001"))
        stock_destino.cantidad = (stock_destino_antes + cantidad_resultado).quantize(Decimal("0.000001"))
        crud.sincronizar_stock_ubicacion(db, origen.id, almacen.id, -cantidad_origen)
        crud.sincronizar_stock_ubicacion(db, resultado.id, almacen.id, cantidad_resultado)

        movimiento_salida = models.MovimientoStock(
            operacion_id=conversion.id, ref_id=conversion.id, tipo="conversion_out",
            producto_id=origen.id, almacen_id=almacen.id, cantidad=-cantidad_origen,
            precio_compra=(costo_total / cantidad_origen).quantize(Decimal("0.01")),
            stock_antes=stock_origen_antes, stock_despues=stock_origen.cantidad,
            usuario_id=current_user.id, nota=f"Conversión a {resultado.codigo} · {data.nota or ''}".strip(),
            numero_operacion=numero,
        )
        movimiento_entrada = models.MovimientoStock(
            operacion_id=conversion.id, ref_id=conversion.id, tipo="conversion_in",
            producto_id=resultado.id, almacen_id=almacen.id, cantidad=cantidad_resultado,
            precio_compra=costo_unitario_resultado,
            precio_venta=data.precio_venta if data.actualizar_precios else None,
            stock_antes=stock_destino_antes, stock_despues=stock_destino.cantidad,
            usuario_id=current_user.id, nota=f"Conversión desde {origen.codigo} · {data.nota or ''}".strip(),
            numero_operacion=numero,
        )
        db.add_all([movimiento_salida, movimiento_entrada])
        db.flush()

        lote = models.Lote(
            almacen_id=almacen.id, numero_lote=numero, movimiento_id=movimiento_entrada.id,
            usuario_id=current_user.id, nota=f"Conversión {numero}: {origen.nombre} → {resultado.nombre}",
            esta_activo=True,
        )
        db.add(lote)
        db.flush()
        distribucion_resultado = _distribuir_cantidad_conversion(
            cantidad_resultado,
            [Decimal(str(cantidad)) for _, cantidad in capas_origen],
            cantidad_origen,
        )
        for indice, (lote_item_origen, cantidad_origen_capa) in enumerate(capas_origen):
            cantidad_resultado_capa = distribucion_resultado[indice]
            if cantidad_resultado_capa <= 0 or cantidad_origen_capa <= 0:
                raise HTTPException(status_code=400, detail="La cantidad resultante es demasiado pequeña para conservar la trazabilidad FIFO")
            lote_item_resultado = models.LoteItem(
                lote_id=lote.id, producto_id=resultado.id,
                costo_unitario=costo_unitario_resultado, precio_venta=data.precio_venta if data.actualizar_precios else None,
                cantidad_original=cantidad_resultado_capa, cantidad_restante=cantidad_resultado_capa,
            )
            db.add(lote_item_resultado)
            db.flush()
            db.add(models.ConversionInventarioCapa(
                conversion_id=conversion.id,
                lote_item_origen_id=lote_item_origen.id,
                lote_item_resultado_id=lote_item_resultado.id,
                cantidad_origen=cantidad_origen_capa,
                cantidad_resultado=cantidad_resultado_capa,
                costo_unitario_origen=lote_item_origen.costo_unitario,
                costo_unitario_resultado=costo_unitario_resultado,
            ))
        movimiento_entrada.lote_item_id = db.query(models.LoteItem).filter(
            models.LoteItem.lote_id == lote.id
        ).order_by(models.LoteItem.id.asc()).first().id

        db.commit()
        background_tasks.add_task(manager.broadcast, "stock_actualizado", {"tipo": "conversion", "operacion_id": str(conversion.id)})
        background_tasks.add_task(manager.broadcast_cuenta, str(almacen.cuenta_admin_id), "precios_actualizados", {"tipo": "conversion", "operacion_id": str(conversion.id)})
        return schemas.ConversionInventarioResponse(
            operacion_id=conversion.id, numero_operacion=numero,
            cantidad_origen=cantidad_origen, cantidad_resultado=cantidad_resultado,
            costo_total=costo_total, costo_unitario_resultado=costo_unitario_resultado,
        )
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error al procesar conversión: {str(exc)}")

# === AJUSTE MASIVO DE STOCK ===
@router.post("/ajustes", response_model=schemas.AjusteResponse)
def realizar_ajuste_masivo(
    data: schemas.AjusteRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)):

    _require_module_action(current_user, ["inventario", "operaciones"], "stock_ajustar", "No autorizado: stock_ajustar")

    almacen = db.query(models.Almacen).filter(models.Almacen.id == data.almacen_id).first()
    if not almacen:
        raise HTTPException(status_code=404, detail="Almacén no encontrado")
    assert_almacen_access(db, current_user, data.almacen_id)

    try:
        ajuste = _aplicar_ajuste_inventario(
            db,
            current_user,
            almacen,
            data.motivo,
            data.observacion,
            [
                {
                    "producto_id": item.producto_id,
                    "cantidad_base": item.cantidad_base,
                    "costo_unitario": item.costo_unitario,
                }
                for item in data.items
            ],
            tipo_origen="manual",
        )
        detalles = db.query(models.MovimientoStock).filter(
            models.MovimientoStock.operacion_id == ajuste.id
        ).all()
        background_tasks.add_task(manager.broadcast, "stock_actualizado", {"tipo": "ajuste_masivo", "operacion_id": str(ajuste.id)})
        return schemas.AjusteResponse(
            operacion_id=ajuste.id,
            numero_operacion=ajuste.numero_operacion,
            exitosos=len(ajuste.items),
            fallidos=0,
            mensajes=[],
            detalles=detalles
        )

    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error en transacción: {str(e)}")


@router.get("/ajustes", response_model=list[schemas.AjusteInventarioResponse])
def listar_ajustes(
    almacen_id: Optional[UUID] = None,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_module_action(current_user, ["inventario", "operaciones"], "stock_ajustar", "No autorizado: stock_ajustar")
    query = db.query(models.AjusteInventario)
    if almacen_id:
        assert_almacen_access(db, current_user, almacen_id)
        query = query.filter(models.AjusteInventario.almacen_id == almacen_id)
    elif not is_superadmin(current_user):
        query = query.filter(models.AjusteInventario.almacen_id.in_(get_allowed_almacen_ids(db, current_user)))
    ajustes = query.options(
        joinedload(models.AjusteInventario.almacen),
        joinedload(models.AjusteInventario.usuario),
        selectinload(models.AjusteInventario.items),
    ).order_by(models.AjusteInventario.creado_en.desc()).limit(200).all()
    return [_ajuste_to_response(a, incluir_items=False) for a in ajustes]


@router.get("/ajustes/{ajuste_id}", response_model=schemas.AjusteInventarioResponse)
def obtener_ajuste(
    ajuste_id: UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_module_action(current_user, ["inventario", "operaciones"], "stock_ajustar", "No autorizado: stock_ajustar")
    ajuste = db.query(models.AjusteInventario).options(
        joinedload(models.AjusteInventario.almacen),
        joinedload(models.AjusteInventario.usuario),
        selectinload(models.AjusteInventario.items).joinedload(models.AjusteInventarioItem.producto),
        selectinload(models.AjusteInventario.items).selectinload(models.AjusteInventarioItem.lotes),
    ).filter(models.AjusteInventario.id == ajuste_id).first()
    if not ajuste:
        raise HTTPException(status_code=404, detail="Ajuste no encontrado")
    assert_almacen_access(db, current_user, ajuste.almacen_id)
    return _ajuste_to_response(ajuste, incluir_items=True)

@router.get("/productos/{producto_id}/historial-precios", response_model=list[schemas.HistorialPrecio])
def ver_historial_precios(producto_id: UUID, db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    _require_perm(current_user, "inventario", "No autorizado: historial de precios")
    producto = db.query(models.Producto).filter(models.Producto.id == producto_id).first()
    if not producto:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    _assert_producto_access(current_user, producto)
    return db.query(models.HistorialPrecio).filter(
        models.HistorialPrecio.producto_id == producto_id
    ).order_by(models.HistorialPrecio.creado_en.desc()).all()


@router.get("/productos/{producto_id}/historial-precios-presentacion")
def listar_historial_precios_presentacion(
    producto_id: UUID,
    sucursal_id: UUID | None = None,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_perm(current_user, "inventario", "No autorizado: inventario")
    producto = db.query(models.Producto).filter(models.Producto.id == producto_id).first()
    if not producto:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    _assert_producto_access(current_user, producto)
    query = db.query(
        models.HistorialPrecioPresentacion,
        models.ProductoPresentacion,
        models.Sucursal,
    ).join(
        models.ProductoPresentacion,
        models.ProductoPresentacion.id == models.HistorialPrecioPresentacion.presentacion_id,
    ).join(
        models.Sucursal,
        models.Sucursal.id == models.HistorialPrecioPresentacion.sucursal_id,
    ).filter(models.ProductoPresentacion.producto_id == producto.id)
    if sucursal_id:
        assert_sucursal_access(current_user, sucursal_id)
        query = query.filter(models.HistorialPrecioPresentacion.sucursal_id == sucursal_id)
    return [{
        "id": str(row.id),
        "sucursal_id": str(row.sucursal_id),
        "sucursal_nombre": sucursal.nombre,
        "presentacion_id": str(row.presentacion_id),
        "presentacion_nombre": presentacion.nombre,
        "precio_venta_anterior": float(row.precio_venta_anterior) if row.precio_venta_anterior is not None else None,
        "precio_venta_nuevo": float(row.precio_venta_nuevo),
        "precio_minimo_anterior": float(row.precio_minimo_anterior) if row.precio_minimo_anterior is not None else None,
        "precio_minimo_nuevo": float(row.precio_minimo_nuevo) if row.precio_minimo_nuevo is not None else None,
        "activo_anterior": row.activo_anterior,
        "activo_nuevo": row.activo_nuevo,
        "origen": row.origen,
        "usuario_id": str(row.usuario_id) if row.usuario_id else None,
        "creado_en": to_local_iso(row.creado_en),
    } for row, presentacion, sucursal in query.order_by(models.HistorialPrecioPresentacion.creado_en.desc()).limit(500).all()]

# === MOVIMIENTOS DE STOCK ===
@router.get("/movimientos", response_model=list[schemas.MovimientoStock])
def listar_movimientos(
    tipo: str = None,
    producto_id: UUID = None,
    almacen_id: UUID = None,
    fecha_desde: str = None,
    fecha_hasta: str = None,
    ordenar_por: str = 'fecha',
    orden: str = 'desc',
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["inventario", "operaciones"], "No autorizado: movimientos")
    query = db.query(models.MovimientoStock).options(
        selectinload(models.MovimientoStock.producto),
        selectinload(models.MovimientoStock.almacen),
    )
    if tipo:
        query = query.filter(models.MovimientoStock.tipo == tipo)
    if producto_id:
        query = query.filter(models.MovimientoStock.producto_id == producto_id)
    if almacen_id:
        assert_almacen_access(db, current_user, almacen_id)
        query = query.filter(models.MovimientoStock.almacen_id == almacen_id)
    elif not is_superadmin(current_user):
        query = query.filter(models.MovimientoStock.almacen_id.in_(get_allowed_almacen_ids(db, current_user)))
    
    if fecha_desde:
        try:
            local_start, _ = local_to_utc_range(fecha_desde)
            query = query.filter(models.MovimientoStock.creado_en >= local_start)
        except ValueError:
            pass
    
    if fecha_hasta:
        try:
            _, local_end = local_to_utc_range(fecha_hasta)
            query = query.filter(models.MovimientoStock.creado_en < local_end)
        except ValueError:
            pass
    
    ordenamiento = models.MovimientoStock.creado_en
    if ordenar_por == 'tipo':
        ordenamiento = models.MovimientoStock.tipo
    elif ordenar_por == 'cantidad':
        ordenamiento = models.MovimientoStock.cantidad
    
    if orden == 'asc':
        query = query.order_by(ordenamiento.asc(), models.MovimientoStock.id.asc())
    else:
        query = query.order_by(ordenamiento.desc(), models.MovimientoStock.id.desc())
    
    return query.offset(skip).limit(limit).all()

def _movimiento_to_dict(m, usuarios=None, proveedores=None, sucursales=None):
    d = schemas.MovimientoStock.model_validate(m).model_dump()
    d['creado_en'] = to_local_iso(m.creado_en)
    d['anulado_en'] = to_local_iso(m.anulado_en)
    if m.producto:
        d['producto_nombre'] = m.producto.nombre
        d['producto_codigo'] = m.producto.codigo or ''
    else:
        d['producto_nombre'] = ''
        d['producto_codigo'] = ''
    usuarios = usuarios or {}
    proveedores = proveedores or {}
    sucursales = sucursales or {}
    usuario = usuarios.get(m.usuario_id)
    anulador = usuarios.get(m.anulado_por)
    proveedor = proveedores.get(m.proveedor_id)
    almacen = m.almacen
    sucursal = sucursales.get(almacen.sucursal_id) if almacen else None
    d['usuario_nombre'] = (usuario.nombre_completo or usuario.nombre_usuario) if usuario else None
    d['anulado_por_nombre'] = (anulador.nombre_completo or anulador.nombre_usuario) if anulador else None
    d['proveedor_nombre'] = proveedor.nombre if proveedor else None
    d['almacen_nombre'] = almacen.nombre if almacen else None
    d['sucursal_id'] = almacen.sucursal_id if almacen else None
    d['sucursal_nombre'] = sucursal.nombre if sucursal else None
    d['venta_id'] = m.ref_id if (m.numero_operacion or '').startswith('VTA-') else None
    return d


def _movimientos_to_dict(movimientos):
    if not movimientos:
        return []
    session = object_session(movimientos[0])
    usuario_ids = {value for m in movimientos for value in (m.usuario_id, m.anulado_por) if value}
    proveedor_ids = {m.proveedor_id for m in movimientos if m.proveedor_id}
    sucursal_ids = {m.almacen.sucursal_id for m in movimientos if m.almacen and m.almacen.sucursal_id}
    usuarios = {u.id: u for u in session.query(Usuario).filter(Usuario.id.in_(usuario_ids)).all()} if usuario_ids else {}
    proveedores = {p.id: p for p in session.query(models.Proveedor).filter(models.Proveedor.id.in_(proveedor_ids)).all()} if proveedor_ids else {}
    sucursales = {s.id: s for s in session.query(models.Sucursal).filter(models.Sucursal.id.in_(sucursal_ids)).all()} if sucursal_ids else {}
    return [_movimiento_to_dict(m, usuarios, proveedores, sucursales) for m in movimientos]

@router.get("/movimientos/all")
def listar_movimientos_all(
    tipo: str = None,
    producto_id: UUID = None,
    almacen_id: UUID = None,
    fecha_desde: str = None,
    fecha_hasta: str = None,
    ordenar_por: str = 'fecha',
    orden: str = 'desc',
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["inventario", "operaciones"], "No autorizado: movimientos")
    query = db.query(models.MovimientoStock).options(
        selectinload(models.MovimientoStock.producto),
        selectinload(models.MovimientoStock.almacen),
    )
    if tipo:
        query = query.filter(models.MovimientoStock.tipo == tipo)
    if producto_id:
        query = query.filter(models.MovimientoStock.producto_id == producto_id)
    if almacen_id:
        assert_almacen_access(db, current_user, almacen_id)
        query = query.filter(models.MovimientoStock.almacen_id == almacen_id)
    elif not is_superadmin(current_user):
        query = query.filter(models.MovimientoStock.almacen_id.in_(get_allowed_almacen_ids(db, current_user)))
    
    if fecha_desde:
        try:
            local_start, _ = local_to_utc_range(fecha_desde)
            query = query.filter(models.MovimientoStock.creado_en >= local_start)
        except ValueError:
            pass
    
    if fecha_hasta:
        try:
            _, local_end = local_to_utc_range(fecha_hasta)
            query = query.filter(models.MovimientoStock.creado_en < local_end)
        except ValueError:
            pass
    
    ordenamiento = models.MovimientoStock.creado_en
    if ordenar_por == 'tipo':
        ordenamiento = models.MovimientoStock.tipo
    elif ordenar_por == 'cantidad':
        ordenamiento = models.MovimientoStock.cantidad
    
    if orden == 'asc':
        query = query.order_by(ordenamiento.asc(), models.MovimientoStock.id.asc())
    else:
        query = query.order_by(ordenamiento.desc(), models.MovimientoStock.id.desc())
    
    movimientos = query.offset(skip).limit(limit).all()
    return _movimientos_to_dict(movimientos)

@router.get("/movimientos/flat")
def listar_movimientos_flat(
    tipo: str = None,
    producto_id: UUID = None,
    almacen_id: UUID = None,
    fecha_desde: str = None,
    fecha_hasta: str = None,
    ordenar_por: str = 'fecha',
    orden: str = 'desc',
    skip: int = Query(0, ge=0),
    limit: int = Query(500, ge=1, le=500),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["inventario", "operaciones"], "No autorizado: movimientos")
    query = db.query(models.MovimientoStock).options(
        selectinload(models.MovimientoStock.producto),
        selectinload(models.MovimientoStock.almacen),
    )
    if tipo:
        query = query.filter(models.MovimientoStock.tipo == tipo)
    if producto_id:
        query = query.filter(models.MovimientoStock.producto_id == producto_id)
    if almacen_id:
        assert_almacen_access(db, current_user, almacen_id)
        query = query.filter(models.MovimientoStock.almacen_id == almacen_id)
    elif not is_superadmin(current_user):
        query = query.filter(models.MovimientoStock.almacen_id.in_(get_allowed_almacen_ids(db, current_user)))
    
    if fecha_desde:
        try:
            local_start, _ = local_to_utc_range(fecha_desde)
            query = query.filter(models.MovimientoStock.creado_en >= local_start)
        except ValueError:
            pass
    
    if fecha_hasta:
        try:
            _, local_end = local_to_utc_range(fecha_hasta)
            query = query.filter(models.MovimientoStock.creado_en < local_end)
        except ValueError:
            pass
    
    ordenamiento = models.MovimientoStock.creado_en
    if ordenar_por == 'tipo':
        ordenamiento = models.MovimientoStock.tipo
    elif ordenar_por == 'cantidad':
        ordenamiento = models.MovimientoStock.cantidad
    
    if orden == 'asc':
        query = query.order_by(ordenamiento.asc(), models.MovimientoStock.id.asc())
    else:
        query = query.order_by(ordenamiento.desc(), models.MovimientoStock.id.desc())
    
    movimientos = query.offset(skip).limit(limit).all()
    return _movimientos_to_dict(movimientos)

@router.post("/movimientos/{movimiento_id}/anular", response_model=schemas.MovimientoStock)
def anular_movimiento(
    movimiento_id: UUID,
    body: schemas.AnularMovimientoRequest,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["inventario", "operaciones"], "stock_ajustar", "No autorizado: stock_ajustar")
    mov_actual = db.query(models.MovimientoStock).filter(models.MovimientoStock.id == movimiento_id).first()
    if not mov_actual:
        raise HTTPException(status_code=404, detail="Movimiento no encontrado o ya anulado")
    if mov_actual.tipo in {"conversion_in", "conversion_out"}:
        raise HTTPException(status_code=409, detail="Anule la conversión completa desde el historial de Operaciones")
    assert_almacen_access(db, current_user, mov_actual.almacen_id)
    mov = crud.anular_movimiento(db, movimiento_id, current_user.id, body.motivo)
    if not mov:
        raise HTTPException(status_code=404, detail="Movimiento no encontrado o ya anulado")
    return mov

@router.post("/movimientos/anular-grupo", response_model=list[schemas.MovimientoStock])
def anular_grupo_movimientos(
    body: schemas.AnularOperacionRequest,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["inventario", "operaciones"], "stock_ajustar", "No autorizado: stock_ajustar")
    operacion_id = body.operacion_id

    conversion = db.query(models.ConversionInventario).filter(
        models.ConversionInventario.id == operacion_id
    ).with_for_update().first()
    if conversion:
        if not body.motivo or not body.motivo.strip():
            raise HTTPException(status_code=400, detail="El motivo de anulación es obligatorio")
        assert_almacen_access(db, current_user, conversion.almacen_id)
        if conversion.anulado:
            raise HTTPException(status_code=409, detail="La conversión ya está anulada")
        try:
            capas = db.query(models.ConversionInventarioCapa).filter(
                models.ConversionInventarioCapa.conversion_id == conversion.id
            ).with_for_update().all()
            if not capas:
                raise HTTPException(status_code=409, detail="La conversión no tiene trazabilidad FIFO para anularse")
            stock_origen = db.query(models.Stock).filter(
                models.Stock.producto_id == conversion.producto_origen_id,
                models.Stock.almacen_id == conversion.almacen_id,
            ).with_for_update().first()
            stock_resultado = db.query(models.Stock).filter(
                models.Stock.producto_id == conversion.producto_resultado_id,
                models.Stock.almacen_id == conversion.almacen_id,
            ).with_for_update().first()
            if not stock_origen or not stock_resultado or Decimal(str(stock_resultado.cantidad or 0)) < Decimal(str(conversion.cantidad_resultado)):
                raise HTTPException(status_code=409, detail="No hay stock resultante suficiente para revertir la conversión")

            resultado_items = [c.lote_item_resultado for c in capas]
            reservations = reservas_activas_por_lote_item(db, [i.id for i in resultado_items])
            for capa in capas:
                restante = Decimal(str(capa.lote_item_resultado.cantidad_restante or 0))
                reservado = Decimal(str(reservations.get(str(capa.lote_item_resultado_id), 0)))
                if restante < Decimal(str(capa.cantidad_resultado)) or reservado > 0:
                    raise HTTPException(
                        status_code=409,
                        detail="No se puede anular: parte del lote convertido ya se vendió, trasladó o reservó",
                    )

            stock_origen_antes = Decimal(str(stock_origen.cantidad))
            stock_resultado_antes = Decimal(str(stock_resultado.cantidad))
            stock_origen.cantidad = (stock_origen_antes + Decimal(str(conversion.cantidad_origen))).quantize(Decimal("0.000001"))
            stock_resultado.cantidad = (stock_resultado_antes - Decimal(str(conversion.cantidad_resultado))).quantize(Decimal("0.000001"))
            crud.sincronizar_stock_ubicacion(db, conversion.producto_origen_id, conversion.almacen_id, conversion.cantidad_origen)
            crud.sincronizar_stock_ubicacion(db, conversion.producto_resultado_id, conversion.almacen_id, -conversion.cantidad_resultado)
            for capa in capas:
                origen_item = db.query(models.LoteItem).filter(
                    models.LoteItem.id == capa.lote_item_origen_id
                ).with_for_update().first()
                resultado_item = db.query(models.LoteItem).filter(
                    models.LoteItem.id == capa.lote_item_resultado_id
                ).with_for_update().first()
                if not origen_item or not resultado_item:
                    raise HTTPException(status_code=409, detail="No se pudo validar la trazabilidad de los lotes")
                origen_item.cantidad_restante = (Decimal(str(origen_item.cantidad_restante)) + Decimal(str(capa.cantidad_origen))).quantize(Decimal("0.000001"))
                resultado_item.cantidad_restante = (Decimal(str(resultado_item.cantidad_restante)) - Decimal(str(capa.cantidad_resultado))).quantize(Decimal("0.000001"))

            movimientos = db.query(models.MovimientoStock).filter(
                models.MovimientoStock.operacion_id == conversion.id,
                models.MovimientoStock.anulado == False,
            ).with_for_update().all()
            if len(movimientos) != 2:
                raise HTTPException(status_code=409, detail="La conversión no tiene sus dos movimientos de stock; no se puede revertir con seguridad")
            ahora = utc_now()
            for mov in movimientos:
                mov.anulado = True
                mov.anulado_en = ahora
                mov.anulado_por = current_user.id
                mov.anulado_motivo = body.motivo.strip()[:500]
            conversion.anulado = True
            conversion.anulado_en = ahora
            conversion.anulado_por = current_user.id
            conversion.anulado_motivo = body.motivo.strip()[:500]
            db.commit()
            return movimientos
        except HTTPException:
            db.rollback()
            raise
        except Exception:
            db.rollback()
            raise

    movimientos = db.query(models.MovimientoStock).filter(
        models.MovimientoStock.operacion_id == operacion_id,
        models.MovimientoStock.anulado == False
    ).with_for_update().all()
    
    if not movimientos:
        raise HTTPException(status_code=404, detail="No se encontraron movimientos para esta operación")
    if not body.motivo or not body.motivo.strip():
        raise HTTPException(status_code=400, detail="El motivo de anulación es obligatorio")
    for mov in movimientos:
        assert_almacen_access(db, current_user, mov.almacen_id)

    try:
        anulados = []
        for mov in movimientos:
            result = crud.anular_movimiento(db, mov.id, current_user.id, body.motivo.strip(), commit=False)
            if not result:
                raise HTTPException(status_code=409, detail="La operación cambió mientras se procesaba; no se anuló ningún movimiento")
            anulados.append(result)
        db.commit()
        return anulados
    except Exception:
        db.rollback()
        raise

def _editar_entrada_atomica(
    db: Session,
    operacion_id: UUID,
    body: schemas.EditarOperacionRequest,
    movimientos: list[models.MovimientoStock],
    current_user: Usuario,
):
    """Reemplaza una entrada preservando las capas FIFO y el historial original."""
    primer = movimientos[0]
    almacen_id = primer.almacen_id
    if any(m.almacen_id != almacen_id or m.tipo != "entrada" for m in movimientos):
        raise HTTPException(status_code=409, detail="La operación no es una entrada homogénea y no puede corregirse automáticamente")
    almacen = db.query(models.Almacen).filter(models.Almacen.id == almacen_id).first()
    if not almacen:
        raise HTTPException(status_code=404, detail="Almacén de la entrada no encontrado")

    originales_por_producto: dict[UUID, models.MovimientoStock] = {}
    lotes_por_movimiento: dict[UUID, tuple[models.Lote, models.LoteItem]] = {}
    for mov in movimientos:
        if mov.producto_id in originales_por_producto:
            raise HTTPException(
                status_code=409,
                detail="La entrada contiene varias líneas del mismo producto; no se puede asociar cada lote con seguridad. Corrija las presentaciones por separado.",
            )
        originales_por_producto[mov.producto_id] = mov
        lote_item = None
        if mov.lote_item_id:
            lote_item = db.query(models.LoteItem).filter(
                models.LoteItem.id == mov.lote_item_id
            ).with_for_update().first()
        if lote_item is None:
            lote_item = db.query(models.LoteItem).join(models.Lote).filter(
                models.Lote.movimiento_id == mov.id,
                models.LoteItem.producto_id == mov.producto_id,
            ).with_for_update().first()
        if lote_item:
            lote = db.query(models.Lote).filter(models.Lote.id == lote_item.lote_id).with_for_update().first()
            if lote:
                lotes_por_movimiento[mov.id] = (lote, lote_item)

    if body.items is None:
        filas = [{
            "producto_id": str(m.producto_id),
            "cantidad": str(m.cantidad),
            "precio_compra": str(m.precio_compra) if m.precio_compra is not None else None,
            "precio_venta": str(m.precio_venta) if m.precio_venta is not None else None,
        } for m in movimientos]
    else:
        filas = body.items
    if not filas or len(filas) > 500:
        raise HTTPException(status_code=400, detail="La entrada debe contener entre 1 y 500 productos")

    normalizadas = []
    ids_vistos: set[UUID] = set()
    productos: dict[UUID, models.Producto] = {}
    for fila in filas:
        try:
            producto_id = UUID(str(fila.get("producto_id")))
            cantidad = Decimal(str(fila.get("cantidad")))
            costo_raw = fila.get("precio_compra")
            precio_raw = fila.get("precio_venta")
            costo = Decimal(str(costo_raw)) if costo_raw is not None else None
            precio_venta = Decimal(str(precio_raw)) if precio_raw is not None else None
        except (ValueError, TypeError, InvalidOperation, AttributeError):
            raise HTTPException(status_code=400, detail="Uno de los productos de la entrada tiene datos inválidos")
        if producto_id in ids_vistos:
            raise HTTPException(status_code=400, detail="No se permiten productos repetidos al corregir una entrada")
        if not cantidad.is_finite() or cantidad <= 0:
            raise HTTPException(status_code=400, detail="Las cantidades deben ser mayores a cero")
        if costo is not None and (not costo.is_finite() or costo < 0):
            raise HTTPException(status_code=400, detail="El costo de compra no puede ser negativo")
        if precio_venta is not None and (not precio_venta.is_finite() or precio_venta < 0):
            raise HTTPException(status_code=400, detail="El precio de venta no puede ser negativo")
        producto = db.query(models.Producto).filter(models.Producto.id == producto_id).first()
        if not producto or producto.cuenta_admin_id != almacen.cuenta_admin_id:
            raise HTTPException(status_code=400, detail="El producto no pertenece a la cuenta del almacén")
        ids_vistos.add(producto_id)
        productos[producto_id] = producto
        original = originales_por_producto.get(producto_id)
        normalizadas.append({
            "producto_id": producto_id,
            "cantidad": cantidad.quantize(Decimal("0.000001")),
            "precio_compra": costo if costo is not None else (Decimal(str(original.precio_compra)) if original and original.precio_compra is not None else Decimal(str(producto.precio_compra or 0))),
            "precio_venta": precio_venta if precio_venta is not None else (Decimal(str(original.precio_venta)) if original and original.precio_venta is not None else None),
            "nota": (fila.get("nota") or body.nota or (original.nota if original else None)),
        })

    for mov in movimientos:
        par = lotes_por_movimiento.get(mov.id)
        if not par:
            continue
        lote, lote_item = par
        consumido = Decimal(str(lote_item.cantidad_original or 0)) - Decimal(str(lote_item.cantidad_restante or 0))
        reemplazo = next((row for row in normalizadas if row["producto_id"] == mov.producto_id), None)
        if consumido > 0 and (reemplazo is None or reemplazo["cantidad"] < consumido):
            raise HTTPException(
                status_code=409,
                detail=f"No se puede reducir o quitar {mov.producto.nombre if mov.producto else 'el producto'}: el lote ya tiene {consumido} unidades consumidas o transferidas.",
            )

    try:
        stocks: dict[UUID, models.Stock | None] = {}
        for mov in movimientos:
            stock = db.query(models.Stock).filter(
                models.Stock.producto_id == mov.producto_id,
                models.Stock.almacen_id == almacen_id,
            ).with_for_update().first()
            if stock is None or Decimal(str(stock.cantidad or 0)) < Decimal(str(mov.cantidad)):
                raise HTTPException(status_code=409, detail="El stock actual no permite revertir la entrada sin dejar cantidades negativas")
            stock.cantidad = (Decimal(str(stock.cantidad)) - Decimal(str(mov.cantidad))).quantize(Decimal("0.000001"))
            crud.sincronizar_stock_ubicacion(db, mov.producto_id, almacen_id, -Decimal(str(mov.cantidad)))
            stocks[mov.producto_id] = stock

        for mov in movimientos:
            mov.anulado = True
            mov.anulado_en = utc_now()
            mov.anulado_por = current_user.id
            motivo = (body.motivo or body.nota or "Corrección de entrada").strip()
            mov.anulado_motivo = f"Editado - original: {motivo}"[:500]

        lotes_activos: dict[UUID, models.Lote] = {}
        for mov in movimientos:
            par = lotes_por_movimiento.get(mov.id)
            if par:
                lote, lote_item = par
                reemplazo = next((row for row in normalizadas if row["producto_id"] == mov.producto_id), None)
                consumido = Decimal(str(lote_item.cantidad_original or 0)) - Decimal(str(lote_item.cantidad_restante or 0))
                if reemplazo is None:
                    lote_item.cantidad_restante = Decimal("0")
                    lote.esta_activo = False
                else:
                    lote.esta_activo = True
                    lote_item.cantidad_original = reemplazo["cantidad"]
                    lote_item.cantidad_restante = reemplazo["cantidad"] - consumido
                    lote_item.costo_unitario = reemplazo["precio_compra"]
                    if reemplazo["precio_venta"] is not None:
                        lote_item.precio_venta = reemplazo["precio_venta"]
                    lotes_activos[lote.id] = lote

        nuevos_por_lote: dict[UUID, list[models.MovimientoStock]] = {}
        for fila in normalizadas:
            producto_id = fila["producto_id"]
            producto = productos[producto_id]
            stock = stocks.get(producto_id)
            if stock is None:
                stock = db.query(models.Stock).filter(
                    models.Stock.producto_id == producto_id,
                    models.Stock.almacen_id == almacen_id,
                ).with_for_update().first()
            antes = Decimal(str(stock.cantidad or 0)) if stock else Decimal("0")
            if stock:
                stock.cantidad = (antes + fila["cantidad"]).quantize(Decimal("0.000001"))
            else:
                stock = models.Stock(producto_id=producto_id, almacen_id=almacen_id, cantidad=fila["cantidad"])
                db.add(stock)
            if Decimal(str(stock.cantidad or 0)) < stock_reservado(db, producto_id, almacen_id):
                raise HTTPException(status_code=409, detail="La corrección dejaría el stock por debajo de las reservas activas")
            crud.sincronizar_stock_ubicacion(db, producto_id, almacen_id, fila["cantidad"])

            nuevo = models.MovimientoStock(
                operacion_id=operacion_id,
                tipo="entrada",
                producto_id=producto_id,
                almacen_id=almacen_id,
                cantidad=fila["cantidad"],
                precio_compra=fila["precio_compra"],
                precio_venta=fila["precio_venta"],
                stock_antes=antes,
                stock_despues=stock.cantidad,
                usuario_id=current_user.id,
                nota=fila["nota"],
                numero_operacion=primer.numero_operacion,
                proveedor_id=body.proveedor_id if body.proveedor_id is not None else primer.proveedor_id,
                numero_factura=body.numero_factura if body.numero_factura is not None else primer.numero_factura,
                creado_en=utc_now(),
            )
            db.add(nuevo)
            db.flush()

            original = originales_por_producto.get(producto_id)
            par = lotes_por_movimiento.get(original.id) if original else None
            if par:
                lote, lote_item = par
            else:
                lote = models.Lote(
                    almacen_id=almacen_id,
                    numero_lote=f"COR-{str(nuevo.id)[:8]}",
                    movimiento_id=nuevo.id,
                    usuario_id=current_user.id,
                    nota=fila["nota"],
                    esta_activo=True,
                )
                db.add(lote)
                db.flush()
                lote_item = models.LoteItem(
                    lote_id=lote.id,
                    producto_id=producto_id,
                    costo_unitario=fila["precio_compra"],
                    precio_venta=fila["precio_venta"],
                    cantidad_original=fila["cantidad"],
                    cantidad_restante=fila["cantidad"],
                )
                db.add(lote_item)
                db.flush()
            nuevo.lote_item_id = lote_item.id
            lote.esta_activo = True
            lotes_activos[lote.id] = lote
            nuevos_por_lote.setdefault(lote.id, []).append(nuevo)

        for lote_id, lote in lotes_activos.items():
            activos = db.query(models.LoteItem.id).filter(
                models.LoteItem.lote_id == lote_id,
                models.LoteItem.cantidad_restante > 0,
            ).first()
            if not activos:
                lote.esta_activo = False
            elif nuevos_por_lote.get(lote_id):
                lote.movimiento_id = nuevos_por_lote[lote_id][0].id

        # Recalcular el costo global desde las capas restantes; los tickets
        # conservan su snapshot en DetalleVentaLote.costo_unitario.
        for producto_id in ids_vistos | set(originales_por_producto):
            producto = productos.get(producto_id) or db.query(models.Producto).filter(models.Producto.id == producto_id).first()
            if not producto:
                continue
            filas_costos = db.query(models.LoteItem.cantidad_restante, models.LoteItem.costo_unitario).join(
                models.Lote, models.Lote.id == models.LoteItem.lote_id
            ).join(models.Almacen, models.Almacen.id == models.Lote.almacen_id).filter(
                models.LoteItem.producto_id == producto_id,
                models.Lote.esta_activo == True,
                models.LoteItem.cantidad_restante > 0,
                models.Almacen.cuenta_admin_id == producto.cuenta_admin_id,
            ).all()
            total_cantidad = sum((Decimal(str(row[0])) for row in filas_costos), Decimal("0"))
            if total_cantidad > 0:
                promedio = sum((Decimal(str(row[0])) * Decimal(str(row[1])) for row in filas_costos), Decimal("0")) / total_cantidad
                anterior = Decimal(str(producto.precio_compra or 0))
                producto.precio_compra = promedio.quantize(Decimal("0.01"))
                _registrar_historial_precio_si_cambia(db, producto, anterior, Decimal(str(producto.precio_venta or 0)), current_user.id)

        db.commit()
        return {"success": True, "mensaje": "Entrada corregida correctamente"}
    except Exception:
        db.rollback()
        raise


@router.put("/movimientos/operacion/{operacion_id}")
def editar_operacion(
    operacion_id: UUID,
    body: schemas.EditarOperacionRequest,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)):

    _require_module_action(current_user, ["inventario", "operaciones"], "stock_ajustar", "No autorizado: stock_ajustar")

    if db.query(models.ConversionInventario.id).filter(models.ConversionInventario.id == operacion_id).first():
        raise HTTPException(status_code=409, detail="Las conversiones no se editan; anule la operación y registre una nueva")
    
    movimientos = db.query(models.MovimientoStock).filter(
        models.MovimientoStock.operacion_id == operacion_id,
        models.MovimientoStock.anulado == False
    ).with_for_update().all()

    if not movimientos:
        movimientos = db.query(models.MovimientoStock).filter(
            models.MovimientoStock.ref_id == operacion_id,
            models.MovimientoStock.anulado == False
        ).with_for_update().all()

    if not movimientos:
        raise HTTPException(status_code=404, detail="No se encontraron movimientos para esta operación")
    for mov in movimientos:
        assert_almacen_access(db, current_user, mov.almacen_id)
    
    primer = movimientos[0]
    tipo_op = primer.tipo

    if tipo_op == "entrada":
        return _editar_entrada_atomica(db, operacion_id, body, movimientos, current_user)

    # Lotes creados por las entradas originales (Lote.movimiento_id) -- se
    # anulan/recrean los MovimientoStock pero el Lote/LoteItem asociado debe
    # seguir reflejando la cantidad/costo corregidos, o el Centro de Precios
    # ("Ver costos por lote") se queda mostrando siempre el primer ingreso.
    lotes_por_producto: dict[str, tuple[models.Lote, models.LoteItem]] = {}
    if tipo_op == 'entrada':
        for m in movimientos:
            lote = db.query(models.Lote).filter(
                models.Lote.movimiento_id == m.id,
                models.Lote.esta_activo == True,
            ).first()
            if not lote:
                continue
            item = next((it for it in lote.items if it.producto_id == m.producto_id), None)
            if item:
                lotes_por_producto[str(m.producto_id)] = (lote, item)

        # Validar ANTES de anular nada: si una corrección reduce la cantidad
        # por debajo de lo que ese lote ya reporta consumido (vendido/usado
        # vía FIFO), abortar sin tocar la base -- no se puede representar un
        # lote con menos unidades originales que las ya consumidas.
        if body.items:
            for item_data in body.items:
                par = lotes_por_producto.get(str(item_data['producto_id']))
                if not par:
                    continue
                lote, lote_item = par
                nueva_cantidad = Decimal(str(item_data['cantidad']))
                consumido = lote_item.cantidad_original - lote_item.cantidad_restante
                nueva_restante = lote_item.cantidad_restante + (nueva_cantidad - lote_item.cantidad_original)
                if nueva_restante < 0:
                    raise HTTPException(
                        status_code=400,
                        detail=(
                            f"No se puede corregir la cantidad del lote {lote.numero_lote or ''} a "
                            f"{nueva_cantidad}: ya se consumieron {consumido} unidades de ese lote."
                        ),
                    )

    # Revertir stock original
    if tipo_op in ('entrada', 'transferencia_in'):
        for m in movimientos:
            stock = db.query(models.Stock).filter(
                models.Stock.producto_id == m.producto_id,
                models.Stock.almacen_id == m.almacen_id
            ).first()
            if stock:
                stock.cantidad = Decimal(str(float(stock.cantidad) - float(m.cantidad)))
            crud.sincronizar_stock_ubicacion(db, m.producto_id, m.almacen_id, Decimal(str(-float(m.cantidad))))
            m.anulado = True
            m.anulado_en = utc_now()
            m.anulado_por = current_user.id
            m.anulado_motivo = f"Editado - original"
    elif tipo_op in ('salida', 'transferencia_out'):
        for m in movimientos:
            stock = db.query(models.Stock).filter(
                models.Stock.producto_id == m.producto_id,
                models.Stock.almacen_id == m.almacen_id
            ).first()
            if stock:
                stock.cantidad = Decimal(str(float(stock.cantidad) + float(m.cantidad)))
            crud.sincronizar_stock_ubicacion(db, m.producto_id, m.almacen_id, Decimal(str(float(m.cantidad))))
            m.anulado = True
            m.anulado_en = utc_now()
            m.anulado_por = current_user.id
            m.anulado_motivo = f"Editado - original"

    es_transferencia = tipo_op in ('transferencia_out', 'transferencia_in')
    almacenes = {}
    if es_transferencia:
        for m in movimientos:
            almacenes[m.tipo] = m.almacen_id
    
    # Crear nuevos movimientos con datos actualizados
    if body.items:
        for item_data in body.items:
            cantidad = Decimal(str(item_data['cantidad']))
            if es_transferencia:
                almacen_origen = almacenes.get('transferencia_out')
                almacen_destino = almacenes.get('transferencia_in')
                for mov_tipo, alm_id in [('transferencia_out', almacen_origen), ('transferencia_in', almacen_destino)]:
                    if not alm_id:
                        continue
                    cant = -cantidad if mov_tipo == 'transferencia_out' else cantidad
                    nuevo_mov = models.MovimientoStock(
                        producto_id=item_data['producto_id'],
                        almacen_id=alm_id,
                        cantidad=cant,
                        precio_compra=item_data.get('precio_compra'),
                        precio_venta=item_data.get('precio_venta'),
                        tipo=mov_tipo,
                        ref_id=operacion_id,
                        numero_operacion=primer.numero_operacion,
                        nota=item_data.get('nota') or body.nota,
                        usuario_id=current_user.id,
                        stock_antes=0,
                        stock_despues=0,
                        anulado=False,
                        creado_en=utc_now()
                    )
                    db.add(nuevo_mov)
                    db.flush()
                    stock = db.query(models.Stock).filter(
                        models.Stock.producto_id == item_data['producto_id'],
                        models.Stock.almacen_id == alm_id
                    ).first()
                    if stock:
                        stock.cantidad = Decimal(str(float(stock.cantidad) + float(cant)))
                        nuevo_mov.stock_antes = Decimal(str(float(stock.cantidad) - float(cant)))
                        nuevo_mov.stock_despues = stock.cantidad
                    else:
                        stock = models.Stock(
                            producto_id=item_data['producto_id'],
                            almacen_id=alm_id,
                            cantidad=cant
                        )
                        db.add(stock)
                        nuevo_mov.stock_antes = 0
                        nuevo_mov.stock_despues = cant
                    crud.sincronizar_stock_ubicacion(db, item_data['producto_id'], alm_id, Decimal(str(float(cant))))
            else:
                nuevo_mov = models.MovimientoStock(
                    producto_id=item_data['producto_id'],
                    almacen_id=primer.almacen_id,
                    cantidad=cantidad,
                    precio_compra=item_data.get('precio_compra'),
                    precio_venta=item_data.get('precio_venta'),
                    tipo=tipo_op,
                    operacion_id=operacion_id,
                    numero_operacion=primer.numero_operacion,
                    nota=item_data.get('nota') or body.nota,
                    usuario_id=current_user.id,
                    proveedor_id=body.proveedor_id,
                    numero_factura=body.numero_factura,
                    stock_antes=0,
                    stock_despues=0,
                    anulado=False,
                    creado_en=utc_now()
                )
                db.add(nuevo_mov)
                db.flush()
                
                stock = db.query(models.Stock).filter(
                    models.Stock.producto_id == item_data['producto_id'],
                    models.Stock.almacen_id == primer.almacen_id
                ).first()
                
                if stock:
                    if tipo_op == 'entrada':
                        stock.cantidad = Decimal(str(float(stock.cantidad) + float(item_data['cantidad'])))
                        nuevo_mov.stock_antes = Decimal(str(float(stock.cantidad) - float(item_data['cantidad'])))
                        nuevo_mov.stock_despues = stock.cantidad
                        crud.sincronizar_stock_ubicacion(db, item_data['producto_id'], primer.almacen_id, Decimal(str(float(item_data['cantidad']))))
                    elif tipo_op == 'salida':
                        stock.cantidad = Decimal(str(float(stock.cantidad) - float(item_data['cantidad'])))
                        nuevo_mov.stock_antes = Decimal(str(float(stock.cantidad) + float(item_data['cantidad'])))
                        nuevo_mov.stock_despues = stock.cantidad
                        crud.sincronizar_stock_ubicacion(db, item_data['producto_id'], primer.almacen_id, Decimal(str(-float(item_data['cantidad']))))
                else:
                    nuevo_mov.stock_antes = 0
                    nuevo_mov.stock_despues = float(item_data['cantidad'])

                if tipo_op == 'entrada':
                    par = lotes_por_producto.get(str(item_data['producto_id']))
                    if par:
                        lote, lote_item = par
                        nueva_cantidad = cantidad
                        if item_data.get('precio_compra') is not None:
                            lote_item.costo_unitario = Decimal(str(item_data['precio_compra']))
                        if item_data.get('precio_venta') is not None:
                            lote_item.precio_venta = Decimal(str(item_data['precio_venta']))
                        lote_item.cantidad_restante = lote_item.cantidad_restante + (nueva_cantidad - lote_item.cantidad_original)
                        lote_item.cantidad_original = nueva_cantidad
                        lote.movimiento_id = nuevo_mov.id

    db.commit()
    
    return {"success": True, "mensaje": "Operación actualizada correctamente"}

@router.get("/movimientos/agrupados", response_model=list[schemas.OperacionAgrupada])
def obtener_movimientos_agrupados(
    tipo_operacion: str = None,
    estado: str = None,
    fecha_desde: str = None,
    fecha_hasta: str = None,
    skip: int = 0,
    limit: int = 100000,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)):
    
    _require_any_perm(current_user, ["inventario", "operaciones"], "No autorizado: operaciones")
    start_filter = None
    end_filter = None
    if fecha_desde:
        s, _ = local_to_utc_range(fecha_desde)
        start_filter = s
    if fecha_hasta:
        _, e = local_to_utc_range(fecha_hasta)
        end_filter = e
    
    operaciones = []
    
    if not tipo_operacion or tipo_operacion in {'entrada', 'devolucion'}:
        query = db.query(models.MovimientoStock).filter(
            models.MovimientoStock.tipo.in_(['entrada', 'devolucion'])
        )
        if not is_superadmin(current_user):
            query = query.filter(models.MovimientoStock.almacen_id.in_(get_allowed_almacen_ids(db, current_user)))
        if start_filter: query = query.filter(models.MovimientoStock.creado_en >= start_filter)
        if end_filter: query = query.filter(models.MovimientoStock.creado_en < end_filter)
        movs = query.order_by(models.MovimientoStock.creado_en.desc()).all()
        
        grupos = {}
        for m in movs:
            key = m.numero_operacion or str(m.id)
            # Excluir movimientos generados por ventas POS (VTA-)
            if not key or key.startswith('VTA-'):
                continue
            if key not in grupos:
                grupos[key] = []
            grupos[key].append(m)
        
        for num_op, items in grupos.items():
            if not num_op:
                continue
            editados = [i for i in items if i.anulado and (i.anulado_motivo or '').startswith('Editado')]
            vigentes = [i for i in items if not i.anulado]
            finales_anulados = [i for i in items if i.anulado and not (i.anulado_motivo or '').startswith('Editado')]
            visibles = vigentes or finales_anulados or items
            primer = visibles[0]
            anulacion = next((i for i in items if i.anulado and not (i.anulado_motivo or '').startswith('Editado')), None)
            editor_id = editados[0].anulado_por if editados else None
            editor = db.query(Usuario).filter(Usuario.id == editor_id).first() if editor_id else None
            anulador = db.query(Usuario).filter(Usuario.id == anulacion.anulado_por).first() if anulacion and anulacion.anulado_por else None
            es_devolucion = bool(primer.tipo == 'devolucion' or num_op.startswith('DEV-') or (primer.nota or '').lower().startswith('devolución'))
            if tipo_operacion == 'entrada' and es_devolucion:
                continue
            if tipo_operacion == 'devolucion' and not es_devolucion:
                continue
            alm = db.query(models.Almacen).filter(models.Almacen.id == primer.almacen_id).first()
            usr = db.query(Usuario).filter(Usuario.id == primer.usuario_id).first()
            prov = None
            if hasattr(primer, 'proveedor_id') and primer.proveedor_id:
                prov = db.query(models.Proveedor).filter(models.Proveedor.id == primer.proveedor_id).first()
            anulado = not vigentes and any(i.anulado for i in items)
            total = sum(float(i.precio_compra or 0) * float(i.cantidad) for i in visibles)
            operaciones.append(schemas.OperacionAgrupada(
                operacion_id=primer.operacion_id,
                numero_operacion=num_op,
                tipo='entrada',
                tipo_operacion='devolucion' if es_devolucion else 'entrada',
                fecha=to_local_iso(primer.creado_en),
                almacen_id=primer.almacen_id,
                almacen_nombre=alm.nombre if alm else None,
                nota=primer.nota,
                usuario_id=primer.usuario_id,
                usuario_nombre=(usr.nombre_completo or usr.nombre_usuario) if usr else None,
                proveedor_nombre=prov.nombre if prov else None,
                total=Decimal(str(total)),
                cantidad_total=sum(i.cantidad for i in visibles),
                anulado=anulado,
                anulado_en=to_local_iso(anulacion.anulado_en) if anulacion else None,
                anulado_por=anulacion.anulado_por if anulacion else None,
                anulado_por_nombre=(anulador.nombre_completo or anulador.nombre_usuario) if anulador else None,
                anulado_motivo=anulacion.anulado_motivo if anulacion else None,
                editado_en=to_local_iso(max((i.anulado_en for i in editados if i.anulado_en), default=None)),
                editado_por=editor_id,
                editado_por_nombre=(editor.nombre_completo or editor.nombre_usuario) if editor else None,
                detalles=[{
                    'producto_id': i.producto_id,
                    'cantidad': float(i.cantidad),
                    'precio_compra': float(i.precio_compra) if i.precio_compra else 0,
                    'stock_antes': float(i.stock_antes) if i.stock_antes else 0,
                    'stock_despues': float(i.stock_despues) if i.stock_despues else 0,
                } for i in visibles]
            ))
    
    if not tipo_operacion or tipo_operacion == 'salida':
        query = db.query(models.MovimientoStock).filter(
            models.MovimientoStock.tipo == 'salida'
        )
        if not is_superadmin(current_user):
            query = query.filter(models.MovimientoStock.almacen_id.in_(get_allowed_almacen_ids(db, current_user)))
        if start_filter: query = query.filter(models.MovimientoStock.creado_en >= start_filter)
        if end_filter: query = query.filter(models.MovimientoStock.creado_en < end_filter)
        movs = query.order_by(models.MovimientoStock.creado_en.desc()).all()
        
        grupos = {}
        for m in movs:
            key = m.numero_operacion or str(m.id)
            # Excluir movimientos generados por ventas POS (VTA-)
            if not key or key.startswith('VTA-'):
                continue
            if key not in grupos:
                grupos[key] = []
            grupos[key].append(m)
        
        for num_op, items in grupos.items():
            if not num_op:
                continue
            editados = [i for i in items if i.anulado and (i.anulado_motivo or '').startswith('Editado')]
            vigentes = [i for i in items if not i.anulado]
            finales_anulados = [i for i in items if i.anulado and not (i.anulado_motivo or '').startswith('Editado')]
            visibles = vigentes or finales_anulados or items
            primer = visibles[0]
            anulacion = next((i for i in items if i.anulado and not (i.anulado_motivo or '').startswith('Editado')), None)
            editor_id = editados[0].anulado_por if editados else None
            editor = db.query(Usuario).filter(Usuario.id == editor_id).first() if editor_id else None
            anulador = db.query(Usuario).filter(Usuario.id == anulacion.anulado_por).first() if anulacion and anulacion.anulado_por else None
            alm = db.query(models.Almacen).filter(models.Almacen.id == primer.almacen_id).first()
            usr = db.query(Usuario).filter(Usuario.id == primer.usuario_id).first()
            anulado = not vigentes and any(i.anulado for i in items)
            operaciones.append(schemas.OperacionAgrupada(
                operacion_id=primer.operacion_id,
                numero_operacion=num_op,
                tipo='salida',
                tipo_operacion='salida',
                fecha=to_local_iso(primer.creado_en),
                almacen_id=primer.almacen_id,
                almacen_nombre=alm.nombre if alm else None,
                nota=primer.nota,
                usuario_id=primer.usuario_id,
                usuario_nombre=(usr.nombre_completo or usr.nombre_usuario) if usr else None,
                proveedor_nombre=None,
                numero_factura=primer.numero_factura if hasattr(primer, 'numero_factura') else None,
                cantidad_total=sum(i.cantidad for i in visibles),
                anulado=anulado,
                anulado_en=to_local_iso(anulacion.anulado_en) if anulacion else None,
                anulado_por=anulacion.anulado_por if anulacion else None,
                anulado_por_nombre=(anulador.nombre_completo or anulador.nombre_usuario) if anulador else None,
                anulado_motivo=anulacion.anulado_motivo if anulacion else None,
                editado_en=to_local_iso(max((i.anulado_en for i in editados if i.anulado_en), default=None)),
                editado_por=editor_id,
                editado_por_nombre=(editor.nombre_completo or editor.nombre_usuario) if editor else None,
                detalles=[{
                    'producto_id': i.producto_id,
                    'cantidad': float(i.cantidad),
                    'stock_antes': float(i.stock_antes) if i.stock_antes else 0,
                    'stock_despues': float(i.stock_despues) if i.stock_despues else 0,
                    'nota': i.nota,
                    'numero_factura': i.numero_factura if hasattr(i, 'numero_factura') else None,
                } for i in visibles]
            ))
    
    if not tipo_operacion or tipo_operacion == 'conversion':
        query = db.query(models.ConversionInventario)
        if not is_superadmin(current_user):
            query = query.filter(models.ConversionInventario.almacen_id.in_(get_allowed_almacen_ids(db, current_user)))
        if start_filter:
            query = query.filter(models.ConversionInventario.creado_en >= start_filter)
        if end_filter:
            query = query.filter(models.ConversionInventario.creado_en < end_filter)
        conversiones = query.order_by(models.ConversionInventario.creado_en.desc()).all()
        for conversion in conversiones:
            almacen = db.query(models.Almacen).filter(models.Almacen.id == conversion.almacen_id).first()
            usuario = db.query(Usuario).filter(Usuario.id == conversion.usuario_id).first()
            anulador = db.query(Usuario).filter(Usuario.id == conversion.anulado_por).first() if conversion.anulado_por else None
            origen = db.query(models.Producto).filter(models.Producto.id == conversion.producto_origen_id).first()
            resultado = db.query(models.Producto).filter(models.Producto.id == conversion.producto_resultado_id).first()
            operaciones.append(schemas.OperacionAgrupada(
                operacion_id=conversion.id,
                numero_operacion=conversion.numero_operacion,
                tipo="conversion",
                tipo_operacion="conversion",
                fecha=to_local_iso(conversion.creado_en),
                almacen_id=conversion.almacen_id,
                almacen_nombre=almacen.nombre if almacen else None,
                nota=conversion.nota,
                usuario_id=conversion.usuario_id,
                usuario_nombre=(usuario.nombre_completo or usuario.nombre_usuario) if usuario else None,
                total=conversion.costo_total,
                cantidad_total=conversion.cantidad_resultado,
                anulado=conversion.anulado,
                anulado_en=to_local_iso(conversion.anulado_en) if conversion.anulado_en else None,
                anulado_por=conversion.anulado_por,
                anulado_por_nombre=(anulador.nombre_completo or anulador.nombre_usuario) if anulador else None,
                anulado_motivo=conversion.anulado_motivo,
                detalles=[
                    {
                        "producto_id": conversion.producto_origen_id,
                        "tipo_linea": "Origen",
                        "cantidad": -float(conversion.cantidad_origen),
                        "precio_compra": float(conversion.costo_total / conversion.cantidad_origen),
                        "producto_nombre_snapshot": origen.nombre if origen else None,
                    },
                    {
                        "producto_id": conversion.producto_resultado_id,
                        "tipo_linea": "Resultado",
                        "cantidad": float(conversion.cantidad_resultado),
                        "precio_compra": float(conversion.costo_total / conversion.cantidad_resultado),
                        "producto_nombre_snapshot": resultado.nombre if resultado else None,
                    },
                ],
            ))

    if not tipo_operacion or tipo_operacion == 'transferencia':
        query = db.query(models.Transferencia)
        if not is_superadmin(current_user):
            allowed_ids = get_allowed_almacen_ids(db, current_user)
            query = query.filter(
                (models.Transferencia.almacen_origen_id.in_(allowed_ids)) |
                (models.Transferencia.almacen_destino_id.in_(allowed_ids))
            )
        query = query.filter(models.Transferencia.estado.in_(['completada', 'cancelada', 'anulada']))
        if start_filter: query = query.filter(models.Transferencia.creado_en >= start_filter)
        if end_filter: query = query.filter(models.Transferencia.creado_en < end_filter)
        transferencias = query.order_by(models.Transferencia.creado_en.desc()).all()
        
        for t in transferencias:
            detalles = db.query(models.DetalleTransferencia).filter(
                models.DetalleTransferencia.transferencia_id == t.id
            ).all()
            alm_orig = db.query(models.Almacen).filter(models.Almacen.id == t.almacen_origen_id).first()
            alm_dest = db.query(models.Almacen).filter(models.Almacen.id == t.almacen_destino_id).first()
            usr = db.query(Usuario).filter(Usuario.id == t.usuario_id).first()
            audit_mov = db.query(models.MovimientoStock).filter(
                models.MovimientoStock.ref_id == t.id,
                models.MovimientoStock.anulado == True,
            ).order_by(models.MovimientoStock.anulado_en.desc().nullslast()).first()
            anulador = db.query(Usuario).filter(Usuario.id == audit_mov.anulado_por).first() if audit_mov and audit_mov.anulado_por else None
            
            anulado_t = t.estado in ('cancelada', 'anulada')
            detalles_agrupados = []
            for d in detalles:
                tdl_list = db.query(models.TransferenciaDetalleLote).filter(
                    models.TransferenciaDetalleLote.transferencia_detalle_id == d.id
                ).order_by(models.TransferenciaDetalleLote.creado_en.asc(), models.TransferenciaDetalleLote.id.asc()).all()
                detalles_agrupados.append({
                    'producto_id': d.producto_id,
                    'cantidad': float(d.cantidad),
                    'cantidad_base': float(d.cantidad_base or d.cantidad),
                    'presentacion_id': str(d.presentacion_id) if d.presentacion_id else None,
                    'presentacion_nombre_snapshot': d.presentacion_nombre_snapshot,
                    'cantidad_presentacion': float(d.cantidad_presentacion) if d.cantidad_presentacion is not None else None,
                    'factor_unidad_base_snapshot': float(d.factor_unidad_base_snapshot) if d.factor_unidad_base_snapshot is not None else None,
                    'lotes': [{
                        'lote_item_origen_id': str(tdl.lote_item_origen_id),
                        'lote_item_destino_id': str(tdl.lote_item_destino_id),
                        'cantidad_base': float(tdl.cantidad_base),
                        'costo_unitario': float(tdl.costo_unitario),
                    } for tdl in tdl_list],
                })
            operaciones.append(schemas.OperacionAgrupada(
                operacion_id=t.id,
                numero_operacion=t.numero_operacion or f"TRF-{t.id}",
                tipo='transferencia',
                tipo_operacion='transferencia',
                fecha=to_local_iso(t.creado_en),
                almacen_origen_id=t.almacen_origen_id,
                almacen_origen_nombre=alm_orig.nombre if alm_orig else None,
                almacen_destino_id=t.almacen_destino_id,
                almacen_destino_nombre=alm_dest.nombre if alm_dest else None,
                nota=t.nota,
                usuario_id=t.usuario_id,
                usuario_nombre=(usr.nombre_completo or usr.nombre_usuario) if usr else None,
                cantidad_total=sum(d.cantidad for d in detalles),
                estado=t.estado,
                anulado=anulado_t,
                anulado_en=to_local_iso(audit_mov.anulado_en) if audit_mov else None,
                anulado_por=audit_mov.anulado_por if audit_mov else None,
                anulado_por_nombre=(anulador.nombre_completo or anulador.nombre_usuario) if anulador else None,
                anulado_motivo=audit_mov.anulado_motivo if audit_mov else None,
                detalles=detalles_agrupados
            ))
    
    if estado == 'anulado':
        operaciones = [op for op in operaciones if op.anulado]
    elif estado == 'vigente':
        operaciones = [op for op in operaciones if not op.anulado]
    operaciones.sort(key=lambda x: x.fecha, reverse=True)
    return operaciones[skip:skip+limit]

# === EXPORTAR MOVIMIENTOS A EXCEL ===
@router.get("/movimientos/exportar")
def exportar_movimientos(
    tipo: str = None,
    almacen_id: UUID = None,
    fecha_desde: str = None,
    fecha_hasta: str = None,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)):
    _require_any_perm(current_user, ["inventario", "operaciones"], "No autorizado: movimientos")
    from io import BytesIO
    from openpyxl import Workbook
    from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
    
    query = db.query(models.MovimientoStock).order_by(models.MovimientoStock.creado_en.desc())
    
    if tipo:
        query = query.filter(models.MovimientoStock.tipo == tipo)
    if almacen_id:
        assert_almacen_access(db, current_user, almacen_id)
        query = query.filter(models.MovimientoStock.almacen_id == almacen_id)
    elif not is_superadmin(current_user):
        query = query.filter(models.MovimientoStock.almacen_id.in_(get_allowed_almacen_ids(db, current_user)))
    
    if fecha_desde:
        try:
            local_start, _ = local_to_utc_range(fecha_desde)
            query = query.filter(models.MovimientoStock.creado_en >= local_start)
        except ValueError:
            pass
    
    if fecha_hasta:
        try:
            _, local_end = local_to_utc_range(fecha_hasta)
            query = query.filter(models.MovimientoStock.creado_en < local_end)
        except ValueError:
            pass
    
    movimientos = query.all()
    
    wb = Workbook()
    ws = wb.active
    ws.title = "Movimientos de Stock"
    
    headers = ["Fecha", "Tipo", "Producto", "Almacén", "Cantidad", "Stock Anterior", "Stock Nuevo", "Nota"]
    for col, header in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col, value=header)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill(start_color="E8000E", end_color="E8000E", fill_type="solid")
        cell.alignment = Alignment(horizontal="center")
    
    productos = {p.id: p.nombre for p in db.query(models.Producto).all()}
    almacenes = {a.id: a.nombre for a in db.query(models.Almacen).all()}
    
    tipo_labels = {
        'entrada': 'Entrada',
        'salida': 'Salida',
        'transferencia_out': 'Transferencia (envío)',
        'transferencia_in': 'Transferencia (recepción)',
        'ajuste': 'Ajuste'
    }
    
    for row, m in enumerate(movimientos, 2):
        bolivia_dt = to_local_iso(m.creado_en)
        dt_obj = datetime.fromisoformat(bolivia_dt.replace('+00:00', '')) if bolivia_dt else None
        ws.cell(row=row, column=1, value=dt_obj.strftime('%d/%m/%Y %H:%M') if dt_obj else '')
        ws.cell(row=row, column=2, value=tipo_labels.get(m.tipo, m.tipo))
        ws.cell(row=row, column=3, value=productos.get(m.producto_id, 'N/A'))
        ws.cell(row=row, column=4, value=almacenes.get(m.almacen_id, 'N/A'))
        ws.cell(row=row, column=5, value=float(m.cantidad))
        ws.cell(row=row, column=6, value=float(m.stock_antes) if m.stock_antes else None)
        ws.cell(row=row, column=7, value=float(m.stock_despues) if m.stock_despues else None)
        ws.cell(row=row, column=8, value=m.nota or '')
    
    for col in ws.columns:
        max_length = 0
        column = col[0].column_letter
        for cell in col:
            if cell.value:
                max_length = max(max_length, len(str(cell.value)))
        ws.column_dimensions[column].width = max_length + 2
    
    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    
    from fastapi.responses import Response
    return Response(
        content=buffer.getvalue(),
        media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        headers={'Content-Disposition': 'attachment; filename=movimientos_stock.xlsx'}
    )

# === REGISTRAR ENTRADA (INGRESO) ===
@router.post("/movimientos/entradas", response_model=schemas.MovimientoStock)
def registrar_entrada(
    movimiento: schemas.MovimientoStockCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)):

    _require_module_action(current_user, ["inventario", "operaciones"], "stock_ajustar", "No autorizado: stock_ajustar")

    try:
        producto = db.query(models.Producto).filter(models.Producto.id == movimiento.producto_id).with_for_update().first()
        if not producto:
            raise HTTPException(status_code=404, detail="Producto no encontrado")

        # El permiso stock_ajustar permite regularizar existencias históricas
        # aunque el producto esté fuera de las nuevas operaciones comerciales.
        _assert_producto_fisico_con_equivalencia(producto)

        almacen = db.query(models.Almacen).filter(models.Almacen.id == movimiento.almacen_id).first()
        if not almacen:
            raise HTTPException(status_code=404, detail="Almacén no encontrado")
        assert_almacen_access(db, current_user, movimiento.almacen_id)
        _assert_producto_almacen_cuenta(producto, almacen)
        presentacion = _resolver_presentacion_compra(db, producto, movimiento.presentacion_id)
        cantidad_presentacion, cantidad_base = _cantidades_base_compra(movimiento.cantidad_presentacion or movimiento.cantidad, presentacion.factor_unidad_base)
        costo_unitario_base = None
        if movimiento.precio_compra is not None:
            costo_unitario_base = (Decimal(str(movimiento.precio_compra)) / Decimal(str(presentacion.factor_unidad_base))).quantize(Decimal("0.01"))

        stock_reg = db.query(models.Stock).filter(
            models.Stock.producto_id == movimiento.producto_id,
            models.Stock.almacen_id == movimiento.almacen_id
        ).with_for_update().first()

        stock_antes = stock_reg.cantidad if stock_reg else 0

        # Actualizacion de precios (si aplica) antes de ajustar stock
        precio_cambiado = False
        if movimiento.actualizar_precios_producto:
            old_compra = Decimal(str(producto.precio_compra or 0))
            old_venta = Decimal(str(producto.precio_venta or 0))
            if movimiento.precio_compra is not None:
                producto.precio_compra = _recalcular_precio_compra_promedio_global(
                    db=db,
                    producto_id=producto.id,
                    costo_actual=old_compra,
                    qty_in=cantidad_base,
                    cost_in=costo_unitario_base or movimiento.precio_compra,
                )
            if movimiento.precio_venta is not None:
                precio_cambiado = _actualizar_precio_venta_desde_operacion(
                    db,
                    almacen=almacen,
                    presentacion=presentacion,
                    precio_venta=movimiento.precio_venta,
                    usuario_id=current_user.id,
                    origen="entrada",
                )
            _registrar_historial_precio_si_cambia(db, producto, old_compra, old_venta, current_user.id)

        if stock_reg:
            stock_reg.cantidad += cantidad_base
        else:
            db.add(models.Stock(
                producto_id=movimiento.producto_id,
                almacen_id=movimiento.almacen_id,
                cantidad=cantidad_base
            ))
        crud.sincronizar_stock_ubicacion(db, movimiento.producto_id, movimiento.almacen_id, cantidad_base, movimiento.ubicacion_id)

        mov = models.MovimientoStock(
            tipo='entrada',
            producto_id=movimiento.producto_id,
            almacen_id=movimiento.almacen_id,
            cantidad=cantidad_base,
            precio_compra=costo_unitario_base or movimiento.precio_compra,
            precio_venta=movimiento.precio_venta,
            stock_antes=stock_antes,
            stock_despues=stock_antes + cantidad_base,
            usuario_id=current_user.id,
            nota=movimiento.nota
        )
        db.add(mov)
        if movimiento.crear_lote:
            db.flush()
            costo = costo_unitario_base or producto.precio_compra or Decimal('0')
            next_num = db.execute(text(
                "SELECT COALESCE(MAX(CAST(SUBSTRING(numero_lote FROM 6) AS INTEGER)), 0) + 1 "
                "FROM lotes WHERE numero_lote ~ '^LOTE-[0-9]+$'"
            )).scalar()
            db_lote = models.Lote(
                almacen_id=movimiento.almacen_id,
                numero_lote=f"LOTE-{next_num:05d}",
                movimiento_id=mov.id,
                usuario_id=current_user.id,
            )
            db.add(db_lote)
            db.flush()
            db.add(models.LoteItem(
                lote_id=db_lote.id,
                producto_id=movimiento.producto_id,
                costo_unitario=costo,
                precio_venta=movimiento.precio_venta,
                cantidad_original=cantidad_base,
                cantidad_restante=cantidad_base,
            ))
        db.commit()
        db.refresh(mov)
        background_tasks.add_task(manager.broadcast, "stock_actualizado", {
            "tipo": "entrada",
            "movimiento_id": str(mov.id),
            "producto_id": str(producto.id),
            "almacen_id": str(almacen.id),
        })
        if precio_cambiado:
            evento = {"tipo": "entrada", "presentacion_ids": [str(presentacion.id)], "sucursal_ids": [str(almacen.sucursal_id)], "usuario_id": str(current_user.id)}
            background_tasks.add_task(manager.broadcast_cuenta, str(almacen.cuenta_admin_id), "precios_actualizados", evento)
            background_tasks.add_task(manager.broadcast_cuenta, str(almacen.cuenta_admin_id), "catalogo_actualizado", evento)
        for n in notificar_admins(
            db=db,
            tipo="entrada",
            titulo=f"Entrada de {producto.nombre}",
            mensaje=f"{float(mov.cantidad)} {producto.unidad} ingresado(s) al almacén '{almacen.nombre}' por {current_user.nombre_completo or current_user.nombre_usuario}",
            referencia_tipo="movimiento",
            referencia_id=mov.id,
        ):
            background_tasks.add_task(enviar_notificacion_ws, n)
        return mov

    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error en transacción: {str(e)}")

# === REGISTRAR SALIDA ===
@router.post("/movimientos/salidas", response_model=schemas.MovimientoStock)
def registrar_salida(
    movimiento: schemas.MovimientoStockCreate,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)):

    _require_module_action(current_user, ["inventario", "operaciones"], "stock_ajustar", "No autorizado: stock_ajustar")
    
    producto = db.query(models.Producto).filter(models.Producto.id == movimiento.producto_id).first()
    if not producto:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    
    # Las salidas administrativas deben poder agotar stock remanente de un
    # producto inactivo; ventas y transferencias conservan su propio bloqueo.
    _assert_producto_fisico_con_equivalencia(producto)
    
    almacen = db.query(models.Almacen).filter(models.Almacen.id == movimiento.almacen_id).first()
    if not almacen:
        raise HTTPException(status_code=404, detail="Almacén no encontrado")
    assert_almacen_access(db, current_user, movimiento.almacen_id)
    _assert_producto_almacen_cuenta(producto, almacen)
    
    stock_reg = db.query(models.Stock).filter(
        models.Stock.producto_id == movimiento.producto_id,
        models.Stock.almacen_id == movimiento.almacen_id
    ).with_for_update().first()
    
    if not stock_reg or stock_reg.cantidad < movimiento.cantidad:
        raise HTTPException(status_code=400, detail="Stock insuficiente")

    # Consumo FIFO real sobre los lotes (mantiene coherente la valorización).
    consumo_fifo = _consumir_fifo_salida(db, movimiento.producto_id, movimiento.almacen_id, movimiento.cantidad)

    stock_antes = stock_reg.cantidad
    stock_reg.cantidad -= movimiento.cantidad
    crud.sincronizar_stock_ubicacion(db, movimiento.producto_id, movimiento.almacen_id, -movimiento.cantidad, movimiento.ubicacion_id)

    mov = models.MovimientoStock(
        tipo='salida',
        producto_id=movimiento.producto_id,
        almacen_id=movimiento.almacen_id,
        cantidad=movimiento.cantidad,
        lote_item_id=consumo_fifo[0][0].id if consumo_fifo else None,
        stock_antes=stock_antes,
        stock_despues=stock_antes - movimiento.cantidad,
        usuario_id=current_user.id,
        nota=movimiento.nota
    )
    db.add(mov)
    db.commit()
    db.refresh(mov)
    return mov

# === BORRADORES / SOLICITUDES DE OPERACIONES ===
@router.post("/operacion-borradores", response_model=schemas.OperacionBorrador, status_code=status.HTTP_201_CREATED)
def crear_operacion_borrador(
    data: schemas.OperacionBorradorCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_perm(current_user, "operaciones", "No autorizado: operaciones")
    estado = data.estado if data.estado in ["borrador", "enviado"] else "borrador"
    _validate_operacion_borrador_payload(db, current_user, data.tipo_operacion, data.payload)
    borrador = models.OperacionBorrador(
        usuario_id=current_user.id,
        cuenta_admin_id=current_user.cuenta_admin_id,
        sucursal_id=current_user.sucursal_id,
        tipo_operacion=data.tipo_operacion,
        estado=estado,
        titulo=data.titulo[:160],
        payload=data.payload,
        enviado_en=utc_now() if estado == "enviado" else None,
    )
    db.add(borrador)
    db.commit()
    db.refresh(borrador)
    if estado == "enviado":
        for n in notificar_admins(
            db=db,
            tipo="operacion_solicitud",
            titulo=f"Solicitud de {data.tipo_operacion}",
            mensaje=f"{current_user.nombre_completo or current_user.nombre_usuario} envió una operación para revisión",
            referencia_tipo="operacion_borrador",
            referencia_id=borrador.id,
        ):
            background_tasks.add_task(enviar_notificacion_ws, n)
    return _operacion_borrador_to_dict(db, borrador)


@router.get("/operacion-borradores", response_model=list[schemas.OperacionBorrador])
def listar_operacion_borradores(
    estado: Optional[str] = None,
    tipo_operacion: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_perm(current_user, "operaciones", "No autorizado: operaciones")
    query = db.query(models.OperacionBorrador)
    if is_admin(current_user) and not is_superadmin(current_user):
        cuenta_admin_id = require_user_cuenta_admin(current_user)
        usuarios_cuenta = db.query(Usuario.id).filter(Usuario.cuenta_admin_id == cuenta_admin_id)
        query = query.filter(or_(
            models.OperacionBorrador.cuenta_admin_id == cuenta_admin_id,
            (models.OperacionBorrador.cuenta_admin_id.is_(None))
            & (models.OperacionBorrador.usuario_id.in_(usuarios_cuenta)),
        ))
    elif not is_admin(current_user):
        query = query.filter(models.OperacionBorrador.usuario_id == current_user.id)
    if estado:
        query = query.filter(models.OperacionBorrador.estado == estado)
    if tipo_operacion:
        query = query.filter(models.OperacionBorrador.tipo_operacion == tipo_operacion)
    borradores = query.order_by(models.OperacionBorrador.actualizado_en.desc()).limit(200).all()
    return [_operacion_borrador_to_dict(db, b) for b in borradores]


@router.get("/operacion-borradores/{borrador_id}", response_model=schemas.OperacionBorrador)
def obtener_operacion_borrador(
    borrador_id: UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_perm(current_user, "operaciones", "No autorizado: operaciones")
    borrador = db.query(models.OperacionBorrador).filter(models.OperacionBorrador.id == borrador_id).first()
    if not borrador:
        raise HTTPException(status_code=404, detail="Borrador no encontrado")
    _assert_operacion_borrador_access(db, borrador, current_user)
    return _operacion_borrador_to_dict(db, borrador)


@router.put("/operacion-borradores/{borrador_id}", response_model=schemas.OperacionBorrador)
def actualizar_operacion_borrador(
    borrador_id: UUID,
    data: schemas.OperacionBorradorUpdate,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_perm(current_user, "operaciones", "No autorizado: operaciones")
    borrador = db.query(models.OperacionBorrador).filter(models.OperacionBorrador.id == borrador_id).first()
    if not borrador:
        raise HTTPException(status_code=404, detail="Borrador no encontrado")
    if borrador.usuario_id != current_user.id:
        raise HTTPException(status_code=403, detail="Solo puede editar sus propios borradores")
    if borrador.estado != "borrador":
        raise HTTPException(status_code=400, detail="Solo se puede editar una solicitud en borrador")
    tipo = data.tipo_operacion or borrador.tipo_operacion
    payload = data.payload if data.payload is not None else borrador.payload
    _validate_operacion_borrador_payload(db, current_user, tipo, payload)
    if data.tipo_operacion is not None:
        borrador.tipo_operacion = data.tipo_operacion
    if data.titulo is not None:
        borrador.titulo = data.titulo[:160]
    if data.payload is not None:
        borrador.payload = data.payload
    db.commit()
    db.refresh(borrador)
    return _operacion_borrador_to_dict(db, borrador)


@router.post("/operacion-borradores/{borrador_id}/enviar", response_model=schemas.OperacionBorrador)
def enviar_operacion_borrador(
    borrador_id: UUID,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_perm(current_user, "operaciones", "No autorizado: operaciones")
    borrador = db.query(models.OperacionBorrador).filter(models.OperacionBorrador.id == borrador_id).first()
    if not borrador:
        raise HTTPException(status_code=404, detail="Borrador no encontrado")
    if borrador.usuario_id != current_user.id:
        raise HTTPException(status_code=403, detail="Solo puede enviar sus propios borradores")
    if borrador.estado not in ["borrador", "enviado"]:
        raise HTTPException(status_code=400, detail="La solicitud ya fue cerrada")
    borrador.estado = "enviado"
    borrador.enviado_en = utc_now()
    db.commit()
    db.refresh(borrador)
    for n in notificar_admins(
        db=db,
        tipo="operacion_solicitud",
        titulo=f"Solicitud de {borrador.tipo_operacion}",
        mensaje=f"{current_user.nombre_completo or current_user.nombre_usuario} envió una operación para revisión",
        referencia_tipo="operacion_borrador",
        referencia_id=borrador.id,
    ):
        background_tasks.add_task(enviar_notificacion_ws, n)
    return _operacion_borrador_to_dict(db, borrador)


@router.post("/operacion-borradores/{borrador_id}/aprobar", response_model=schemas.OperacionBorrador)
def aprobar_operacion_borrador(
    borrador_id: UUID,
    data: schemas.OperacionBorradorRevision,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_module_action(current_user, ["operaciones"], "stock_ajustar", "No autorizado: stock_ajustar")
    assert_admin(current_user)
    borrador = db.query(models.OperacionBorrador).filter(models.OperacionBorrador.id == borrador_id).first()
    if not borrador:
        raise HTTPException(status_code=404, detail="Borrador no encontrado")
    _assert_operacion_borrador_access(db, borrador, current_user)
    compra_existente = db.query(models.Compra).filter(models.Compra.origen_borrador_id == borrador.id).first()
    if compra_existente:
        borrador.estado = "aprobado"
        borrador.operacion_generada_id = compra_existente.id
        borrador.almacen_destino_id = compra_existente.almacen_id
        borrador.confirmado_en = borrador.confirmado_en or utc_now()
        db.commit()
        db.refresh(borrador)
        return _operacion_borrador_to_dict(db, borrador)
    if borrador.estado != "enviado":
        raise HTTPException(status_code=400, detail="Solo puede aprobar solicitudes enviadas")
    if borrador.tipo_operacion == "entrada":
        if not data.almacen_destino_id:
            raise HTTPException(status_code=400, detail="almacen_destino_id requerido para confirmar entrada")
        _confirmar_entrada_borrador(db, borrador, current_user, data.almacen_destino_id, data.payload_confirmado)
        borrador.respuesta = data.respuesta
        db.commit()
        db.refresh(borrador)
        payload_aprobado = data.payload_confirmado or borrador.payload or {}
        if payload_aprobado.get("actualizar_precios"):
            cuenta_id = borrador.cuenta_admin_id or require_user_cuenta_admin(current_user)
            evento = {"tipo": "entrada_revision", "usuario_id": str(current_user.id)}
            background_tasks.add_task(manager.broadcast_cuenta, str(cuenta_id), "precios_actualizados", evento)
            background_tasks.add_task(manager.broadcast_cuenta, str(cuenta_id), "catalogo_actualizado", evento)
        return _operacion_borrador_to_dict(db, borrador)
    borrador.estado = "aprobado"
    borrador.respuesta = data.respuesta
    borrador.revisado_por = current_user.id
    borrador.revisado_en = utc_now()
    db.commit()
    db.refresh(borrador)
    return _operacion_borrador_to_dict(db, borrador)


@router.post("/operacion-borradores/{borrador_id}/rechazar", response_model=schemas.OperacionBorrador)
def rechazar_operacion_borrador(
    borrador_id: UUID,
    data: schemas.OperacionBorradorRevision,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_module_action(current_user, ["operaciones"], "stock_ajustar", "No autorizado: stock_ajustar")
    assert_admin(current_user)
    borrador = db.query(models.OperacionBorrador).filter(models.OperacionBorrador.id == borrador_id).first()
    if not borrador:
        raise HTTPException(status_code=404, detail="Borrador no encontrado")
    _assert_operacion_borrador_access(db, borrador, current_user)
    if borrador.estado not in ["enviado", "borrador"]:
        raise HTTPException(status_code=400, detail="La solicitud ya fue cerrada")
    borrador.estado = "rechazado"
    borrador.respuesta = data.respuesta
    borrador.revisado_por = current_user.id
    borrador.revisado_en = utc_now()
    db.commit()
    db.refresh(borrador)
    return _operacion_borrador_to_dict(db, borrador)


@router.delete("/operacion-borradores/{borrador_id}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_operacion_borrador(
    borrador_id: UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_perm(current_user, "operaciones", "No autorizado: operaciones")
    borrador = db.query(models.OperacionBorrador).filter(models.OperacionBorrador.id == borrador_id).first()
    if not borrador:
        raise HTTPException(status_code=404, detail="Borrador no encontrado")
    _assert_operacion_borrador_access(db, borrador, current_user)
    if borrador.usuario_id != current_user.id and not is_admin(current_user):
        raise HTTPException(status_code=403, detail="No autorizado: eliminar")
    if borrador.estado not in ["borrador", "rechazado"] and not is_admin(current_user):
        raise HTTPException(status_code=400, detail="No se puede eliminar una solicitud enviada")
    db.delete(borrador)
    db.commit()
    return None


# === TRANSFERENCIAS ===
@router.post("/transferencias", response_model=schemas.Transferencia, status_code=status.HTTP_201_CREATED)
def crear_transferencias(
    transferencia: schemas.TransferenciaCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)):

    _require_module_action(current_user, ["operaciones"], "stock_ajustar", "No autorizado: stock_ajustar")
    assert_admin(current_user)
    assert_almacen_access(db, current_user, transferencia.almacen_origen_id)
    # El usuario no-admin solo puede iniciar transferencias desde su propia sucursal.
    # El destino puede ser otra sucursal para reposicion inter-sucursal.
    almacen_destino = db.query(models.Almacen).filter(
        models.Almacen.id == transferencia.almacen_destino_id,
        models.Almacen.esta_activo == True,
    ).first()
    if not almacen_destino:
        raise HTTPException(status_code=404, detail="Almacén destino no encontrado o inactivo")
    almacen_origen = db.query(models.Almacen).filter(
        models.Almacen.id == transferencia.almacen_origen_id,
        models.Almacen.esta_activo == True,
    ).first()
    if not almacen_origen:
        raise HTTPException(status_code=404, detail="Almacén origen no encontrado o inactivo")
    if almacen_origen.id == almacen_destino.id:
        raise HTTPException(status_code=400, detail="Almacén origen y destino deben ser distintos")
    if almacen_origen.cuenta_admin_id != almacen_destino.cuenta_admin_id:
        raise HTTPException(status_code=400, detail="Los almacenes deben pertenecer a la misma cuenta administradora")
    assert_cuenta_admin_access(current_user, almacen_origen.cuenta_admin_id)
    productos_transferencia = [detalle.producto_id for detalle in transferencia.detalles]
    if len(productos_transferencia) != len(set(productos_transferencia)):
        raise HTTPException(status_code=400, detail="No se puede repetir un producto en la transferencia")
    db_transferencia = models.Transferencia(
        cuenta_admin_id=almacen_origen.cuenta_admin_id,
        usuario_id=current_user.id,
        almacen_origen_id=transferencia.almacen_origen_id,
        almacen_destino_id=transferencia.almacen_destino_id,
        nota=transferencia.nota
    )
    db.add(db_transferencia)
    db.flush()
    
    seq = db.connection().execute(text("SELECT COALESCE(MAX(CAST(SPLIT_PART(numero_operacion, '-', 2) AS INTEGER)), 0) + 1 AS siguiente FROM transferencias WHERE numero_operacion IS NOT NULL")).fetchone()
    num_trf = f"TRF-{(seq[0] if seq and seq[0] else 1):05d}"
    db_transferencia.numero_operacion = num_trf
    
    for detalle_model in transferencia.detalles:
        detalle = detalle_model.model_dump()
        # Validar que el producto esté activo (prevenir movimientos zombie)
        producto = db.query(models.Producto).filter(models.Producto.id == detalle['producto_id']).first()
        if not producto:
            raise HTTPException(status_code=404, detail=f"Producto {detalle['producto_id']} no encontrado")
        _assert_producto_almacen_cuenta(producto, almacen_origen)
        _assert_producto_almacen_cuenta(producto, almacen_destino)
        if not producto.esta_activo:
            raise HTTPException(
                status_code=400,
                detail=f"No se pueden transferir productos inactivos: {producto.nombre}"
            )
        normalizado = _normalizar_detalle_transferencia(db, producto, detalle)
        db_detalle = models.DetalleTransferencia(
            transferencia_id=db_transferencia.id,
            producto_id=detalle['producto_id'],
            cantidad=normalizado["cantidad_base"],
            cantidad_base=normalizado["cantidad_base"],
            presentacion_id=normalizado["presentacion_id"],
            presentacion_nombre_snapshot=normalizado["presentacion_nombre_snapshot"],
            cantidad_presentacion=normalizado["cantidad_presentacion"],
            factor_unidad_base_snapshot=normalizado["factor_unidad_base_snapshot"],
        )
        db.add(db_detalle)
    
    db.commit()
    db.refresh(db_transferencia)
    for n in notificar_admins(
        db=db,
        tipo="transferencia",
        titulo=f"Transferencia {num_trf}",
        mensaje=f"Transferencia creada por {current_user.nombre_completo or current_user.nombre_usuario} desde '{almacen_origen.nombre}' hacia '{almacen_destino.nombre}'",
        referencia_tipo="transferencia",
        referencia_id=db_transferencia.id,
    ):
        background_tasks.add_task(enviar_notificacion_ws, n)
    return db_transferencia

@router.get("/transferencias", response_model=list[schemas.Transferencia])
def listar_transferencias(
    estado: str = None,
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)):
    _require_perm(current_user, "operaciones", "No autorizado: operaciones")
    query = db.query(models.Transferencia)
    if is_admin(current_user) and not is_superadmin(current_user):
        query = query.filter(models.Transferencia.cuenta_admin_id == require_user_cuenta_admin(current_user))
    elif not is_admin(current_user):
        allowed_ids = get_allowed_almacen_ids(db, current_user)
        query = query.filter(
            (models.Transferencia.almacen_origen_id.in_(allowed_ids)) |
            (models.Transferencia.almacen_destino_id.in_(allowed_ids))
        )
    if estado:
        query = query.filter(models.Transferencia.estado == estado)
    return query.order_by(models.Transferencia.creado_en.desc()).offset(skip).limit(limit).all()

@router.get("/transferencias/{transferencia_id}", response_model=schemas.Transferencia)
def obtener_transferencias(
    transferencia_id: UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)):
    _require_perm(current_user, "operaciones", "No autorizado: operaciones")
    transferencia = db.query(models.Transferencia).filter(models.Transferencia.id == transferencia_id).first()
    if not transferencia:
        raise HTTPException(status_code=404, detail="Transferencia no encontrada")
    if is_admin(current_user) and not is_superadmin(current_user):
        assert_cuenta_admin_access(current_user, transferencia.cuenta_admin_id)
    elif not is_admin(current_user):
        allowed_ids = get_allowed_almacen_ids(db, current_user)
        if transferencia.almacen_origen_id not in allowed_ids and transferencia.almacen_destino_id not in allowed_ids:
            raise HTTPException(status_code=403, detail="Solo puede consultar transferencias de su sucursal asignada")
    return transferencia

@router.get("/transferencias/{transferencia_id}/detalle")
def obtener_detalle_transferencia(
    transferencia_id: UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)):
    _require_perm(current_user, "operaciones", "No autorizado: operaciones")
    transferencia = db.query(models.Transferencia).filter(models.Transferencia.id == transferencia_id).first()
    if not transferencia:
        raise HTTPException(status_code=404, detail="Transferencia no encontrada")
    if is_admin(current_user) and not is_superadmin(current_user):
        assert_cuenta_admin_access(current_user, transferencia.cuenta_admin_id)
    elif not is_admin(current_user):
        allowed_ids = get_allowed_almacen_ids(db, current_user)
        if transferencia.almacen_origen_id not in allowed_ids and transferencia.almacen_destino_id not in allowed_ids:
            raise HTTPException(status_code=403, detail="Solo puede consultar transferencias de su sucursal asignada")
    detalles = db.query(models.DetalleTransferencia).filter(
        models.DetalleTransferencia.transferencia_id == transferencia_id
    ).order_by(models.DetalleTransferencia.id.asc()).all()
    resultado = []
    for d in detalles:
        lotes_trazabilidad = []
        for tdl in db.query(models.TransferenciaDetalleLote).filter(
            models.TransferenciaDetalleLote.transferencia_detalle_id == d.id
        ).order_by(models.TransferenciaDetalleLote.creado_en.asc(), models.TransferenciaDetalleLote.id.asc()).all():
            lote_origen = db.query(models.Lote).filter(models.Lote.id == tdl.lote_item_origen.lote_id).first()
            lote_destino = db.query(models.Lote).filter(models.Lote.id == tdl.lote_item_destino.lote_id).first()
            lotes_trazabilidad.append({
                "lote_item_origen_id": str(tdl.lote_item_origen_id),
                "lote_item_destino_id": str(tdl.lote_item_destino_id),
                "lote_origen_numero": lote_origen.numero_lote if lote_origen else None,
                "lote_destino_numero": lote_destino.numero_lote if lote_destino else None,
                "cantidad_base": float(tdl.cantidad_base),
                "costo_unitario": float(tdl.costo_unitario),
                "creado_en": tdl.creado_en.isoformat() if tdl.creado_en else None,
            })
        resultado.append({
            "id": str(d.id),
            "producto_id": str(d.producto_id),
            "cantidad": float(d.cantidad),
            "cantidad_base": float(d.cantidad_base or d.cantidad),
            "presentacion_id": str(d.presentacion_id) if d.presentacion_id else None,
            "presentacion_nombre_snapshot": d.presentacion_nombre_snapshot,
            "cantidad_presentacion": float(d.cantidad_presentacion) if d.cantidad_presentacion is not None else None,
            "factor_unidad_base_snapshot": float(d.factor_unidad_base_snapshot) if d.factor_unidad_base_snapshot is not None else None,
            "lotes": lotes_trazabilidad,
        })
    return resultado

@router.put("/transferencias/{transferencia_id}/confirmar")
def confirmar_transferencias(
    transferencia_id: UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["operaciones"], "stock_ajustar", "No autorizado: stock_ajustar")
    assert_admin(current_user)
    try:
        transferencia = db.query(models.Transferencia).filter(models.Transferencia.id == transferencia_id).with_for_update().first()
        if not transferencia:
            raise HTTPException(status_code=404, detail="Transferencia no encontrada")
        assert_almacen_access(db, current_user, transferencia.almacen_origen_id)
        assert_cuenta_admin_access(current_user, transferencia.cuenta_admin_id)
        if transferencia.estado == 'completada':
            return transferencia
        if transferencia.estado != 'pendiente':
            raise HTTPException(status_code=400, detail="Solo se pueden confirmar transferencias pendientes")

        almacen_origen = db.query(models.Almacen).filter(models.Almacen.id == transferencia.almacen_origen_id, models.Almacen.esta_activo == True).first()
        almacen_destino = db.query(models.Almacen).filter(models.Almacen.id == transferencia.almacen_destino_id, models.Almacen.esta_activo == True).first()
        if not almacen_origen or not almacen_destino:
            raise HTTPException(status_code=404, detail="Almacén origen o destino no encontrado o inactivo")
        if almacen_origen.id == almacen_destino.id:
            raise HTTPException(status_code=400, detail="Almacén origen y destino deben ser distintos")
        if almacen_origen.cuenta_admin_id != almacen_destino.cuenta_admin_id:
            raise HTTPException(status_code=400, detail="Los almacenes deben pertenecer a la misma cuenta administradora")

        detalles = db.query(models.DetalleTransferencia).filter(
            models.DetalleTransferencia.transferencia_id == transferencia_id
        ).order_by(models.DetalleTransferencia.id.asc()).all()
        if not detalles:
            raise HTTPException(status_code=400, detail="La transferencia no tiene detalles")

        lote_destino = models.Lote(
            almacen_id=transferencia.almacen_destino_id,
            numero_lote=f"TRF-{transferencia.numero_operacion or str(transferencia.id)[:8]}",
            usuario_id=current_user.id,
            nota=f"Transferencia desde {almacen_origen.nombre}",
        )
        db.add(lote_destino)
        db.flush()

        first_mov_in_id = None
        for detalle in detalles:
            cantidad_base = Decimal(str(detalle.cantidad_base or detalle.cantidad)).quantize(Decimal("0.000001"))
            if cantidad_base <= 0:
                raise HTTPException(status_code=400, detail="La cantidad a transferir debe ser mayor a cero")

            producto = db.query(models.Producto).filter(models.Producto.id == detalle.producto_id).with_for_update().first()
            if not producto:
                raise HTTPException(status_code=404, detail=f"Producto {detalle.producto_id} no encontrado")
            if not producto.esta_activo:
                raise HTTPException(status_code=400, detail=f"No se pueden transferir productos inactivos: {producto.nombre}")
            _assert_producto_fisico_con_equivalencia(producto)
            _assert_producto_almacen_cuenta(producto, almacen_origen)
            _assert_producto_almacen_cuenta(producto, almacen_destino)
            if detalle.presentacion_id:
                presentacion = _resolver_presentacion_transferencia(db, producto, detalle.presentacion_id)
                if Decimal(str(detalle.factor_unidad_base_snapshot or 0)) != Decimal(str(presentacion.factor_unidad_base)):
                    raise HTTPException(status_code=409, detail=f"La presentación de '{producto.nombre}' cambió desde la creación de la transferencia; revalide el detalle")

            stock_origen = db.query(models.Stock).filter(
                models.Stock.producto_id == detalle.producto_id,
                models.Stock.almacen_id == transferencia.almacen_origen_id,
            ).with_for_update().first()
            reservado_orig = stock_reservado(db, detalle.producto_id, transferencia.almacen_origen_id)
            disponible_stock = Decimal(str(stock_origen.cantidad or 0)) - reservado_orig
            if disponible_stock < cantidad_base:
                raise HTTPException(status_code=400, detail=f"Stock insuficiente para producto {detalle.producto_id}: disponible {disponible_stock}")

            fifo_items = _capas_fifo_transferencia(db, detalle.producto_id, transferencia.almacen_origen_id, cantidad_base)
            restante = cantidad_base
            for origen_item, disponible_capa in fifo_items:
                if restante <= 0:
                    break
                tomar = min(restante, disponible_capa)
                stock_antes_origen = Decimal(str(stock_origen.cantidad or 0))
                stock_origen.cantidad = (stock_antes_origen - tomar).quantize(Decimal("0.000001"))
                origen_item.cantidad_restante = (Decimal(str(origen_item.cantidad_restante)) - tomar).quantize(Decimal("0.000001"))

                mov_salida = models.MovimientoStock(
                    lote_item_id=origen_item.id,
                    tipo="transferencia_out",
                    ref_id=transferencia.id,
                    producto_id=detalle.producto_id,
                    almacen_id=transferencia.almacen_origen_id,
                    cantidad=-tomar,
                    precio_compra=origen_item.costo_unitario,
                    stock_antes=stock_antes_origen,
                    stock_despues=stock_origen.cantidad,
                    usuario_id=current_user.id,
                    nota=f"Transferencia {transferencia.numero_operacion} a {almacen_destino.nombre}",
                    numero_operacion=transferencia.numero_operacion,
                )
                db.add(mov_salida)

                stock_destino = db.query(models.Stock).filter(
                    models.Stock.producto_id == detalle.producto_id,
                    models.Stock.almacen_id == transferencia.almacen_destino_id,
                ).with_for_update().first()
                stock_antes_destino = Decimal(str(stock_destino.cantidad if stock_destino else 0))
                if stock_destino:
                    stock_destino.cantidad = (stock_antes_destino + tomar).quantize(Decimal("0.000001"))
                else:
                    stock_destino = models.Stock(
                        producto_id=detalle.producto_id,
                        almacen_id=transferencia.almacen_destino_id,
                        cantidad=tomar,
                    )
                    db.add(stock_destino)
                    db.flush()

                destino_item = models.LoteItem(
                    lote_id=lote_destino.id,
                    producto_id=detalle.producto_id,
                    costo_unitario=origen_item.costo_unitario,
                    precio_venta=origen_item.precio_venta,
                    cantidad_original=tomar,
                    cantidad_restante=tomar,
                    presentacion_compra_id=origen_item.presentacion_compra_id,
                    presentacion_nombre_snapshot=origen_item.presentacion_nombre_snapshot,
                    cantidad_presentacion_original=None,
                    factor_unidad_base_snapshot=origen_item.factor_unidad_base_snapshot,
                    costo_presentacion_original=origen_item.costo_presentacion_original,
                )
                db.add(destino_item)
                db.flush()

                mov_entrada = models.MovimientoStock(
                    lote_item_id=destino_item.id,
                    tipo="transferencia_in",
                    ref_id=transferencia.id,
                    producto_id=detalle.producto_id,
                    almacen_id=transferencia.almacen_destino_id,
                    cantidad=tomar,
                    precio_compra=origen_item.costo_unitario,
                    stock_antes=stock_antes_destino,
                    stock_despues=stock_destino.cantidad,
                    usuario_id=current_user.id,
                    nota=f"Transferencia {transferencia.numero_operacion} desde {almacen_origen.nombre}",
                    numero_operacion=transferencia.numero_operacion,
                )
                db.add(mov_entrada)
                db.flush()
                if first_mov_in_id is None:
                    first_mov_in_id = mov_entrada.id
                    lote_destino.movimiento_id = first_mov_in_id

                db.add(models.TransferenciaDetalleLote(
                    transferencia_detalle_id=detalle.id,
                    lote_item_origen_id=origen_item.id,
                    lote_item_destino_id=destino_item.id,
                    cantidad_base=tomar,
                    costo_unitario=origen_item.costo_unitario,
                ))
                restante = (restante - tomar).quantize(Decimal("0.000001"))

            if restante > 0:
                raise HTTPException(status_code=409, detail="Inventario inconsistente: los lotes no cubren la cantidad a trasladar")

            crud.sincronizar_stock_ubicacion(db, detalle.producto_id, transferencia.almacen_origen_id, -cantidad_base)
            crud.sincronizar_stock_ubicacion(db, detalle.producto_id, transferencia.almacen_destino_id, cantidad_base)

        transferencia.estado = 'completada'
        transferencia.completado_en = utc_now()
        transferencia.confirmado_en = transferencia.completado_en
        db.commit()
        db.refresh(transferencia)
        return transferencia
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error al confirmar transferencia: {str(exc)}")

@router.put("/transferencias/{transferencia_id}/cancelar")
def cancelar_transferencias(
    transferencia_id: UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["operaciones"], "stock_ajustar", "No autorizado: stock_ajustar")
    transferencia = assert_transferencia_origin_access(db, current_user, transferencia_id)
    if transferencia.estado != 'pendiente':
        raise HTTPException(status_code=400, detail="Solo se pueden cancelar transferencias pendientes")
    
    transferencia.estado = 'cancelada'
    db.commit()
    db.refresh(transferencia)
    return transferencia

@router.put("/transferencias/{transferencia_id}/anular")
def anular_transferencia(
    transferencia_id: UUID,
    body: schemas.AnularTransferenciaRequest,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)):
    _require_module_action(current_user, ["operaciones"], "stock_ajustar", "No autorizado: stock_ajustar")
    transferencia = assert_transferencia_origin_access(db, current_user, transferencia_id)
    if transferencia.estado != 'completada':
        raise HTTPException(status_code=400, detail="Solo se pueden anular transferencias completadas")
    if db.query(models.TransferenciaDetalleLote.id).join(models.DetalleTransferencia, models.TransferenciaDetalleLote.transferencia_detalle_id == models.DetalleTransferencia.id).filter(
        models.DetalleTransferencia.transferencia_id == transferencia_id
    ).first():
        raise HTTPException(status_code=400, detail="La anulación FIFO exacta de transferencias confirmadas queda pendiente; realice un traslado inverso controlado")

    movimientos = db.query(models.MovimientoStock).filter(
        models.MovimientoStock.ref_id == transferencia_id,
        models.MovimientoStock.anulado == False
    ).all()

    if not movimientos:
        raise HTTPException(status_code=404, detail="No se encontraron movimientos para esta transferencia")

    for mov in movimientos:
        mov.anulado = True
        mov.anulado_en = utc_now()
        mov.anulado_por = current_user.id
        mov.anulado_motivo = body.motivo

        producto_id = mov.producto_id
        cantidad = abs(mov.cantidad)

        if mov.tipo == "transferencia_in":
            stock = db.query(models.Stock).filter(
                models.Stock.producto_id == producto_id,
                models.Stock.almacen_id == mov.almacen_id
            ).first()
            stock_antes = stock.cantidad if stock else Decimal("0")
            if stock:
                stock.cantidad -= cantidad
            crud.sincronizar_stock_ubicacion(db, producto_id, mov.almacen_id, -cantidad)

            mov_reverso = models.MovimientoStock(
                tipo="transferencia_out",
                ref_id=transferencia_id,
                producto_id=producto_id,
                almacen_id=mov.almacen_id,
                cantidad=-cantidad,
                stock_antes=stock_antes,
                stock_despues=stock.cantidad if stock else -cantidad,
                usuario_id=current_user.id,
                nota=f"Anulación: {body.motivo}"
            )
            db.add(mov_reverso)

        elif mov.tipo == "transferencia_out":
            stock = db.query(models.Stock).filter(
                models.Stock.producto_id == producto_id,
                models.Stock.almacen_id == mov.almacen_id
            ).first()
            if stock:
                stock.cantidad += cantidad
            else:
                stock = models.Stock(
                    producto_id=producto_id,
                    almacen_id=mov.almacen_id,
                    cantidad=cantidad
                )
                db.add(stock)
            crud.sincronizar_stock_ubicacion(db, producto_id, mov.almacen_id, cantidad)

            stock_antes = stock.cantidad - cantidad if stock else 0
            mov_reverso = models.MovimientoStock(
                tipo="transferencia_in",
                ref_id=transferencia_id,
                producto_id=producto_id,
                almacen_id=mov.almacen_id,
                cantidad=cantidad,
                stock_antes=stock_antes,
                stock_despues=stock.cantidad,
                usuario_id=current_user.id,
                nota=f"Anulación: {body.motivo}"
            )
            db.add(mov_reverso)

    transferencia.estado = 'anulada'
    db.commit()
    db.refresh(transferencia)
    return transferencia


# === LOTES / BATCHES ===

@router.get("/productos/{producto_id}/lotes", response_model=list[schemas.Lote])
def listar_lotes_por_producto(
    producto_id: UUID,
    almacen_id: Optional[UUID] = None,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_any_perm(current_user, ["inventario", "ventas", "operaciones"], "No autorizado")
    query = (
        db.query(models.Lote)
        .join(models.LoteItem)
        .filter(
            models.LoteItem.producto_id == producto_id,
            models.Lote.esta_activo == True,
        )
    )
    if almacen_id:
        assert_almacen_access(db, current_user, almacen_id)
        query = query.filter(models.Lote.almacen_id == almacen_id)
    elif not is_superadmin(current_user):
        query = query.filter(models.Lote.almacen_id.in_(get_allowed_almacen_ids(db, current_user)))
    lotes = query.order_by(models.Lote.creado_en.desc()).all()
    return [_lote_to_schema(l) for l in lotes]


@router.get("/lotes", response_model=list[schemas.Lote])
def listar_lotes(
    producto_id: Optional[UUID] = None,
    almacen_id: Optional[UUID] = None,
    incluir_inactivos: bool = False,
    solo_con_stock: bool = False,
    search: Optional[str] = None,
    fecha_desde: Optional[str] = None,
    fecha_hasta: Optional[str] = None,
    limit: int = Query(200, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_any_perm(current_user, ["inventario", "ventas", "operaciones"], "No autorizado")
    query = db.query(models.Lote)
    if not incluir_inactivos:
        query = query.filter(models.Lote.esta_activo == True)
    if solo_con_stock:
        query = query.filter(models.Lote.items.any(models.LoteItem.cantidad_restante > 0))
    if producto_id:
        query = query.join(models.LoteItem).filter(models.LoteItem.producto_id == producto_id)
    if almacen_id:
        assert_almacen_access(db, current_user, almacen_id)
        query = query.filter(models.Lote.almacen_id == almacen_id)
    elif not is_superadmin(current_user):
        query = query.filter(models.Lote.almacen_id.in_(get_allowed_almacen_ids(db, current_user)))
    if search:
        query = query.filter(contains_text_without_accents(models.Lote.numero_lote, search))
    if fecha_desde:
        try:
            fd, _ = local_to_utc_range(fecha_desde)
            query = query.filter(models.Lote.creado_en >= fd)
        except ValueError:
            raise HTTPException(status_code=400, detail="Fecha inicial inválida")
    if fecha_hasta:
        try:
            _, fh = local_to_utc_range(fecha_hasta)
            query = query.filter(models.Lote.creado_en < fh)
        except ValueError:
            raise HTTPException(status_code=400, detail="Fecha final inválida")
    lotes = query.order_by(models.Lote.creado_en.desc(), models.Lote.id.desc()).offset(offset).limit(limit).all()
    return [_lote_to_schema(l) for l in lotes]


@router.get("/lotes/{lote_id}", response_model=schemas.Lote)
def obtener_lote(
    lote_id: UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_any_perm(current_user, ["inventario", "ventas", "operaciones"], "No autorizado")
    lote = db.query(models.Lote).filter(models.Lote.id == lote_id).first()
    if not lote:
        raise HTTPException(status_code=404, detail="Lote no encontrado")
    assert_almacen_access(db, current_user, lote.almacen_id)
    return _lote_to_schema(lote)


@router.get("/lotes/{lote_id}/historial", response_model=schemas.LoteHistorial)
def historial_lote(
    lote_id: UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_any_perm(current_user, ["inventario", "ventas", "operaciones"], "No autorizado")
    lote = db.query(models.Lote).filter(models.Lote.id == lote_id).first()
    if not lote:
        raise HTTPException(status_code=404, detail="Lote no encontrado")
    assert_almacen_access(db, current_user, lote.almacen_id)

    origen = None
    if lote.movimiento_id:
        mov = db.query(models.MovimientoStock).filter(models.MovimientoStock.id == lote.movimiento_id).first()
        if mov:
            usr_nombre = None
            if mov.usuario_id:
                u = db.query(Usuario).filter(Usuario.id == mov.usuario_id).first()
                if u:
                    usr_nombre = u.nombre_completo or u.nombre_usuario
            origen = schemas.LoteOrigen(
                tipo=mov.tipo,
                numero_operacion=mov.numero_operacion,
                usuario_nombre=usr_nombre,
                nota=mov.nota,
                creado_en=mov.creado_en,
            )

    consumo_rows = db.execute(text("""
        SELECT dvl.detalle_venta_id, dvl.lote_item_id, dvl.cantidad, dvl.costo_unitario,
               v.id, v.numero_nota, v.creado_en,
               c.nombre_completo
        FROM detalle_venta_lotes dvl
        JOIN detalle_ventas dv ON dv.id = dvl.detalle_venta_id
        JOIN ventas v ON v.id = dv.venta_id
        LEFT JOIN clientes c ON c.id = v.cliente_id
        JOIN lote_items li ON li.id = dvl.lote_item_id
        WHERE li.lote_id = :lote_id
        ORDER BY v.creado_en DESC
    """), {"lote_id": lote_id}).fetchall()

    consumo = []
    for row in consumo_rows:
        consumo.append(schemas.LoteConsumo(
            detalle_venta_id=row[0],
            lote_item_id=row[1],
            cantidad=row[2],
            costo_unitario=row[3],
            venta_id=row[4],
            numero_nota=row[5],
            creado_en=row[6],
            cliente_nombre=row[7],
        ))

    return schemas.LoteHistorial(
        lote=_lote_to_schema(lote),
        origen=origen,
        consumo=consumo,
    )


@router.put("/lotes/{lote_id}/items/{item_id}", response_model=schemas.LoteItem)
def actualizar_item_lote(
    lote_id: UUID,
    item_id: UUID,
    data: schemas.LoteUpdate,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_module_action(current_user, ["inventario"], "editar", "No autorizado: editar lotes")
    lote = db.query(models.Lote).filter(models.Lote.id == lote_id).first()
    if not lote:
        raise HTTPException(status_code=404, detail="Lote no encontrado")
    assert_almacen_access(db, current_user, lote.almacen_id)
    item = db.query(models.LoteItem).filter(
        models.LoteItem.id == item_id, models.LoteItem.lote_id == lote_id
    ).first()
    if not item:
        raise HTTPException(status_code=404, detail="Item de lote no encontrado")
    update_data = data.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(item, key, value)
    db.commit()
    db.refresh(item)
    return schemas.LoteItem(
        id=item.id,
        lote_id=item.lote_id,
        producto_id=item.producto_id,
        costo_unitario=item.costo_unitario,
        precio_venta=item.precio_venta,
        cantidad_original=item.cantidad_original,
        cantidad_restante=item.cantidad_restante,
        compra_id=item.compra_id,
        fecha_vencimiento=item.fecha_vencimiento,
        producto_nombre=item.producto.nombre if item.producto else None,
        producto_codigo=item.producto.codigo if item.producto else None,
    )


@router.post("/lotes", response_model=schemas.Lote, status_code=status.HTTP_201_CREATED)
def crear_lote_manual(
    lote: schemas.LoteCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_module_action(
        current_user,
        ["inventario", "operaciones"],
        "stock_ajustar",
        "No autorizado: registrar entradas por lote",
    )
    assert_almacen_access(db, current_user, lote.almacen_id)
    almacen = db.query(models.Almacen).filter(
        models.Almacen.id == lote.almacen_id,
        models.Almacen.esta_activo == True,
    ).first()
    if not almacen:
        raise HTTPException(status_code=404, detail="Almacén no encontrado o inactivo")

    productos_ids = [item.producto_id for item in lote.items]
    if len(productos_ids) != len(set(productos_ids)):
        raise HTTPException(status_code=400, detail="No se puede repetir un producto dentro del mismo lote")

    productos = {
        producto.id: producto
        for producto in db.query(models.Producto).filter(models.Producto.id.in_(productos_ids)).with_for_update().all()
    }
    if len(productos) != len(productos_ids):
        raise HTTPException(status_code=404, detail="Uno o más productos no existen")
    for producto in productos.values():
        if not producto.esta_activo:
            raise HTTPException(status_code=400, detail=f"El producto '{producto.nombre}' está inactivo")
        _assert_producto_fisico_con_equivalencia(producto)
        _assert_producto_almacen_cuenta(producto, almacen)

    numero_lote = (lote.numero_lote or "").strip() or None
    operacion_id = uuid4()
    numero_operacion = f"LOM-{str(operacion_id)[:8].upper()}"
    db_lote = models.Lote(
        almacen_id=lote.almacen_id,
        numero_lote=numero_lote or numero_operacion,
        usuario_id=current_user.id,
        nota=lote.nota or "Entrada por creación manual de lote",
    )
    db.add(db_lote)
    db.flush()

    primer_movimiento_id = None
    for item in lote.items:
        producto = productos[item.producto_id]
        cantidad = Decimal(str(item.cantidad)).quantize(Decimal("0.000001"))
        costo = Decimal(str(item.costo_unitario)).quantize(Decimal("0.01"))
        if not cantidad.is_finite() or cantidad <= 0 or not costo.is_finite() or costo <= 0:
            raise HTTPException(status_code=400, detail="Cantidad y costo deben ser números positivos")

        stock = db.query(models.Stock).filter(
            models.Stock.producto_id == producto.id,
            models.Stock.almacen_id == almacen.id,
        ).with_for_update().first()
        stock_antes = Decimal(str(stock.cantidad if stock else 0))
        stock_despues = stock_antes + cantidad
        if stock:
            stock.cantidad = stock_despues
        else:
            db.add(models.Stock(producto_id=producto.id, almacen_id=almacen.id, cantidad=stock_despues))

        db_item = models.LoteItem(
            lote_id=db_lote.id,
            producto_id=item.producto_id,
            costo_unitario=costo,
            precio_venta=item.precio_venta,
            cantidad_original=cantidad,
            cantidad_restante=cantidad,
            fecha_vencimiento=item.fecha_vencimiento,
        )
        db.add(db_item)
        db.flush()
        crud.sincronizar_stock_ubicacion(db, producto.id, almacen.id, cantidad, item.ubicacion_id)

        movimiento = models.MovimientoStock(
            lote_item_id=db_item.id,
            operacion_id=operacion_id,
            tipo="entrada",
            ref_id=db_lote.id,
            producto_id=producto.id,
            almacen_id=almacen.id,
            cantidad=cantidad,
            precio_compra=costo,
            precio_venta=item.precio_venta,
            stock_antes=stock_antes,
            stock_despues=stock_despues,
            usuario_id=current_user.id,
            nota=lote.nota or "Entrada por creación manual de lote",
            numero_operacion=numero_operacion,
        )
        db.add(movimiento)
        db.flush()
        primer_movimiento_id = primer_movimiento_id or movimiento.id

    db_lote.movimiento_id = primer_movimiento_id
    db.add(models.OperacionSecuencia(
        operacion_id=operacion_id,
        tipo="lote_manual",
        numero=numero_operacion,
    ))
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(db_lote)
    background_tasks.add_task(manager.broadcast, "stock_actualizado", {
        "tipo": "lote_manual",
        "operacion_id": str(operacion_id),
        "numero_operacion": numero_operacion,
        "almacen_id": str(almacen.id),
        "productos": len(lote.items),
    })
    return _lote_to_schema(db_lote)


@router.post("/conteos", response_model=schemas.ConteoFisicoResponse, status_code=status.HTTP_201_CREATED)
def crear_conteo(
    data: schemas.ConteoFisicoCreate,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_perm(current_user, "inventario", "No autorizado: inventario")
    assert_almacen_access(db, current_user, data.almacen_id)

    almacen = db.query(models.Almacen).filter(models.Almacen.id == data.almacen_id).first()
    if not almacen:
        raise HTTPException(status_code=404, detail="Almacén no encontrado")

    conteo = models.ConteoFisico(
        cuenta_admin_id=almacen.cuenta_admin_id,
        almacen_id=data.almacen_id,
        usuario_id=current_user.id,
        sucursal_id=almacen.sucursal_id,
        estado="borrador",
    )
    db.add(conteo)
    db.commit()
    db.refresh(conteo)
    return _conteo_to_response(conteo)


@router.get("/conteos", response_model=list[schemas.ConteoFisicoResponse])
def listar_conteos(
    almacen_id: Optional[UUID] = None,
    estado: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_perm(current_user, "inventario", "No autorizado: inventario")
    query = db.query(models.ConteoFisico)
    if almacen_id:
        assert_almacen_access(db, current_user, almacen_id)
        query = query.filter(models.ConteoFisico.almacen_id == almacen_id)
    elif not is_superadmin(current_user):
        query = query.filter(models.ConteoFisico.almacen_id.in_(get_allowed_almacen_ids(db, current_user)))
    if estado:
        query = query.filter(models.ConteoFisico.estado == estado)
    conteos = query.order_by(models.ConteoFisico.creado_en.desc()).all()
    return [_conteo_to_response(c) for c in conteos]


@router.get("/conteos/{conteo_id}", response_model=schemas.ConteoFisicoResponse)
def obtener_conteo(
    conteo_id: UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_perm(current_user, "inventario", "No autorizado: inventario")
    conteo = db.query(models.ConteoFisico).filter(models.ConteoFisico.id == conteo_id).first()
    if not conteo:
        raise HTTPException(status_code=404, detail="Conteo no encontrado")
    assert_almacen_access(db, current_user, conteo.almacen_id)
    return _conteo_to_response(conteo, incluir_detalles=True)


@router.post("/conteos/{conteo_id}/iniciar", response_model=schemas.ConteoFisicoResponse)
def iniciar_conteo(
    conteo_id: UUID,
    data: schemas.ConteoFisicoCreate,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_perm(current_user, "inventario", "No autorizado: inventario")
    conteo = db.query(models.ConteoFisico).filter(models.ConteoFisico.id == conteo_id).first()
    if not conteo:
        raise HTTPException(status_code=404, detail="Conteo no encontrado")
    assert_almacen_access(db, current_user, conteo.almacen_id)
    if data.almacen_id != conteo.almacen_id:
        raise HTTPException(status_code=400, detail="El almacén no corresponde al conteo")
    if conteo.estado not in ("borrador",):
        raise HTTPException(status_code=400, detail=f"No se puede iniciar un conteo en estado '{conteo.estado}'")
    almacen = conteo.almacen
    if not almacen:
        raise HTTPException(status_code=404, detail="Almacén del conteo no encontrado")

    stock_query = db.query(
        models.Stock.producto_id,
        func.coalesce(models.Stock.cantidad, 0).label("cantidad")
    ).join(
        models.Producto,
        models.Producto.id == models.Stock.producto_id,
    ).filter(
        models.Stock.almacen_id == conteo.almacen_id,
        models.Producto.cuenta_admin_id == almacen.cuenta_admin_id,
        models.Producto.controlar_stock == True,
    )

    if not data.incluir_sin_stock:
        stock_query = stock_query.filter(models.Stock.cantidad > 0)

    stocks = stock_query.all()
    stock_map = {s.producto_id: s.cantidad for s in stocks}

    if data.incluir_sin_stock:
        productos_sin_stock = db.query(models.Producto).filter(
            models.Producto.cuenta_admin_id == almacen.cuenta_admin_id,
            models.Producto.esta_activo == True,
            models.Producto.controlar_stock == True,
            ~models.Producto.id.in_(list(stock_map.keys()))
        ).all()
        for p in productos_sin_stock:
            stock_map[p.id] = Decimal("0")

    productos_ids = list(stock_map.keys())
    productos = db.query(models.Producto).filter(models.Producto.id.in_(productos_ids)).all()
    prod_map = {p.id: p for p in productos}

    bases = db.query(models.ProductoPresentacion).filter(
        models.ProductoPresentacion.producto_id.in_(productos_ids),
        models.ProductoPresentacion.es_base == True,
    ).all()
    base_map = {b.producto_id: b for b in bases}

    db.query(models.ConteoFisicoDetalle).filter(
        models.ConteoFisicoDetalle.conteo_id == conteo_id
    ).delete()

    detalles = []
    for pid in productos_ids:
        prod = prod_map.get(pid)
        base = base_map.get(pid)
        detalle = models.ConteoFisicoDetalle(
            conteo_id=conteo_id,
            producto_id=pid,
            presentacion_id=base.id if base else None,
            presentacion_nombre_snapshot=base.nombre if base else None,
            factor_unidad_base_snapshot=base.factor_unidad_base if base else Decimal("1"),
            stock_sistema=Decimal(str(stock_map.get(pid, 0))),
            cantidad_contada=None,
            diferencia=None,
        )
        db.add(detalle)
        detalles.append(detalle)

    seq = db.query(models.OperacionSecuencia).filter(
        models.OperacionSecuencia.tipo == 'conteo'
    ).order_by(models.OperacionSecuencia.creado_en.desc()).first()

    next_num = 1
    if seq and seq.numero:
        try:
            num_str = seq.numero.replace('CON-', '')
            next_num = int(num_str) + 1
        except (ValueError, AttributeError):
            next_num = 1

    conteo_numero = f"CON-{next_num:05d}"
    db.add(models.OperacionSecuencia(
        operacion_id=conteo_id,
        tipo='conteo',
        numero=conteo_numero,
    ))
    conteo.numero = conteo_numero
    conteo.estado = "en_progreso"
    conteo.iniciado_en = utc_now()

    db.commit()
    db.refresh(conteo)
    return _conteo_to_response(conteo, incluir_detalles=True)


@router.put("/conteos/{conteo_id}/lineas", response_model=schemas.ConteoFisicoResponse)
def guardar_lineas_conteo(
    conteo_id: UUID,
    data: schemas.ConteoFisicoGuardarLineas,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_perm(current_user, "inventario", "No autorizado: inventario")
    conteo = db.query(models.ConteoFisico).filter(models.ConteoFisico.id == conteo_id).first()
    if not conteo:
        raise HTTPException(status_code=404, detail="Conteo no encontrado")
    assert_almacen_access(db, current_user, conteo.almacen_id)
    if conteo.estado not in ("en_progreso",):
        raise HTTPException(status_code=400, detail=f"No se puede editar un conteo en estado '{conteo.estado}'")

    detalles_db = {d.producto_id: d for d in conteo.detalles}
    productos_recibidos: set[UUID] = set()
    ubicaciones_validas = {
        row.id for row in db.query(models.Ubicacion).filter(
            models.Ubicacion.almacen_id == conteo.almacen_id,
            models.Ubicacion.esta_activo == True,
        ).all()
    }
    for linea in data.lineas:
        if linea.producto_id in productos_recibidos:
            raise HTTPException(status_code=400, detail=f"Producto {linea.producto_id} repetido en el conteo")
        productos_recibidos.add(linea.producto_id)
        detalle = detalles_db.get(linea.producto_id)
        if not detalle:
            raise HTTPException(status_code=400, detail=f"El producto {linea.producto_id} no pertenece a este conteo")

        cantidad_contada = (
            Decimal(str(linea.cantidad_contada)).quantize(Decimal("0.000001"))
            if linea.cantidad_contada is not None else None
        )
        if linea.desglose_ubicaciones is not None:
            ids_invalidos = set(linea.desglose_ubicaciones) - ubicaciones_validas
            if ids_invalidos:
                raise HTTPException(status_code=400, detail="El desglose contiene ubicaciones inválidas o inactivas")
            cantidades = [Decimal(str(value)) for value in linea.desglose_ubicaciones.values()]
            if any(not value.is_finite() or value < 0 for value in cantidades):
                raise HTTPException(status_code=400, detail="Las cantidades por ubicación deben ser números no negativos")
            total_ubicaciones = sum(cantidades, Decimal("0")).quantize(Decimal("0.000001"))
            if cantidad_contada is None or total_ubicaciones != cantidad_contada:
                raise HTTPException(status_code=400, detail="La suma por ubicaciones debe coincidir con la cantidad contada")

        detalle.cantidad_contada = cantidad_contada
        if linea.cantidad_contada is not None:
            detalle.diferencia = cantidad_contada - detalle.stock_sistema
        else:
            detalle.diferencia = None
        if linea.costo_unitario is not None:
            detalle.costo_unitario = linea.costo_unitario
        if linea.desglose_ubicaciones is not None:
            detalle.desglose_ubicaciones = {str(k): str(v) for k, v in linea.desglose_ubicaciones.items()}

    conteo.actualizado_en = utc_now()
    db.commit()
    db.refresh(conteo)
    return _conteo_to_response(conteo, incluir_detalles=True)


@router.post("/conteos/{conteo_id}/completar", response_model=schemas.ConteoFisicoResponse)
def completar_conteo(
    conteo_id: UUID,
    data: schemas.ConteoFisicoCompletar,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_module_action(current_user, ["inventario", "operaciones"], "stock_ajustar", "No autorizado: stock_ajustar")
    conteo = db.query(models.ConteoFisico).filter(models.ConteoFisico.id == conteo_id).with_for_update().first()
    if not conteo:
        raise HTTPException(status_code=404, detail="Conteo no encontrado")
    assert_almacen_access(db, current_user, conteo.almacen_id)
    if conteo.estado not in ("en_progreso",):
        raise HTTPException(status_code=400, detail=f"No se puede completar un conteo en estado '{conteo.estado}'")

    conteo.nota = data.nota
    if data.motivo:
        conteo.motivo = data.motivo
    if data.observacion:
        conteo.observacion = data.observacion

    sin_contar = [detalle for detalle in conteo.detalles if detalle.cantidad_contada is None]
    if sin_contar:
        raise HTTPException(
            status_code=400,
            detail=f"El conteo tiene {len(sin_contar)} producto(s) sin contar",
        )

    items_ajuste = []
    for detalle in conteo.detalles:
        if detalle.cantidad_contada is None:
            continue

        stock = db.query(models.Stock).filter(
            models.Stock.producto_id == detalle.producto_id,
            models.Stock.almacen_id == conteo.almacen_id,
        ).with_for_update().first()
        stock_actual = Decimal(str(stock.cantidad if stock else 0))

        if stock_actual != detalle.stock_sistema:
            raise HTTPException(
                status_code=409,
                detail=f"El stock del producto '{detalle.producto.nombre if detalle.producto else ''}' cambió desde que se realizó el conteo. Actualice/recuente este producto.",
            )

        if detalle.diferencia == 0:
            continue

        items_ajuste.append({
            "producto_id": detalle.producto_id,
            "cantidad_base": detalle.diferencia,
            "costo_unitario": detalle.costo_unitario,
        })

    try:
        if items_ajuste:
            _aplicar_ajuste_inventario(
                db,
                current_user,
                conteo.almacen,
                conteo.motivo or "conteo físico",
                conteo.observacion,
                items_ajuste,
                tipo_origen="conteo",
                conteo=conteo,
                commit_transaction=False,
            )
        for detalle in conteo.detalles:
            if detalle.desglose_ubicaciones:
                crud.aplicar_desglose_ubicaciones_conteo(
                    db, detalle.producto_id, conteo.almacen_id,
                    {UUID(k): v for k, v in detalle.desglose_ubicaciones.items()},
                )

        conteo.estado = "completado"
        conteo.completado_en = utc_now()
        conteo.confirmado_en = utc_now()
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise
    db.refresh(conteo)

    if items_ajuste:
        background_tasks.add_task(manager.broadcast, "stock_actualizado", {
            "tipo": "conteo_fisico",
            "conteo_id": str(conteo.id),
            "conteo_numero": conteo.numero,
            "almacen_id": str(conteo.almacen_id),
            "ajustes": len(items_ajuste),
        })

    return _conteo_to_response(conteo, incluir_detalles=True)


@router.post("/conteos/{conteo_id}/anular", response_model=schemas.ConteoFisicoResponse)
def anular_conteo(
    conteo_id: UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_module_action(current_user, ["inventario", "operaciones"], "stock_ajustar", "No autorizado: stock_ajustar")
    conteo = db.query(models.ConteoFisico).filter(models.ConteoFisico.id == conteo_id).first()
    if not conteo:
        raise HTTPException(status_code=404, detail="Conteo no encontrado")
    assert_almacen_access(db, current_user, conteo.almacen_id)
    if conteo.estado in ("completado", "anulado"):
        raise HTTPException(status_code=400, detail=f"No se puede anular un conteo en estado '{conteo.estado}'")

    conteo.estado = "anulado"
    conteo.anulado_en = utc_now()
    db.commit()
    db.refresh(conteo)
    return _conteo_to_response(conteo, incluir_detalles=True)


def _ajuste_to_response(a: models.AjusteInventario, incluir_items: bool = False) -> schemas.AjusteInventarioResponse:
    items = []
    if incluir_items:
        for item in a.items:
            lotes = []
            for lt in item.lotes:
                lotes.append(schemas.AjusteInventarioLoteItem(
                    lote_item_id=lt.lote_item_id,
                    cantidad_base=lt.cantidad_base,
                    costo_unitario=lt.costo_unitario,
                ))
            items.append(schemas.AjusteInventarioItemResponse(
                id=item.id,
                producto_id=item.producto_id,
                producto_nombre=item.producto.nombre if item.producto else "",
                producto_codigo=item.producto.codigo if item.producto else "",
                producto_unidad=item.producto.unidad if item.producto else "unidad",
                presentacion_id=item.presentacion_id,
                presentacion_nombre_snapshot=item.presentacion_nombre_snapshot,
                cantidad_base=item.cantidad_base,
                cantidad_presentacion=item.cantidad_presentacion,
                costo_unitario=item.costo_unitario,
                stock_sistema_snapshot=item.stock_sistema_snapshot,
                stock_antes=item.stock_antes,
                stock_despues=item.stock_despues,
                lotes=lotes,
            ))

    return schemas.AjusteInventarioResponse(
        id=a.id,
        cuenta_admin_id=a.cuenta_admin_id,
        almacen_id=a.almacen_id,
        almacen_nombre=a.almacen.nombre if a.almacen else "",
        usuario_id=a.usuario_id,
        usuario_nombre=a.usuario.nombre_completo or "" if a.usuario else "",
        sucursal_id=a.sucursal_id,
        conteo_id=a.conteo_id,
        tipo_origen=a.tipo_origen,
        numero_operacion=a.numero_operacion,
        motivo=a.motivo,
        observacion=a.observacion,
        estado=a.estado,
        creado_en=a.creado_en,
        confirmado_en=a.confirmado_en,
        total_items=len(a.items),
        items=items,
    )


def _conteo_to_response(c: models.ConteoFisico, incluir_detalles: bool = False) -> schemas.ConteoFisicoResponse:
    detalles = []
    total_contados = 0
    total_sobrantes = Decimal("0")
    total_faltantes = Decimal("0")
    total_inconsistencias_lotes = 0

    ubic_map: dict = {}
    ubicacion_ids_map: dict = {}
    producto_map: dict = {}
    stock_actual_map: dict = {}
    lote_map: dict = {}
    if incluir_detalles and c.detalles:
        _sess = object_session(c)
        if _sess is not None:
            prod_ids = [d.producto_id for d in c.detalles]
            productos = _sess.query(models.Producto).options(
                joinedload(models.Producto.catalogo_producto),
                joinedload(models.Producto.categoria),
                joinedload(models.Producto.proveedor),
            ).filter(models.Producto.id.in_(prod_ids)).all()
            producto_map = {producto.id: producto for producto in productos}
            for pid, ubic, cantidad in _sess.query(
                models.Stock.producto_id,
                models.Stock.ubicacion,
                models.Stock.cantidad,
            ).filter(
                models.Stock.almacen_id == c.almacen_id,
                models.Stock.producto_id.in_(prod_ids),
            ).all():
                ubic_map[pid] = ubic
                stock_actual_map[pid] = Decimal(str(cantidad or 0))

            ubicacion_rows = _sess.query(
                models.StockUbicacion.producto_id,
                models.StockUbicacion.ubicacion_id,
            ).join(
                models.Ubicacion,
                models.Ubicacion.id == models.StockUbicacion.ubicacion_id,
            ).filter(
                models.Ubicacion.almacen_id == c.almacen_id,
                models.Ubicacion.esta_activo == True,
                models.StockUbicacion.producto_id.in_(prod_ids),
                models.StockUbicacion.cantidad > 0,
            ).all()
            for pid, ubicacion_id in ubicacion_rows:
                ubicacion_ids_map.setdefault(pid, []).append(ubicacion_id)

            lot_rows = _sess.query(
                models.LoteItem.producto_id,
                func.count(models.LoteItem.id),
                func.coalesce(func.sum(models.LoteItem.cantidad_restante), 0),
                func.coalesce(func.sum(models.LoteItem.cantidad_restante * models.LoteItem.costo_unitario), 0),
            ).join(models.Lote).filter(
                models.Lote.almacen_id == c.almacen_id,
                models.Lote.esta_activo == True,
                models.LoteItem.producto_id.in_(prod_ids),
                models.LoteItem.cantidad_restante > 0,
            ).group_by(models.LoteItem.producto_id).all()
            for pid, total_lotes, stock_lotes, valor_lotes in lot_rows:
                cantidad_lotes = Decimal(str(stock_lotes or 0))
                costo_sugerido = None
                if cantidad_lotes > 0:
                    costo_sugerido = (Decimal(str(valor_lotes or 0)) / cantidad_lotes).quantize(Decimal("0.01"))
                lote_map[pid] = {
                    "total_lotes": int(total_lotes or 0),
                    "stock_lotes": cantidad_lotes,
                    "costo_sugerido": costo_sugerido,
                    "costo_sugerido_origen": "promedio ponderado de lotes" if costo_sugerido is not None else None,
                }

    for d in c.detalles:
        contado = d.cantidad_contada is not None
        if contado:
            total_contados += 1
            if d.diferencia and d.diferencia > 0:
                total_sobrantes += d.diferencia
            elif d.diferencia and d.diferencia < 0:
                total_faltantes += abs(d.diferencia)
        if incluir_detalles:
            producto = producto_map.get(d.producto_id) or d.producto
            stock_actual = stock_actual_map.get(d.producto_id, Decimal("0"))
            lote_info = lote_map.get(d.producto_id, {})
            stock_lotes = lote_info.get("stock_lotes", Decimal("0"))
            diferencia_stock_lotes = (stock_actual - stock_lotes).quantize(Decimal("0.001"))
            if diferencia_stock_lotes != 0:
                total_inconsistencias_lotes += 1
            costo_sugerido = lote_info.get("costo_sugerido")
            costo_sugerido_origen = lote_info.get("costo_sugerido_origen")
            if costo_sugerido is None and producto and producto.precio_compra and producto.precio_compra > 0:
                costo_sugerido = Decimal(str(producto.precio_compra)).quantize(Decimal("0.01"))
                costo_sugerido_origen = "precio de compra del producto"
            detalles.append(schemas.ConteoFisicoDetalleItem(
                id=d.id,
                producto_id=d.producto_id,
                producto_nombre=(producto.catalogo_producto.nombre if producto and producto.catalogo_producto else producto.nombre) if producto else "",
                producto_codigo=producto.codigo if producto else "",
                producto_codigo_barras=(producto.codigo_barras or "") if producto else "",
                producto_unidad=producto.unidad if producto else "unidad",
                producto_marca=(producto.catalogo_producto.marca if producto and producto.catalogo_producto and producto.catalogo_producto.marca else producto.marca) if producto else None,
                categoria_id=producto.categoria_id if producto else None,
                categoria_nombre=producto.categoria.nombre if producto and producto.categoria else None,
                categoria_padre_id=producto.categoria.padre_id if producto and producto.categoria and producto.categoria.padre else None,
                categoria_padre_nombre=producto.categoria.padre.nombre if producto and producto.categoria and producto.categoria.padre else None,
                proveedor_id=producto.proveedor_id if producto else None,
                proveedor_nombre=producto.proveedor.nombre if producto and producto.proveedor else None,
                ubicacion=ubic_map.get(d.producto_id) or None,
                ubicacion_ids=ubicacion_ids_map.get(d.producto_id, []),
                presentacion_id=d.presentacion_id,
                presentacion_nombre_snapshot=d.presentacion_nombre_snapshot,
                factor_unidad_base_snapshot=d.factor_unidad_base_snapshot,
                cantidad_presentacion=d.cantidad_presentacion,
                stock_sistema=d.stock_sistema,
                stock_actual=stock_actual,
                stock_lotes=stock_lotes,
                diferencia_stock_lotes=diferencia_stock_lotes,
                total_lotes=lote_info.get("total_lotes", 0),
                cantidad_contada=d.cantidad_contada,
                diferencia=d.diferencia,
                costo_unitario=d.costo_unitario,
                costo_sugerido=costo_sugerido,
                costo_sugerido_origen=costo_sugerido_origen,
                desglose_ubicaciones=d.desglose_ubicaciones or None,
            ))

    if incluir_detalles:
        # Ruta de picking: ordena por ubicacion (vacias al final), luego por nombre.
        detalles.sort(key=lambda it: (
            it.ubicacion is None,
            (it.ubicacion or "").lower(),
            (it.producto_nombre or "").lower(),
        ))

    return schemas.ConteoFisicoResponse(
        id=c.id,
        almacen_id=c.almacen_id,
        almacen_nombre=c.almacen.nombre if c.almacen else "",
        usuario_id=c.usuario_id,
        usuario_nombre=c.usuario.nombre_completo or "" if c.usuario else "",
        sucursal_id=c.sucursal_id,
        estado=c.estado,
        numero=c.numero,
        nota=c.nota,
        motivo=c.motivo,
        observacion=c.observacion,
        creado_en=c.creado_en,
        actualizado_en=c.actualizado_en,
        iniciado_en=c.iniciado_en,
        completado_en=c.completado_en,
        confirmado_en=c.confirmado_en,
        anulado_en=c.anulado_en,
        total_productos=len(c.detalles),
        total_contados=total_contados,
        total_sobrantes=total_sobrantes,
        total_faltantes=total_faltantes,
        total_inconsistencias_lotes=total_inconsistencias_lotes,
        detalles=detalles,
    )


def _lote_to_schema(l: models.Lote) -> schemas.Lote:
    items = []
    for item in l.items:
        items.append(schemas.LoteItem(
            id=item.id,
            lote_id=item.lote_id,
            producto_id=item.producto_id,
            costo_unitario=item.costo_unitario,
            precio_venta=item.precio_venta,
            cantidad_original=item.cantidad_original,
            cantidad_restante=item.cantidad_restante,
            compra_id=item.compra_id,
            fecha_vencimiento=item.fecha_vencimiento,
            producto_nombre=item.producto.nombre if item.producto else None,
            producto_codigo=item.producto.codigo if item.producto else None,
        ))
    return schemas.Lote(
        id=l.id,
        almacen_id=l.almacen_id,
        numero_lote=l.numero_lote,
        movimiento_id=l.movimiento_id,
        usuario_id=l.usuario_id,
        nota=l.nota,
        esta_activo=l.esta_activo,
        creado_en=l.creado_en,
        almacen_nombre=l.almacen.nombre if l.almacen else None,
        items=items,
    )
