from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from typing import Optional, List
from uuid import UUID
from datetime import datetime, date, timedelta
from decimal import Decimal
from sqlalchemy import func

from app.modules.reports import schemas as report_schemas

from app.core.database import get_db
from app.core.deps import get_current_user
from app.modules.auth.models import Usuario
from app.modules.sales.models import Venta, DetalleVenta, SesionCaja, Cliente
from app.modules.inventory.models import Stock, Producto, Almacen, Sucursal, MovimientoStock, Categoria, Compra, DetalleCompra, Proveedor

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


def _local_day_to_utc_range(d: date):
    # Bolivia (America/La_Paz) is UTC-4. We keep it simple like the other modules.
    start = datetime(d.year, d.month, d.day, 0, 0, 0)
    end = start + timedelta(days=1)
    # Convert local naive to UTC naive by adding 4 hours
    return start + timedelta(hours=4), end + timedelta(hours=4)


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
    if desde > hasta:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="'desde' no puede ser mayor que 'hasta'")
    top_n = max(1, min(50, top_n))

    start_utc, _ = _local_day_to_utc_range(desde)
    _, end_utc = _local_day_to_utc_range(hasta)

    # --- Consumo (preparados: controlar_stock=false) desde ventas ---
    q_consumo = (
        db.query(
            Producto.categoria_id.label("categoria_id"),
            func.coalesce(func.sum(DetalleVenta.cantidad * Producto.equivalencia_litros), 0).label("litros"),
        )
        .select_from(DetalleVenta)
        .join(Venta, DetalleVenta.venta_id == Venta.id)
        .join(Producto, DetalleVenta.producto_id == Producto.id)
        .filter(Venta.anulada == False)
        .filter(Venta.creado_en >= start_utc)
        .filter(Venta.creado_en < end_utc)
        .filter(Producto.controlar_stock == False)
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
            func.coalesce(func.sum(DetalleVenta.cantidad * Producto.equivalencia_litros), 0).label("litros"),
        )
        .select_from(DetalleVenta)
        .join(Venta, DetalleVenta.venta_id == Venta.id)
        .join(Producto, DetalleVenta.producto_id == Producto.id)
        .filter(Venta.anulada == False)
        .filter(Venta.creado_en >= start_utc)
        .filter(Venta.creado_en < end_utc)
        .filter(Producto.controlar_stock == False)
    )
    if categorias_consumo:
        q_consumo_prod = q_consumo_prod.filter(Producto.categoria_id.in_(categorias_consumo))
    if almacen_id:
        q_consumo_prod = q_consumo_prod.filter(Venta.almacen_id == almacen_id)
    elif sucursal_id:
        q_consumo_prod = q_consumo_prod.join(Almacen, Venta.almacen_id == Almacen.id).filter(Almacen.sucursal_id == sucursal_id)
    consumo_top_prod_rows = (
        q_consumo_prod.group_by(Producto.id, Producto.codigo, Producto.nombre)
        .order_by(func.sum(DetalleVenta.cantidad * Producto.equivalencia_litros).desc())
        .limit(top_n)
        .all()
    )

    # --- Salidas (bases: controlar_stock=true) desde movimientos_stock tipo salida ---
    q_salidas = (
        db.query(
            Producto.categoria_id.label("categoria_id"),
            func.coalesce(func.sum(MovimientoStock.cantidad * Producto.equivalencia_litros), 0).label("litros"),
        )
        .select_from(MovimientoStock)
        .join(Producto, MovimientoStock.producto_id == Producto.id)
        .filter(MovimientoStock.tipo == "salida")
        .filter(MovimientoStock.anulado == False)
        .filter(MovimientoStock.creado_en >= start_utc)
        .filter(MovimientoStock.creado_en < end_utc)
        .filter(Producto.controlar_stock == True)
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
            func.coalesce(func.sum(MovimientoStock.cantidad * Producto.equivalencia_litros), 0).label("litros"),
        )
        .select_from(MovimientoStock)
        .join(Producto, MovimientoStock.producto_id == Producto.id)
        .filter(MovimientoStock.tipo == "salida")
        .filter(MovimientoStock.anulado == False)
        .filter(MovimientoStock.creado_en >= start_utc)
        .filter(MovimientoStock.creado_en < end_utc)
        .filter(Producto.controlar_stock == True)
    )
    if categorias_salidas:
        q_salidas_prod = q_salidas_prod.filter(Producto.categoria_id.in_(categorias_salidas))
    if almacen_id:
        q_salidas_prod = q_salidas_prod.filter(MovimientoStock.almacen_id == almacen_id)
    elif sucursal_id:
        q_salidas_prod = q_salidas_prod.join(Almacen, MovimientoStock.almacen_id == Almacen.id).filter(Almacen.sucursal_id == sucursal_id)
    salidas_top_prod_rows = (
        q_salidas_prod.group_by(Producto.id, Producto.codigo, Producto.nombre)
        .order_by(func.sum(MovimientoStock.cantidad * Producto.equivalencia_litros).desc())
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
            db.query(func.coalesce(func.sum(DetalleVenta.cantidad * Producto.equivalencia_litros), 0))
            .select_from(DetalleVenta)
            .join(Venta, DetalleVenta.venta_id == Venta.id)
            .join(Producto, DetalleVenta.producto_id == Producto.id)
            .filter(Venta.anulada == False)
            .filter(Venta.creado_en >= day_start)
            .filter(Venta.creado_en < day_end)
            .filter(Producto.controlar_stock == False)
        )
        if categorias_consumo:
            consumo_day_q = consumo_day_q.filter(Producto.categoria_id.in_(categorias_consumo))
        if almacen_id:
            consumo_day_q = consumo_day_q.filter(Venta.almacen_id == almacen_id)
        elif sucursal_id:
            consumo_day_q = consumo_day_q.join(Almacen, Venta.almacen_id == Almacen.id).filter(Almacen.sucursal_id == sucursal_id)
        consumo_day = float(consumo_day_q.scalar() or 0)

        salidas_day_q = (
            db.query(func.coalesce(func.sum(MovimientoStock.cantidad * Producto.equivalencia_litros), 0))
            .select_from(MovimientoStock)
            .join(Producto, MovimientoStock.producto_id == Producto.id)
            .filter(MovimientoStock.tipo == "salida")
            .filter(MovimientoStock.anulado == False)
            .filter(MovimientoStock.creado_en >= day_start)
            .filter(MovimientoStock.creado_en < day_end)
            .filter(Producto.controlar_stock == True)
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
            func.count(Compra.id).label('compras_count'),
            func.coalesce(func.sum(Compra.total), 0).label('total_bs'),
        )
        .select_from(Compra)
        .join(Proveedor, Compra.proveedor_id == Proveedor.id)
        .filter(Compra.creado_en >= start_utc)
        .filter(Compra.creado_en < end_utc)
    )

    if almacen_id:
        q = q.filter(Compra.almacen_id == almacen_id)
    elif sucursal_id:
        q = q.join(Almacen, Compra.almacen_id == Almacen.id).filter(Almacen.sucursal_id == sucursal_id)

    prov_rows = (
        q.group_by(Proveedor.id, Proveedor.nombre)
        .order_by(func.sum(Compra.total).desc())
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

    # Top productos comprados (por proveedor)
    qtp = (
        db.query(
            Proveedor.id.label('proveedor_id'),
            Producto.id.label('producto_id'),
            Producto.codigo.label('producto_codigo'),
            Producto.nombre.label('producto_nombre'),
            func.coalesce(func.sum(DetalleCompra.cantidad), 0).label('cantidad_total'),
            func.coalesce(func.sum(DetalleCompra.subtotal), 0).label('total_bs'),
        )
        .select_from(DetalleCompra)
        .join(Compra, DetalleCompra.compra_id == Compra.id)
        .join(Proveedor, Compra.proveedor_id == Proveedor.id)
        .join(Producto, DetalleCompra.producto_id == Producto.id)
        .filter(Compra.creado_en >= start_utc)
        .filter(Compra.creado_en < end_utc)
    )
    if almacen_id:
        qtp = qtp.filter(Compra.almacen_id == almacen_id)
    elif sucursal_id:
        qtp = qtp.join(Almacen, Compra.almacen_id == Almacen.id).filter(Almacen.sucursal_id == sucursal_id)

    top_rows = (
        qtp.group_by(Proveedor.id, Producto.id, Producto.codigo, Producto.nombre)
        .order_by(func.sum(DetalleCompra.subtotal).desc())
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

@router.get("/ventas")
def reporte_ventas(
    sucursal_id: Optional[UUID] = None,
    desde: Optional[datetime] = None,
    hasta: Optional[datetime] = None,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    _require_any_perm(current_user, ["reportes"], "No autorizado: reportes")
    query = db.query(Venta)
    if sucursal_id:
        query = query.join(Almacen, Venta.almacen_id == Almacen.id).filter(Almacen.sucursal_id == sucursal_id)
    if desde:
        query = query.filter(Venta.creado_en >= desde)
    if hasta:
        query = query.filter(Venta.creado_en <= hasta)
    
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
    query = db.query(Stock).join(Producto).filter(Producto.esta_activo == True)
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
    sesion = db.query(SesionCaja).filter(SesionCaja.id == sesion_id).first()
    if not sesion:
        return {"error": "Sesión no encontrada"}
    
    query = db.query(Venta).filter(
        Venta.sesion_caja_id == sesion.id,
        Venta.anulada == False,
        Venta.creado_en >= sesion.apertura_en
    )
    
    if sesion.cierre_en is not None:
        query = query.filter(Venta.creado_en <= sesion.cierre_en)
    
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
