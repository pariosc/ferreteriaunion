from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session, aliased
from typing import Optional, List
from uuid import UUID
from datetime import date
from sqlalchemy import case, func, or_, text

from app.modules.reports import schemas as report_schemas

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.scope import assert_almacen_access, assert_cuenta_admin_access, assert_sucursal_access, is_admin, is_superadmin, require_user_cuenta_admin, require_user_sucursal
from app.core.timezone import local_day_to_utc_range as _local_day_to_utc_range, local_period_to_dates, utc_to_local_date
from app.modules.interadmin.reservas import stock_reservado
from app.modules.auth.models import Usuario
from app.modules.sales.models import Venta, DetalleVenta, SesionCaja, Cliente, Devolucion, PagoVenta
from app.modules.inventory.models import Stock, Producto, Almacen, Sucursal, MovimientoStock, Categoria, Proveedor
from app.modules.requests.models import Solicitud

router = APIRouter(prefix="/reports", tags=["Reports"])


def _has_any_perm(user: Usuario, required: list[str]) -> bool:
    if user.rol and (user.rol.nombre or '').lower() in {'admin', 'superadmin'}:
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
    if is_superadmin(user):
        return sucursal_id, almacen_id
    if is_admin(user):
        if almacen_id:
            assert_almacen_access(db, user, almacen_id)
        if sucursal_id:
            sucursal = db.query(Sucursal).filter(Sucursal.id == sucursal_id).first()
            if not sucursal:
                from fastapi import HTTPException
                raise HTTPException(status_code=404, detail="Sucursal no encontrada")
            assert_cuenta_admin_access(user, sucursal.cuenta_admin_id)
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
    if not is_superadmin(user):
        q = q.filter(Almacen.cuenta_admin_id == require_user_cuenta_admin(user))
    if almacen_id:
        q = q.filter(Almacen.id == almacen_id)
    elif sucursal_id:
        q = q.filter(Almacen.sucursal_id == sucursal_id)
    return [r[0] for r in q.all()]


