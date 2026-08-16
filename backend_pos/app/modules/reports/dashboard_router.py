from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_, text
from sqlalchemy.orm import Session
from datetime import datetime, timedelta
from cachetools import TTLCache
from threading import Lock
import json

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.scope import assert_cuenta_admin_access, is_admin, is_superadmin, require_user_cuenta_admin, require_user_sucursal
from app.core.timezone import TZ, local_day_to_utc_range, utc_now
from app.modules.auth.models import Usuario
from app.modules.inventory.models import Sucursal
from app.modules.inventory.models import Stock, Producto, Almacen, Categoria
from app.modules.sales.models import SesionCaja, Venta, MovimientoCaja

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])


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

_cache = TTLCache(maxsize=20, ttl=300)
_cache_lock = Lock()


def _get_period_range(period: str) -> tuple[datetime, datetime]:
    now_local = datetime.now(TZ)
    today = now_local.date()
    if period == "today":
        start_date = today
    elif period == "week":
        start_date = today - timedelta(days=today.weekday())
    elif period == "month":
        start_date = today.replace(day=1)
    elif period == "year":
        start_date = today.replace(month=1, day=1)
    else:
        start_date = today.replace(day=1)
    start, _ = local_day_to_utc_range(start_date)
    return start, utc_now()


def _get_prev_period_range(period: str) -> tuple[datetime, datetime]:
    now_local = datetime.now(TZ)
    today = now_local.date()
    if period == "today":
        prev_start, prev_end_exclusive = local_day_to_utc_range(today - timedelta(days=1))
    elif period == "week":
        current_week_start = today - timedelta(days=today.weekday())
        prev_start, _ = local_day_to_utc_range(current_week_start - timedelta(days=7))
        prev_end_exclusive, _ = local_day_to_utc_range(current_week_start)
    elif period == "month":
        current_month_start = today.replace(day=1)
        prev_month_last = current_month_start - timedelta(days=1)
        prev_start, _ = local_day_to_utc_range(prev_month_last.replace(day=1))
        prev_end_exclusive, _ = local_day_to_utc_range(current_month_start)
    elif period == "year":
        current_year_start = today.replace(month=1, day=1)
        prev_start, _ = local_day_to_utc_range(current_year_start.replace(year=current_year_start.year - 1))
        prev_end_exclusive, _ = local_day_to_utc_range(current_year_start)
    else:
        current_month_start = today.replace(day=1)
        prev_month_last = current_month_start - timedelta(days=1)
        prev_start, _ = local_day_to_utc_range(prev_month_last.replace(day=1))
        prev_end_exclusive, _ = local_day_to_utc_range(current_month_start)
    return prev_start, prev_end_exclusive


def _parse_custom_range(desde: str | None, hasta: str | None) -> tuple[datetime | None, datetime | None]:
    if not desde or not hasta:
        return None, None
    try:
        start, _ = local_day_to_utc_range(desde)
        _, end_exclusive = local_day_to_utc_range(hasta)
        return start, end_exclusive
    except ValueError:
        return None, None


def _format_dashboard_period_label(period_value, group_unit: str) -> str:
    if isinstance(period_value, str):
        dt = datetime.fromisoformat(period_value.replace("Z", "+00:00"))
    else:
        dt = period_value
    if group_unit in {"day", "week"}:
        return dt.strftime("%d/%m")
    return dt.strftime("%m/%Y")


