from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session, aliased
from typing import Optional, List
from uuid import UUID
from datetime import datetime, date, timedelta
from decimal import Decimal
from sqlalchemy import case, func, or_, text

from app.modules.reports import schemas as report_schemas

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.scope import assert_almacen_access, assert_sesion_caja_access, assert_sucursal_access, is_admin, require_user_sucursal
from app.core.timezone import local_day_to_utc_range as _local_day_to_utc_range, utc_to_local_date
from app.modules.auth.models import Usuario
from app.modules.sales.models import Venta, DetalleVenta, SesionCaja, Cliente, Devolucion
from app.modules.inventory.models import Stock, Producto, Almacen, Sucursal, MovimientoStock, Categoria, Compra, DetalleCompra, Proveedor
from app.modules.delivery.models import DeliveryProforma
from app.modules.requests.models import Solicitud

router = APIRouter(prefix="/reports", tags=["Reports"])


def _has_any_perm(user: Usuario, required: list[str]) -> bool:
    if user.rol and (user.rol.nombre or '').lower() == 'admin':
        return True
    perms = getattr(getattr(user, 'rol', None), 'permisos', None)
    if not perms:
        return False
    codes = {p.codigo for p in perms}
    return any(c in codes for c in required)


def _require_any_perm(user: Usuario, required: list[str], detail: str):
    from fastapi import HTTPException
    if not _has_any_perm(user, required):
        raise HTTPException(status_code=403, detail=detail)


def _scope_report_filters(db: Session, user: Usuario, sucursal_id: Optional[UUID], almacen_id: Optional[UUID]) -> tuple[Optional[UUID], Optional[UUID]]:
    if is_admin(user):
        return sucursal_id, almacen_id
    if almacen_id:
        assert_almacen_access(db, user, almacen_id)
        return None, almacen_id
    if sucursal_id:
        assert_sucursal_access(user, sucursal_id)
    return require_user_sucursal(user), None


def _scoped_almacen_ids(db: Session, user: Usuario, sucursal_id: Optional[UUID], almacen_id: Optional[UUID]) -> list[UUID]:
    sucursal_id, almacen_id = _scope_report_filters(db, user, sucursal_id, almacen_id)
    q = db.query(Almacen.id).filter(Almacen.esta_activo == True)
    if almacen_id:
        q = q.filter(Almacen.id == almacen_id)
    elif sucursal_id:
        q = q.filter(Almacen.sucursal_id == sucursal_id)
    return [r[0] for r in q.all()]


