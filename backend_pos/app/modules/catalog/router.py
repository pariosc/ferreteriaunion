from decimal import Decimal, InvalidOperation
import re
import unicodedata
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status, UploadFile, File
from fastapi.responses import StreamingResponse
import io
from openpyxl import Workbook, load_workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from sqlalchemy import case, func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.scope import assert_admin, assert_catalog_entity_access, assert_cuenta_admin_access, assert_superadmin, is_superadmin, require_user_cuenta_admin
from app.core.websocket_manager import manager
from app.core.search import contains_all_terms_without_accents, search_terms
from app.modules.auth.models import Usuario
from app.modules.catalog import models, schemas
from app.modules.inventory.models import Categoria, Producto, ProductoProveedor, Proveedor
from app.modules.inventory.product_state import programar_eventos_estado_producto, set_producto_activo
from app.modules.inventory.router import _ensure_producto_comercial_defaults
from app.modules.inventory.image_storage import (
    IMAGE_MAX_BYTES,
    cleanup_unreferenced_images,
    content_addressed_image_url,
    lock_image_urls,
    is_reusable_product_image_url,
    normalize_product_image,
    store_product_image,
)


router = APIRouter(prefix="/catalog", tags=["Catalogo maestro"])

EXCEL_MAX_BYTES = 10 * 1024 * 1024

CATALOG_IMPORT_COLUMNS = (
    {
        "key": "codigo",
        "obligatoria": True,
        "tipo": "Texto (máx. 50)",
        "desc": "Código único del catálogo común. Si ya existe, actualiza el producto; si no, crea uno nuevo.",
        "ejemplo": "PROD-001",
        "ancho": 24,
    },
    {
        "key": "nombre",
        "obligatoria": True,
        "tipo": "Texto",
        "desc": "Nombre común del producto. Debe completarse junto con el código.",
        "ejemplo": "Ejemplo producto",
        "ancho": 34,
    },
    {
        "key": "marca",
        "obligatoria": False,
        "tipo": "Texto",
        "desc": "Marca común del producto.",
        "ejemplo": "Marca",
        "ancho": 24,
    },
    {
        "key": "proveedor",
        "obligatoria": False,
        "tipo": "Nombre de proveedor referencial",
        "desc": "Nombre del proveedor referencial. Debe existir en el maestro de proveedores (cárguelo antes con su propia plantilla). Vacío conserva el valor al actualizar; BORRAR quita la referencia. Es informativo y no crea proveedores dentro de las cuentas.",
        "ejemplo": "Distribuidora Ejemplo",
        "ancho": 30,
    },
    {
        "key": "descripcion",
        "obligatoria": False,
        "tipo": "Texto",
        "desc": "Descripción general del producto.",
        "ejemplo": "Descripción básica",
        "ancho": 42,
    },
    {
        "key": "codigo_barras_global",
        "obligatoria": False,
        "tipo": "Texto",
        "desc": "Código de barras compartido. Se recomienda escribirlo como texto para conservar ceros iniciales.",
        "ejemplo": "7500000000000",
        "ancho": 26,
    },
    {
        "key": "imagen_url",
        "obligatoria": False,
        "tipo": "URL o ruta",
        "desc": "Dirección de la imagen compartida. Puede dejarla vacía y cargar la imagen desde la pantalla.",
        "ejemplo": "",
        "ancho": 42,
    },
    {
        "key": "estado",
        "obligatoria": False,
        "tipo": "Lista",
        "desc": "pendiente, verificado o inactivo. Si queda vacío, se usa pendiente.",
        "ejemplo": "pendiente",
        "ancho": 20,
    },
    {
        "key": "categoria",
        "obligatoria": False,
        "tipo": "Nombre de categoría",
        "desc": "Nombre de la categoría principal. Vacío conserva el valor al actualizar; BORRAR quita la clasificación.",
        "ejemplo": "Herramientas",
        "ancho": 30,
    },
    {
        "key": "subcategoria",
        "obligatoria": False,
        "tipo": "Nombre de subcategoría",
        "desc": "Nombre de la subcategoría perteneciente a la categoría indicada.",
        "ejemplo": "Herramientas manuales",
        "ancho": 32,
    },
)

PROVEEDOR_GLOBAL_IMPORT_COLUMNS = (
    {"key": "nombre", "obligatoria": True, "tipo": "Texto", "desc": "Nombre del proveedor referencial.", "ejemplo": "Distribuidora Ejemplo", "ancho": 34},
    {"key": "esta_activo", "obligatoria": False, "tipo": "true / false", "desc": "Estado del proveedor referencial.", "ejemplo": "true", "ancho": 18},
    {"key": "codigo", "obligatoria": False, "tipo": "Código interno", "desc": "Opcional. El sistema lo genera automáticamente; se conserva para actualizar o integrar datos.", "ejemplo": "DISTRIBUIDORA-EJEMPLO", "ancho": 28},
)

GLOBAL_CATEGORY_IMPORT_COLUMNS = (
    {"key": "nombre", "obligatoria": True, "tipo": "Texto", "desc": "Nombre de la categoría o subcategoría.", "ejemplo": "Herramientas", "ancho": 32},
    {"key": "categoria_padre", "obligatoria": False, "tipo": "Nombre de categoría", "desc": "Nombre de la categoría principal. Vacío crea una categoría raíz.", "ejemplo": "", "ancho": 32},
    {"key": "esta_activa", "obligatoria": False, "tipo": "true / false", "desc": "Estado operativo de la clasificación.", "ejemplo": "true", "ancho": 18},
    {"key": "orden_visual", "obligatoria": False, "tipo": "Número", "desc": "Orden de presentación.", "ejemplo": "0", "ancho": 18},
    {"key": "color_pastel", "obligatoria": False, "tipo": "Color hexadecimal", "desc": "Color visual opcional.", "ejemplo": "#DBEAFE", "ancho": 22},
    {"key": "codigo", "obligatoria": False, "tipo": "Código interno", "desc": "Opcional. El sistema lo genera automáticamente; se conserva para actualizar o integrar datos.", "ejemplo": "HERRAMIENTAS", "ancho": 24},
)