DASHBOARD_QUERY = """
WITH
current_sales AS (
    SELECT
        COALESCE(SUM(v.total), 0) AS total,
        COUNT(v.id) AS tickets
    FROM ventas v
    WHERE v.anulada = FALSE
      AND v.creado_en >= :start
      AND v.creado_en < :end
      AND v.almacen_id = ANY(:almacen_ids)
),
prev_sales AS (
    SELECT
        COALESCE(SUM(v.total), 0) AS total,
        COUNT(v.id) AS tickets
    FROM ventas v
    WHERE v.anulada = FALSE
      AND v.creado_en >= :prev_start
      AND v.creado_en < :prev_end
      AND v.almacen_id = ANY(:almacen_ids)
),
current_profit AS (
    SELECT COALESCE(SUM((dv.precio_unitario - dv.costo_unitario) * dv.cantidad), 0) AS profit
    FROM detalle_ventas dv
    JOIN ventas v ON dv.venta_id = v.id
    WHERE v.anulada = FALSE
      AND v.creado_en >= :start
      AND v.creado_en < :end
      AND v.almacen_id = ANY(:almacen_ids)
),
estante_profit AS (
    SELECT COALESCE(SUM(
        CASE
            WHEN cat.tipo_uso = 'preparado'
                THEN 0
            ELSE (dv.precio_unitario - dv.costo_unitario) * dv.cantidad
        END
    ), 0) AS profit
    FROM detalle_ventas dv
    JOIN ventas v ON dv.venta_id = v.id
    JOIN productos p ON dv.producto_id = p.id
    LEFT JOIN categorias cat ON p.categoria_id = cat.id
    WHERE v.anulada = FALSE
      AND v.creado_en >= :start
      AND v.creado_en < :end
      AND v.almacen_id = ANY(:almacen_ids)
),
prev_profit AS (
    SELECT COALESCE(SUM((dv.precio_unitario - dv.costo_unitario) * dv.cantidad), 0) AS profit
    FROM detalle_ventas dv
    JOIN ventas v ON dv.venta_id = v.id
    WHERE v.anulada = FALSE
      AND v.creado_en >= :prev_start
      AND v.creado_en < :prev_end
      AND v.almacen_id = ANY(:almacen_ids)
),
preparados_count AS (
    SELECT COUNT(DISTINCT dv.venta_id) AS count
    FROM detalle_ventas dv
    JOIN ventas v ON dv.venta_id = v.id
    JOIN productos p ON dv.producto_id = p.id
    LEFT JOIN categorias cat ON p.categoria_id = cat.id
    WHERE v.anulada = FALSE
      AND v.creado_en >= :start
      AND v.creado_en < :end
      AND v.almacen_id = ANY(:almacen_ids)
      AND cat.tipo_uso = 'preparado'
),
trend AS (
    SELECT
        period,
        COALESCE(SUM(sale_total), 0) AS sales,
        COALESCE(SUM(profit), 0) AS profit,
        COUNT(*) AS tickets,
        COALESCE(SUM(prepared_sales), 0) AS prepared_sales
    FROM (
        SELECT
            date_trunc(:group_unit, v.creado_en AT TIME ZONE 'UTC' AT TIME ZONE 'America/La_Paz') AS period,
            v.id,
            MAX(v.total) AS sale_total,
            COALESCE(SUM((dv.precio_unitario - dv.costo_unitario) * dv.cantidad), 0) AS profit,
            COALESCE(SUM(CASE WHEN cat.tipo_uso = 'preparado' THEN dv.subtotal ELSE 0 END), 0) AS prepared_sales
        FROM ventas v
        JOIN detalle_ventas dv ON dv.venta_id = v.id
        JOIN productos p ON dv.producto_id = p.id
        LEFT JOIN categorias cat ON p.categoria_id = cat.id
        WHERE v.anulada = FALSE
          AND v.creado_en >= :start
          AND v.creado_en < :end
          AND v.almacen_id = ANY(:almacen_ids)
        GROUP BY date_trunc(:group_unit, v.creado_en AT TIME ZONE 'UTC' AT TIME ZONE 'America/La_Paz'), v.id
    ) sale_periods
    GROUP BY period
    ORDER BY period
),
prev_trend AS (
    SELECT
        period,
        COALESCE(SUM(sale_total), 0) AS sales,
        COALESCE(SUM(profit), 0) AS profit,
        COUNT(*) AS tickets,
        COALESCE(SUM(prepared_sales), 0) AS prepared_sales
    FROM (
        SELECT
            date_trunc(:group_unit, v.creado_en AT TIME ZONE 'UTC' AT TIME ZONE 'America/La_Paz') AS period,
            v.id,
            MAX(v.total) AS sale_total,
            COALESCE(SUM((dv.precio_unitario - dv.costo_unitario) * dv.cantidad), 0) AS profit,
            COALESCE(SUM(CASE WHEN cat.tipo_uso = 'preparado' THEN dv.subtotal ELSE 0 END), 0) AS prepared_sales
        FROM ventas v
        JOIN detalle_ventas dv ON dv.venta_id = v.id
        JOIN productos p ON dv.producto_id = p.id
        LEFT JOIN categorias cat ON p.categoria_id = cat.id
        WHERE v.anulada = FALSE
          AND v.creado_en >= :prev_start
          AND v.creado_en < :prev_end
          AND v.almacen_id = ANY(:almacen_ids)
        GROUP BY date_trunc(:group_unit, v.creado_en AT TIME ZONE 'UTC' AT TIME ZONE 'America/La_Paz'), v.id
    ) sale_periods
    GROUP BY period
    ORDER BY period
),
doughnut AS (
    SELECT
        COALESCE(SUM(CASE WHEN cat.tipo_uso = 'preparado' THEN dv.subtotal ELSE 0 END), 0) AS preparados_total,
        COALESCE(SUM(CASE WHEN COALESCE(cat.tipo_uso, '') <> 'preparado' THEN dv.subtotal ELSE 0 END), 0) AS estante_total
    FROM detalle_ventas dv
    JOIN ventas v ON dv.venta_id = v.id
    JOIN productos p ON dv.producto_id = p.id
    LEFT JOIN categorias cat ON p.categoria_id = cat.id
    WHERE v.anulada = FALSE
      AND v.creado_en >= :start
      AND v.creado_en < :end
      AND v.almacen_id = ANY(:almacen_ids)
),
top_clientes AS (
    SELECT
        c.nombre_completo,
        COUNT(v.id) AS notas_venta,
        COALESCE(SUM(v.total), 0) AS volumen
    FROM clientes c
    JOIN ventas v ON v.cliente_id = c.id
    WHERE v.anulada = FALSE
      AND v.creado_en >= :start
      AND v.creado_en < :end
      AND v.almacen_id = ANY(:almacen_ids)
    GROUP BY c.id, c.nombre_completo
    ORDER BY volumen DESC
    LIMIT 5
),
top_prod AS (
    SELECT
        p.nombre,
        COALESCE(SUM(dv.cantidad), 0) AS unidades,
        COALESCE(SUM((dv.precio_unitario - dv.costo_unitario) * dv.cantidad), 0) AS ganancia
    FROM productos p
    JOIN detalle_ventas dv ON dv.producto_id = p.id
    JOIN ventas v ON dv.venta_id = v.id
    WHERE v.anulada = FALSE
      AND v.creado_en >= :start
      AND v.creado_en < :end
      AND v.almacen_id = ANY(:almacen_ids)
    GROUP BY p.id, p.nombre
),
top_prov AS (
    SELECT
        pr.nombre,
        COALESCE(SUM(dv.subtotal), 0) AS volumen,
        COALESCE(SUM((dv.precio_unitario - dv.costo_unitario) * dv.cantidad), 0) AS ganancia
    FROM proveedores pr
    JOIN productos p ON p.proveedor_id = pr.id
    JOIN detalle_ventas dv ON dv.producto_id = p.id
    JOIN ventas v ON dv.venta_id = v.id
    WHERE v.anulada = FALSE
      AND v.creado_en >= :start
      AND v.creado_en < :end
      AND v.almacen_id = ANY(:almacen_ids)
    GROUP BY pr.id, pr.nombre
),
six_month AS (
    SELECT
        date_trunc('month', v.creado_en AT TIME ZONE 'UTC' AT TIME ZONE 'America/La_Paz') AS month,
        COALESCE(SUM(v.total), 0) AS total
    FROM ventas v
    WHERE v.anulada = FALSE
      AND v.creado_en >= :six_month_start
      AND v.creado_en < :now
      AND v.almacen_id = ANY(:almacen_ids)
    GROUP BY date_trunc('month', v.creado_en AT TIME ZONE 'UTC' AT TIME ZONE 'America/La_Paz')
    ORDER BY month
)
SELECT json_build_object(
    'current_sales', (SELECT total FROM current_sales),
    'current_tickets', (SELECT tickets FROM current_sales),
    'prev_sales', (SELECT total FROM prev_sales),
    'prev_tickets', (SELECT tickets FROM prev_sales),
    'current_profit', (SELECT profit FROM current_profit),
    'estante_profit', (SELECT profit FROM estante_profit),
    'prev_profit', (SELECT profit FROM prev_profit),
    'preparados_count', (SELECT count FROM preparados_count),
    'trend', COALESCE((SELECT json_agg(json_build_object('period', period, 'sales', sales, 'profit', profit, 'tickets', tickets, 'prepared_sales', prepared_sales) ORDER BY period) FROM trend), '[]'::json),
    'prev_trend', COALESCE((SELECT json_agg(json_build_object('period', period, 'sales', sales, 'profit', profit, 'tickets', tickets, 'prepared_sales', prepared_sales) ORDER BY period) FROM prev_trend), '[]'::json),
    'doughnut_preparados', (SELECT preparados_total FROM doughnut),
    'doughnut_estante', (SELECT estante_total FROM doughnut),
    'top_clientes', COALESCE((SELECT json_agg(json_build_object('nombre_completo', nombre_completo, 'notas_venta', notas_venta, 'volumen', volumen)) FROM top_clientes), '[]'::json),
    'top_prod', COALESCE((SELECT json_agg(json_build_object('nombre', nombre, 'unidades', unidades, 'ganancia', ganancia) ORDER BY unidades DESC) FROM top_prod), '[]'::json),
    'top_prov', COALESCE((SELECT json_agg(json_build_object('nombre', nombre, 'volumen', volumen, 'ganancia', ganancia) ORDER BY volumen DESC) FROM top_prov), '[]'::json),
    'six_month', COALESCE((SELECT json_agg(json_build_object('month', month, 'total', total) ORDER BY month) FROM six_month), '[]'::json)
)::text AS result
"""