@router.get("/comparativo-litros", response_model=report_schemas.ReporteComparativoLitrosResponse)
def reporte_comparativo_litros(
    desde: date,
    hasta: date,
    categorias_consumo: List[UUID] = Query(default=[]),
    categorias_salidas: List[UUID] = Query(default=[]),
    sucursal_id: Optional[UUID] = None,
    almacen_id: Optional[UUID] = None,
    top_n: int = 15,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["reportes"], "No autorizado: reportes")
    sucursal_id, almacen_id = _scope_report_filters(db, current_user, sucursal_id, almacen_id)
    if desde > hasta:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="'desde' no puede ser mayor que 'hasta'")
    top_n = max(1, min(50, top_n))

    start_utc, _ = _local_day_to_utc_range(desde)
    _, end_utc = _local_day_to_utc_range(hasta)

    litros_venta_expr = DetalleVenta.cantidad * func.coalesce(Producto.equivalencia_litros, 1)
    litros_mov_expr = MovimientoStock.cantidad * func.coalesce(Producto.equivalencia_litros, 1)

    # --- Consumo (preparados) desde ventas ---
    q_consumo = (
        db.query(
            Producto.categoria_id.label("categoria_id"),
            func.coalesce(func.sum(litros_venta_expr), 0).label("litros"),
        )
        .select_from(DetalleVenta)
        .join(Venta, DetalleVenta.venta_id == Venta.id)
        .join(Producto, DetalleVenta.producto_id == Producto.id)
        .join(Categoria, Producto.categoria_id == Categoria.id)
        .filter(Venta.anulada == False)
        .filter(Venta.creado_en >= start_utc)
        .filter(Venta.creado_en < end_utc)
        .filter(Categoria.tipo_uso == 'preparado')
    )

    if categorias_consumo:
        q_consumo = q_consumo.filter(Producto.categoria_id.in_(categorias_consumo))
    if almacen_id:
        q_consumo = q_consumo.filter(Venta.almacen_id == almacen_id)
    elif sucursal_id:
        q_consumo = q_consumo.join(Almacen, Venta.almacen_id == Almacen.id).filter(Almacen.sucursal_id == sucursal_id)

    consumo_por_cat_rows = q_consumo.group_by(Producto.categoria_id).all()

    consumo_total = float(sum(r.litros for r in consumo_por_cat_rows) or 0)

    # Top productos consumo
    q_consumo_prod = (
        db.query(
            Producto.id.label("producto_id"),
            Producto.codigo.label("codigo"),
            Producto.nombre.label("nombre"),
            func.coalesce(func.sum(litros_venta_expr), 0).label("litros"),
        )
        .select_from(DetalleVenta)
        .join(Venta, DetalleVenta.venta_id == Venta.id)
        .join(Producto, DetalleVenta.producto_id == Producto.id)
        .join(Categoria, Producto.categoria_id == Categoria.id)
        .filter(Venta.anulada == False)
        .filter(Venta.creado_en >= start_utc)
        .filter(Venta.creado_en < end_utc)
        .filter(Categoria.tipo_uso == 'preparado')
    )
    if categorias_consumo:
        q_consumo_prod = q_consumo_prod.filter(Producto.categoria_id.in_(categorias_consumo))
    if almacen_id:
        q_consumo_prod = q_consumo_prod.filter(Venta.almacen_id == almacen_id)
    elif sucursal_id:
        q_consumo_prod = q_consumo_prod.join(Almacen, Venta.almacen_id == Almacen.id).filter(Almacen.sucursal_id == sucursal_id)
    consumo_top_prod_rows = (
        q_consumo_prod.group_by(Producto.id, Producto.codigo, Producto.nombre)
        .order_by(func.sum(litros_venta_expr).desc())
        .limit(top_n)
        .all()
    )

    # --- Salidas (bases/estante) desde movimientos_stock tipo salida ---
    q_salidas = (
        db.query(
            Producto.categoria_id.label("categoria_id"),
            func.coalesce(func.sum(litros_mov_expr), 0).label("litros"),
        )
        .select_from(MovimientoStock)
        .join(Producto, MovimientoStock.producto_id == Producto.id)
        .outerjoin(Categoria, Producto.categoria_id == Categoria.id)
        .filter(MovimientoStock.tipo == "salida")
        .filter(MovimientoStock.anulado == False)
        .filter(MovimientoStock.creado_en >= start_utc)
        .filter(MovimientoStock.creado_en < end_utc)
        .filter(Producto.controlar_stock == True)
        .filter(Categoria.tipo_uso == 'base')
    )
    if categorias_salidas:
        q_salidas = q_salidas.filter(Producto.categoria_id.in_(categorias_salidas))
    if almacen_id:
        q_salidas = q_salidas.filter(MovimientoStock.almacen_id == almacen_id)
    elif sucursal_id:
        q_salidas = q_salidas.join(Almacen, MovimientoStock.almacen_id == Almacen.id).filter(Almacen.sucursal_id == sucursal_id)
    salidas_por_cat_rows = q_salidas.group_by(Producto.categoria_id).all()
    salidas_total = float(sum(r.litros for r in salidas_por_cat_rows) or 0)

    q_salidas_prod = (
        db.query(
            Producto.id.label("producto_id"),
            Producto.codigo.label("codigo"),
            Producto.nombre.label("nombre"),
            func.coalesce(func.sum(litros_mov_expr), 0).label("litros"),
        )
        .select_from(MovimientoStock)
        .join(Producto, MovimientoStock.producto_id == Producto.id)
        .outerjoin(Categoria, Producto.categoria_id == Categoria.id)
        .filter(MovimientoStock.tipo == "salida")
        .filter(MovimientoStock.anulado == False)
        .filter(MovimientoStock.creado_en >= start_utc)
        .filter(MovimientoStock.creado_en < end_utc)
        .filter(Producto.controlar_stock == True)
        .filter(Categoria.tipo_uso == 'base')
    )
    if categorias_salidas:
        q_salidas_prod = q_salidas_prod.filter(Producto.categoria_id.in_(categorias_salidas))
    if almacen_id:
        q_salidas_prod = q_salidas_prod.filter(MovimientoStock.almacen_id == almacen_id)
    elif sucursal_id:
        q_salidas_prod = q_salidas_prod.join(Almacen, MovimientoStock.almacen_id == Almacen.id).filter(Almacen.sucursal_id == sucursal_id)
    salidas_top_prod_rows = (
        q_salidas_prod.group_by(Producto.id, Producto.codigo, Producto.nombre)
        .order_by(func.sum(litros_mov_expr).desc())
        .limit(top_n)
        .all()
    )

    # Categoria names lookup
    cat_ids = {r.categoria_id for r in consumo_por_cat_rows if r.categoria_id} | {r.categoria_id for r in salidas_por_cat_rows if r.categoria_id}
    cat_map = {}
    if cat_ids:
        for c in db.query(Categoria).filter(Categoria.id.in_(list(cat_ids))).all():
            cat_map[c.id] = c.nombre

    consumo_por_categoria = [
        report_schemas.LitrosPorCategoria(
            categoria_id=r.categoria_id,
            categoria_nombre=cat_map.get(r.categoria_id, "(Sin categoria)"),
            litros=float(r.litros or 0),
        )
        for r in consumo_por_cat_rows
        if r.categoria_id
    ]
    salidas_por_categoria = [
        report_schemas.LitrosPorCategoria(
            categoria_id=r.categoria_id,
            categoria_nombre=cat_map.get(r.categoria_id, "(Sin categoria)"),
            litros=float(r.litros or 0),
        )
        for r in salidas_por_cat_rows
        if r.categoria_id
    ]

    consumo_top_productos = [
        report_schemas.LitrosPorProducto(
            producto_id=r.producto_id,
            codigo=r.codigo,
            nombre=r.nombre,
            litros=float(r.litros or 0),
        )
        for r in consumo_top_prod_rows
    ]
    salidas_top_productos = [
        report_schemas.LitrosPorProducto(
            producto_id=r.producto_id,
            codigo=r.codigo,
            nombre=r.nombre,
            litros=float(r.litros or 0),
        )
        for r in salidas_top_prod_rows
    ]

    # Serie diaria: construir iterando dias en rango y consultando por dia (simple y ok para rangos cortos)
    serie = []
    cur = desde
    while cur <= hasta:
        day_start, day_end = _local_day_to_utc_range(cur)
        consumo_day_q = (
            db.query(func.coalesce(func.sum(litros_venta_expr), 0))
            .select_from(DetalleVenta)
            .join(Venta, DetalleVenta.venta_id == Venta.id)
            .join(Producto, DetalleVenta.producto_id == Producto.id)
            .join(Categoria, Producto.categoria_id == Categoria.id)
            .filter(Venta.anulada == False)
            .filter(Venta.creado_en >= day_start)
            .filter(Venta.creado_en < day_end)
            .filter(Categoria.tipo_uso == 'preparado')
        )
        if categorias_consumo:
            consumo_day_q = consumo_day_q.filter(Producto.categoria_id.in_(categorias_consumo))
        if almacen_id:
            consumo_day_q = consumo_day_q.filter(Venta.almacen_id == almacen_id)
        elif sucursal_id:
            consumo_day_q = consumo_day_q.join(Almacen, Venta.almacen_id == Almacen.id).filter(Almacen.sucursal_id == sucursal_id)
        consumo_day = float(consumo_day_q.scalar() or 0)

        salidas_day_q = (
            db.query(func.coalesce(func.sum(litros_mov_expr), 0))
            .select_from(MovimientoStock)
            .join(Producto, MovimientoStock.producto_id == Producto.id)
            .outerjoin(Categoria, Producto.categoria_id == Categoria.id)
            .filter(MovimientoStock.tipo == "salida")
            .filter(MovimientoStock.anulado == False)
            .filter(MovimientoStock.creado_en >= day_start)
            .filter(MovimientoStock.creado_en < day_end)
            .filter(Producto.controlar_stock == True)
            .filter(Categoria.tipo_uso == 'base')
        )
        if categorias_salidas:
            salidas_day_q = salidas_day_q.filter(Producto.categoria_id.in_(categorias_salidas))
        if almacen_id:
            salidas_day_q = salidas_day_q.filter(MovimientoStock.almacen_id == almacen_id)
        elif sucursal_id:
            salidas_day_q = salidas_day_q.join(Almacen, MovimientoStock.almacen_id == Almacen.id).filter(Almacen.sucursal_id == sucursal_id)
        salidas_day = float(salidas_day_q.scalar() or 0)

        serie.append(report_schemas.LitrosSerieDia(fecha=cur, consumo_litros=consumo_day, salidas_litros=salidas_day))
        cur = cur + timedelta(days=1)

    diferencia = round(consumo_total - salidas_total, 3)
    cobertura = round((salidas_total / consumo_total * 100), 1) if consumo_total else 0.0

    return report_schemas.ReporteComparativoLitrosResponse(
        desde=desde,
        hasta=hasta,
        resumen=report_schemas.LitrosResumen(
            consumo_litros=round(consumo_total, 3),
            salidas_litros=round(salidas_total, 3),
            diferencia_litros=diferencia,
            cobertura_pct=cobertura,
        ),
        consumo_por_categoria=sorted(consumo_por_categoria, key=lambda x: x.litros, reverse=True),
        salidas_por_categoria=sorted(salidas_por_categoria, key=lambda x: x.litros, reverse=True),
        consumo_top_productos=consumo_top_productos,
        salidas_top_productos=salidas_top_productos,
        serie_diaria=serie,
    )


