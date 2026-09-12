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
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.scope import assert_admin, assert_catalog_entity_access, assert_superadmin, is_superadmin, require_user_cuenta_admin
from app.core.websocket_manager import manager
from app.modules.auth.models import Usuario
from app.modules.catalog import models, schemas
from app.modules.inventory.models import Producto
from app.modules.inventory.product_state import programar_eventos_estado_producto, set_producto_activo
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
)


def _clean_optional(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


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
        "descripcion": row.descripcion,
        "codigo_barras_global": row.codigo_barras_global,
        "imagen_url": row.imagen_url,
        "estado": row.estado,
        "esta_activo": row.esta_activo,
        "creado_por_cuenta_id": row.creado_por_cuenta_id,
        "creado_por_usuario_id": row.creado_por_usuario_id,
        "fusionado_en_id": row.fusionado_en_id,
        "total_vinculos": int(total_vinculos or 0),
        "creado_en": row.creado_en,
        "actualizado_en": row.actualizado_en,
    }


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
        "Llene únicamente la hoja 'Catalogo' y no cambie los nombres de sus columnas.",
        "La fila 2 es solo un ejemplo y el sistema la ignora; escriba sus productos desde la fila 3.",
        "Complete siempre codigo y nombre; el UUID interno se genera automáticamente y no se incluye aquí.",
        "Si codigo ya existe, se actualiza ese producto; si no existe, se crea uno nuevo.",
        "Si estado queda vacío, se registra como pendiente.",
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