@router.get("")
def get_dashboard(
    period: str = Query("month", pattern="^(today|week|month|year)$"),
    desde: str | None = Query(default=None),
    hasta: str | None = Query(default=None),
    sucursal_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["dashboard"], "No autorizado: dashboard")
    es_admin = is_admin(current_user) or is_superadmin(current_user)
    custom_start, custom_end = _parse_custom_range(desde, hasta)
    if custom_start and custom_end:
        start, end = custom_start, custom_end
        duration = end - start
        prev_end = start - timedelta(seconds=1)
        prev_start = prev_end - duration
        duration_days = max(1, duration.days + 1)
        if duration_days <= 14:
            group_unit = 'day'
        elif duration_days <= 120:
            group_unit = 'week'
        else:
            group_unit = 'month'
    else:
        start, end = _get_period_range(period)
        prev_start, prev_end = _get_prev_period_range(period)

        group_unit = {"today": "day", "week": "day", "month": "week", "year": "month"}[period]

    selected_sucursal_id = None
    if is_superadmin(current_user):
        selected_sucursal_id = sucursal_id
    elif is_admin(current_user):
        selected_sucursal_id = sucursal_id
        if selected_sucursal_id:
            sucursal = db.query(Sucursal).filter(Sucursal.id == selected_sucursal_id).first()
            if not sucursal:
                from fastapi import HTTPException
                raise HTTPException(status_code=404, detail="Sucursal no encontrada")
            assert_cuenta_admin_access(current_user, sucursal.cuenta_admin_id)
    else:
        selected_sucursal_id = str(require_user_sucursal(current_user))

    if selected_sucursal_id:
        almacenes = db.query(Almacen).filter(
            Almacen.sucursal_id == selected_sucursal_id,
            Almacen.esta_activo == True,
        ).all()
        almacen_ids = [a.id for a in almacenes]
    else:
        query_almacenes = db.query(Almacen).filter(Almacen.esta_activo == True)
        if not is_superadmin(current_user):
            query_almacenes = query_almacenes.filter(Almacen.cuenta_admin_id == require_user_cuenta_admin(current_user))
        almacenes = query_almacenes.all()
        almacen_ids = [a.id for a in almacenes]

    if not almacen_ids:
        return _empty_response()

    sucursal_row = None
    sucursal_meta = None
    if selected_sucursal_id:
        sucursal_row = db.query(Sucursal).filter(Sucursal.id == selected_sucursal_id).first()
        if sucursal_row and sucursal_row.meta_ganancia:
            sucursal_meta = float(sucursal_row.meta_ganancia)

    # NOTE: evitamos retornar cache aqui porque el dashboard incluye valores editables
    # (meta/penalizacion) y el UI espera reflejar cambios inmediatamente.

    now = utc_now()
    six_month_month = now.month - 5
    six_month_year = now.year
    while six_month_month < 1:
        six_month_month += 12
        six_month_year -= 1
    six_month_start = datetime(six_month_year, six_month_month, 1)

    params = {
        "start": start,
        "end": end,
        "prev_start": prev_start,
        "prev_end": prev_end,
        "almacen_ids": almacen_ids,
        "group_unit": group_unit,
        "six_month_start": six_month_start,
        "now": now,
    }

    result_json = db.execute(text(DASHBOARD_QUERY), params).scalar()
    data = json.loads(result_json)

    current_sales = float(data["current_sales"])
    current_tickets = data["current_tickets"]
    prev_sales = float(data["prev_sales"])
    prev_tickets = data["prev_tickets"]
    current_profit = float(data["current_profit"])
    estante_profit = float(data.get("estante_profit") or 0)
    prev_profit = float(data["prev_profit"])
    preparados_count = data["preparados_count"]

    variation_percent = round(((current_sales - prev_sales) / prev_sales * 100) if prev_sales else 0, 1)
    ticket_change = round(((current_tickets - prev_tickets) / prev_tickets * 100), 1) if prev_tickets else 0

    trend_data = []
    for t in data["trend"]:
        trend_data.append({
            "day": _format_dashboard_period_label(t["period"], group_unit),
            "sales": float(t["sales"]),
            "ganancia": float(t["profit"]),
        })

    doughnut_estante = float(data["doughnut_estante"])
    doughnut_preparados = float(data["doughnut_preparados"])

    if doughnut_preparados <= 0:
        doughnut_estante = current_sales
        doughnut_preparados = 0

    # Penalizacion fija para estimar ganancia de productos categorizados como preparados.
    penal_pct = 30.0

    ganancia_preparados_est = round(doughnut_preparados * (1 - (penal_pct / 100.0)), 2)
    ganancia_estante = float(estante_profit)
    ganancia_total_ajustada = round(ganancia_estante + ganancia_preparados_est, 2)

    margin_pct = round((ganancia_total_ajustada / current_sales * 100), 1) if current_sales else 0
    profit_change = round(((ganancia_total_ajustada - prev_profit) / prev_profit * 100), 1) if prev_profit else 0

    total_cat = doughnut_estante + doughnut_preparados
    doughnut_data = {
        "estante": {"value": doughnut_estante, "percent": round((doughnut_estante / total_cat * 100), 1) if total_cat else 0},
        "preparados": {"value": doughnut_preparados, "percent": round((doughnut_preparados / total_cat * 100), 1) if total_cat else 0},
    }

    top_clientes = []
    for i, row in enumerate(data["top_clientes"]):
        vol = float(row["volumen"])
        top_clientes.append({
            "position": i + 1,
            "name": row["nombre_completo"],
            "notasVenta": row["notas_venta"],
            "volumen": vol,
            "percentage": round((vol / current_sales * 100), 1) if current_sales else 0,
            "color": ["warn", "primary", "accent", "warn", "primary"][i],
        })

    prod_vol = data["top_prod"]
    max_vol = float(prod_vol[0]["unidades"]) if prod_vol else 1
    top_products_volumen = [
        {"name": r["nombre"], "unidades": float(r["unidades"]), "ganancia": float(r["ganancia"]),
         "percentage": round((float(r["unidades"]) / max_vol * 100), 1)}
        for r in prod_vol[:5]
    ]

    prod_gan = sorted(prod_vol, key=lambda x: float(x["ganancia"]), reverse=True)
    max_gan = float(prod_gan[0]["ganancia"]) if prod_gan else 1
    top_products_ganancia = [
        {"name": r["nombre"], "unidades": float(r["unidades"]), "ganancia": float(r["ganancia"]),
         "percentage": round((float(r["ganancia"]) / max_gan * 100), 1)}
        for r in prod_gan[:5]
    ]

    prov_vol = data["top_prov"]
    max_prov_vol = float(prov_vol[0]["volumen"]) if prov_vol else 1
    top_proveedores_volumen = [
        {"name": r["nombre"], "volumen": float(r["volumen"]), "ganancia": float(r["ganancia"]),
         "percentage": round((float(r["volumen"]) / max_prov_vol * 100), 1)}
        for r in prov_vol[:5]
    ]

    prov_gan = sorted(prov_vol, key=lambda x: float(x["ganancia"]), reverse=True)
    max_prov_gan = float(prov_gan[0]["ganancia"]) if prov_gan else 1
    top_proveedores_ganancia = [
        {"name": r["nombre"], "volumen": float(r["volumen"]), "ganancia": float(r["ganancia"]),
         "percentage": round((float(r["ganancia"]) / max_prov_gan * 100), 1)}
        for r in prov_gan[:5]
    ]

    total_prov_vol = sum(float(r["volumen"]) for r in prov_vol)
    top_proveedores = [
        {"name": r["nombre"], "percentage": round((float(r["volumen"]) / total_prov_vol * 100), 1) if total_prov_vol else 0}
        for r in prov_vol[:5]
    ]

    six_month_lookup = {}
    for r in data["six_month"]:
        month_str = r["month"]
        if month_str:
            if isinstance(month_str, str):
                dt = datetime.fromisoformat(month_str.replace("Z", "+00:00"))
            else:
                dt = month_str
            six_month_lookup[(dt.year, dt.month)] = float(r["total"])

    six_month_data = []
    for i in range(5, -1, -1):
        m = now.month - i
        y = now.year
        while m < 1:
            m += 12
            y -= 1
        six_month_data.append(six_month_lookup.get((y, m), 0.0))

    meta_ganancia = sucursal_meta or round(current_sales * 0.4, 2)
    cumplimiento = round((ganancia_total_ajustada / meta_ganancia * 100), 1) if meta_ganancia else 0

    stock_visible_filter = or_(Stock.alerta_ignorada == False, Stock.alerta_ignorada.is_(None))
    producto_estante_filter = or_(Categoria.tipo_uso != 'preparado', Categoria.tipo_uso.is_(None))

    stock_critico = db.query(Stock).join(Producto, Producto.id == Stock.producto_id).outerjoin(Categoria, Producto.categoria_id == Categoria.id).filter(
        Stock.almacen_id.in_(almacen_ids),
        Producto.controlar_stock == True,
        producto_estante_filter,
        Producto.stock_minimo > 0,
        stock_visible_filter,
        Stock.cantidad > 0,
        Stock.cantidad <= Producto.stock_minimo,
        Producto.esta_activo == True,
    ).count()

    agotados = db.query(Stock).join(Producto, Producto.id == Stock.producto_id).outerjoin(Categoria, Producto.categoria_id == Categoria.id).filter(
        Stock.almacen_id.in_(almacen_ids),
        Producto.controlar_stock == True,
        producto_estante_filter,
        Producto.stock_minimo > 0,
        stock_visible_filter,
        Stock.cantidad <= 0,
        Producto.esta_activo == True,
    ).count()

    if selected_sucursal_id:
        caja_abierta = db.query(SesionCaja).filter(
            SesionCaja.sucursal_id == selected_sucursal_id,
            SesionCaja.usuario_id == current_user.id,
            SesionCaja.estado == 'abierta'
        ).first()
    else:
        caja_abierta = db.query(SesionCaja).filter(
            SesionCaja.usuario_id == current_user.id,
            SesionCaja.estado == 'abierta'
        ).first()

    efectivo_esperado = 0.0
    ingresos_efectivo = 0.0
    total_ventas_sesion = 0
    if caja_abierta:
        ventas_sesion = db.query(Venta).filter(
            Venta.sesion_caja_id == caja_abierta.id,
            Venta.anulada == False,
        ).all()
        movimientos_sesion = db.query(MovimientoCaja).filter(
            MovimientoCaja.sesion_caja_id == caja_abierta.id
        ).all()
        ingresos_efectivo = float(sum(v.total for v in ventas_sesion if v.metodo_pago == 'efectivo'))
        ingresos_manuales = float(sum(m.monto for m in movimientos_sesion if m.tipo == 'ingreso'))
        egresos = float(sum(m.monto for m in movimientos_sesion if m.tipo == 'egreso'))
        efectivo_esperado = float(caja_abierta.monto_apertura) + ingresos_efectivo + ingresos_manuales - egresos
        total_ventas_sesion = len(ventas_sesion)

    anuladas_recientes = db.query(Venta).filter(
        Venta.anulada == True,
        Venta.anulada_en.isnot(None),
        Venta.anulada_en >= start,
        Venta.anulada_en < end,
        Venta.almacen_id.in_(almacen_ids),
    ).count()

    operational_alerts = []
    if not caja_abierta:
        operational_alerts.append({
            'icon': 'point_of_sale',
            'title': 'Caja cerrada',
            'detail': 'No hay una sesión de caja abierta para la sucursal actual.',
            'tone': 'danger',
        })
    if agotados > 0:
        operational_alerts.append({
            'icon': 'remove_shopping_cart',
            'title': 'Productos agotados',
            'detail': f'{agotados} producto(s) sin stock requieren reposición.',
            'tone': 'danger',
        })
    if stock_critico > 0:
        operational_alerts.append({
            'icon': 'warning_amber',
            'title': 'Stock crítico',
            'detail': f'{stock_critico} producto(s) están por debajo del mínimo.',
            'tone': 'warn',
        })
    if anuladas_recientes > 0:
        operational_alerts.append({
            'icon': 'cancel',
            'title': 'Ventas anuladas',
            'detail': f'{anuladas_recientes} venta(s) anuladas en el período actual.',
            'tone': 'info',
        })

    critical_products = []
    crit_rows = db.query(Producto, Stock).join(Stock, Stock.producto_id == Producto.id).outerjoin(Categoria, Producto.categoria_id == Categoria.id).filter(
        Stock.almacen_id.in_(almacen_ids),
        Producto.controlar_stock == True,
        producto_estante_filter,
        Producto.esta_activo == True,
        Producto.stock_minimo > 0,
        stock_visible_filter,
        Stock.cantidad <= Producto.stock_minimo,
    ).order_by(Stock.cantidad.asc()).limit(5).all()
    for producto, stock in crit_rows:
        critical_products.append({
            'producto': producto.nombre,
            'codigo': producto.codigo,
            'stock': float(stock.cantidad),
            'min': float(producto.stock_minimo or 0),
            'estado': 'agotado' if float(stock.cantidad) <= 0 else 'critico',
        })

    vendidos_rows = db.execute(text("""
        SELECT DISTINCT dv.producto_id
        FROM detalle_ventas dv
        JOIN ventas v ON dv.venta_id = v.id
        WHERE v.anulada = FALSE
          AND v.creado_en >= :start
          AND v.creado_en < :end
          AND v.almacen_id = ANY(:almacen_ids)
    """), {"start": start, "end": end, "almacen_ids": almacen_ids}).fetchall()
    vendidos_set = {str(r[0]) for r in vendidos_rows}

    no_rotation_products = []
    no_rot_rows = db.query(Producto, Stock).join(Stock, Stock.producto_id == Producto.id).outerjoin(Categoria, Producto.categoria_id == Categoria.id).filter(
        Stock.almacen_id.in_(almacen_ids),
        Producto.controlar_stock == True,
        producto_estante_filter,
        Producto.esta_activo == True,
        Stock.cantidad > 0,
    ).all()
    for producto, stock in no_rot_rows:
        if str(producto.id) not in vendidos_set:
            no_rotation_products.append({
                'producto': producto.nombre,
                'codigo': producto.codigo,
                'stock': float(stock.cantidad),
            })
    no_rotation_products = sorted(no_rotation_products, key=lambda x: x['stock'], reverse=True)[:5]

    recent_events = []
    recent_movs = db.query(MovimientoCaja).join(SesionCaja, SesionCaja.id == MovimientoCaja.sesion_caja_id)
    if selected_sucursal_id:
        recent_movs = recent_movs.filter(SesionCaja.sucursal_id == selected_sucursal_id)
    recent_movs = recent_movs.filter(
        MovimientoCaja.created_at >= start,
        MovimientoCaja.created_at < end,
    ).order_by(MovimientoCaja.created_at.desc()).limit(3).all()
    for mov in recent_movs:
        recent_events.append({
            'tipo': mov.tipo,
            'titulo': 'Movimiento de caja',
            'detalle': f'{mov.tipo.title()} de Bs {float(mov.monto):.2f} - {mov.concepto}',
            'fecha': mov.created_at.isoformat() if mov.created_at else None,
        })

    recent_anuladas = db.query(Venta).filter(
        Venta.anulada == True,
        Venta.anulada_en.isnot(None),
        Venta.anulada_en >= start,
        Venta.anulada_en < end,
        Venta.almacen_id.in_(almacen_ids),
    ).order_by(Venta.anulada_en.desc()).limit(3).all()
    for venta in recent_anuladas:
        recent_events.append({
            'tipo': 'anulacion',
            'titulo': f'Venta anulada #{venta.numero_nota}',
            'detalle': venta.anulada_motivo or 'Sin motivo registrado',
            'fecha': venta.anulada_en.isoformat() if venta.anulada_en else None,
        })
    recent_events = recent_events[:5]

    branch_scope = db.query(Sucursal).filter(Sucursal.esta_activo == True)
    if not es_admin and current_user.sucursal_id:
        branch_scope = branch_scope.filter(Sucursal.id == current_user.sucursal_id)
    sucursales_perf = branch_scope.all()
    branch_performance = []
    for suc in sucursales_perf:
        branch_almacenes = db.query(Almacen).filter(
            Almacen.sucursal_id == suc.id,
            Almacen.esta_activo == True,
        ).all()
        branch_almacen_ids = [a.id for a in branch_almacenes]
        if not branch_almacen_ids:
            branch_performance.append({
                'sucursalId': str(suc.id),
                'sucursalNombre': suc.nombre,
                'ventas': 0.0,
                'ganancia': 0.0,
            })
            continue
        branch_sales = db.query(Venta).filter(
            Venta.anulada == False,
            Venta.creado_en >= start,
            Venta.creado_en < end,
            Venta.almacen_id.in_(branch_almacen_ids),
        ).all()
        branch_ventas_total = float(sum(v.total for v in branch_sales))
        branch_profit = db.execute(text("""
            SELECT COALESCE(SUM((dv.precio_unitario - dv.costo_unitario) * dv.cantidad), 0)
            FROM detalle_ventas dv
            JOIN ventas v ON dv.venta_id = v.id
            WHERE v.anulada = FALSE
              AND v.creado_en >= :start
              AND v.creado_en < :end
              AND v.almacen_id = ANY(:almacen_ids)
        """), {"start": start, "end": end, "almacen_ids": branch_almacen_ids}).scalar() or 0
        branch_performance.append({
            'sucursalId': str(suc.id),
            'sucursalNombre': suc.nombre,
            'ventas': branch_ventas_total,
            'ganancia': float(branch_profit),
        })

    kpi_cards = [
        {"label": "Ventas totales", "value": current_sales, "change": variation_percent, "isPositive": current_sales >= prev_sales, "icon": "trending_up", "currency": True},
        {"label": "Ganancia (ajustada)", "value": ganancia_total_ajustada, "change": profit_change, "isPositive": ganancia_total_ajustada >= prev_profit, "icon": "trending_up", "currency": True, "subtext": f"Margen: {margin_pct}% | Prep. penal {penal_pct}%"},
        {"label": "Notas de venta", "value": current_tickets, "change": ticket_change, "isPositive": current_tickets >= prev_tickets, "icon": "receipt_long", "currency": False},
        {"label": "Preparados realizados", "value": preparados_count, "change": 0, "isPositive": True, "icon": "palette", "currency": False},
    ]

    result = {
        "kpiCards": kpi_cards,
        "trendData": trend_data,
        "prevTrendData": [
            {
                "day": _format_dashboard_period_label(t["period"], group_unit),
                "sales": float(t["sales"]),
                "ganancia": float(t["profit"]),
            }
            for t in data.get("prev_trend", [])
        ],
        "topClientes": top_clientes,
        "doughnutData": doughnut_data,
        "marginPercent": margin_pct,
        "topProveedores": top_proveedores,
        "topProductsVolumen": top_products_volumen,
        "topProductsGanancia": top_products_ganancia,
        "topProveedoresVolumen": top_proveedores_volumen,
        "topProveedoresGanancia": top_proveedores_ganancia,
        "prevSales": prev_sales,
        "prevTickets": prev_tickets,
        "currentSales": current_sales,
        "currentTickets": current_tickets,
        "variationPercent": variation_percent,
        "gananciaActual": ganancia_total_ajustada,
        "gananciaActualRaw": current_profit,
        "ventasPreparados": doughnut_preparados,
        "ventasEstante": doughnut_estante,
        "gananciaPreparadosEst": ganancia_preparados_est,
        "gananciaEstante": ganancia_estante,
        "penalizacionPreparadosPct": penal_pct,
        "metaGanancia": float(meta_ganancia),
        "cumplimiento": cumplimiento,
        "sixMonthData": six_month_data,
        "operationalAlerts": operational_alerts,
        "criticalProducts": critical_products,
        "noRotationProducts": no_rotation_products,
        "cashStatus": {
            "abierta": bool(caja_abierta),
            "efectivoEsperado": efectivo_esperado,
            "ingresosEfectivo": ingresos_efectivo,
            "totalVentas": total_ventas_sesion,
        },
        "recentEvents": recent_events,
        "branchPerformance": branch_performance,
    }

    return result