@router.get("/producto-por-cliente", response_model=report_schemas.ReporteProductoClienteResponse)
def reporte_producto_por_cliente(
    desde: date,
    hasta: date,
    producto_ids: List[UUID] = Query(default=[]),
    sucursal_id: Optional[UUID] = None,
    almacen_id: Optional[UUID] = None,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["reportes"], "No autorizado: reportes")
    sucursal_id, almacen_id = _scope_report_filters(db, current_user, sucursal_id, almacen_id)
    if desde > hasta:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="'desde' no puede ser mayor que 'hasta'")
    if not producto_ids:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="Debes enviar al menos un producto_id")

    start_utc, _ = _local_day_to_utc_range(desde)
    _, end_utc = _local_day_to_utc_range(hasta)

    # Agrupar por cliente (si cliente_id es NULL, lo agrupamos como Consumidor Final)
    q = (
        db.query(
            Venta.cliente_id.label("cliente_id"),
            func.coalesce(Cliente.nombre_completo, "Consumidor Final").label("cliente_nombre"),
            Cliente.nit.label("cliente_documento"),
            func.coalesce(func.sum(DetalleVenta.cantidad), 0).label("cantidad_total"),
            func.coalesce(func.sum(DetalleVenta.cantidad * Producto.equivalencia_litros), 0).label("litros_total"),
        )
        .select_from(DetalleVenta)
        .join(Venta, DetalleVenta.venta_id == Venta.id)
        .join(Producto, DetalleVenta.producto_id == Producto.id)
        .outerjoin(Cliente, Venta.cliente_id == Cliente.id)
        .filter(Venta.anulada == False)
        .filter(Venta.creado_en >= start_utc)
        .filter(Venta.creado_en < end_utc)
        .filter(DetalleVenta.producto_id.in_(producto_ids))
    )

    if almacen_id:
        q = q.filter(Venta.almacen_id == almacen_id)
    elif sucursal_id:
        q = q.join(Almacen, Venta.almacen_id == Almacen.id).filter(Almacen.sucursal_id == sucursal_id)

    rows = (
        q.group_by(Venta.cliente_id, Cliente.nombre_completo, Cliente.nit)
        .order_by(func.sum(DetalleVenta.cantidad).desc())
        .all()
    )

    out_rows = [
        report_schemas.ClienteProductoRow(
            cliente_id=r.cliente_id,
            cliente_nombre=r.cliente_nombre,
            cliente_documento=r.cliente_documento,
            cantidad_total=float(r.cantidad_total or 0),
            litros_total=float(r.litros_total or 0),
        )
        for r in rows
    ]

    return report_schemas.ReporteProductoClienteResponse(
        desde=desde,
        hasta=hasta,
        productos=producto_ids,
        rows=out_rows,
    )


@router.get("/compras-por-proveedor", response_model=report_schemas.ReporteComprasProveedorResponse)
def reporte_compras_por_proveedor(
    desde: date,
    hasta: date,
    sucursal_id: Optional[UUID] = None,
    almacen_id: Optional[UUID] = None,
    top_n: int = 15,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["reportes"], "No autorizado: reportes")
    sucursal_id, almacen_id = _scope_report_filters(db, current_user, sucursal_id, almacen_id)
    if desde > hasta:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="'desde' no puede ser mayor que 'hasta'")
    top_n = max(1, min(50, top_n))

    start_utc, _ = _local_day_to_utc_range(desde)
    _, end_utc = _local_day_to_utc_range(hasta)

    q = (
        db.query(
            Proveedor.id.label('proveedor_id'),
            Proveedor.nombre.label('proveedor_nombre'),
            func.count(MovimientoStock.id).label('compras_count'),
            func.coalesce(func.sum(MovimientoStock.cantidad * MovimientoStock.precio_compra), 0).label('total_bs'),
        )
        .select_from(MovimientoStock)
        .join(Proveedor, MovimientoStock.proveedor_id == Proveedor.id)
        .filter(MovimientoStock.tipo == 'entrada')
        .filter(MovimientoStock.anulado == False)
        .filter(MovimientoStock.creado_en >= start_utc)
        .filter(MovimientoStock.creado_en < end_utc)
    )

    if almacen_id:
        q = q.filter(MovimientoStock.almacen_id == almacen_id)
    elif sucursal_id:
        q = q.join(Almacen, MovimientoStock.almacen_id == Almacen.id).filter(Almacen.sucursal_id == sucursal_id)

    prov_rows = (
        q.group_by(Proveedor.id, Proveedor.nombre)
        .order_by(func.sum(MovimientoStock.cantidad * MovimientoStock.precio_compra).desc())
        .all()
    )

    por_proveedor = [
        report_schemas.ComprasProveedorRow(
            proveedor_id=r.proveedor_id,
            proveedor_nombre=r.proveedor_nombre,
            compras_count=int(r.compras_count or 0),
            total_bs=float(r.total_bs or 0),
        )
        for r in prov_rows
    ]

    resumen_total_bs = float(sum(r.total_bs for r in prov_rows) or 0)
    resumen_compras_count = int(sum(r.compras_count for r in prov_rows) or 0)

    # Top productos ingresados (por proveedor)
    qtp = (
        db.query(
            Proveedor.id.label('proveedor_id'),
            Producto.id.label('producto_id'),
            Producto.codigo.label('producto_codigo'),
            Producto.nombre.label('producto_nombre'),
            func.coalesce(func.sum(MovimientoStock.cantidad), 0).label('cantidad_total'),
            func.coalesce(func.sum(MovimientoStock.cantidad * MovimientoStock.precio_compra), 0).label('total_bs'),
        )
        .select_from(MovimientoStock)
        .join(Proveedor, MovimientoStock.proveedor_id == Proveedor.id)
        .join(Producto, MovimientoStock.producto_id == Producto.id)
        .filter(MovimientoStock.tipo == 'entrada')
        .filter(MovimientoStock.anulado == False)
        .filter(MovimientoStock.creado_en >= start_utc)
        .filter(MovimientoStock.creado_en < end_utc)
    )
    if almacen_id:
        qtp = qtp.filter(MovimientoStock.almacen_id == almacen_id)
    elif sucursal_id:
        qtp = qtp.join(Almacen, MovimientoStock.almacen_id == Almacen.id).filter(Almacen.sucursal_id == sucursal_id)

    top_rows = (
        qtp.group_by(Proveedor.id, Producto.id, Producto.codigo, Producto.nombre)
        .order_by(func.sum(MovimientoStock.cantidad * MovimientoStock.precio_compra).desc())
        .limit(top_n)
        .all()
    )
    top_productos = [
        report_schemas.CompraTopProductoRow(
            proveedor_id=r.proveedor_id,
            producto_id=r.producto_id,
            producto_codigo=r.producto_codigo,
            producto_nombre=r.producto_nombre,
            cantidad_total=float(r.cantidad_total or 0),
            total_bs=float(r.total_bs or 0),
        )
        for r in top_rows
    ]

    return report_schemas.ReporteComprasProveedorResponse(
        desde=desde,
        hasta=hasta,
        resumen_total_bs=round(resumen_total_bs, 2),
        resumen_compras_count=resumen_compras_count,
        por_proveedor=por_proveedor,
        top_productos=top_productos,
    )