def _expand_categoria_ids(db: Session, user: Usuario, categoria_ids: list[UUID]) -> list[UUID]:
    """Expande raíces a sus hijos sin salir del tenant visible del usuario."""
    if not categoria_ids:
        return []
    query = db.query(Categoria).filter(Categoria.id.in_(categoria_ids))
    if not is_superadmin(user):
        query = query.filter(Categoria.cuenta_admin_id == require_user_cuenta_admin(user))
    seleccionadas = query.all()
    expanded = {categoria.id for categoria in seleccionadas}
    raices = [categoria.id for categoria in seleccionadas if categoria.padre_id is None]
    if raices:
        hijos = db.query(Categoria.id).filter(Categoria.padre_id.in_(raices))
        if not is_superadmin(user):
            hijos = hijos.filter(Categoria.cuenta_admin_id == require_user_cuenta_admin(user))
        expanded.update(row[0] for row in hijos.all())
    return list(expanded)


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
    almacen_ids = _scoped_almacen_ids(db, current_user, sucursal_id, almacen_id)
    if not almacen_ids:
        return report_schemas.ReporteProductoClienteResponse(desde=desde, hasta=hasta, productos=producto_ids, rows=[])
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
            func.coalesce(func.sum(func.coalesce(DetalleVenta.cantidad_base, DetalleVenta.cantidad)), 0).label("cantidad_total"),
            func.coalesce(func.sum(func.coalesce(DetalleVenta.cantidad_base, DetalleVenta.cantidad) * Producto.equivalencia_litros), 0).label("litros_total"),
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

    q = q.filter(Venta.almacen_id.in_(almacen_ids))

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
    almacen_ids = _scoped_almacen_ids(db, current_user, sucursal_id, almacen_id)
    if not almacen_ids:
        return report_schemas.ReporteComprasProveedorResponse(desde=desde, hasta=hasta, resumen_total_bs=0, resumen_compras_count=0, por_proveedor=[], top_productos=[])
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

    q = q.filter(MovimientoStock.almacen_id.in_(almacen_ids))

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
    qtp = qtp.filter(MovimientoStock.almacen_id.in_(almacen_ids))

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
    almacen_ids = _scoped_almacen_ids(db, current_user, sucursal_id, almacen_id)
    if not almacen_ids:
        return report_schemas.ReporteMargenProductoResponse(desde=desde, hasta=hasta, rows=[])
    if desde > hasta:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="'desde' no puede ser mayor que 'hasta'")
    top_n = max(1, min(200, top_n))

    start_utc, _ = _local_day_to_utc_range(desde)
    _, end_utc = _local_day_to_utc_range(hasta)

    q = (
        db.query(
            Producto.id.label('producto_id'),
            func.coalesce(func.max(DetalleVenta.producto_codigo_snapshot), Producto.codigo).label('producto_codigo'),
            func.coalesce(func.max(DetalleVenta.producto_nombre_snapshot), Producto.nombre).label('producto_nombre'),
            func.coalesce(func.sum(func.coalesce(DetalleVenta.cantidad_base, DetalleVenta.cantidad)), 0).label('cantidad_total'),
            func.coalesce(func.sum(DetalleVenta.subtotal), 0).label('ventas_bs'),
            func.coalesce(func.sum(DetalleVenta.costo_unitario * func.coalesce(DetalleVenta.cantidad_base, DetalleVenta.cantidad)), 0).label('costo_bs'),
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
    q = q.filter(Venta.almacen_id.in_(almacen_ids))

    rows = (
        q.group_by(Producto.id, Producto.codigo, Producto.nombre)
        .order_by(func.sum(DetalleVenta.subtotal).desc())
        .limit(top_n)
        .all()
    )

    # Devoluciones no anuladas, imputadas a la fecha de la venta: se restan de
    # ventas / costo / unidades por producto para reportar cifras NETAS.
    dev_params = {"s": start_utc, "e": end_utc, "aids": almacen_ids}
    dev_rev = {
        str(row.pid): float(row.rev or 0)
        for row in db.execute(text("""
            SELECT dd.producto_id AS pid, COALESCE(SUM(dd.subtotal), 0) AS rev
            FROM detalle_devoluciones dd
            JOIN devoluciones d ON d.id = dd.devolucion_id
            JOIN ventas v ON v.id = d.venta_id
            WHERE d.anulada = FALSE AND v.anulada = FALSE
              AND v.creado_en >= :s AND v.creado_en < :e AND v.almacen_id = ANY(:aids)
            GROUP BY dd.producto_id
        """), dev_params).fetchall()
    }
    dev_cost, dev_qty = {}, {}
    for row in db.execute(text("""
        SELECT li.producto_id AS pid,
               COALESCE(SUM(dl.cantidad * dl.costo_unitario), 0) AS costo,
               COALESCE(SUM(dl.cantidad), 0) AS qty
        FROM devolucion_lotes dl
        JOIN devoluciones d ON d.id = dl.devolucion_id
        JOIN ventas v ON v.id = d.venta_id
        JOIN lote_items li ON li.id = dl.lote_item_id
        WHERE d.anulada = FALSE AND v.anulada = FALSE
          AND v.creado_en >= :s AND v.creado_en < :e AND v.almacen_id = ANY(:aids)
        GROUP BY li.producto_id
    """), dev_params).fetchall():
        dev_cost[str(row.pid)] = float(row.costo or 0)
        dev_qty[str(row.pid)] = float(row.qty or 0)

    out = []
    for r in rows:
        pid = str(r.producto_id)
        ventas = float(r.ventas_bs or 0) - dev_rev.get(pid, 0.0)
        costo = float(r.costo_bs or 0) - dev_cost.get(pid, 0.0)
        cantidad = float(r.cantidad_total or 0) - dev_qty.get(pid, 0.0)
        gan = ventas - costo
        margen = (gan / ventas * 100) if ventas else 0.0
        out.append(
            report_schemas.MargenProductoRow(
                producto_id=r.producto_id,
                producto_codigo=r.producto_codigo,
                producto_nombre=r.producto_nombre,
                cantidad_total=round(cantidad, 6),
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
    almacen_ids = _scoped_almacen_ids(db, current_user, sucursal_id, almacen_id)
    if not almacen_ids:
        return report_schemas.ReporteTopClientesResponse(desde=desde, hasta=hasta, rows=[])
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
    q = q.filter(Venta.almacen_id.in_(almacen_ids))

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
    almacen_ids = _scoped_almacen_ids(db, current_user, sucursal_id, almacen_id)
    if not almacen_ids:
        return report_schemas.ReporteTopProveedoresVentasResponse(desde=desde, hasta=hasta, rows=[])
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
            func.coalesce(func.sum(func.coalesce(DetalleVenta.cantidad_base, DetalleVenta.cantidad)), 0).label('unidades_total'),
            func.coalesce(func.sum(DetalleVenta.subtotal), 0).label('ventas_bs'),
            func.coalesce(func.sum(DetalleVenta.subtotal - (DetalleVenta.costo_unitario * func.coalesce(DetalleVenta.cantidad_base, DetalleVenta.cantidad))), 0).label('ganancia_bs'),
        )
        .select_from(DetalleVenta)
        .join(Venta, DetalleVenta.venta_id == Venta.id)
        .join(Producto, DetalleVenta.producto_id == Producto.id)
        .join(Proveedor, Producto.proveedor_id == Proveedor.id)
        .filter(Venta.anulada == False)
        .filter(Venta.creado_en >= start_utc)
        .filter(Venta.creado_en < end_utc)
    )
    q = q.filter(Venta.almacen_id.in_(almacen_ids))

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
               COALESCE(SUM(fifo.valor_stock_bs), 0) AS valor_stock_bs
        FROM productos p
        JOIN stock s ON s.producto_id = p.id
        LEFT JOIN categorias c ON c.id = p.categoria_id
        LEFT JOIN proveedores pr ON pr.id = p.proveedor_id
        LEFT JOIN (
            SELECT li.producto_id, l.almacen_id, SUM(li.cantidad_restante * li.costo_unitario) AS valor_stock_bs
            FROM lote_items li
            JOIN lotes l ON l.id = li.lote_id
            WHERE l.almacen_id = ANY(:almacen_ids)
              AND li.cantidad_restante > 0
            GROUP BY li.producto_id, l.almacen_id
        ) fifo ON fifo.producto_id = p.id AND fifo.almacen_id = s.almacen_id
        WHERE p.esta_activo = TRUE
          AND p.controlar_stock = TRUE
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
    desde: Optional[date] = None,
    hasta: Optional[date] = None,
    period: Optional[str] = Query(default=None, pattern="^(today|week|month|year)$"),
    sucursal_id: Optional[UUID] = None,
    almacen_id: Optional[UUID] = None,
    top_n: int = 50,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["reportes"], "No autorizado: reportes")
    from fastapi import HTTPException
    # `period` (semantica de negocio compartida con el dashboard) tiene prioridad
    # sobre desde/hasta explicitos para evitar recalculo divergente en el frontend.
    if period:
        desde, hasta = local_period_to_dates(period)
    if desde is None or hasta is None:
        raise HTTPException(status_code=400, detail="Se requiere 'period' o el par 'desde'/'hasta'")
    if desde > hasta:
        raise HTTPException(status_code=400, detail="'desde' no puede ser mayor que 'hasta'")
    almacen_ids = _scoped_almacen_ids(db, current_user, sucursal_id, almacen_id)
    if not almacen_ids:
        return report_schemas.ReporteVendedoresResponse(desde=desde, hasta=hasta, rows=[])
    top_n = max(1, min(200, top_n))
    start_utc, _ = _local_day_to_utc_range(desde)
    _, end_utc = _local_day_to_utc_range(hasta)

    # ventas_bs / ganancia_bs se reportan NETOS de devoluciones no anuladas
    # (imputadas al vendedor y fecha de la venta), en unidades base -> coherente
    # con el dashboard y /reports/margen-por-producto.
    rows = db.execute(text("""
        WITH sale_profit AS (
            SELECT v.id, v.usuario_id, v.total,
                   COALESCE(SUM(dv.subtotal - (dv.costo_unitario * COALESCE(dv.cantidad_base, dv.cantidad))), 0) AS ganancia_bruta
            FROM ventas v
            JOIN detalle_ventas dv ON dv.venta_id = v.id
            WHERE v.anulada = FALSE
              AND v.creado_en >= :start
              AND v.creado_en < :end
              AND v.almacen_id = ANY(:almacen_ids)
            GROUP BY v.id, v.usuario_id, v.total
        ),
        dev AS (
            SELECT d.venta_id,
                   COALESCE(SUM(d.total), 0) AS refund,
                   COALESCE(SUM((
                       SELECT SUM(dl.cantidad * dl.costo_unitario)
                       FROM devolucion_lotes dl
                       WHERE dl.devolucion_id = d.id
                   )), 0) AS costo_devuelto
            FROM devoluciones d
            JOIN ventas v ON v.id = d.venta_id
            WHERE d.anulada = FALSE AND v.anulada = FALSE
              AND v.creado_en >= :start
              AND v.creado_en < :end
              AND v.almacen_id = ANY(:almacen_ids)
            GROUP BY d.venta_id
        )
        SELECT u.id AS vendedor_id, COALESCE(u.nombre_completo, u.nombre_usuario) AS vendedor_nombre,
               COUNT(sp.id) AS tickets,
               COALESCE(SUM(sp.total - COALESCE(dev.refund, 0)), 0) AS ventas_bs,
               COALESCE(SUM(sp.ganancia_bruta - (COALESCE(dev.refund, 0) - COALESCE(dev.costo_devuelto, 0))), 0) AS ganancia_bs
        FROM sale_profit sp
        JOIN usuarios u ON u.id = sp.usuario_id
        LEFT JOIN dev ON dev.venta_id = sp.id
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
                   COALESCE(SUM(COALESCE(dv.cantidad_base, dv.cantidad)), 0) AS unidades_total,
                   COALESCE(SUM(dv.subtotal), 0) AS ventas_bs,
                   COALESCE(SUM(dv.costo_unitario * COALESCE(dv.cantidad_base, dv.cantidad)), 0) AS costo_bs,
                   COALESCE(SUM(dv.subtotal - (dv.costo_unitario * COALESCE(dv.cantidad_base, dv.cantidad))), 0) AS ganancia_bs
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
    categoria_ids: List[UUID] = Query(default=[]),
    top_n: int = 200,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["reportes"], "No autorizado: reportes")
    almacen_ids = _scoped_almacen_ids(db, current_user, sucursal_id, almacen_id)
    if not almacen_ids:
        return report_schemas.ReporteStockCriticoResponse(rows=[])
    top_n = max(1, min(500, top_n))
    categoria_ids_expandidas = _expand_categoria_ids(db, current_user, categoria_ids)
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
        .filter(Almacen.esta_activo == True)
        .filter(Stock.almacen_id.in_(almacen_ids))
    )
    if categoria_ids:
        q = q.filter(Producto.categoria_id.in_(categoria_ids_expandidas or [UUID(int=0)]))
    rows = q.order_by(Stock.cantidad.asc()).limit(top_n).all()
    out = []
    for producto, stock, almacen, sucursal, categoria in rows:
        cantidad = float(stock.cantidad or 0)
        reservado = float(stock_reservado(db, producto.id, almacen.id) or 0)
        disponible = cantidad - reservado
        minimo = float(producto.stock_minimo or 0)
        out.append(report_schemas.StockCriticoRow(
            producto_id=producto.id,
            producto_codigo=producto.codigo,
            producto_nombre=producto.nombre,
            categoria_nombre=categoria.nombre if categoria else None,
            categoria_padre_id=categoria.padre_id if categoria and categoria.padre else None,
            categoria_padre_nombre=categoria.padre.nombre if categoria and categoria.padre else None,
            almacen_nombre=almacen.nombre,
            sucursal_nombre=sucursal.nombre,
            stock=cantidad,
            reservado=round(reservado, 6),
            disponible=round(disponible, 6),
            stock_minimo=minimo,
            faltante=round(max(minimo - disponible, 0), 3),
            estado='agotado' if disponible <= 0 else 'critico',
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
    if is_superadmin(current_user):
        pass
    elif is_admin(current_user):
        if sucursal_id:
            sucursal = db.query(Sucursal).filter(Sucursal.id == sucursal_id).first()
            if not sucursal:
                from fastapi import HTTPException
                raise HTTPException(status_code=404, detail="Sucursal no encontrada")
            assert_cuenta_admin_access(current_user, sucursal.cuenta_admin_id)
    else:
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
    elif not is_superadmin(current_user):
        q = q.join(Sucursal, Solicitud.sucursal_id == Sucursal.id).filter(Sucursal.cuenta_admin_id == require_user_cuenta_admin(current_user))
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
            func.coalesce(PagoVenta.metodo_pago, 'sin_metodo').label('metodo_pago'),
            func.count(func.distinct(Venta.id)).label('ventas_count'),
            func.coalesce(func.sum(PagoVenta.monto), 0).label('total_bs'),
        )
        .select_from(PagoVenta)
        .join(Venta, Venta.id == PagoVenta.venta_id)
        .filter(Venta.anulada == False)
        .filter(Venta.creado_en >= start_utc)
        .filter(Venta.creado_en < end_utc)
        .filter(Venta.almacen_id.in_(almacen_ids))
        .group_by(PagoVenta.metodo_pago)
        .order_by(func.sum(PagoVenta.monto).desc())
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