def _empty_response():
    return {
        "kpiCards": [
            {"label": "Ventas totales", "value": 0, "change": 0, "isPositive": True, "icon": "trending_up", "currency": True},
            {"label": "Ganancia real neto", "value": 0, "change": 0, "isPositive": True, "icon": "trending_up", "currency": True, "subtext": "Margen: 0%"},
            {"label": "Notas de venta", "value": 0, "change": 0, "isPositive": True, "icon": "receipt_long", "currency": False},
            {"label": "Preparados realizados", "value": 0, "change": 0, "isPositive": True, "icon": "palette", "currency": False},
        ],
        "trendData": [],
        "prevTrendData": [],
        "topClientes": [],
        "doughnutData": {"estante": {"value": 0, "percent": 0}, "preparados": {"value": 0, "percent": 0}},
        "marginPercent": 0,
        "topProveedores": [],
        "topProductsVolumen": [],
        "topProductsGanancia": [],
        "topProveedoresVolumen": [],
        "topProveedoresGanancia": [],
        "prevSales": 0,
        "prevTickets": 0,
        "currentSales": 0,
        "currentTickets": 0,
        "variationPercent": 0,
        "gananciaActual": 0,
        "gananciaActualRaw": 0,
        "ventasPreparados": 0,
        "ventasEstante": 0,
        "gananciaPreparadosEst": 0,
        "gananciaEstante": 0,
        "penalizacionPreparadosPct": 30.0,
        "metaGanancia": 0,
        "cumplimiento": 0,
        "sixMonthData": [0, 0, 0, 0, 0, 0],
        "operationalAlerts": [],
        "criticalProducts": [],
        "noRotationProducts": [],
        "cashStatus": {"abierta": False, "efectivoEsperado": 0, "ingresosEfectivo": 0, "totalVentas": 0},
        "recentEvents": [],
        "branchPerformance": [],
    }