@router.get("/margen-por-producto", response_model=report_schemas.ReporteMargenProductoResponse)
def reporte_margen_por_producto(
    desde: date,
    hasta: date,
    sucursal_id: Optional[UUID] = None,
    almacen_id: Optional[UUID] = None,
    categoria_ids: List[UUID] = Query(default=[]),
    top_n: int = 50,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["reportes"], "No autorizado: reportes")
    sucursal_id, almacen_id = _scope_report_filters(db, current_user, sucursal_id, almacen_id)
    if desde > hasta:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="'desde' no puede ser mayor que 'hasta'")
    top_n = max(1, min(200, top_n))

    start_utc, _ = _local_day_to_utc_range(desde)
    _, end_utc = _local_day_to_utc_range(hasta)

    q = (
        db.query(
            Producto.id.label('producto_id'),
            Producto.codigo.label('producto_codigo'),
            Producto.nombre.label('producto_nombre'),
            func.coalesce(func.sum(DetalleVenta.cantidad), 0).label('cantidad_total'),
            func.coalesce(func.sum(DetalleVenta.subtotal), 0).label('ventas_bs'),
            func.coalesce(func.sum(DetalleVenta.costo_unitario * DetalleVenta.cantidad), 0).label('costo_bs'),
        )
        .select_from(DetalleVenta)
        .join(Venta, DetalleVenta.venta_id == Venta.id)
        .join(Producto, DetalleVenta.producto_id == Producto.id)
        .filter(Venta.anulada == False)
        .filter(Venta.creado_en >= start_utc)
        .filter(Venta.creado_en < end_utc)
    )

    if categoria_ids:
        q = q.filter(Producto.categoria_id.in_(categoria_ids))
    if almacen_id:
        q = q.filter(Venta.almacen_id == almacen_id)
    elif sucursal_id:
        q = q.join(Almacen, Venta.almacen_id == Almacen.id).filter(Almacen.sucursal_id == sucursal_id)

    rows = (
        q.group_by(Producto.id, Producto.codigo, Producto.nombre)
        .order_by(func.sum(DetalleVenta.subtotal).desc())
        .limit(top_n)
        .all()
    )

    out = []
    for r in rows:
        ventas = float(r.ventas_bs or 0)
        costo = float(r.costo_bs or 0)
        gan = ventas - costo
        margen = (gan / ventas * 100) if ventas else 0.0
        out.append(
            report_schemas.MargenProductoRow(
                producto_id=r.producto_id,
                producto_codigo=r.producto_codigo,
                producto_nombre=r.producto_nombre,
                cantidad_total=float(r.cantidad_total or 0),
                ventas_bs=round(ventas, 2),
                costo_bs=round(costo, 2),
                ganancia_bs=round(gan, 2),
                margen_pct=round(margen, 1),
            )
        )

    return report_schemas.ReporteMargenProductoResponse(desde=desde, hasta=hasta, rows=out)


@router.get("/top-clientes", response_model=report_schemas.ReporteTopClientesResponse)
def reporte_top_clientes(
    desde: date,
    hasta: date,
    sucursal_id: Optional[UUID] = None,
    almacen_id: Optional[UUID] = None,
    top_n: int = 20,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["reportes"], "No autorizado: reportes")
    sucursal_id, almacen_id = _scope_report_filters(db, current_user, sucursal_id, almacen_id)
    if desde > hasta:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="'desde' no puede ser mayor que 'hasta'")
    top_n = max(1, min(100, top_n))

    start_utc, _ = _local_day_to_utc_range(desde)
    _, end_utc = _local_day_to_utc_range(hasta)

    q = (
        db.query(
            Venta.cliente_id.label('cliente_id'),
            func.coalesce(Cliente.nombre_completo, 'Consumidor Final').label('cliente_nombre'),
            Cliente.nit.label('cliente_documento'),
            Cliente.telefono.label('cliente_telefono'),
            func.count(Venta.id).label('ventas_count'),
            func.coalesce(func.sum(Venta.total), 0).label('total_bs'),
            func.max(Venta.creado_en).label('ultima_compra'),
        )
        .select_from(Venta)
        .outerjoin(Cliente, Venta.cliente_id == Cliente.id)
        .filter(Venta.anulada == False)
        .filter(Venta.creado_en >= start_utc)
        .filter(Venta.creado_en < end_utc)
    )
    if almacen_id:
        q = q.filter(Venta.almacen_id == almacen_id)
    elif sucursal_id:
        q = q.join(Almacen, Venta.almacen_id == Almacen.id).filter(Almacen.sucursal_id == sucursal_id)

    rows = (
        q.group_by(Venta.cliente_id, Cliente.nombre_completo, Cliente.nit, Cliente.telefono)
        .order_by(func.sum(Venta.total).desc())
        .limit(top_n)
        .all()
    )

    out = []
    for r in rows:
        ventas_count = int(r.ventas_count or 0)
        total = float(r.total_bs or 0)
        out.append(report_schemas.TopClienteRow(
            cliente_id=r.cliente_id,
            cliente_nombre=r.cliente_nombre,
            cliente_documento=r.cliente_documento,
            cliente_telefono=r.cliente_telefono,
            ventas_count=ventas_count,
            total_bs=round(total, 2),
            ticket_promedio_bs=round(total / ventas_count, 2) if ventas_count else 0,
            ultima_compra=utc_to_local_date(r.ultima_compra) if r.ultima_compra else None,
        ))

    return report_schemas.ReporteTopClientesResponse(desde=desde, hasta=hasta, rows=out)


@router.get("/top-proveedores-ventas", response_model=report_schemas.ReporteTopProveedoresVentasResponse)
def reporte_top_proveedores_ventas(
    desde: date,
    hasta: date,
    sucursal_id: Optional[UUID] = None,
    almacen_id: Optional[UUID] = None,
    top_n: int = 20,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["reportes"], "No autorizado: reportes")
    sucursal_id, almacen_id = _scope_report_filters(db, current_user, sucursal_id, almacen_id)
    if desde > hasta:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="'desde' no puede ser mayor que 'hasta'")
    top_n = max(1, min(100, top_n))

    start_utc, _ = _local_day_to_utc_range(desde)
    _, end_utc = _local_day_to_utc_range(hasta)

    q = (
        db.query(
            Proveedor.id.label('proveedor_id'),
            Proveedor.nombre.label('proveedor_nombre'),
            func.coalesce(func.sum(DetalleVenta.cantidad), 0).label('unidades_total'),
            func.coalesce(func.sum(DetalleVenta.subtotal), 0).label('ventas_bs'),
            func.coalesce(func.sum((DetalleVenta.precio_unitario - DetalleVenta.costo_unitario) * DetalleVenta.cantidad), 0).label('ganancia_bs'),
        )
        .select_from(DetalleVenta)
        .join(Venta, DetalleVenta.venta_id == Venta.id)
        .join(Producto, DetalleVenta.producto_id == Producto.id)
        .join(Proveedor, Producto.proveedor_id == Proveedor.id)
        .filter(Venta.anulada == False)
        .filter(Venta.creado_en >= start_utc)
        .filter(Venta.creado_en < end_utc)
    )
    if almacen_id:
        q = q.filter(Venta.almacen_id == almacen_id)
    elif sucursal_id:
        q = q.join(Almacen, Venta.almacen_id == Almacen.id).filter(Almacen.sucursal_id == sucursal_id)

    rows = (
        q.group_by(Proveedor.id, Proveedor.nombre)
        .order_by(func.sum(DetalleVenta.subtotal).desc())
        .limit(top_n)
        .all()
    )

    out = []
    for r in rows:
        ventas = float(r.ventas_bs or 0)
        ganancia = float(r.ganancia_bs or 0)
        out.append(report_schemas.TopProveedorVentaRow(
            proveedor_id=r.proveedor_id,
            proveedor_nombre=r.proveedor_nombre,
            unidades_total=float(r.unidades_total or 0),
            ventas_bs=round(ventas, 2),
            ganancia_bs=round(ganancia, 2),
            margen_pct=round((ganancia / ventas * 100), 1) if ventas else 0,
        ))

    return report_schemas.ReporteTopProveedoresVentasResponse(desde=desde, hasta=hasta, rows=out)