def _clean_optional(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def _normalize_category_name(value: object) -> str:
    text_value = unicodedata.normalize("NFKD", str(value or ""))
    text_value = text_value.encode("ascii", "ignore").decode("ascii")
    return " ".join(text_value.strip().casefold().split())


def _buscar_categoria_global_por_nombre(
    db: Session,
    nombre: object,
    padre_id: UUID | None,
    *,
    solo_activas: bool = False,
) -> models.CategoriaGlobal | None:
    normalized = _normalize_category_name(nombre)
    if not normalized:
        return None
    query = db.query(models.CategoriaGlobal).filter(models.CategoriaGlobal.padre_id == padre_id)
    if solo_activas:
        query = query.filter(models.CategoriaGlobal.esta_activa == True)
    return next(
        (row for row in query.all() if _normalize_category_name(row.nombre) == normalized),
        None,
    )


def _buscar_proveedor_global_por_nombre(
    db: Session,
    nombre: object,
    *,
    solo_activos: bool = False,
) -> models.ProveedorGlobal | None:
    normalized = _normalize_category_name(nombre)
    if not normalized:
        return None
    query = db.query(models.ProveedorGlobal)
    if solo_activos:
        query = query.filter(models.ProveedorGlobal.esta_activo == True)
    return next(
        (row for row in query.all() if _normalize_category_name(row.nombre) == normalized),
        None,
    )


def _generar_codigo_proveedor_global(db: Session, nombre: str) -> str:
    base = unicodedata.normalize("NFKD", nombre).encode("ascii", "ignore").decode("ascii")
    base = re.sub(r"[^A-Za-z0-9]+", "-", base).strip("-").upper() or "PROV"
    base = base[:45].rstrip("-")
    candidate = base
    suffix = 2
    while db.query(models.ProveedorGlobal.id).filter(models.ProveedorGlobal.codigo == candidate).first():
        candidate = f"{base[:42]}-{suffix}"
        suffix += 1
    return candidate


def _validar_catalogo_proveedor_global(db: Session, proveedor_global_id: UUID | None) -> None:
    if not proveedor_global_id:
        return
    proveedor = db.query(models.ProveedorGlobal).filter(
        models.ProveedorGlobal.id == proveedor_global_id,
        models.ProveedorGlobal.esta_activo == True,
    ).first()
    if not proveedor:
        raise HTTPException(status_code=400, detail="Proveedor referencial no encontrado o inactivo")


def _resolver_proveedor_global_para_catalogo(db: Session, proveedor_nombre: object) -> tuple[bool, UUID | None]:
    """Resuelve el nombre de proveedor de una fila importada contra el maestro global.

    Vacío conserva el valor actual (no se informa); BORRAR limpia la referencia.
    """
    nombre = _clean_optional(str(proveedor_nombre or ""))
    if not nombre:
        return False, None
    if nombre.upper() == "BORRAR":
        return True, None
    proveedor = _buscar_proveedor_global_por_nombre(db, nombre, solo_activos=True)
    if not proveedor:
        raise HTTPException(status_code=400, detail=f"Proveedor '{nombre}' no existe o está inactivo en el maestro de proveedores")
    return True, proveedor.id


def _normalize_catalog_code(value: object) -> str:
    code = str(value or "").strip().upper()
    if not code:
        raise HTTPException(status_code=400, detail="Código de producto requerido")
    if len(code) > 50:
        raise HTTPException(status_code=400, detail="El código de producto admite máximo 50 caracteres")
    return code


def _validate_catalog_code(db: Session, code: str, catalogo_id: UUID | None = None) -> None:
    query = db.query(models.CatalogoProducto.id).filter(models.CatalogoProducto.codigo == code)
    if catalogo_id:
        query = query.filter(models.CatalogoProducto.id != catalogo_id)
    if query.first():
        raise HTTPException(status_code=409, detail="Ya existe un producto maestro con ese código")


def _serialize(row: models.CatalogoProducto, total_vinculos: int = 0) -> dict:
    return {
        "id": row.id,
        "codigo": row.codigo,
        "nombre": row.nombre,
        "marca": row.marca,
        "proveedor_global_id": row.proveedor_global_id,
        "proveedor_global_nombre": row.proveedor_global.nombre if row.proveedor_global else None,
        "descripcion": row.descripcion,
        "codigo_barras_global": row.codigo_barras_global,
        "imagen_url": row.imagen_url,
        "estado": row.estado,
        "esta_activo": row.esta_activo,
        "creado_por_cuenta_id": row.creado_por_cuenta_id,
        "creado_por_usuario_id": row.creado_por_usuario_id,
        "fusionado_en_id": row.fusionado_en_id,
        "categoria_global_id": row.categoria_global_id,
        "categoria_global_nombre": row.categoria_global.nombre if row.categoria_global else None,
        "categoria_global_padre_id": row.categoria_global.padre_id if row.categoria_global and row.categoria_global.padre else None,
        "categoria_global_padre_nombre": row.categoria_global.padre.nombre if row.categoria_global and row.categoria_global.padre else None,
        "total_vinculos": int(total_vinculos or 0),
        "creado_en": row.creado_en,
        "actualizado_en": row.actualizado_en,
    }


def _validar_categoria_global(
    db: Session,
    padre_id: UUID | None,
    categoria_id: UUID | None = None,
    nombre: str | None = None,
) -> int:
    padre = None
    if padre_id:
        padre = db.query(models.CategoriaGlobal).filter(models.CategoriaGlobal.id == padre_id).first()
        if not padre:
            raise HTTPException(status_code=400, detail="Categoría global padre no encontrada")
        if padre.padre_id is not None:
            raise HTTPException(status_code=400, detail="Solo se permite una categoría global y una subcategoría")

    if nombre is not None:
        duplicate = db.query(models.CategoriaGlobal.id).filter(
            func.lower(func.trim(models.CategoriaGlobal.nombre)) == nombre.strip().lower(),
            models.CategoriaGlobal.padre_id == padre_id,
        )
        if categoria_id:
            duplicate = duplicate.filter(models.CategoriaGlobal.id != categoria_id)
        if duplicate.first():
            raise HTTPException(status_code=400, detail="Ya existe una categoría global con ese nombre en el mismo nivel")

    if categoria_id and padre_id:
        tiene_hijas = db.query(models.CategoriaGlobal.id).filter(
            models.CategoriaGlobal.padre_id == categoria_id,
        ).first()
        actual = db.query(models.CategoriaGlobal.padre_id).filter(models.CategoriaGlobal.id == categoria_id).scalar()
        if tiene_hijas and actual is None:
            raise HTTPException(status_code=400, detail="Una categoría global con subcategorías no puede convertirse en subcategoría")
    return 1 if padre_id else 0


def _generar_codigo_categoria_global(db: Session, nombre: str, padre_id: UUID | None = None) -> str:
    base = unicodedata.normalize("NFKD", nombre).encode("ascii", "ignore").decode("ascii")
    base = re.sub(r"[^A-Za-z0-9]+", "-", base).strip("-").upper() or "CAT"
    # El código es globalmente único: usar el nombre completo evita repetir el
    # prefijo cuando la subcategoría ya incluye el nombre de su categoría padre.
    base = base[:45].rstrip("-")
    candidate = base
    suffix = 2
    while db.query(models.CategoriaGlobal.id).filter(models.CategoriaGlobal.codigo == candidate).first():
        candidate = f"{base[:42]}-{suffix}"
        suffix += 1
    return candidate


def _validar_catalogo_categoria_global(db: Session, categoria_global_id: UUID | None) -> None:
    if not categoria_global_id:
        return
    categoria = db.query(models.CategoriaGlobal).filter(
        models.CategoriaGlobal.id == categoria_global_id,
        models.CategoriaGlobal.esta_activa == True,
    ).first()
    if not categoria:
        raise HTTPException(status_code=400, detail="Categoría global no encontrada o inactiva")


def _resolver_categoria_global_para_catalogo(
    db: Session,
    *,
    categoria_nombre: object = None,
    subcategoria_nombre: object = None,
    categoria_codigo: object = None,
    subcategoria_codigo: object = None,
) -> tuple[bool, UUID | None]:
    category_name = _clean_optional(str(categoria_nombre or ""))
    subcategory_name = _clean_optional(str(subcategoria_nombre or ""))
    categoria_code = _clean_optional(str(categoria_codigo or ""))
    subcategoria_code = _clean_optional(str(subcategoria_codigo or ""))
    if not any((category_name, subcategory_name, categoria_code, subcategoria_code)):
        return False, None
    if category_name and category_name.upper() == "BORRAR":
        if subcategory_name and subcategory_name.upper() != "BORRAR":
            raise HTTPException(status_code=400, detail="BORRAR en categoría no admite una subcategoría")
        return True, None
    if not category_name and not categoria_code:
        raise HTTPException(status_code=400, detail="La subcategoría requiere una categoría")

    if category_name:
        categoria = _buscar_categoria_global_por_nombre(
            db,
            category_name,
            None,
            solo_activas=True,
        )
    else:
        categoria = db.query(models.CategoriaGlobal).filter(
            models.CategoriaGlobal.codigo == categoria_code.upper(),
            models.CategoriaGlobal.padre_id.is_(None),
            models.CategoriaGlobal.esta_activa == True,
        ).first()
    if not categoria:
        reference = category_name or categoria_code
        raise HTTPException(status_code=400, detail=f"Categoría '{reference}' no existe, está inactiva o no es principal")
    if not subcategory_name and not subcategoria_code:
        return True, categoria.id

    if subcategory_name:
        subcategoria = _buscar_categoria_global_por_nombre(
            db,
            subcategory_name,
            categoria.id,
            solo_activas=True,
        )
    else:
        subcategoria = db.query(models.CategoriaGlobal).filter(
            models.CategoriaGlobal.codigo == subcategoria_code.upper(),
            models.CategoriaGlobal.padre_id == categoria.id,
            models.CategoriaGlobal.esta_activa == True,
        ).first()
    if not subcategoria:
        sub_reference = subcategory_name or subcategoria_code
        category_reference = category_name or categoria_code
        raise HTTPException(status_code=400, detail=f"Subcategoría '{sub_reference}' no pertenece a '{category_reference}'")
    return True, subcategoria.id


@router.get("/categorias-globales", response_model=schemas.CategoriaGlobalListResponse)
def listar_categorias_globales(
    q: Optional[str] = None,
    incluir_inactivas: bool = False,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_admin(current_user)
    query = db.query(models.CategoriaGlobal)
    if not incluir_inactivas:
        query = query.filter(models.CategoriaGlobal.esta_activa == True)
    if q and q.strip():
        query = query.filter(contains_all_terms_without_accents([
            models.CategoriaGlobal.nombre, models.CategoriaGlobal.codigo,
        ], q))
    total = query.with_entities(func.count(models.CategoriaGlobal.id)).scalar() or 0
    items = query.order_by(
        models.CategoriaGlobal.nivel.asc(), models.CategoriaGlobal.orden_visual.asc(), models.CategoriaGlobal.nombre.asc()
    ).offset(skip).limit(limit).all()
    return {"items": items, "total": total}


@router.post("/categorias-globales", response_model=schemas.CategoriaGlobalResponse, status_code=status.HTTP_201_CREATED)
def crear_categoria_global(
    data: schemas.CategoriaGlobalCreate,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_superadmin(current_user)
    nombre = data.nombre.strip()
    if not nombre:
        raise HTTPException(status_code=400, detail="Nombre requerido")
    codigo = (data.codigo or "").strip().upper() or _generar_codigo_categoria_global(db, nombre, data.padre_id)
    if db.query(models.CategoriaGlobal.id).filter(models.CategoriaGlobal.codigo == codigo).first():
        raise HTTPException(status_code=400, detail="El código global ya existe")
    nivel = _validar_categoria_global(db, data.padre_id, nombre=nombre)
    row = models.CategoriaGlobal(
        codigo=codigo,
        nombre=nombre,
        padre_id=data.padre_id,
        nivel=nivel,
        esta_activa=data.esta_activa,
        orden_visual=data.orden_visual,
        color_pastel=data.color_pastel,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@router.put("/categorias-globales/{categoria_id}", response_model=schemas.CategoriaGlobalResponse)
def actualizar_categoria_global(
    categoria_id: UUID,
    data: schemas.CategoriaGlobalUpdate,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_superadmin(current_user)
    row = db.query(models.CategoriaGlobal).filter(models.CategoriaGlobal.id == categoria_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Categoría global no encontrada")
    values = data.model_dump(exclude_unset=True)
    nombre = str(values.get("nombre", row.nombre)).strip()
    padre_id = values.get("padre_id", row.padre_id)
    nivel = _validar_categoria_global(db, padre_id, categoria_id=categoria_id, nombre=nombre)
    if "codigo" in values:
        codigo = str(values["codigo"]).strip().upper()
        duplicate = db.query(models.CategoriaGlobal.id).filter(
            models.CategoriaGlobal.codigo == codigo,
            models.CategoriaGlobal.id != categoria_id,
        ).first()
        if duplicate:
            raise HTTPException(status_code=400, detail="El código global ya existe")
        values["codigo"] = codigo
    values["nombre"] = nombre
    values["padre_id"] = padre_id
    values["nivel"] = nivel
    for key, value in values.items():
        setattr(row, key, value)
    db.commit()
    db.refresh(row)
    return row


@router.delete("/categorias-globales/{categoria_id}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_categoria_global(
    categoria_id: UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_superadmin(current_user)
    row = db.query(models.CategoriaGlobal).filter(models.CategoriaGlobal.id == categoria_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Categoría global no encontrada")
    if db.query(models.CategoriaGlobal.id).filter(models.CategoriaGlobal.padre_id == categoria_id).first():
        raise HTTPException(status_code=400, detail="No se puede eliminar una categoría global con subcategorías")
    if db.query(models.CatalogoProducto.id).filter(models.CatalogoProducto.categoria_global_id == categoria_id).first():
        raise HTTPException(status_code=400, detail="No se puede eliminar una categoría global con productos maestros asociados")
    db.delete(row)
    db.commit()
    return None


@router.get("/proveedores-globales", response_model=list[schemas.ProveedorGlobalResponse])
def listar_proveedores_globales(
    incluir_inactivos: bool = False,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_admin(current_user)
    query = db.query(models.ProveedorGlobal)
    if not incluir_inactivos:
        query = query.filter(models.ProveedorGlobal.esta_activo == True)
    return query.order_by(models.ProveedorGlobal.nombre.asc()).all()


@router.post("/proveedores-globales", response_model=schemas.ProveedorGlobalResponse, status_code=status.HTTP_201_CREATED)
def crear_proveedor_global(
    data: schemas.ProveedorGlobalCreate,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_superadmin(current_user)
    nombre = data.nombre.strip()
    if not nombre:
        raise HTTPException(status_code=400, detail="Nombre requerido")
    if _buscar_proveedor_global_por_nombre(db, nombre):
        raise HTTPException(status_code=400, detail="Ya existe un proveedor referencial con ese nombre")
    codigo = (data.codigo or "").strip().upper() or _generar_codigo_proveedor_global(db, nombre)
    if db.query(models.ProveedorGlobal.id).filter(models.ProveedorGlobal.codigo == codigo).first():
        raise HTTPException(status_code=400, detail="El código de proveedor referencial ya existe")
    row = models.ProveedorGlobal(codigo=codigo, nombre=nombre, esta_activo=data.esta_activo)
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@router.put("/proveedores-globales/{proveedor_id}", response_model=schemas.ProveedorGlobalResponse)
def actualizar_proveedor_global(
    proveedor_id: UUID,
    data: schemas.ProveedorGlobalUpdate,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_superadmin(current_user)
    row = db.query(models.ProveedorGlobal).filter(models.ProveedorGlobal.id == proveedor_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Proveedor referencial no encontrado")
    values = data.model_dump(exclude_unset=True)
    if "nombre" in values:
        nombre = str(values["nombre"]).strip()
        if not nombre:
            raise HTTPException(status_code=400, detail="Nombre requerido")
        duplicado = _buscar_proveedor_global_por_nombre(db, nombre)
        if duplicado and duplicado.id != row.id:
            raise HTTPException(status_code=400, detail="Ya existe un proveedor referencial con ese nombre")
        values["nombre"] = nombre
    if "codigo" in values:
        codigo = str(values["codigo"]).strip().upper()
        duplicado = db.query(models.ProveedorGlobal.id).filter(
            models.ProveedorGlobal.codigo == codigo,
            models.ProveedorGlobal.id != proveedor_id,
        ).first()
        if duplicado:
            raise HTTPException(status_code=400, detail="El código de proveedor referencial ya existe")
        values["codigo"] = codigo
    for key, value in values.items():
        setattr(row, key, value)
    db.commit()
    db.refresh(row)
    return row


@router.delete("/proveedores-globales/{proveedor_id}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_proveedor_global(
    proveedor_id: UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_superadmin(current_user)
    row = db.query(models.ProveedorGlobal).filter(models.ProveedorGlobal.id == proveedor_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Proveedor referencial no encontrado")
    if db.query(models.CatalogoProducto.id).filter(models.CatalogoProducto.proveedor_global_id == proveedor_id).first():
        raise HTTPException(status_code=400, detail="No se puede eliminar un proveedor referencial con productos maestros asociados")
    db.delete(row)
    db.commit()
    return None


def _crear_plantilla_proveedores_globales() -> Workbook:
    wb = Workbook()
    ws = wb.active
    ws.title = "ProveedoresGlobales"
    header_font = Font(bold=True, color="FFFFFF")
    for index, meta in enumerate(PROVEEDOR_GLOBAL_IMPORT_COLUMNS, 1):
        cell = ws.cell(row=1, column=index, value=meta["key"])
        cell.font = header_font
        cell.fill = PatternFill(start_color="2563EB", end_color="2563EB", fill_type="solid")
        cell.comment = Comment(meta["desc"], "Ferretería Unión")
        ws.column_dimensions[get_column_letter(index)].width = meta["ancho"]
    ws.freeze_panes = "A2"
    code_column = next(
        index for index, meta in enumerate(PROVEEDOR_GLOBAL_IMPORT_COLUMNS, 1) if meta["key"] == "codigo"
    )
    ws.column_dimensions[get_column_letter(code_column)].hidden = True
    instructions = wb.create_sheet("Instrucciones")
    instructions.append(["Complete nombre. Es el proveedor referencial que luego elegirá al cargar la plantilla de productos."])
    instructions.append(["No necesita inventar códigos: el sistema genera codigo automáticamente y mantiene esa columna oculta."])
    instructions.append(["Al exportar y volver a importar, no elimine el codigo interno; permite reconocer cambios de nombre sin duplicar proveedores."])
    instructions.append(["Cargue esta plantilla antes que la de productos para poder referenciar el proveedor por nombre."])
    return wb


@router.get("/proveedores-globales/plantilla")
def descargar_plantilla_proveedores_globales(current_user: Usuario = Depends(get_current_user)):
    assert_superadmin(current_user)
    wb = _crear_plantilla_proveedores_globales()
    buffer = io.BytesIO(); wb.save(buffer); buffer.seek(0)
    return StreamingResponse(
        buffer,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=plantilla_proveedores_globales.xlsx"},
    )


@router.get("/proveedores-globales/exportar")
def exportar_proveedores_globales(
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_superadmin(current_user)
    wb = Workbook()
    ws = wb.active; ws.title = "ProveedoresGlobales"
    headers = [meta["key"] for meta in PROVEEDOR_GLOBAL_IMPORT_COLUMNS]
    ws.append(headers)
    for proveedor in db.query(models.ProveedorGlobal).order_by(models.ProveedorGlobal.nombre.asc()).all():
        values = {"nombre": proveedor.nombre, "esta_activo": bool(proveedor.esta_activo), "codigo": proveedor.codigo}
        ws.append([values[header] for header in headers])
    code_column = headers.index("codigo") + 1
    ws.column_dimensions[get_column_letter(code_column)].hidden = True
    buffer = io.BytesIO(); wb.save(buffer); buffer.seek(0)
    return StreamingResponse(
        buffer,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=proveedores_globales.xlsx"},
    )


@router.post("/proveedores-globales/importar")
def importar_proveedores_globales(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_superadmin(current_user)
    if not (file.filename or "").lower().endswith(".xlsx"):
        raise HTTPException(status_code=400, detail="El archivo debe ser .xlsx")
    contents = file.file.read(EXCEL_MAX_BYTES + 1)
    if len(contents) > EXCEL_MAX_BYTES:
        raise HTTPException(status_code=413, detail="El Excel es demasiado grande (máx. 10 MB)")
    try:
        workbook = load_workbook(io.BytesIO(contents), data_only=True)
        sheet = workbook["ProveedoresGlobales"] if "ProveedoresGlobales" in workbook.sheetnames else workbook.active
        headers = [str(cell.value or "").strip().lower() for cell in sheet[1]]
    except Exception as exc:
        raise HTTPException(status_code=400, detail="No se pudo leer el Excel de proveedores globales") from exc
    required = {"nombre"}
    if not required.issubset(set(headers)):
        raise HTTPException(status_code=400, detail="Falta nombre en la plantilla")
    created = updated = 0
    errors = []
    for number, values in enumerate(sheet.iter_rows(min_row=2, values_only=True), 2):
        row = dict(zip(headers, values))
        if not any(v not in (None, "") for v in values):
            continue
        try:
            codigo = str(row.get("codigo") or "").strip().upper()
            nombre = str(row.get("nombre") or "").strip()
            if not nombre:
                raise HTTPException(status_code=400, detail="nombre es obligatorio")
            actual = (
                db.query(models.ProveedorGlobal).filter(models.ProveedorGlobal.codigo == codigo).first()
                if codigo else _buscar_proveedor_global_por_nombre(db, nombre)
            )
            duplicado = _buscar_proveedor_global_por_nombre(db, nombre)
            if duplicado and (not actual or duplicado.id != actual.id):
                raise HTTPException(status_code=400, detail=f"Ya existe otro proveedor referencial con el nombre '{nombre}'")
            activo = str(row.get("esta_activo") or "true").strip().lower() not in {"false", "0", "no"}
            if actual:
                actual.nombre = nombre; actual.esta_activo = activo
                updated += 1
            else:
                generated_code = codigo or _generar_codigo_proveedor_global(db, nombre)
                db.add(models.ProveedorGlobal(codigo=generated_code, nombre=nombre, esta_activo=activo))
                created += 1
            db.flush()
        except HTTPException as exc:
            errors.append(f"Fila {number}: {exc.detail}")
    db.commit()
    return {"success": True, "creados": created, "actualizados": updated, "total_errores": len(errors), "errores": errors[:50]}


def _validate_verified_barcode(db: Session, catalogo_id: UUID | None, barcode: str | None, estado: str) -> None:
    if estado != "verificado" or not barcode:
        return
    query = db.query(models.CatalogoProducto.id).filter(
        func.lower(func.trim(models.CatalogoProducto.codigo_barras_global)) == barcode.lower(),
        models.CatalogoProducto.estado == "verificado",
        models.CatalogoProducto.esta_activo == True,
    )
    if catalogo_id:
        query = query.filter(models.CatalogoProducto.id != catalogo_id)
    if query.first():
        raise HTTPException(status_code=409, detail="Ya existe un producto verificado con ese código de barras global")


def _sync_legacy_fields(db: Session, catalogo: models.CatalogoProducto) -> None:
    productos = db.query(Producto).filter(Producto.catalogo_producto_id == catalogo.id).all()
    for producto in productos:
        producto.nombre = catalogo.nombre
        producto.marca = catalogo.marca
        producto.imagen_url = catalogo.imagen_url


def _crear_plantilla_catalogo() -> Workbook:
    """Crea una plantilla guiada sin alterar los encabezados del importador."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Catalogo"

    header_font = Font(bold=True, color="FFFFFF")
    required_fill = PatternFill(start_color="DC2626", end_color="DC2626", fill_type="solid")
    optional_fill = PatternFill(start_color="2563EB", end_color="2563EB", fill_type="solid")
    example_fill = PatternFill(start_color="F3F4F6", end_color="F3F4F6", fill_type="solid")

    for column, meta in enumerate(CATALOG_IMPORT_COLUMNS, 1):
        header = ws.cell(row=1, column=column, value=meta["key"])
        header.font = header_font
        header.fill = required_fill if meta["obligatoria"] else optional_fill
        header.alignment = Alignment(horizontal="center", vertical="center")
        label = "OBLIGATORIO" if meta["obligatoria"] else "OPCIONAL"
        header.comment = Comment(
            f"[{label}] {meta['tipo']}. {meta['desc']}",
            "Ferretería Unión",
        )
        ws.column_dimensions[get_column_letter(column)].width = meta["ancho"]

        example = ws.cell(row=2, column=column, value=meta["ejemplo"])
        example.fill = example_fill
        example.font = Font(italic=True, color="6B7280")

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(CATALOG_IMPORT_COLUMNS))}1"
    ws.row_dimensions[1].height = 30
    ws.sheet_properties.tabColor = "2563EB"

    state_column = next(
        index for index, meta in enumerate(CATALOG_IMPORT_COLUMNS, 1) if meta["key"] == "estado"
    )
    state_letter = get_column_letter(state_column)
    state_validation = DataValidation(
        type="list",
        formula1='"pendiente,verificado,inactivo"',
        allow_blank=True,
    )
    state_validation.error = "Use pendiente, verificado o inactivo"
    state_validation.errorTitle = "Estado inválido"
    state_validation.showErrorMessage = True
    state_validation.prompt = "Seleccione un estado; vacío equivale a pendiente"
    state_validation.promptTitle = "Estado del producto"
    state_validation.showInputMessage = True
    ws.add_data_validation(state_validation)
    state_validation.add(f"{state_letter}2:{state_letter}10001")

    instrucciones = wb.create_sheet("Instrucciones")
    instrucciones.sheet_properties.tabColor = "16A34A"
    instrucciones.column_dimensions["A"].width = 27
    instrucciones.column_dimensions["B"].width = 16
    instrucciones.column_dimensions["C"].width = 22
    instrucciones.column_dimensions["D"].width = 95
    titulo = instrucciones.cell(row=1, column=1, value="Cómo llenar la plantilla del catálogo común")
    titulo.font = Font(bold=True, size=14)

    reglas = (
        "ROJO = obligatorio. AZUL = opcional.",
        "Antes de cargar esta plantilla, cargue primero la de clasificación (categorías/subcategorías) y la de proveedores referenciales; los productos los referencian por nombre.",
        "Llene únicamente la hoja 'Catalogo' y no cambie los nombres de sus columnas.",
        "La fila 2 es solo un ejemplo y el sistema la ignora; escriba sus productos desde la fila 3.",
        "Complete siempre codigo y nombre; el UUID interno se genera automáticamente y no se incluye aquí.",
        "Si codigo ya existe, se actualiza ese producto; si no existe, se crea uno nuevo.",
        "Si estado queda vacío, se registra como pendiente.",
        "Clasifique con los nombres de categoria y subcategoria; no necesita conocer códigos internos.",
        "Escriba en proveedor el nombre exacto de un proveedor referencial ya existente en su propio maestro.",
        "Al actualizar, una categoría o un proveedor vacíos conservan el valor actual; escriba BORRAR para quitarlos.",
        "Las filas con error se informan sin impedir que se guarden las demás filas válidas.",
        "Máximo 10 MB por archivo .xlsx.",
    )
    for row, rule in enumerate(reglas, 3):
        cell = instrucciones.cell(row=row, column=1, value=f"• {rule}")
        if row == 3:
            cell.font = Font(bold=True)

    table_row = len(reglas) + 5
    for column, text in enumerate(("Columna", "¿Obligatoria?", "Tipo de dato", "Qué debe ingresar"), 1):
        cell = instrucciones.cell(row=table_row, column=column, value=text)
        cell.font = header_font
        cell.fill = PatternFill(start_color="111827", end_color="111827", fill_type="solid")
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for row, meta in enumerate(CATALOG_IMPORT_COLUMNS, table_row + 1):
        instrucciones.cell(row=row, column=1, value=meta["key"])
        required = instrucciones.cell(
            row=row,
            column=2,
            value="Sí" if meta["obligatoria"] else "No",
        )
        required.fill = required_fill if meta["obligatoria"] else optional_fill
        required.font = Font(bold=True, color="FFFFFF")
        required.alignment = Alignment(horizontal="center")
        instrucciones.cell(row=row, column=3, value=meta["tipo"])
        instrucciones.cell(row=row, column=4, value=meta["desc"])

    instrucciones.freeze_panes = f"A{table_row + 1}"
    return wb


def _filtrar_catalogo_productos(
    query,
    *,
    incluir_inactivos: bool,
    estado: Optional[str],
    q: Optional[str],
    proveedor_global_id: Optional[UUID],
    categoria_global_id: Optional[UUID],
):
    if not incluir_inactivos:
        query = query.filter(models.CatalogoProducto.esta_activo == True, models.CatalogoProducto.estado != "inactivo")
    if estado:
        query = query.filter(models.CatalogoProducto.estado == estado)
    if proveedor_global_id:
        query = query.filter(models.CatalogoProducto.proveedor_global_id == proveedor_global_id)
    if categoria_global_id:
        query = query.filter(models.CatalogoProducto.categoria_global_id == categoria_global_id)
    if q and q.strip():
        query = query.filter(contains_all_terms_without_accents([
            models.CatalogoProducto.codigo,
            models.CatalogoProducto.nombre,
            models.CatalogoProducto.marca,
            models.ProveedorGlobal.nombre,
            models.CatalogoProducto.codigo_barras_global,
        ], q))
    return query


def _catalogo_relevancia(q: Optional[str]):
    terms = search_terms(q)
    if not terms:
        return None
    phrase = " ".join(terms)
    codigo = func.unaccent(func.lower(models.CatalogoProducto.codigo))
    nombre = func.unaccent(func.lower(models.CatalogoProducto.nombre))
    consulta = func.unaccent(func.lower(phrase))
    prefijo = func.unaccent(func.lower(f"{phrase}%"))
    return case(
        (codigo == consulta, 0),
        (codigo.like(prefijo), 1),
        (nombre.like(prefijo), 2),
        else_=3,
    )


@router.get("/productos", response_model=schemas.CatalogoProductoListResponse)
def listar_catalogo_productos(
    q: Optional[str] = None,
    estado: Optional[schemas.CatalogoEstado] = None,
    proveedor_global_id: Optional[UUID] = None,
    categoria_global_id: Optional[UUID] = None,
    incluir_inactivos: bool = False,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_admin(current_user)
    filtro_kwargs = dict(
        incluir_inactivos=incluir_inactivos,
        estado=estado,
        q=q,
        proveedor_global_id=proveedor_global_id,
        categoria_global_id=categoria_global_id,
    )

    count_query = db.query(func.count(models.CatalogoProducto.id.distinct())).outerjoin(
        models.ProveedorGlobal, models.ProveedorGlobal.id == models.CatalogoProducto.proveedor_global_id
    )
    total = _filtrar_catalogo_productos(count_query, **filtro_kwargs).scalar() or 0

    rows_query = db.query(models.CatalogoProducto, func.count(Producto.id)).outerjoin(
        Producto, Producto.catalogo_producto_id == models.CatalogoProducto.id
    ).outerjoin(
        models.ProveedorGlobal, models.ProveedorGlobal.id == models.CatalogoProducto.proveedor_global_id
    ).group_by(models.CatalogoProducto.id)
    rows_query = _filtrar_catalogo_productos(rows_query, **filtro_kwargs)
    relevancia = _catalogo_relevancia(q)
    ordenamiento = [relevancia, models.CatalogoProducto.nombre.asc()] if relevancia is not None else [models.CatalogoProducto.nombre.asc()]
    rows = rows_query.order_by(*ordenamiento).offset(skip).limit(limit).all()
    return {"items": [_serialize(row, count) for row, count in rows], "total": total}


@router.get("/imagenes", response_model=schemas.BibliotecaImagenResponse)
def listar_biblioteca_imagenes(
    q: Optional[str] = None,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=80, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    """Biblioteca reutilizable sin exponer productos privados de otras cuentas."""
    assert_admin(current_user)
    term = (q or "").strip()
    catalog_query = db.query(models.CatalogoProducto).filter(
        models.CatalogoProducto.imagen_url.isnot(None),
        models.CatalogoProducto.imagen_url != "",
        models.CatalogoProducto.esta_activo == True,
        models.CatalogoProducto.estado != "inactivo",
    )
    if term:
        catalog_query = catalog_query.filter(contains_all_terms_without_accents([
            models.CatalogoProducto.codigo, models.CatalogoProducto.nombre, models.CatalogoProducto.marca,
        ], term))

    items_by_url: dict[str, dict] = {}
    for catalogo in catalog_query.order_by(models.CatalogoProducto.nombre.asc()).all():
        image_url = (catalogo.imagen_url or "").strip()
        if not image_url or not is_reusable_product_image_url(image_url):
            continue
        current = items_by_url.get(image_url)
        if current:
            continue
        items_by_url[image_url] = {
            "imagen_url": image_url,
            "nombre": catalogo.nombre,
            "marca": catalogo.marca,
            "usos": 0,
            "origen": "catalogo",
        }

    # Los productos sin vínculo maestro pueden existir en bases antiguas. Se
    # muestran sólo al dueño de la cuenta (o al superadmin), nunca entre tenants.
    product_query = db.query(Producto).filter(
        Producto.imagen_url.isnot(None),
        Producto.imagen_url != "",
    )
    if not is_superadmin(current_user):
        product_query = product_query.filter(
            Producto.cuenta_admin_id == require_user_cuenta_admin(current_user)
        )
    if term:
        product_query = product_query.filter(contains_all_terms_without_accents([
            Producto.codigo, Producto.nombre, Producto.marca,
        ], term))
    for producto in product_query.order_by(Producto.nombre.asc()).all():
        image_url = (producto.imagen_url or "").strip()
        if not image_url or not is_reusable_product_image_url(image_url):
            continue
        current = items_by_url.get(image_url)
        if current:
            current["usos"] += 1
            continue
        # Un producto vinculado cuyo catálogo no coincide con la búsqueda no
        # debe aparecer como un resultado lateral inesperado.
        if producto.catalogo_producto_id is not None:
            continue
        items_by_url[image_url] = {
            "imagen_url": image_url,
            "nombre": producto.nombre,
            "marca": producto.marca,
            "usos": 1,
            "origen": "mi_cuenta",
        }

    items = sorted(items_by_url.values(), key=lambda item: (item["nombre"].lower(), item["imagen_url"]))
    return {"items": items[skip:skip + limit], "total": len(items)}


@router.get("/mi-cuenta/exportar-configuracion")
def exportar_configuracion_cuenta(db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    """Exporta identidad común como referencia y configuración privada editable."""
    assert_admin(current_user); cuenta_id = require_user_cuenta_admin(current_user)
    rows = db.query(Producto, models.CatalogoProducto).join(models.CatalogoProducto, Producto.catalogo_producto_id == models.CatalogoProducto.id).filter(Producto.cuenta_admin_id == cuenta_id).order_by(Producto.nombre.asc()).all()
    wb = Workbook(); ws = wb.active; ws.title = "Productos"
    ws.append(["producto_id", "catalogo_producto_id", "nombre_comun_SOLO_LECTURA", "marca_SOLO_LECTURA", "codigo_barras_comun_SOLO_LECTURA", "codigo_interno", "categoria_id", "proveedor_id", "precio_compra", "precio_venta_SOLO_LECTURA", "precio_venta_minimo_SOLO_LECTURA", "margen_minimo_porcentaje", "unidad", "stock_minimo", "controlar_stock", "esta_activo"])
    for p, c in rows:
        ws.append([str(p.id), str(c.id), c.nombre, c.marca or "", c.codigo_barras_global or "", p.codigo, str(p.categoria_id) if p.categoria_id else "", str(p.proveedor_id) if p.proveedor_id else "", float(p.precio_compra or 0), float(p.precio_venta or 0), float(p.precio_venta_minimo) if p.precio_venta_minimo is not None else "", float(p.margen_minimo_porcentaje or 0), p.unidad or "unidad", float(p.stock_minimo or 0), bool(p.controlar_stock), bool(p.esta_activo)])
    note = wb.create_sheet("Instrucciones"); note.append(["Importación", "Solo se actualizan columnas privadas; las columnas comunes son referencia."]); note.append(["Identificación", "Use producto_id; no cambie IDs."]); note.append(["Presentaciones", "Se administran en una plantilla separada desde el producto."])
    buffer = io.BytesIO(); wb.save(buffer); buffer.seek(0)
    return StreamingResponse(buffer, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": "attachment; filename=configuracion_productos_mi_cuenta.xlsx"})


@router.post("/mi-cuenta/importar-configuracion")
def importar_configuracion_cuenta(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_admin(current_user); cuenta_id = require_user_cuenta_admin(current_user)
    contents = file.file.read(EXCEL_MAX_BYTES + 1)
    if len(contents) > EXCEL_MAX_BYTES: raise HTTPException(status_code=413, detail="El Excel es demasiado grande (máx. 10 MB)")
    try: sheet = load_workbook(io.BytesIO(contents), data_only=True).active; headers = [str(c.value or '').strip().lower() for c in sheet[1]]
    except Exception as exc: raise HTTPException(status_code=400, detail="No se pudo leer el Excel .xlsx") from exc
    if 'producto_id' not in headers: raise HTTPException(status_code=400, detail="Falta la columna producto_id")
    editable = {'codigo_interno': 'codigo', 'categoria_id': 'categoria_id', 'proveedor_id': 'proveedor_id', 'precio_compra': 'precio_compra', 'margen_minimo_porcentaje': 'margen_minimo_porcentaje', 'unidad': 'unidad', 'stock_minimo': 'stock_minimo', 'controlar_stock': 'controlar_stock', 'esta_activo': 'esta_activo'}
    updated = 0; errors = []; productos_estado_cambiado = []
    for number, values in enumerate(sheet.iter_rows(min_row=2, values_only=True), 2):
        row = dict(zip(headers, values)); raw_id = row.get('producto_id')
        if not raw_id: continue
        try: pid = UUID(str(raw_id)); product = db.query(Producto).filter(Producto.id == pid, Producto.cuenta_admin_id == cuenta_id).first()
        except ValueError: product = None
        if not product: errors.append(f"Fila {number}: producto_id no pertenece a esta cuenta"); continue
        changes = {}
        row_errors = []
        for col, attr in editable.items():
            if col not in row or row[col] in (None, ''):
                continue
            raw = row[col]
            if attr == 'codigo':
                value = str(raw).strip()
                if not value or len(value) > 50:
                    row_errors.append("codigo_interno debe tener entre 1 y 50 caracteres")
                    continue
                duplicate = db.query(Producto.id).filter(
                    Producto.cuenta_admin_id == cuenta_id,
                    Producto.codigo == value,
                    Producto.id != pid,
                ).first()
                if duplicate:
                    row_errors.append("codigo_interno duplicado")
                else:
                    changes[attr] = value
            elif attr in {'precio_compra', 'margen_minimo_porcentaje', 'stock_minimo'}:
                try:
                    value = Decimal(str(raw))
                    if not value.is_finite() or value < 0:
                        raise InvalidOperation
                    changes[attr] = value
                except (InvalidOperation, ValueError):
                    row_errors.append(f"{col} debe ser un número mayor o igual a cero")
            elif attr in {'esta_activo', 'controlar_stock'}:
                normalized = str(raw).strip().lower()
                if normalized not in {'true', 'false', '1', '0', 'si', 'sí', 'no'}:
                    row_errors.append(f"{col} debe ser true o false")
                else:
                    changes[attr] = normalized in {'true', '1', 'si', 'sí'}
            elif attr in {'categoria_id', 'proveedor_id'}:
                try:
                    relation_id = UUID(str(raw))
                except ValueError:
                    row_errors.append(f"{col} inválido")
                    continue
                model = Categoria if attr == 'categoria_id' else Proveedor
                relation = db.query(model).filter(
                    model.id == relation_id,
                    model.cuenta_admin_id == cuenta_id,
                ).first()
                if not relation:
                    row_errors.append(f"{col} no pertenece a esta cuenta")
                else:
                    changes[attr] = relation_id
            else:
                changes[attr] = str(raw).strip()

        final_category_id = changes.get('categoria_id', product.categoria_id)
        if changes.get('controlar_stock') is False and final_category_id:
            final_category = db.query(Categoria).filter(
                Categoria.id == final_category_id,
                Categoria.cuenta_admin_id == cuenta_id,
            ).first()
            if final_category and final_category.tipo_uso == 'catalizador':
                row_errors.append("los catalizadores siempre deben controlar stock")

        if row_errors:
            errors.extend(f"Fila {number}: {message}" for message in row_errors)
            continue

        estado_solicitado = changes.pop('esta_activo', None)
        for attr, value in changes.items():
            setattr(product, attr, value)
        if estado_solicitado is not None and set_producto_activo(product, estado_solicitado):
            productos_estado_cambiado.append(product)
        updated += 1
    db.commit()
    for target in (False, True):
        cambiados = [p for p in productos_estado_cambiado if bool(p.esta_activo) is target]
        if cambiados:
            programar_eventos_estado_producto(background_tasks, cambiados, target, current_user.id)
    return {'success': True, 'actualizados': updated, 'total_errores': len(errors), 'errores': errors[:50]}


def _crear_plantilla_categorias_globales() -> Workbook:
    wb = Workbook()
    ws = wb.active
    ws.title = "CategoriasGlobales"
    header_font = Font(bold=True, color="FFFFFF")
    for index, meta in enumerate(GLOBAL_CATEGORY_IMPORT_COLUMNS, 1):
        cell = ws.cell(row=1, column=index, value=meta["key"])
        cell.font = header_font
        cell.fill = PatternFill(start_color="2563EB", end_color="2563EB", fill_type="solid")
        cell.comment = Comment(meta["desc"], "Ferretería Unión")
        ws.column_dimensions[get_column_letter(index)].width = meta["ancho"]
    ws.freeze_panes = "A2"
    code_column = next(
        index for index, meta in enumerate(GLOBAL_CATEGORY_IMPORT_COLUMNS, 1) if meta["key"] == "codigo"
    )
    ws.column_dimensions[get_column_letter(code_column)].hidden = True
    instructions = wb.create_sheet("Instrucciones")
    instructions.append(["Complete nombre. Para una subcategoría, escriba el nombre de su categoría principal en categoria_padre."])
    instructions.append(["No necesita inventar códigos: el sistema genera codigo automáticamente y mantiene esa columna oculta."])
    instructions.append(["Al exportar y volver a importar, no elimine el codigo interno; permite reconocer cambios de nombre sin duplicar categorías."])
    instructions.append(["Ejemplo categoría principal: nombre = Herramientas; categoria_padre vacío."])
    instructions.append(["Ejemplo subcategoría: nombre = Herramientas manuales; categoria_padre = Herramientas."])
    return wb


@router.get("/categorias-globales/plantilla")
def descargar_plantilla_categorias_globales(current_user: Usuario = Depends(get_current_user)):
    assert_superadmin(current_user)
    wb = _crear_plantilla_categorias_globales()
    buffer = io.BytesIO(); wb.save(buffer); buffer.seek(0)
    return StreamingResponse(
        buffer,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=plantilla_categorias_globales.xlsx"},
    )


@router.get("/categorias-globales/exportar")
def exportar_categorias_globales(
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_superadmin(current_user)
    wb = Workbook()
    ws = wb.active; ws.title = "CategoriasGlobales"
    headers = [meta["key"] for meta in GLOBAL_CATEGORY_IMPORT_COLUMNS]
    ws.append(headers)
    for category in db.query(models.CategoriaGlobal).order_by(models.CategoriaGlobal.nivel.asc(), models.CategoriaGlobal.orden_visual.asc(), models.CategoriaGlobal.nombre.asc()).all():
        values = {
            "nombre": category.nombre,
            "categoria_padre": category.padre.nombre if category.padre else "",
            "esta_activa": bool(category.esta_activa),
            "orden_visual": category.orden_visual,
            "color_pastel": category.color_pastel or "",
            "codigo": category.codigo,
        }
        ws.append([values[header] for header in headers])
    code_column = headers.index("codigo") + 1
    ws.column_dimensions[get_column_letter(code_column)].hidden = True
    buffer = io.BytesIO(); wb.save(buffer); buffer.seek(0)
    return StreamingResponse(
        buffer,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=categorias_globales.xlsx"},
    )


@router.post("/categorias-globales/importar")
def importar_categorias_globales(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_superadmin(current_user)
    if not (file.filename or "").lower().endswith(".xlsx"):
        raise HTTPException(status_code=400, detail="El archivo debe ser .xlsx")
    contents = file.file.read(EXCEL_MAX_BYTES + 1)
    if len(contents) > EXCEL_MAX_BYTES:
        raise HTTPException(status_code=413, detail="El Excel es demasiado grande (máx. 10 MB)")
    try:
        workbook = load_workbook(io.BytesIO(contents), data_only=True)
        sheet = workbook["CategoriasGlobales"] if "CategoriasGlobales" in workbook.sheetnames else workbook.active
        headers = [str(cell.value or "").strip().lower() for cell in sheet[1]]
    except Exception as exc:
        raise HTTPException(status_code=400, detail="No se pudo leer el Excel de categorías globales") from exc
    required = {"nombre"}
    if not required.issubset(set(headers)):
        raise HTTPException(status_code=400, detail="Falta nombre en la plantilla")
    rows = [dict(zip(headers, values)) for values in sheet.iter_rows(min_row=2, values_only=True) if any(v not in (None, "") for v in values)]
    created = updated = 0
    errors = []
    pending = list(enumerate(rows, 2))
    for _ in range(len(pending) + 1):
        if not pending:
            break
        next_pending = []
        progress = False
        for number, row in pending:
            try:
                codigo = str(row.get("codigo") or "").strip().upper()
                nombre = str(row.get("nombre") or "").strip()
                if not nombre:
                    raise HTTPException(status_code=400, detail="nombre es obligatorio")
                padre_nombre = _clean_optional(str(row.get("categoria_padre") or ""))
                padre_codigo = _clean_optional(str(row.get("padre_codigo") or ""))  # Compatibilidad con plantillas antiguas.
                padre = None
                if padre_nombre:
                    padre = _buscar_categoria_global_por_nombre(db, padre_nombre, None)
                    if not padre:
                        next_pending.append((number, row)); continue
                elif padre_codigo:
                    padre = db.query(models.CategoriaGlobal).filter(models.CategoriaGlobal.codigo == padre_codigo.upper()).first()
                    if not padre:
                        next_pending.append((number, row)); continue
                actual = (
                    db.query(models.CategoriaGlobal).filter(models.CategoriaGlobal.codigo == codigo).first()
                    if codigo else _buscar_categoria_global_por_nombre(db, nombre, padre.id if padre else None)
                )
                nivel = _validar_categoria_global(db, padre.id if padre else None, categoria_id=actual.id if actual else None, nombre=nombre)
                activa = str(row.get("esta_activa") or "true").strip().lower() not in {"false", "0", "no"}
                try:
                    orden = int(row.get("orden_visual") or 0)
                except (TypeError, ValueError):
                    raise HTTPException(status_code=400, detail="orden_visual inválido")
                color = _clean_optional(str(row.get("color_pastel") or ""))
                if actual:
                    actual.nombre = nombre; actual.padre_id = padre.id if padre else None; actual.nivel = nivel; actual.esta_activa = activa; actual.orden_visual = orden; actual.color_pastel = color
                    updated += 1
                else:
                    generated_code = codigo or _generar_codigo_categoria_global(db, nombre, padre.id if padre else None)
                    db.add(models.CategoriaGlobal(codigo=generated_code, nombre=nombre, padre_id=padre.id if padre else None, nivel=nivel, esta_activa=activa, orden_visual=orden, color_pastel=color))
                    created += 1
                db.flush(); progress = True
            except HTTPException as exc:
                errors.append(f"Fila {number}: {exc.detail}")
        if not progress and next_pending:
            errors.extend(f"Fila {number}: la categoría padre no existe en el catálogo global" for number, _ in next_pending)
            break
        pending = next_pending
    db.commit()
    return {"success": True, "creadas": created, "actualizadas": updated, "total_errores": len(errors), "errores": errors[:50]}


@router.get("/productos/plantilla")
def descargar_plantilla_catalogo(current_user: Usuario = Depends(get_current_user)):
    assert_superadmin(current_user)
    wb = _crear_plantilla_catalogo()
    buffer = io.BytesIO(); wb.save(buffer); buffer.seek(0)
    return StreamingResponse(buffer, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": "attachment; filename=plantilla_catalogo_comun.xlsx"})


@router.get("/productos/exportar")
def exportar_catalogo_productos(
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_superadmin(current_user)
    wb = Workbook(); ws = wb.active; ws.title = "Catalogo"
    ws.append([meta["key"] for meta in CATALOG_IMPORT_COLUMNS])
    rows = db.query(models.CatalogoProducto).order_by(models.CatalogoProducto.nombre.asc()).all()
    for row in rows:
        category = row.categoria_global
        root = category.padre if category and category.padre else category
        ws.append([
            row.codigo or "",
            row.nombre,
            row.marca or "",
            row.proveedor_global_nombre or "",
            row.descripcion or "",
            row.codigo_barras_global or "",
            row.imagen_url or "",
            row.estado,
            root.nombre if root else "",
            category.nombre if category and category.padre else "",
        ])
    buffer = io.BytesIO(); wb.save(buffer); buffer.seek(0)
    return StreamingResponse(
        buffer,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=catalogo_productos.xlsx"},
    )


@router.post("/productos/importar")
def importar_catalogo_excel(file: UploadFile = File(...), db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user)):
    assert_superadmin(current_user)
    if not (file.filename or "").lower().endswith(".xlsx"):
        raise HTTPException(status_code=400, detail="El archivo debe ser .xlsx")
    contents = file.file.read(EXCEL_MAX_BYTES + 1)
    if len(contents) > EXCEL_MAX_BYTES:
        raise HTTPException(status_code=413, detail="El Excel es demasiado grande (máx. 10 MB)")
    try:
        sheet = load_workbook(io.BytesIO(contents), data_only=True).active
        headers = [str(cell.value or "").strip().lower() for cell in sheet[1]]
    except Exception as exc:
        raise HTTPException(status_code=400, detail="No se pudo leer el Excel .xlsx") from exc
    required = {"codigo", "nombre", "marca", "descripcion", "codigo_barras_global", "imagen_url", "estado"}
    if not required.issubset(set(headers)):
        raise HTTPException(status_code=400, detail="La plantilla no tiene las columnas del catálogo común")
    created = updated = 0; errors = []
    for number, values in enumerate(sheet.iter_rows(min_row=2, values_only=True), 2):
        row = dict(zip(headers, values)); name = str(row.get("nombre") or "").strip()
        if not name or name.lower().startswith("ejemplo "):
            if not any(v not in (None, "") for v in values): continue
            errors.append(f"Fila {number}: nombre requerido"); continue
        try:
            code = _normalize_catalog_code(row.get("codigo"))
        except HTTPException as exc:
            errors.append(f"Fila {number}: {exc.detail}"); continue
        state = str(row.get("estado") or "pendiente").strip().lower()
        if state not in {"pendiente", "verificado", "inactivo"}:
            errors.append(f"Fila {number}: estado inválido"); continue
        catalog = db.query(models.CatalogoProducto).filter(models.CatalogoProducto.codigo == code).first()
        barcode = _clean_optional(str(row.get("codigo_barras_global") or ""))
        try:
            category_headers_present = any(header in headers for header in (
                "categoria",
                "subcategoria",
                "categoria_global_codigo",
                "subcategoria_global_codigo",
            ))
            category_supplied, resolved_category_id = _resolver_categoria_global_para_catalogo(
                db,
                categoria_nombre=row.get("categoria"),
                subcategoria_nombre=row.get("subcategoria"),
                categoria_codigo=row.get("categoria_global_codigo"),
                subcategoria_codigo=row.get("subcategoria_global_codigo"),
            ) if category_headers_present else (False, None)
            categoria_global_id = (
                resolved_category_id
                if category_supplied else (catalog.categoria_global_id if catalog else None)
            )
            proveedor_supplied, resolved_proveedor_id = (
                _resolver_proveedor_global_para_catalogo(db, row.get("proveedor"))
                if "proveedor" in headers else (False, None)
            )
            proveedor_global_id = (
                resolved_proveedor_id
                if proveedor_supplied else (catalog.proveedor_global_id if catalog else None)
            )
            _validate_verified_barcode(db, catalog.id if catalog else None, barcode, state)
            if catalog:
                catalog.nombre = name
                catalog.marca = _clean_optional(str(row.get("marca") or ""))
                catalog.proveedor_global_id = proveedor_global_id
                catalog.descripcion = _clean_optional(str(row.get("descripcion") or ""))
                catalog.codigo_barras_global = barcode
                catalog.imagen_url = _clean_optional(str(row.get("imagen_url") or ""))
                catalog.estado = state
                catalog.esta_activo = state != "inactivo"
                catalog.categoria_global_id = categoria_global_id
                _sync_legacy_fields(db, catalog)
                updated += 1
            else:
                db.add(models.CatalogoProducto(
                    codigo=code,
                    nombre=name,
                    marca=_clean_optional(str(row.get("marca") or "")),
                    proveedor_global_id=proveedor_global_id,
                    descripcion=_clean_optional(str(row.get("descripcion") or "")),
                    codigo_barras_global=barcode,
                    imagen_url=_clean_optional(str(row.get("imagen_url") or "")),
                    estado=state,
                    esta_activo=state != "inactivo",
                    categoria_global_id=categoria_global_id,
                    creado_por_usuario_id=current_user.id,
                ))
                created += 1
            db.flush()
        except HTTPException as exc: errors.append(f"Fila {number}: {exc.detail}")
    db.commit()
    return {"success": True, "creados": created, "actualizados": updated, "errores": errors[:50], "total_errores": len(errors)}


def _generar_codigo_producto_local(db: Session, cuenta_admin_id: UUID, catalogo: models.CatalogoProducto) -> str:
    base = (catalogo.codigo or catalogo.nombre or "PROD").strip().upper()
    base = re.sub(r"[^A-Za-z0-9]+", "-", base).strip("-")[:45] or "PROD"
    candidate = base
    suffix = 2
    while db.query(Producto.id).filter(Producto.cuenta_admin_id == cuenta_admin_id, Producto.codigo == candidate).first():
        candidate = f"{base[:42]}-{suffix}"
        suffix += 1
    return candidate


@router.get("/productos/disponibles", response_model=schemas.CatalogoProductoListResponse)
def listar_catalogo_disponibles_para_traer(
    q: Optional[str] = None,
    proveedor_global_id: Optional[UUID] = None,
    categoria_global_id: Optional[UUID] = None,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    """Productos del catálogo común que esta cuenta todavía no vinculó ni descartó."""
    assert_admin(current_user)
    cuenta_admin_id = require_user_cuenta_admin(current_user)
    vinculados = db.query(Producto.catalogo_producto_id).filter(
        Producto.cuenta_admin_id == cuenta_admin_id,
        Producto.catalogo_producto_id.isnot(None),
    )
    descartados = db.query(models.CatalogoProductoDescartado.catalogo_producto_id).filter(
        models.CatalogoProductoDescartado.cuenta_admin_id == cuenta_admin_id,
    )
    query = db.query(models.CatalogoProducto).filter(
        models.CatalogoProducto.esta_activo == True,
        models.CatalogoProducto.estado != "inactivo",
        models.CatalogoProducto.id.notin_(vinculados),
        models.CatalogoProducto.id.notin_(descartados),
    )
    if proveedor_global_id:
        query = query.filter(models.CatalogoProducto.proveedor_global_id == proveedor_global_id)
    if categoria_global_id:
        query = query.filter(models.CatalogoProducto.categoria_global_id == categoria_global_id)
    if q and q.strip():
        query = query.outerjoin(
            models.ProveedorGlobal, models.ProveedorGlobal.id == models.CatalogoProducto.proveedor_global_id
        ).filter(contains_all_terms_without_accents([
            models.CatalogoProducto.codigo, models.CatalogoProducto.nombre,
            models.CatalogoProducto.marca, models.ProveedorGlobal.nombre,
        ], q))
    total = query.count()
    relevancia = _catalogo_relevancia(q)
    ordenamiento = [relevancia, models.CatalogoProducto.nombre.asc(), models.CatalogoProducto.id.asc()] if relevancia is not None else [models.CatalogoProducto.nombre.asc(), models.CatalogoProducto.id.asc()]
    rows = query.order_by(*ordenamiento).offset(skip).limit(limit).all()
    return {"items": [_serialize(row) for row in rows], "total": total}


@router.post("/productos/traer", response_model=schemas.CatalogoTraerResponse)
def traer_catalogo_productos(
    data: schemas.CatalogoTraerRequest,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    """Crea productos locales activos a partir del catálogo común, con presentación base y precios de sucursal listos para completar."""
    assert_admin(current_user)
    cuenta_admin_id = require_user_cuenta_admin(current_user)
    ids = list(dict.fromkeys(data.catalogo_producto_ids))
    catalogos = {
        row.id: row
        for row in db.query(models.CatalogoProducto).filter(
            models.CatalogoProducto.id.in_(ids),
            models.CatalogoProducto.esta_activo == True,
            models.CatalogoProducto.estado != "inactivo",
        ).all()
    }
    ya_vinculados = {
        row[0]
        for row in db.query(Producto.catalogo_producto_id).filter(
            Producto.cuenta_admin_id == cuenta_admin_id,
            Producto.catalogo_producto_id.in_(ids),
        ).all()
    }
    # Mismo criterio que el alta manual: si el proveedor referencial coincide por
    # nombre con uno propio se preselecciona como principal; si no existe ninguno
    # con ese nombre, se crea (igual que ya se hace con la categoría local).
    proveedores_por_nombre = {
        proveedor.nombre.strip().lower(): proveedor
        for proveedor in db.query(Proveedor).filter(
            Proveedor.cuenta_admin_id == cuenta_admin_id,
            Proveedor.esta_activo == True,
        ).all()
    }
    creados = omitidos = 0
    errores: list[str] = []
    for catalogo_id in ids:
        catalogo = catalogos.get(catalogo_id)
        if not catalogo or catalogo_id in ya_vinculados:
            omitidos += 1
            continue
        proveedor_nombre = (catalogo.proveedor_global_nombre or "").strip()
        proveedor_local = proveedores_por_nombre.get(proveedor_nombre.lower()) if proveedor_nombre else None
        producto = Producto(
            cuenta_admin_id=cuenta_admin_id,
            catalogo_producto_id=catalogo.id,
            codigo=_generar_codigo_producto_local(db, cuenta_admin_id, catalogo),
            nombre=catalogo.nombre,
            marca=catalogo.marca,
            imagen_url=catalogo.imagen_url,
            precio_compra=Decimal("0"),
            precio_venta=Decimal("0"),
            esta_activo=True,
        )
        try:
            with db.begin_nested():
                if proveedor_nombre and not proveedor_local:
                    proveedor_local = Proveedor(
                        cuenta_admin_id=cuenta_admin_id,
                        nombre=proveedor_nombre,
                        esta_activo=True,
                    )
                    db.add(proveedor_local)
                    db.flush()
                    proveedores_por_nombre[proveedor_nombre.lower()] = proveedor_local
                if proveedor_local:
                    producto.proveedor_id = proveedor_local.id
                db.add(producto)
                db.flush()
                _ensure_producto_comercial_defaults(db, producto)
                _asegurar_categoria_local_desde_global(db, producto, catalogo.categoria_global_id)
                if proveedor_local:
                    db.add(ProductoProveedor(
                        cuenta_admin_id=cuenta_admin_id,
                        producto_id=producto.id,
                        proveedor_id=proveedor_local.id,
                        es_principal=True,
                        esta_activo=True,
                    ))
        except IntegrityError:
            omitidos += 1
            continue
        creados += 1
    db.commit()
    return schemas.CatalogoTraerResponse(creados=creados, omitidos=omitidos, errores=errores)


@router.get("/productos/descartados", response_model=list[schemas.CatalogoDescartadoResponse])
def listar_catalogo_descartados(
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_admin(current_user)
    cuenta_admin_id = require_user_cuenta_admin(current_user)
    rows = db.query(models.CatalogoProductoDescartado, models.CatalogoProducto).join(
        models.CatalogoProducto, models.CatalogoProducto.id == models.CatalogoProductoDescartado.catalogo_producto_id
    ).filter(models.CatalogoProductoDescartado.cuenta_admin_id == cuenta_admin_id).order_by(
        models.CatalogoProductoDescartado.creado_en.desc()
    ).all()
    return [
        schemas.CatalogoDescartadoResponse(
            catalogo_producto_id=catalogo.id,
            nombre=catalogo.nombre,
            marca=catalogo.marca,
            creado_en=descarte.creado_en,
        )
        for descarte, catalogo in rows
    ]


@router.post("/productos/descartar", status_code=status.HTTP_204_NO_CONTENT)
def descartar_catalogo_productos(
    data: schemas.CatalogoDescartarRequest,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_admin(current_user)
    cuenta_admin_id = require_user_cuenta_admin(current_user)
    existentes = {
        row[0]
        for row in db.query(models.CatalogoProductoDescartado.catalogo_producto_id).filter(
            models.CatalogoProductoDescartado.cuenta_admin_id == cuenta_admin_id,
            models.CatalogoProductoDescartado.catalogo_producto_id.in_(data.catalogo_producto_ids),
        ).all()
    }
    for catalogo_id in dict.fromkeys(data.catalogo_producto_ids):
        if catalogo_id in existentes:
            continue
        db.add(models.CatalogoProductoDescartado(cuenta_admin_id=cuenta_admin_id, catalogo_producto_id=catalogo_id))
    db.commit()
    return None


@router.delete("/productos/descartados/{catalogo_id}", status_code=status.HTTP_204_NO_CONTENT)
def deshacer_descarte_catalogo_producto(
    catalogo_id: UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_admin(current_user)
    cuenta_admin_id = require_user_cuenta_admin(current_user)
    row = db.query(models.CatalogoProductoDescartado).filter(
        models.CatalogoProductoDescartado.cuenta_admin_id == cuenta_admin_id,
        models.CatalogoProductoDescartado.catalogo_producto_id == catalogo_id,
    ).first()
    if row:
        db.delete(row)
        db.commit()
    return None


@router.get("/productos/{catalogo_id}", response_model=schemas.CatalogoProductoResponse)
def obtener_catalogo_producto(
    catalogo_id: UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_admin(current_user)
    row = db.query(models.CatalogoProducto).filter(models.CatalogoProducto.id == catalogo_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Producto maestro no encontrado")
    count = db.query(func.count(Producto.id)).filter(Producto.catalogo_producto_id == row.id).scalar() or 0
    return _serialize(row, count)


@router.post("/productos", response_model=schemas.CatalogoProductoResponse, status_code=status.HTTP_201_CREATED)
def crear_catalogo_producto(
    data: schemas.CatalogoProductoCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_superadmin(current_user)
    cuenta_admin_id = None if is_superadmin(current_user) else require_user_cuenta_admin(current_user)
    nombre = data.nombre.strip()
    codigo = _normalize_catalog_code(data.codigo) if is_superadmin(current_user) else _clean_optional(data.codigo)
    if codigo:
        codigo = codigo.upper()
        _validate_catalog_code(db, codigo)
    marca = _clean_optional(data.marca)
    barcode = _clean_optional(data.codigo_barras_global)
    estado = data.estado if is_superadmin(current_user) else "pendiente"
    _validar_catalogo_categoria_global(db, data.categoria_global_id)
    _validar_catalogo_proveedor_global(db, data.proveedor_global_id)
    _validate_verified_barcode(db, None, barcode, estado)
    row = models.CatalogoProducto(
        codigo=codigo,
        nombre=nombre,
        marca=marca,
        proveedor_global_id=data.proveedor_global_id,
        descripcion=_clean_optional(data.descripcion),
        codigo_barras_global=barcode,
        imagen_url=_clean_optional(data.imagen_url),
        estado=estado,
        esta_activo=estado != "inactivo",
        categoria_global_id=data.categoria_global_id,
        creado_por_cuenta_id=cuenta_admin_id,
        creado_por_usuario_id=current_user.id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    background_tasks.add_task(manager.broadcast, "catalogo_maestro_actualizado", {"catalogo_producto_id": str(row.id)})
    return _serialize(row)


@router.put("/productos/{catalogo_id}", response_model=schemas.CatalogoProductoResponse)
def actualizar_catalogo_producto(
    catalogo_id: UUID,
    data: schemas.CatalogoProductoUpdate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_superadmin(current_user)
    row = db.query(models.CatalogoProducto).filter(models.CatalogoProducto.id == catalogo_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Producto maestro no encontrado")
    if row.fusionado_en_id:
        raise HTTPException(status_code=409, detail="El producto maestro fue fusionado; edite el registro destino")
    values = data.model_dump(exclude_unset=True)
    for key in ("nombre", "marca", "descripcion", "codigo_barras_global", "imagen_url"):
        if key in values:
            values[key] = _clean_optional(values[key])
    if "codigo" in values:
        values["codigo"] = _normalize_catalog_code(values["codigo"])
        _validate_catalog_code(db, values["codigo"], row.id)
    if "nombre" in values and not values["nombre"]:
        raise HTTPException(status_code=400, detail="Nombre requerido")
    if "categoria_global_id" in values:
        _validar_catalogo_categoria_global(db, values["categoria_global_id"])
    if "proveedor_global_id" in values:
        _validar_catalogo_proveedor_global(db, values["proveedor_global_id"])
    next_estado = values.get("estado", row.estado)
    next_barcode = values.get("codigo_barras_global", row.codigo_barras_global)
    _validate_verified_barcode(db, row.id, next_barcode, next_estado)
    for key, value in values.items():
        setattr(row, key, value)
    row.esta_activo = row.estado != "inactivo"
    _sync_legacy_fields(db, row)
    db.commit()
    db.refresh(row)
    count = db.query(func.count(Producto.id)).filter(Producto.catalogo_producto_id == row.id).scalar() or 0
    background_tasks.add_task(manager.broadcast, "catalogo_maestro_actualizado", {"catalogo_producto_id": str(row.id)})
    background_tasks.add_task(manager.broadcast, "catalogo_actualizado", {"catalogo_producto_id": str(row.id)})
    return _serialize(row, count)


@router.post("/productos/{catalogo_id}/imagen")
def subir_imagen_catalogo(
    catalogo_id: UUID,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_superadmin(current_user)
    row = db.query(models.CatalogoProducto).filter(models.CatalogoProducto.id == catalogo_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Producto maestro no encontrado")
    payload = file.file.read(IMAGE_MAX_BYTES + 1)
    if len(payload) > IMAGE_MAX_BYTES:
        raise HTTPException(status_code=413, detail="La imagen es demasiado grande (máx. 5 MB)")
    normalized, ext = normalize_product_image(payload)
    imagen_url = content_addressed_image_url(normalized, ext)
    vinculados = db.query(Producto).filter(Producto.catalogo_producto_id == row.id).all()
    previous_urls = {row.imagen_url, *(producto.imagen_url for producto in vinculados)}
    lock_image_urls(db, [imagen_url, *previous_urls])
    store_product_image(normalized, ext)
    row.imagen_url = imagen_url
    for producto in vinculados:
        producto.imagen_url = imagen_url
    db.commit()
    try:
        cleanup_unreferenced_images(db, previous_urls - {imagen_url})
        db.commit()
    except Exception:
        db.rollback()
    return {"imagen_url": imagen_url}


def _asegurar_categoria_local_desde_global(db: Session, producto: Producto, categoria_global_id: UUID | None) -> int:
    if producto.categoria_id or not categoria_global_id:
        return 0
    global_node = db.query(models.CategoriaGlobal).filter(
        models.CategoriaGlobal.id == categoria_global_id,
        models.CategoriaGlobal.esta_activa == True,
    ).first()
    if not global_node:
        return 0
    global_root = global_node.padre or global_node
    creadas = 0
    local_root = db.query(Categoria).filter(
        Categoria.cuenta_admin_id == producto.cuenta_admin_id,
        Categoria.categoria_global_id == global_root.id,
    ).first()
    if not local_root:
        local_root = Categoria(
            cuenta_admin_id=producto.cuenta_admin_id,
            categoria_global_id=global_root.id,
            nombre=global_root.nombre,
            controlar_stock_default=True,
            tipo_uso=None,
            color_pastel=global_root.color_pastel,
        )
        db.add(local_root)
        db.flush()
        creadas += 1
    if global_node.id == global_root.id:
        producto.categoria_id = local_root.id
        return creadas
    local_child = db.query(Categoria).filter(
        Categoria.cuenta_admin_id == producto.cuenta_admin_id,
        Categoria.categoria_global_id == global_node.id,
    ).first()
    if not local_child:
        local_child = Categoria(
            cuenta_admin_id=producto.cuenta_admin_id,
            categoria_global_id=global_node.id,
            padre_id=local_root.id,
            nombre=global_node.nombre,
            controlar_stock_default=True,
            tipo_uso=None,
            color_pastel=global_node.color_pastel,
        )
        db.add(local_child)
        db.flush()
        creadas += 1
    producto.categoria_id = local_child.id
    return creadas


@router.post("/categorias-globales/sincronizar", response_model=schemas.CategoriaGlobalSyncResponse)
def sincronizar_categorias_globales(
    data: schemas.CategoriaGlobalSyncRequest,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_superadmin(current_user)
    if data.cuenta_admin_id:
        assert_cuenta_admin_access(current_user, data.cuenta_admin_id)
    query = db.query(Producto, models.CatalogoProducto).join(
        models.CatalogoProducto,
        Producto.catalogo_producto_id == models.CatalogoProducto.id,
    ).filter(models.CatalogoProducto.categoria_global_id.isnot(None))
    if data.cuenta_admin_id:
        query = query.filter(Producto.cuenta_admin_id == data.cuenta_admin_id)
    revisados = asignados = creadas = excepciones = sin_clasificacion = 0
    conflictos: list[str] = []
    for producto, catalogo in query.all():
        revisados += 1
        if producto.categoria_id:
            categoria_local = db.query(Categoria).filter(Categoria.id == producto.categoria_id).first()
            if not categoria_local or categoria_local.categoria_global_id != catalogo.categoria_global_id:
                excepciones += 1
                conflictos.append(f"producto {producto.codigo}: conserva una clasificación local diferente")
            if data.solo_sin_clasificar:
                continue
        if not data.aplicar:
            asignados += 1
            continue
        creadas += _asegurar_categoria_local_desde_global(db, producto, catalogo.categoria_global_id)
        if producto.categoria_id:
            asignados += 1
        else:
            sin_clasificacion += 1
    if data.aplicar:
        db.commit()
    return schemas.CategoriaGlobalSyncResponse(
        revisados=revisados,
        asignados=asignados,
        categorias_locales_creadas=creadas,
        excepciones=excepciones,
        sin_clasificacion=sin_clasificacion,
        conflictos=conflictos[:100],
    )


@router.post("/productos/{catalogo_id}/vincular")
def vincular_catalogo_producto(
    catalogo_id: UUID,
    data: schemas.CatalogoVincularRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_admin(current_user)
    catalogo = db.query(models.CatalogoProducto).filter(
        models.CatalogoProducto.id == catalogo_id,
        models.CatalogoProducto.esta_activo == True,
        models.CatalogoProducto.estado != "inactivo",
    ).first()
    if not catalogo:
        raise HTTPException(status_code=404, detail="Producto maestro no encontrado o inactivo")
    producto = db.query(Producto).filter(Producto.id == data.producto_id).first()
    if not producto:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    assert_catalog_entity_access(current_user, producto, "producto")
    duplicado = db.query(Producto).filter(
        Producto.cuenta_admin_id == producto.cuenta_admin_id,
        Producto.catalogo_producto_id == catalogo.id,
        Producto.id != producto.id,
    ).first()
    if duplicado:
        raise HTTPException(status_code=409, detail=f"La cuenta ya vinculó este catálogo al producto '{duplicado.nombre}'")
    producto.catalogo_producto_id = catalogo.id
    producto.nombre = catalogo.nombre
    producto.marca = catalogo.marca
    producto.imagen_url = catalogo.imagen_url
    _asegurar_categoria_local_desde_global(db, producto, catalogo.categoria_global_id)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="El catálogo ya está vinculado en esta cuenta")
    background_tasks.add_task(manager.broadcast, "catalogo_actualizado", {"producto_id": str(producto.id), "catalogo_producto_id": str(catalogo.id)})
    return {"producto_id": str(producto.id), "catalogo_producto_id": str(catalogo.id), "nombre": producto.nombre}


@router.post("/productos/fusionar")
def fusionar_catalogo_productos(
    data: schemas.CatalogoFusionarRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_superadmin(current_user)
    if data.origen_id == data.destino_id:
        raise HTTPException(status_code=400, detail="Origen y destino deben ser diferentes")
    origen = db.query(models.CatalogoProducto).filter(models.CatalogoProducto.id == data.origen_id).first()
    destino = db.query(models.CatalogoProducto).filter(models.CatalogoProducto.id == data.destino_id).first()
    if not origen or not destino:
        raise HTTPException(status_code=404, detail="Producto maestro de origen o destino no encontrado")
    if origen.fusionado_en_id or origen.estado == "inactivo":
        raise HTTPException(status_code=409, detail="El origen ya está inactivo o fusionado")
    if destino.fusionado_en_id or destino.estado == "inactivo" or not destino.esta_activo:
        raise HTTPException(status_code=409, detail="El destino debe ser un producto maestro activo")
    cuentas_origen = {row[0] for row in db.query(Producto.cuenta_admin_id).filter(Producto.catalogo_producto_id == origen.id).all()}
    cuentas_destino = {row[0] for row in db.query(Producto.cuenta_admin_id).filter(Producto.catalogo_producto_id == destino.id).all()}
    if cuentas_origen & cuentas_destino:
        raise HTTPException(status_code=409, detail="No se puede fusionar: una cuenta tiene productos vinculados a ambos registros")
    vinculados = db.query(Producto).filter(Producto.catalogo_producto_id == origen.id).all()
    for producto in vinculados:
        producto.catalogo_producto_id = destino.id
        producto.nombre = destino.nombre
        producto.marca = destino.marca
        producto.imagen_url = destino.imagen_url
    origen.estado = "inactivo"
    origen.esta_activo = False
    origen.fusionado_en_id = destino.id
    db.commit()
    background_tasks.add_task(manager.broadcast, "catalogo_maestro_actualizado", {"catalogo_producto_id": str(destino.id), "fusionado_id": str(origen.id)})
    background_tasks.add_task(manager.broadcast, "catalogo_actualizado", {"catalogo_producto_id": str(destino.id)})
    return {"fusionados": len(vinculados), "origen_id": str(origen.id), "destino_id": str(destino.id)}