@router.get("/productos", response_model=list[schemas.CatalogoProductoResponse])
def listar_catalogo_productos(
    q: Optional[str] = None,
    estado: Optional[schemas.CatalogoEstado] = None,
    incluir_inactivos: bool = False,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    assert_admin(current_user)
    query = db.query(models.CatalogoProducto, func.count(Producto.id)).outerjoin(
        Producto, Producto.catalogo_producto_id == models.CatalogoProducto.id
    ).group_by(models.CatalogoProducto.id)
    if not incluir_inactivos:
        query = query.filter(models.CatalogoProducto.esta_activo == True, models.CatalogoProducto.estado != "inactivo")
    if estado:
        query = query.filter(models.CatalogoProducto.estado == estado)
    if q and q.strip():
        term = f"%{q.strip()}%"
        query = query.filter(or_(
            models.CatalogoProducto.codigo.ilike(term),
            models.CatalogoProducto.nombre.ilike(term),
            models.CatalogoProducto.marca.ilike(term),
            models.CatalogoProducto.codigo_barras_global.ilike(term),
        ))
    rows = query.order_by(models.CatalogoProducto.nombre.asc()).offset(skip).limit(limit).all()
    return [_serialize(row, count) for row, count in rows]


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
        like = f"%{term}%"
        catalog_query = catalog_query.filter(or_(
            models.CatalogoProducto.codigo.ilike(like),
            models.CatalogoProducto.nombre.ilike(like),
            models.CatalogoProducto.marca.ilike(like),
        ))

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
        like = f"%{term}%"
        product_query = product_query.filter(or_(
            Producto.codigo.ilike(like),
            Producto.nombre.ilike(like),
            Producto.marca.ilike(like),
        ))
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
    ws.append(["producto_id", "catalogo_producto_id", "nombre_comun_SOLO_LECTURA", "marca_SOLO_LECTURA", "codigo_barras_comun_SOLO_LECTURA", "codigo_interno", "categoria_id", "proveedor_id", "precio_compra", "precio_venta", "precio_venta_minimo", "margen_minimo_porcentaje", "unidad", "stock_minimo", "controlar_stock", "esta_activo"])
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
    editable = {'codigo_interno': 'codigo', 'categoria_id': 'categoria_id', 'proveedor_id': 'proveedor_id', 'precio_compra': 'precio_compra', 'precio_venta': 'precio_venta', 'precio_venta_minimo': 'precio_venta_minimo', 'margen_minimo_porcentaje': 'margen_minimo_porcentaje', 'unidad': 'unidad', 'stock_minimo': 'stock_minimo', 'controlar_stock': 'controlar_stock', 'esta_activo': 'esta_activo'}
    updated = 0; errors = []; productos_estado_cambiado = []
    for number, values in enumerate(sheet.iter_rows(min_row=2, values_only=True), 2):
        row = dict(zip(headers, values)); raw_id = row.get('producto_id')
        if not raw_id: continue
        try: pid = UUID(str(raw_id)); product = db.query(Producto).filter(Producto.id == pid, Producto.cuenta_admin_id == cuenta_id).first()
        except ValueError: product = None
        if not product: errors.append(f"Fila {number}: producto_id no pertenece a esta cuenta"); continue
        if row.get('codigo_interno') not in (None, ''):
            duplicate = db.query(Producto.id).filter(Producto.cuenta_admin_id == cuenta_id, Producto.codigo == str(row['codigo_interno']).strip(), Producto.id != pid).first()
            if duplicate: errors.append(f"Fila {number}: codigo_interno duplicado"); continue
            product.codigo = str(row['codigo_interno']).strip()
        for col, attr in editable.items():
            if col == 'codigo_interno' or col not in row or row[col] in (None, ''): continue
            if attr in {'precio_compra','precio_venta','precio_venta_minimo','margen_minimo_porcentaje','stock_minimo'}: setattr(product, attr, row[col])
            elif attr == 'esta_activo':
                if set_producto_activo(product, str(row[col]).strip().lower() in {'true','1','si','sí'}):
                    productos_estado_cambiado.append(product)
            elif attr == 'controlar_stock': setattr(product, attr, str(row[col]).strip().lower() in {'true','1','si','sí'})
            elif attr in {'categoria_id','proveedor_id'}:
                try: setattr(product, attr, UUID(str(row[col])))
                except ValueError: errors.append(f"Fila {number}: {col} inválido")
            else: setattr(product, attr, str(row[col]).strip())
        updated += 1
    db.commit()
    for target in (False, True):
        cambiados = [p for p in productos_estado_cambiado if bool(p.esta_activo) is target]
        if cambiados:
            programar_eventos_estado_producto(background_tasks, cambiados, target, current_user.id)
    return {'success': True, 'actualizados': updated, 'total_errores': len(errors), 'errores': errors[:50]}


@router.get("/productos/plantilla")
def descargar_plantilla_catalogo(current_user: Usuario = Depends(get_current_user)):
    assert_superadmin(current_user)
    wb = _crear_plantilla_catalogo()
    buffer = io.BytesIO(); wb.save(buffer); buffer.seek(0)
    return StreamingResponse(buffer, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": "attachment; filename=plantilla_catalogo_comun.xlsx"})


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
            _validate_verified_barcode(db, catalog.id if catalog else None, barcode, state)
            if catalog:
                catalog.nombre = name; catalog.marca = _clean_optional(str(row.get("marca") or "")); catalog.descripcion = _clean_optional(str(row.get("descripcion") or "")); catalog.codigo_barras_global = barcode; catalog.imagen_url = _clean_optional(str(row.get("imagen_url") or "")); catalog.estado = state; catalog.esta_activo = state != "inactivo"; _sync_legacy_fields(db, catalog); updated += 1
            else:
                db.add(models.CatalogoProducto(codigo=code, nombre=name, marca=_clean_optional(str(row.get("marca") or "")), descripcion=_clean_optional(str(row.get("descripcion") or "")), codigo_barras_global=barcode, imagen_url=_clean_optional(str(row.get("imagen_url") or "")), estado=state, esta_activo=state != "inactivo", creado_por_usuario_id=current_user.id)); created += 1
            db.flush()
        except HTTPException as exc: errors.append(f"Fila {number}: {exc.detail}")
    db.commit()
    return {"success": True, "creados": created, "actualizados": updated, "errores": errors[:50], "total_errores": len(errors)}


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
    assert_admin(current_user)
    cuenta_admin_id = None if is_superadmin(current_user) else require_user_cuenta_admin(current_user)
    nombre = data.nombre.strip()
    codigo = _normalize_catalog_code(data.codigo) if is_superadmin(current_user) else _clean_optional(data.codigo)
    if codigo:
        codigo = codigo.upper()
        _validate_catalog_code(db, codigo)
    marca = _clean_optional(data.marca)
    barcode = _clean_optional(data.codigo_barras_global)
    estado = data.estado if is_superadmin(current_user) else "pendiente"
    _validate_verified_barcode(db, None, barcode, estado)
    row = models.CatalogoProducto(
        codigo=codigo,
        nombre=nombre,
        marca=marca,
        descripcion=_clean_optional(data.descripcion),
        codigo_barras_global=barcode,
        imagen_url=_clean_optional(data.imagen_url),
        estado=estado,
        esta_activo=estado != "inactivo",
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