@router.get("/ventas-anuladas", response_model=report_schemas.ReporteVentasAnuladasResponse)
def reporte_ventas_anuladas(
    desde: date,
    hasta: date,
    sucursal_id: Optional[UUID] = None,
    almacen_id: Optional[UUID] = None,
    top_n: int = 100,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["reportes"], "No autorizado: reportes")
    if desde > hasta:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="'desde' no puede ser mayor que 'hasta'")
    almacen_ids = _scoped_almacen_ids(db, current_user, sucursal_id, almacen_id)
    if not almacen_ids:
        return report_schemas.ReporteVentasAnuladasResponse(desde=desde, hasta=hasta, rows=[])
    top_n = max(1, min(500, top_n))
    start_utc, _ = _local_day_to_utc_range(desde)
    _, end_utc = _local_day_to_utc_range(hasta)

    anulador = aliased(Usuario)
    rows = (
        db.query(Venta, Cliente, Usuario, anulador)
        .outerjoin(Cliente, Venta.cliente_id == Cliente.id)
        .join(Usuario, Venta.usuario_id == Usuario.id)
        .outerjoin(anulador, Venta.anulada_por == anulador.id)
        .filter(Venta.anulada == True)
        .filter(Venta.anulada_en >= start_utc)
        .filter(Venta.anulada_en < end_utc)
        .filter(Venta.almacen_id.in_(almacen_ids))
        .order_by(Venta.anulada_en.desc())
        .limit(top_n)
        .all()
    )
    out = [
        report_schemas.VentaAnuladaRow(
            venta_id=v.id,
            numero_nota=v.numero_nota,
            creado_en=utc_to_local_date(v.creado_en) if v.creado_en else desde,
            anulada_en=utc_to_local_date(v.anulada_en) if v.anulada_en else None,
            cliente_nombre=c.nombre_completo if c else 'Consumidor Final',
            vendedor_nombre=u.nombre_completo or u.nombre_usuario,
            anulador_nombre=(a.nombre_completo or a.nombre_usuario) if a else None,
            motivo=v.anulada_motivo,
            metodo_pago=v.metodo_pago,
            total_bs=float(v.total or 0),
        )
        for v, c, u, a in rows
    ]
    return report_schemas.ReporteVentasAnuladasResponse(desde=desde, hasta=hasta, rows=out)


@router.get("/productos-sin-rotacion", response_model=report_schemas.ReporteProductosSinRotacionResponse)
def reporte_productos_sin_rotacion(
    desde: date,
    hasta: date,
    sucursal_id: Optional[UUID] = None,
    almacen_id: Optional[UUID] = None,
    top_n: int = 100,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["reportes"], "No autorizado: reportes")
    if desde > hasta:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="'desde' no puede ser mayor que 'hasta'")
    almacen_ids = _scoped_almacen_ids(db, current_user, sucursal_id, almacen_id)
    if not almacen_ids:
        return report_schemas.ReporteProductosSinRotacionResponse(desde=desde, hasta=hasta, rows=[])
    top_n = max(1, min(500, top_n))
    start_utc, _ = _local_day_to_utc_range(desde)
    _, end_utc = _local_day_to_utc_range(hasta)

    rows = db.execute(text("""
        SELECT p.id AS producto_id, p.codigo AS producto_codigo, p.nombre AS producto_nombre,
               c.nombre AS categoria_nombre, pr.nombre AS proveedor_nombre,
               COALESCE(SUM(s.cantidad), 0) AS stock_total,
               p.precio_venta AS precio_venta,
               COALESCE(SUM(s.cantidad), 0) * p.precio_venta AS valor_stock_bs
        FROM productos p
        JOIN stock s ON s.producto_id = p.id
        LEFT JOIN categorias c ON c.id = p.categoria_id
        LEFT JOIN proveedores pr ON pr.id = p.proveedor_id
        WHERE p.esta_activo = TRUE
          AND p.controlar_stock = TRUE
          AND COALESCE(c.tipo_uso, '') <> 'preparado'
          AND s.almacen_id = ANY(:almacen_ids)
          AND NOT EXISTS (
              SELECT 1
              FROM detalle_ventas dv
              JOIN ventas v ON v.id = dv.venta_id
              WHERE dv.producto_id = p.id
                AND v.anulada = FALSE
                AND v.creado_en >= :start
                AND v.creado_en < :end
                AND v.almacen_id = ANY(:almacen_ids)
          )
        GROUP BY p.id, p.codigo, p.nombre, c.nombre, pr.nombre, p.precio_venta
        HAVING COALESCE(SUM(s.cantidad), 0) > 0
        ORDER BY valor_stock_bs DESC
        LIMIT :top_n
    """), {"almacen_ids": almacen_ids, "start": start_utc, "end": end_utc, "top_n": top_n}).mappings().all()
    out = [report_schemas.ProductoSinRotacionRow(**{**r, "stock_total": float(r["stock_total"] or 0), "precio_venta": float(r["precio_venta"] or 0), "valor_stock_bs": float(r["valor_stock_bs"] or 0)}) for r in rows]
    return report_schemas.ReporteProductosSinRotacionResponse(desde=desde, hasta=hasta, rows=out)


@router.get("/clientes-inactivos", response_model=report_schemas.ReporteClientesInactivosResponse)
def reporte_clientes_inactivos(
    desde: date,
    hasta: date,
    sucursal_id: Optional[UUID] = None,
    almacen_id: Optional[UUID] = None,
    top_n: int = 100,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["reportes"], "No autorizado: reportes")
    if desde > hasta:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="'desde' no puede ser mayor que 'hasta'")
    almacen_ids = _scoped_almacen_ids(db, current_user, sucursal_id, almacen_id)
    if not almacen_ids:
        return report_schemas.ReporteClientesInactivosResponse(desde=desde, hasta=hasta, rows=[])
    top_n = max(1, min(500, top_n))
    start_utc, _ = _local_day_to_utc_range(desde)
    _, end_utc = _local_day_to_utc_range(hasta)

    rows = db.execute(text("""
        SELECT c.id AS cliente_id, c.nombre_completo AS cliente_nombre, c.nit AS cliente_documento,
               c.telefono AS cliente_telefono, MAX(v.creado_en) AS ultima_compra,
               COUNT(v.id) AS compras_historicas, COALESCE(SUM(v.total), 0) AS total_historico_bs
        FROM clientes c
        JOIN ventas v ON v.cliente_id = c.id
        WHERE c.esta_activo = TRUE
          AND v.anulada = FALSE
          AND v.creado_en < :start
          AND v.almacen_id = ANY(:almacen_ids)
          AND NOT EXISTS (
              SELECT 1 FROM ventas vx
              WHERE vx.cliente_id = c.id
                AND vx.anulada = FALSE
                AND vx.creado_en >= :start
                AND vx.creado_en < :end
                AND vx.almacen_id = ANY(:almacen_ids)
          )
        GROUP BY c.id, c.nombre_completo, c.nit, c.telefono
        ORDER BY ultima_compra ASC
        LIMIT :top_n
    """), {"almacen_ids": almacen_ids, "start": start_utc, "end": end_utc, "top_n": top_n}).mappings().all()
    out = []
    for r in rows:
        ultima = utc_to_local_date(r["ultima_compra"]) if r["ultima_compra"] else None
        out.append(report_schemas.ClienteInactivoRow(
            cliente_id=r["cliente_id"],
            cliente_nombre=r["cliente_nombre"],
            cliente_documento=r["cliente_documento"],
            cliente_telefono=r["cliente_telefono"],
            ultima_compra=ultima,
            dias_inactivo=(hasta - ultima).days if ultima else None,
            compras_historicas=int(r["compras_historicas"] or 0),
            total_historico_bs=float(r["total_historico_bs"] or 0),
        ))
    return report_schemas.ReporteClientesInactivosResponse(desde=desde, hasta=hasta, rows=out)


@router.get("/vendedores", response_model=report_schemas.ReporteVendedoresResponse)
def reporte_vendedores(
    desde: date,
    hasta: date,
    sucursal_id: Optional[UUID] = None,
    almacen_id: Optional[UUID] = None,
    top_n: int = 50,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["reportes"], "No autorizado: reportes")
    if desde > hasta:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="'desde' no puede ser mayor que 'hasta'")
    almacen_ids = _scoped_almacen_ids(db, current_user, sucursal_id, almacen_id)
    if not almacen_ids:
        return report_schemas.ReporteVendedoresResponse(desde=desde, hasta=hasta, rows=[])
    top_n = max(1, min(200, top_n))
    start_utc, _ = _local_day_to_utc_range(desde)
    _, end_utc = _local_day_to_utc_range(hasta)

    rows = db.execute(text("""
        WITH sale_profit AS (
            SELECT v.id, v.usuario_id, v.total,
                   COALESCE(SUM((dv.precio_unitario - dv.costo_unitario) * dv.cantidad), 0) AS ganancia
            FROM ventas v
            JOIN detalle_ventas dv ON dv.venta_id = v.id
            WHERE v.anulada = FALSE
              AND v.creado_en >= :start
              AND v.creado_en < :end
              AND v.almacen_id = ANY(:almacen_ids)
            GROUP BY v.id, v.usuario_id, v.total
        )
        SELECT u.id AS vendedor_id, COALESCE(u.nombre_completo, u.nombre_usuario) AS vendedor_nombre,
               COUNT(sp.id) AS tickets, COALESCE(SUM(sp.total), 0) AS ventas_bs,
               COALESCE(SUM(sp.ganancia), 0) AS ganancia_bs
        FROM sale_profit sp
        JOIN usuarios u ON u.id = sp.usuario_id
        GROUP BY u.id, u.nombre_completo, u.nombre_usuario
        ORDER BY ventas_bs DESC
        LIMIT :top_n
    """), {"almacen_ids": almacen_ids, "start": start_utc, "end": end_utc, "top_n": top_n}).mappings().all()
    out = []
    for r in rows:
        tickets = int(r["tickets"] or 0)
        ventas = float(r["ventas_bs"] or 0)
        ganancia = float(r["ganancia_bs"] or 0)
        out.append(report_schemas.VendedorRendimientoRow(
            vendedor_id=r["vendedor_id"], vendedor_nombre=r["vendedor_nombre"], tickets=tickets,
            ventas_bs=round(ventas, 2), ganancia_bs=round(ganancia, 2),
            ticket_promedio_bs=round(ventas / tickets, 2) if tickets else 0,
            margen_pct=round((ganancia / ventas * 100), 1) if ventas else 0,
        ))
    return report_schemas.ReporteVendedoresResponse(desde=desde, hasta=hasta, rows=out)


@router.get("/descuentos", response_model=report_schemas.ReporteDescuentosResponse)
def reporte_descuentos(
    desde: date,
    hasta: date,
    sucursal_id: Optional[UUID] = None,
    almacen_id: Optional[UUID] = None,
    top_n: int = 100,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["reportes"], "No autorizado: reportes")
    if desde > hasta:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="'desde' no puede ser mayor que 'hasta'")
    almacen_ids = _scoped_almacen_ids(db, current_user, sucursal_id, almacen_id)
    if not almacen_ids:
        return report_schemas.ReporteDescuentosResponse(desde=desde, hasta=hasta, rows=[])
    top_n = max(1, min(500, top_n))
    start_utc, _ = _local_day_to_utc_range(desde)
    _, end_utc = _local_day_to_utc_range(hasta)
    rows = (
        db.query(Venta, Cliente, Usuario)
        .outerjoin(Cliente, Venta.cliente_id == Cliente.id)
        .join(Usuario, Venta.usuario_id == Usuario.id)
        .filter(Venta.anulada == False)
        .filter(Venta.creado_en >= start_utc)
        .filter(Venta.creado_en < end_utc)
        .filter(Venta.almacen_id.in_(almacen_ids))
        .filter(Venta.descuento > 0)
        .order_by(Venta.descuento.desc())
        .limit(top_n)
        .all()
    )
    out = [report_schemas.DescuentoVentaRow(
        venta_id=v.id, numero_nota=v.numero_nota, creado_en=utc_to_local_date(v.creado_en) if v.creado_en else desde,
        cliente_nombre=c.nombre_completo if c else 'Consumidor Final', vendedor_nombre=u.nombre_completo or u.nombre_usuario,
        total_bs=float(v.total or 0), descuento_bs=float(v.descuento or 0), descuento_tipo=v.descuento_tipo, metodo_pago=v.metodo_pago,
    ) for v, c, u in rows]
    return report_schemas.ReporteDescuentosResponse(desde=desde, hasta=hasta, rows=out)


@router.get("/rentabilidad-categorias", response_model=report_schemas.ReporteRentabilidadCategoriasResponse)
def reporte_rentabilidad_categorias(
    desde: date,
    hasta: date,
    sucursal_id: Optional[UUID] = None,
    almacen_id: Optional[UUID] = None,
    top_n: int = 100,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["reportes"], "No autorizado: reportes")
    if desde > hasta:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="'desde' no puede ser mayor que 'hasta'")
    almacen_ids = _scoped_almacen_ids(db, current_user, sucursal_id, almacen_id)
    if not almacen_ids:
        return report_schemas.ReporteRentabilidadCategoriasResponse(desde=desde, hasta=hasta, rows=[])
    top_n = max(1, min(200, top_n))
    start_utc, _ = _local_day_to_utc_range(desde)
    _, end_utc = _local_day_to_utc_range(hasta)
    rows = db.execute(text("""
        SELECT c.id AS categoria_id, COALESCE(c.nombre, '(Sin categoria)') AS categoria_nombre,
               COALESCE(SUM(dv.cantidad), 0) AS unidades_total,
               COALESCE(SUM(dv.subtotal), 0) AS ventas_bs,
               COALESCE(SUM(dv.costo_unitario * dv.cantidad), 0) AS costo_bs,
               COALESCE(SUM((dv.precio_unitario - dv.costo_unitario) * dv.cantidad), 0) AS ganancia_bs
        FROM detalle_ventas dv
        JOIN ventas v ON v.id = dv.venta_id
        JOIN productos p ON p.id = dv.producto_id
        LEFT JOIN categorias c ON c.id = p.categoria_id
        WHERE v.anulada = FALSE
          AND v.creado_en >= :start
          AND v.creado_en < :end
          AND v.almacen_id = ANY(:almacen_ids)
        GROUP BY c.id, c.nombre
        ORDER BY ganancia_bs DESC
        LIMIT :top_n
    """), {"almacen_ids": almacen_ids, "start": start_utc, "end": end_utc, "top_n": top_n}).mappings().all()
    out = []
    for r in rows:
        ventas = float(r["ventas_bs"] or 0)
        ganancia = float(r["ganancia_bs"] or 0)
        out.append(report_schemas.RentabilidadCategoriaRow(
            categoria_id=r["categoria_id"], categoria_nombre=r["categoria_nombre"],
            unidades_total=float(r["unidades_total"] or 0), ventas_bs=round(ventas, 2),
            costo_bs=float(r["costo_bs"] or 0), ganancia_bs=round(ganancia, 2),
            margen_pct=round((ganancia / ventas * 100), 1) if ventas else 0,
        ))
    return report_schemas.ReporteRentabilidadCategoriasResponse(desde=desde, hasta=hasta, rows=out)


@router.get("/stock-critico", response_model=report_schemas.ReporteStockCriticoResponse)
def reporte_stock_critico(
    sucursal_id: Optional[UUID] = None,
    almacen_id: Optional[UUID] = None,
    top_n: int = 200,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["reportes"], "No autorizado: reportes")
    sucursal_id, almacen_id = _scope_report_filters(db, current_user, sucursal_id, almacen_id)
    top_n = max(1, min(500, top_n))
    q = (
        db.query(Producto, Stock, Almacen, Sucursal, Categoria)
        .join(Stock, Stock.producto_id == Producto.id)
        .join(Almacen, Stock.almacen_id == Almacen.id)
        .join(Sucursal, Almacen.sucursal_id == Sucursal.id)
        .outerjoin(Categoria, Producto.categoria_id == Categoria.id)
        .filter(Producto.esta_activo == True)
        .filter(Producto.controlar_stock == True)
        .filter(Producto.stock_minimo > 0)
        .filter(Stock.cantidad <= Producto.stock_minimo)
        .filter(or_(Stock.alerta_ignorada == False, Stock.alerta_ignorada.is_(None)))
        .filter(or_(Categoria.tipo_uso != 'preparado', Categoria.tipo_uso.is_(None)))
        .filter(Almacen.esta_activo == True)
    )
    if almacen_id:
        q = q.filter(Almacen.id == almacen_id)
    elif sucursal_id:
        q = q.filter(Sucursal.id == sucursal_id)
    rows = q.order_by(Stock.cantidad.asc()).limit(top_n).all()
    out = []
    for producto, stock, almacen, sucursal, categoria in rows:
        cantidad = float(stock.cantidad or 0)
        minimo = float(producto.stock_minimo or 0)
        out.append(report_schemas.StockCriticoRow(
            producto_id=producto.id,
            producto_codigo=producto.codigo,
            producto_nombre=producto.nombre,
            categoria_nombre=categoria.nombre if categoria else None,
            almacen_nombre=almacen.nombre,
            sucursal_nombre=sucursal.nombre,
            stock=cantidad,
            stock_minimo=minimo,
            faltante=round(max(minimo - cantidad, 0), 3),
            estado='agotado' if cantidad <= 0 else 'critico',
        ))
    return report_schemas.ReporteStockCriticoResponse(rows=out)


@router.get("/devoluciones", response_model=report_schemas.ReporteDevolucionesResponse)
def reporte_devoluciones(
    desde: date,
    hasta: date,
    sucursal_id: Optional[UUID] = None,
    almacen_id: Optional[UUID] = None,
    top_n: int = 200,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["reportes"], "No autorizado: reportes")
    if desde > hasta:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="'desde' no puede ser mayor que 'hasta'")
    almacen_ids = _scoped_almacen_ids(db, current_user, sucursal_id, almacen_id)
    if not almacen_ids:
        return report_schemas.ReporteDevolucionesResponse(desde=desde, hasta=hasta, rows=[])
    top_n = max(1, min(500, top_n))
    start_utc, _ = _local_day_to_utc_range(desde)
    _, end_utc = _local_day_to_utc_range(hasta)
    rows = (
        db.query(Devolucion, Venta, Cliente, Usuario)
        .join(Venta, Devolucion.venta_id == Venta.id)
        .outerjoin(Cliente, Venta.cliente_id == Cliente.id)
        .join(Usuario, Devolucion.usuario_id == Usuario.id)
        .filter(Devolucion.anulada == False)
        .filter(Devolucion.creado_en >= start_utc)
        .filter(Devolucion.creado_en < end_utc)
        .filter(Venta.almacen_id.in_(almacen_ids))
        .order_by(Devolucion.creado_en.desc())
        .limit(top_n)
        .all()
    )
    out = [report_schemas.DevolucionRow(
        devolucion_id=d.id,
        numero_nota=d.numero_nota,
        venta_numero_nota=v.numero_nota if v else None,
        creado_en=utc_to_local_date(d.creado_en) if d.creado_en else desde,
        cliente_nombre=c.nombre_completo if c else 'Consumidor Final',
        usuario_nombre=u.nombre_completo or u.nombre_usuario,
        motivo=d.motivo,
        tipo_reembolso=d.tipo_reembolso,
        total_bs=float(d.total or 0),
    ) for d, v, c, u in rows]
    return report_schemas.ReporteDevolucionesResponse(desde=desde, hasta=hasta, rows=out)


@router.get("/delivery", response_model=report_schemas.ReporteDeliveryResponse)
def reporte_delivery(
    desde: date,
    hasta: date,
    sucursal_id: Optional[UUID] = None,
    almacen_id: Optional[UUID] = None,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["reportes"], "No autorizado: reportes")
    if desde > hasta:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="'desde' no puede ser mayor que 'hasta'")
    sucursal_id, almacen_id = _scope_report_filters(db, current_user, sucursal_id, almacen_id)
    start_utc, _ = _local_day_to_utc_range(desde)
    _, end_utc = _local_day_to_utc_range(hasta)
    q = (
        db.query(
            DeliveryProforma.estado_delivery.label('estado_delivery'),
            func.count(DeliveryProforma.id).label('proformas_count'),
            func.coalesce(func.sum(DeliveryProforma.total), 0).label('total_bs'),
            func.coalesce(func.sum(DeliveryProforma.monto_a_cobrar), 0).label('monto_a_cobrar_bs'),
            func.coalesce(func.sum(DeliveryProforma.monto_cobrado), 0).label('monto_cobrado_bs'),
            func.count(DeliveryProforma.venta_id).label('convertidas_count'),
        )
        .filter(DeliveryProforma.creado_en >= start_utc)
        .filter(DeliveryProforma.creado_en < end_utc)
    )
    if almacen_id:
        q = q.filter(DeliveryProforma.almacen_id == almacen_id)
    elif sucursal_id:
        q = q.filter(DeliveryProforma.sucursal_id == sucursal_id)
    rows = q.group_by(DeliveryProforma.estado_delivery).order_by(func.count(DeliveryProforma.id).desc()).all()
    out = [report_schemas.DeliveryResumenRow(
        estado_delivery=r.estado_delivery or 'sin_estado',
        proformas_count=int(r.proformas_count or 0),
        total_bs=float(r.total_bs or 0),
        monto_a_cobrar_bs=float(r.monto_a_cobrar_bs or 0),
        monto_cobrado_bs=float(r.monto_cobrado_bs or 0),
        convertidas_count=int(r.convertidas_count or 0),
    ) for r in rows]
    return report_schemas.ReporteDeliveryResponse(desde=desde, hasta=hasta, rows=out)


@router.get("/solicitudes", response_model=report_schemas.ReporteSolicitudesResponse)
def reporte_solicitudes(
    desde: date,
    hasta: date,
    sucursal_id: Optional[UUID] = None,
    top_n: int = 200,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["reportes"], "No autorizado: reportes")
    if desde > hasta:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="'desde' no puede ser mayor que 'hasta'")
    if not is_admin(current_user):
        if sucursal_id:
            assert_sucursal_access(current_user, sucursal_id)
        sucursal_id = require_user_sucursal(current_user)
    top_n = max(1, min(500, top_n))
    start_utc, _ = _local_day_to_utc_range(desde)
    _, end_utc = _local_day_to_utc_range(hasta)
    q = (
        db.query(
            func.coalesce(Solicitud.modulo, 'general').label('modulo'),
            Solicitud.estado.label('estado'),
            Solicitud.prioridad.label('prioridad'),
            func.count(Solicitud.id).label('solicitudes_count'),
            func.sum(case((Solicitud.resuelto_en.isnot(None), 1), else_=0)).label('resueltas_count'),
        )
        .filter(Solicitud.creado_en >= start_utc)
        .filter(Solicitud.creado_en < end_utc)
    )
    if sucursal_id:
        q = q.filter(Solicitud.sucursal_id == sucursal_id)
    rows = q.group_by(Solicitud.modulo, Solicitud.estado, Solicitud.prioridad).order_by(func.count(Solicitud.id).desc()).limit(top_n).all()
    out = [report_schemas.SolicitudResumenRow(
        modulo=r.modulo,
        estado=r.estado,
        prioridad=r.prioridad,
        solicitudes_count=int(r.solicitudes_count or 0),
        resueltas_count=int(r.resueltas_count or 0),
    ) for r in rows]
    return report_schemas.ReporteSolicitudesResponse(desde=desde, hasta=hasta, rows=out)


@router.get("/metodos-pago", response_model=report_schemas.ReporteMetodosPagoResponse)
def reporte_metodos_pago(
    desde: date,
    hasta: date,
    sucursal_id: Optional[UUID] = None,
    almacen_id: Optional[UUID] = None,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["reportes"], "No autorizado: reportes")
    if desde > hasta:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="'desde' no puede ser mayor que 'hasta'")
    almacen_ids = _scoped_almacen_ids(db, current_user, sucursal_id, almacen_id)
    if not almacen_ids:
        return report_schemas.ReporteMetodosPagoResponse(desde=desde, hasta=hasta, rows=[])
    start_utc, _ = _local_day_to_utc_range(desde)
    _, end_utc = _local_day_to_utc_range(hasta)
    rows = (
        db.query(
            func.coalesce(Venta.metodo_pago, 'sin_metodo').label('metodo_pago'),
            func.count(Venta.id).label('ventas_count'),
            func.coalesce(func.sum(Venta.total), 0).label('total_bs'),
        )
        .filter(Venta.anulada == False)
        .filter(Venta.creado_en >= start_utc)
        .filter(Venta.creado_en < end_utc)
        .filter(Venta.almacen_id.in_(almacen_ids))
        .group_by(Venta.metodo_pago)
        .order_by(func.sum(Venta.total).desc())
        .all()
    )
    out = []
    for r in rows:
        count = int(r.ventas_count or 0)
        total = float(r.total_bs or 0)
        out.append(report_schemas.MetodoPagoRow(
            metodo_pago=r.metodo_pago,
            ventas_count=count,
            total_bs=round(total, 2),
            ticket_promedio_bs=round(total / count, 2) if count else 0,
        ))
    return report_schemas.ReporteMetodosPagoResponse(desde=desde, hasta=hasta, rows=out)

@router.get("/ventas")
def reporte_ventas(
    sucursal_id: Optional[UUID] = None,
    desde: Optional[datetime] = None,
    hasta: Optional[datetime] = None,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_any_perm(current_user, ["reportes"], "No autorizado: reportes")
    if not is_admin(current_user):
        if sucursal_id:
            assert_sucursal_access(current_user, sucursal_id)
        sucursal_id = require_user_sucursal(current_user)
    query = db.query(Venta)
    if sucursal_id:
        query = query.join(Almacen, Venta.almacen_id == Almacen.id).filter(Almacen.sucursal_id == sucursal_id)
    if desde:
        query = query.filter(Venta.creado_en >= desde)
    if hasta:
        query = query.filter(Venta.creado_en < hasta)
    
    ventas = query.all()
    total = sum(v.total for v in ventas)
    return {
        "total_ventas": len(ventas),
        "monto_total": total,
        "ventas": ventas
    }

@router.get("/stock/bajo")
def reporte_stock_bajo(
    minimo: Decimal = Decimal("10"),
    sucursal_id: Optional[UUID] = None,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_any_perm(current_user, ["reportes"], "No autorizado: reportes")
    if not is_admin(current_user):
        if sucursal_id:
            assert_sucursal_access(current_user, sucursal_id)
        sucursal_id = require_user_sucursal(current_user)
    query = db.query(Stock).join(Producto).outerjoin(Categoria, Producto.categoria_id == Categoria.id).filter(
        Producto.esta_activo == True,
        Producto.controlar_stock == True,
        Producto.stock_minimo > 0,
        or_(Stock.alerta_ignorada == False, Stock.alerta_ignorada.is_(None)),
        or_(Categoria.tipo_uso != 'preparado', Categoria.tipo_uso.is_(None)),
    )
    if sucursal_id:
        query = query.join(Almacen, Stock.almacen_id == Almacen.id).filter(Almacen.sucursal_id == sucursal_id)
    query = query.filter(Stock.cantidad < minimo)
    return query.all()

@router.get("/caja/{sesion_id}")
def reporte_corte_caja(
    sesion_id: UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_any_perm(current_user, ["reportes"], "No autorizado: reportes")
    sesion = assert_sesion_caja_access(db, current_user, sesion_id)
    
    query = db.query(Venta).filter(
        Venta.sesion_caja_id == sesion.id,
        Venta.anulada == False,
        Venta.creado_en >= sesion.apertura_en
    )
    
    if sesion.cierre_en is not None:
        query = query.filter(Venta.creado_en < sesion.cierre_en)
    
    ventas = query.all()
    total_ventas = sum(v.total for v in ventas)
    diferencia = (sesion.monto_real or Decimal("0")) - (sesion.monto_apertura + total_ventas)
    
    return {
        "sesion_id": str(sesion_id),
        "apertura": sesion.monto_apertura,
        "ventas": total_ventas,
        "monto_real": sesion.monto_real,
        "diferencia": diferencia,
        "num_ventas": len(ventas)
    }
