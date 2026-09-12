from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_, text, func
from sqlalchemy.orm import Session
from datetime import date, datetime, timedelta
import json

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.scope import assert_cuenta_admin_access, is_admin, is_superadmin, require_user_cuenta_admin, require_user_sucursal
from app.core.timezone import TZ, local_day_to_utc_range, utc_now
from app.modules.auth.models import Usuario
from app.modules.inventory.models import Sucursal
from app.modules.inventory.models import Stock, Producto, Almacen, Categoria
from app.modules.sales.models import SesionCaja, Venta, MovimientoCaja, PagoVenta
from app.modules.sales import crud as sales_crud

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


_MES_ABREV = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]


def _last_six_month_labels(ref: datetime | None = None) -> list[str]:
    ref = ref or datetime.now(TZ)
    labels = []
    for i in range(5, -1, -1):
        m = ref.month - i
        while m < 1:
            m += 12
        labels.append(_MES_ABREV[m - 1])
    return labels


def _format_dashboard_period_label(period_value, group_unit: str) -> str:
    if isinstance(period_value, str):
        dt = datetime.fromisoformat(period_value.replace("Z", "+00:00"))
    else:
        dt = period_value
    if group_unit in {"day", "week"}:
        return dt.strftime("%d/%m")
    return dt.strftime("%m/%Y")


def _ranking_percentage(value, maximum) -> float:
    """Return a safe progress percentage for rankings without positive values."""
    numeric_value = float(value or 0)
    numeric_maximum = float(maximum or 0)
    if numeric_maximum <= 0:
        return 0.0
    return round((max(numeric_value, 0.0) / numeric_maximum) * 100, 1)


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
    SELECT COALESCE(SUM(dv.subtotal - (dv.costo_unitario * COALESCE(dv.cantidad_base, dv.cantidad))), 0) AS profit
    FROM detalle_ventas dv
    JOIN ventas v ON dv.venta_id = v.id
    WHERE v.anulada = FALSE
      AND v.creado_en >= :start
      AND v.creado_en < :end
      AND v.almacen_id = ANY(:almacen_ids)
),
prev_profit AS (
    SELECT COALESCE(SUM(dv.subtotal - (dv.costo_unitario * COALESCE(dv.cantidad_base, dv.cantidad))), 0) AS profit
    FROM detalle_ventas dv
    JOIN ventas v ON dv.venta_id = v.id
    WHERE v.anulada = FALSE
      AND v.creado_en >= :prev_start
      AND v.creado_en < :prev_end
      AND v.almacen_id = ANY(:almacen_ids)
),
current_devoluciones AS (
    SELECT
        COALESCE(SUM(d.total), 0) AS refund,
        COALESCE((
            SELECT SUM(dl.cantidad * dl.costo_unitario)
            FROM devolucion_lotes dl
            JOIN devoluciones d2 ON d2.id = dl.devolucion_id
            JOIN ventas v2 ON v2.id = d2.venta_id
            WHERE d2.anulada = FALSE AND v2.anulada = FALSE
              AND v2.creado_en >= :start AND v2.creado_en < :end
              AND v2.almacen_id = ANY(:almacen_ids)
        ), 0) AS costo_devuelto
    FROM devoluciones d
    JOIN ventas v ON v.id = d.venta_id
    WHERE d.anulada = FALSE AND v.anulada = FALSE
      AND v.creado_en >= :start AND v.creado_en < :end
      AND v.almacen_id = ANY(:almacen_ids)
),
prev_devoluciones AS (
    SELECT
        COALESCE(SUM(d.total), 0) AS refund,
        COALESCE((
            SELECT SUM(dl.cantidad * dl.costo_unitario)
            FROM devolucion_lotes dl
            JOIN devoluciones d2 ON d2.id = dl.devolucion_id
            JOIN ventas v2 ON v2.id = d2.venta_id
            WHERE d2.anulada = FALSE AND v2.anulada = FALSE
              AND v2.creado_en >= :prev_start AND v2.creado_en < :prev_end
              AND v2.almacen_id = ANY(:almacen_ids)
        ), 0) AS costo_devuelto
    FROM devoluciones d
    JOIN ventas v ON v.id = d.venta_id
    WHERE d.anulada = FALSE AND v.anulada = FALSE
      AND v.creado_en >= :prev_start AND v.creado_en < :prev_end
      AND v.almacen_id = ANY(:almacen_ids)
),
trend AS (
    SELECT
        period,
        COALESCE(SUM(sale_total), 0) AS sales,
        COALESCE(SUM(profit), 0) AS profit,
        COUNT(*) AS tickets
    FROM (
        SELECT
            date_trunc(:group_unit, v.creado_en AT TIME ZONE 'UTC' AT TIME ZONE 'America/La_Paz') AS period,
            v.id,
            MAX(v.total) - COALESCE((SELECT SUM(d.total) FROM devoluciones d WHERE d.venta_id = v.id AND d.anulada = FALSE), 0) AS sale_total,
            COALESCE(SUM(dv.subtotal - (dv.costo_unitario * COALESCE(dv.cantidad_base, dv.cantidad))), 0)
              - COALESCE((SELECT SUM(d.total) FROM devoluciones d WHERE d.venta_id = v.id AND d.anulada = FALSE), 0)
              + COALESCE((SELECT SUM(dl.cantidad * dl.costo_unitario) FROM devolucion_lotes dl JOIN devoluciones d ON d.id = dl.devolucion_id WHERE d.venta_id = v.id AND d.anulada = FALSE), 0) AS profit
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
        COUNT(*) AS tickets
    FROM (
        SELECT
            date_trunc(:group_unit, v.creado_en AT TIME ZONE 'UTC' AT TIME ZONE 'America/La_Paz') AS period,
            v.id,
            MAX(v.total) - COALESCE((SELECT SUM(d.total) FROM devoluciones d WHERE d.venta_id = v.id AND d.anulada = FALSE), 0) AS sale_total,
            COALESCE(SUM(dv.subtotal - (dv.costo_unitario * COALESCE(dv.cantidad_base, dv.cantidad))), 0)
              - COALESCE((SELECT SUM(d.total) FROM devoluciones d WHERE d.venta_id = v.id AND d.anulada = FALSE), 0)
              + COALESCE((SELECT SUM(dl.cantidad * dl.costo_unitario) FROM devolucion_lotes dl JOIN devoluciones d ON d.id = dl.devolucion_id WHERE d.venta_id = v.id AND d.anulada = FALSE), 0) AS profit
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
        COALESCE(SUM(COALESCE(dv.cantidad_base, dv.cantidad)), 0) AS unidades,
        COALESCE(SUM(dv.subtotal - (dv.costo_unitario * COALESCE(dv.cantidad_base, dv.cantidad))), 0) AS ganancia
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
        COALESCE(SUM(dv.subtotal - (dv.costo_unitario * COALESCE(dv.cantidad_base, dv.cantidad))), 0) AS ganancia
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
        COALESCE(SUM(v.total - COALESCE((SELECT SUM(d.total) FROM devoluciones d WHERE d.venta_id = v.id AND d.anulada = FALSE), 0)), 0) AS total
    FROM ventas v
    WHERE v.anulada = FALSE
      AND v.creado_en >= :six_month_start
      AND v.creado_en < :now
      AND v.almacen_id = ANY(:almacen_ids)
    GROUP BY date_trunc('month', v.creado_en AT TIME ZONE 'UTC' AT TIME ZONE 'America/La_Paz')
    ORDER BY month
)
-- current_sales / current_profit se reportan NETOS de devoluciones no anuladas
-- (imputadas a la fecha de la venta): ventas -= reembolso; ganancia -= (reembolso - costo devuelto).
SELECT json_build_object(
    'current_sales', (SELECT total FROM current_sales) - (SELECT refund FROM current_devoluciones),
    'current_tickets', (SELECT tickets FROM current_sales),
    'prev_sales', (SELECT total FROM prev_sales) - (SELECT refund FROM prev_devoluciones),
    'prev_tickets', (SELECT tickets FROM prev_sales),
    'current_profit', (SELECT profit FROM current_profit) - ((SELECT refund FROM current_devoluciones) - (SELECT costo_devuelto FROM current_devoluciones)),
    'prev_profit', (SELECT profit FROM prev_profit) - ((SELECT refund FROM prev_devoluciones) - (SELECT costo_devuelto FROM prev_devoluciones)),
    'trend', COALESCE((SELECT json_agg(json_build_object('period', period, 'sales', sales, 'profit', profit, 'tickets', tickets) ORDER BY period) FROM trend), '[]'::json),
    'prev_trend', COALESCE((SELECT json_agg(json_build_object('period', period, 'sales', sales, 'profit', profit, 'tickets', tickets) ORDER BY period) FROM prev_trend), '[]'::json),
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
        prev_end = start
        prev_start = start - duration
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

    now = utc_now()
    six_month_month = now.month - 5
    six_month_year = now.year
    while six_month_month < 1:
        six_month_month += 12
        six_month_year -= 1
    six_month_start, _ = local_day_to_utc_range(date(six_month_year, six_month_month, 1))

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
    prev_profit = float(data["prev_profit"])

    variation_percent = round(((current_sales - prev_sales) / prev_sales * 100) if prev_sales else 0, 1)
    ticket_change = round(((current_tickets - prev_tickets) / prev_tickets * 100), 1) if prev_tickets else 0

    trend_data = []
    for t in data["trend"]:
        trend_data.append({
            "day": _format_dashboard_period_label(t["period"], group_unit),
            "sales": float(t["sales"]),
            "ganancia": float(t["profit"]),
            "tickets": int(t["tickets"]),
        })

    ganancia_total = round(current_profit, 2)

    margin_pct = round((ganancia_total / current_sales * 100), 1) if current_sales else 0
    profit_change = round(((ganancia_total - prev_profit) / prev_profit * 100), 1) if prev_profit else 0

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
    max_vol = max((float(r["unidades"] or 0) for r in prod_vol), default=0.0)
    top_products_volumen = [
        {"name": r["nombre"], "unidades": float(r["unidades"]), "ganancia": float(r["ganancia"]),
         "percentage": _ranking_percentage(r["unidades"], max_vol)}
        for r in prod_vol[:5]
    ]

    prod_gan = sorted(prod_vol, key=lambda x: float(x["ganancia"]), reverse=True)
    max_gan = max((float(r["ganancia"] or 0) for r in prod_gan), default=0.0)
    top_products_ganancia = [
        {"name": r["nombre"], "unidades": float(r["unidades"]), "ganancia": float(r["ganancia"]),
         "percentage": _ranking_percentage(r["ganancia"], max_gan)}
        for r in prod_gan[:5]
    ]

    prov_vol = data["top_prov"]
    max_prov_vol = max((float(r["volumen"] or 0) for r in prov_vol), default=0.0)
    top_proveedores_volumen = [
        {"name": r["nombre"], "volumen": float(r["volumen"]), "ganancia": float(r["ganancia"]),
         "percentage": _ranking_percentage(r["volumen"], max_prov_vol)}
        for r in prov_vol[:5]
    ]

    prov_gan = sorted(prov_vol, key=lambda x: float(x["ganancia"]), reverse=True)
    max_prov_gan = max((float(r["ganancia"] or 0) for r in prov_gan), default=0.0)
    top_proveedores_ganancia = [
        {"name": r["nombre"], "volumen": float(r["volumen"]), "ganancia": float(r["ganancia"]),
         "percentage": _ranking_percentage(r["ganancia"], max_prov_gan)}
        for r in prov_gan[:5]
    ]

    total_prov_vol = sum(float(r["volumen"]) for r in prov_vol)
    top_proveedores = [
        {"name": r["nombre"], "percentage": round((float(r["volumen"]) / total_prov_vol * 100), 1) if total_prov_vol else 0}
        for r in prov_vol[:5]
    ]

    marca_rows = db.execute(text("""
        SELECT COALESCE(NULLIF(TRIM(p.marca), ''), '(Sin marca)') AS marca,
               COALESCE(SUM(dv.subtotal), 0) AS ventas,
               COALESCE(SUM(dv.subtotal - (dv.costo_unitario * COALESCE(dv.cantidad_base, dv.cantidad))), 0) AS ganancia
        FROM detalle_ventas dv
        JOIN ventas v ON v.id = dv.venta_id
        JOIN productos p ON p.id = dv.producto_id
        WHERE v.anulada = FALSE AND v.creado_en >= :start AND v.creado_en < :end
          AND v.almacen_id = ANY(:almacen_ids)
        GROUP BY COALESCE(NULLIF(TRIM(p.marca), ''), '(Sin marca)')
        ORDER BY ganancia DESC LIMIT 5
    """), {"start": start, "end": end, "almacen_ids": almacen_ids}).mappings().all()
    max_marca_ganancia = max((float(r["ganancia"] or 0) for r in marca_rows), default=0.0)
    rentabilidad_marcas = [{
        "name": r["marca"], "ventas": round(float(r["ventas"] or 0), 2),
        "ganancia": round(float(r["ganancia"] or 0), 2),
        "margen": round((float(r["ganancia"] or 0) / float(r["ventas"]) * 100), 1) if float(r["ventas"] or 0) else 0,
        "percentage": _ranking_percentage(r["ganancia"], max_marca_ganancia),
    } for r in marca_rows]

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
    six_month_labels = []
    for i in range(5, -1, -1):
        m = now.month - i
        y = now.year
        while m < 1:
            m += 12
            y -= 1
        six_month_data.append(six_month_lookup.get((y, m), 0.0))
        six_month_labels.append(_MES_ABREV[m - 1])

    meta_ganancia = sucursal_meta or round(current_sales * 0.4, 2)
    cumplimiento = round((ganancia_total / meta_ganancia * 100), 1) if meta_ganancia else 0

    stock_visible_filter = or_(Stock.alerta_ignorada == False, Stock.alerta_ignorada.is_(None))

    stock_critico = db.query(Stock).join(Producto, Producto.id == Stock.producto_id).outerjoin(Categoria, Producto.categoria_id == Categoria.id).filter(
        Stock.almacen_id.in_(almacen_ids),
        Producto.controlar_stock == True,
        Producto.stock_minimo > 0,
        stock_visible_filter,
        Stock.cantidad > 0,
        Stock.cantidad <= Producto.stock_minimo,
        Producto.esta_activo == True,
    ).count()

    agotados = db.query(Stock).join(Producto, Producto.id == Stock.producto_id).outerjoin(Categoria, Producto.categoria_id == Categoria.id).filter(
        Stock.almacen_id.in_(almacen_ids),
        Producto.controlar_stock == True,
        Producto.stock_minimo > 0,
        stock_visible_filter,
        Stock.cantidad <= 0,
        Producto.esta_activo == True,
    ).count()

    inventory_value_row = db.execute(text("""
        SELECT
            COALESCE(SUM(GREATEST(st.cantidad, 0) * p.precio_compra), 0) AS costo,
            COALESCE(SUM(GREATEST(st.cantidad, 0) * p.precio_venta), 0) AS venta
        FROM stock st
        JOIN productos p ON p.id = st.producto_id
        WHERE st.almacen_id = ANY(:almacen_ids)
          AND p.esta_activo = TRUE
          AND p.controlar_stock = TRUE
    """), {"almacen_ids": almacen_ids}).mappings().one()

    reorder_row = db.execute(text("""
        SELECT
            COUNT(*) AS items,
            COALESCE(SUM((GREATEST(p.stock_minimo - st.cantidad, 0) * p.precio_compra)), 0) AS estimated_cost
        FROM stock st
        JOIN productos p ON p.id = st.producto_id
        WHERE st.almacen_id = ANY(:almacen_ids)
          AND p.esta_activo = TRUE
          AND p.controlar_stock = TRUE
          AND p.stock_minimo > 0
          AND st.cantidad <= p.stock_minimo
          AND (st.alerta_ignorada = FALSE OR st.alerta_ignorada IS NULL)
    """), {"almacen_ids": almacen_ids}).mappings().one()

    payment_rows = db.query(
        PagoVenta.metodo_pago,
        func.coalesce(func.sum(PagoVenta.monto), 0).label('total'),
    ).join(Venta, Venta.id == PagoVenta.venta_id).filter(
        Venta.anulada == False, Venta.creado_en >= start, Venta.creado_en < end,
        Venta.almacen_id.in_(almacen_ids),
    ).group_by(PagoVenta.metodo_pago).order_by(func.sum(PagoVenta.monto).desc()).all()
    payment_summary = [{"method": r[0] or "sin_metodo", "total": round(float(r[1] or 0), 2)} for r in payment_rows]

    low_margin_row = db.execute(text("""
        SELECT COUNT(*) AS total
        FROM (
            SELECT p.id,
                   COALESCE(SUM(dv.subtotal), 0) AS ventas,
                   COALESCE(SUM(dv.subtotal - (dv.costo_unitario * COALESCE(dv.cantidad_base, dv.cantidad))), 0) AS ganancia,
                   COALESCE(p.margen_minimo_porcentaje, 0) AS minimo
            FROM detalle_ventas dv
            JOIN ventas v ON v.id = dv.venta_id
            JOIN productos p ON p.id = dv.producto_id
            WHERE v.anulada = FALSE AND v.creado_en >= :start AND v.creado_en < :end
              AND v.almacen_id = ANY(:almacen_ids) AND p.esta_activo = TRUE
            GROUP BY p.id, p.margen_minimo_porcentaje
        ) vendidos
        WHERE ventas > 0 AND (ganancia / ventas * 100) < minimo
    """), {"start": start, "end": end, "almacen_ids": almacen_ids}).mappings().one()
    low_margin_count = int(low_margin_row["total"] or 0)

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
        ingresos_efectivo = float(sales_crud.calcular_ingresos_por_metodo(db, caja_abierta.id).get('efectivo', 0))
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
    if low_margin_count > 0:
        operational_alerts.append({
            'icon': 'trending_down',
            'title': 'Productos con margen bajo',
            'detail': f'{low_margin_count} producto(s) se vendieron por debajo del margen mínimo configurado.',
            'tone': 'warn',
        })

    critical_products = []
    crit_rows = db.query(Producto, Stock).join(Stock, Stock.producto_id == Producto.id).outerjoin(Categoria, Producto.categoria_id == Categoria.id).filter(
        Stock.almacen_id.in_(almacen_ids),
        Producto.controlar_stock == True,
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
        Producto.esta_activo == True,
        Stock.cantidad > 0,
    ).all()
    for producto, stock in no_rot_rows:
        if str(producto.id) not in vendidos_set:
            no_rotation_products.append({
                'producto': producto.nombre,
                'codigo': producto.codigo,
                'stock': float(stock.cantidad),
                'valor': round(float(stock.cantidad or 0) * float(producto.precio_compra or 0), 2),
            })
    no_rotation_products = sorted(no_rotation_products, key=lambda x: x['stock'], reverse=True)[:5]

    recent_events = []
    recent_movs = db.query(MovimientoCaja).join(SesionCaja, SesionCaja.id == MovimientoCaja.sesion_caja_id)
    if selected_sucursal_id:
        recent_movs = recent_movs.filter(SesionCaja.sucursal_id == selected_sucursal_id)
    elif not is_superadmin(current_user):
        recent_movs = recent_movs.join(Sucursal, SesionCaja.sucursal_id == Sucursal.id).filter(
            Sucursal.cuenta_admin_id == require_user_cuenta_admin(current_user)
        )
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
    if is_superadmin(current_user):
        pass
    elif is_admin(current_user):
        branch_scope = branch_scope.filter(Sucursal.cuenta_admin_id == require_user_cuenta_admin(current_user))
    elif current_user.sucursal_id:
        branch_scope = branch_scope.filter(Sucursal.id == current_user.sucursal_id)
    # Si hay una sucursal seleccionada en el filtro, el rendimiento por sucursal
    # se restringe a ella (coherencia con el resto del dashboard filtrado).
    if selected_sucursal_id:
        branch_scope = branch_scope.filter(Sucursal.id == selected_sucursal_id)
    sucursales_perf = branch_scope.all()
    branch_performance = []
    branch_sucursal_ids = [s.id for s in sucursales_perf]
    if branch_sucursal_ids:
        # Rendimiento por sucursal en una sola pasada y NETO de devoluciones no anuladas
        # (mismo criterio que current_sales / current_profit del DASHBOARD_QUERY).
        branch_rows = db.execute(text("""
            WITH alm AS (
                SELECT a.id AS almacen_id, a.sucursal_id
                FROM almacenes a
                WHERE a.esta_activo = TRUE
                  AND a.sucursal_id = ANY(:sucursal_ids)
            ),
            ventas_periodo AS (
                SELECT v.id, v.total, alm.sucursal_id
                FROM ventas v
                JOIN alm ON alm.almacen_id = v.almacen_id
                WHERE v.anulada = FALSE
                  AND v.creado_en >= :start
                  AND v.creado_en < :end
            ),
            ventas_agg AS (
                SELECT sucursal_id, COALESCE(SUM(total), 0) AS ventas_brutas
                FROM ventas_periodo
                GROUP BY sucursal_id
            ),
            profit_agg AS (
                SELECT vp.sucursal_id,
                       COALESCE(SUM(dv.subtotal - (dv.costo_unitario * COALESCE(dv.cantidad_base, dv.cantidad))), 0) AS profit_bruto
                FROM detalle_ventas dv
                JOIN ventas_periodo vp ON vp.id = dv.venta_id
                GROUP BY vp.sucursal_id
            ),
            devol_agg AS (
                SELECT vp.sucursal_id,
                       COALESCE(SUM(d.total), 0) AS refund,
                       COALESCE(SUM((
                           SELECT SUM(dl.cantidad * dl.costo_unitario)
                           FROM devolucion_lotes dl
                           WHERE dl.devolucion_id = d.id
                       )), 0) AS costo_devuelto
                FROM devoluciones d
                JOIN ventas_periodo vp ON vp.id = d.venta_id
                WHERE d.anulada = FALSE
                GROUP BY vp.sucursal_id
            )
            SELECT
                s.id::text AS sucursal_id,
                s.nombre AS sucursal_nombre,
                COALESCE(va.ventas_brutas, 0) - COALESCE(da.refund, 0) AS ventas,
                COALESCE(pa.profit_bruto, 0) - (COALESCE(da.refund, 0) - COALESCE(da.costo_devuelto, 0)) AS ganancia
            FROM sucursales s
            LEFT JOIN ventas_agg va ON va.sucursal_id = s.id
            LEFT JOIN profit_agg pa ON pa.sucursal_id = s.id
            LEFT JOIN devol_agg da ON da.sucursal_id = s.id
            WHERE s.id = ANY(:sucursal_ids)
            ORDER BY ventas DESC, sucursal_nombre ASC
            LIMIT :branch_limit
        """), {"start": start, "end": end, "sucursal_ids": branch_sucursal_ids, "branch_limit": 15}).fetchall()
        branch_performance = [
            {
                'sucursalId': r[0],
                'sucursalNombre': r[1],
                'ventas': float(r[2] or 0),
                'ganancia': float(r[3] or 0),
            }
            for r in branch_rows
        ]

    kpi_cards = [
        {"label": "Ventas totales", "value": current_sales, "change": variation_percent, "isPositive": current_sales >= prev_sales, "icon": "trending_up", "currency": True},
        {"label": "Ganancia", "value": ganancia_total, "change": profit_change, "isPositive": ganancia_total >= prev_profit, "icon": "trending_up", "currency": True, "subtext": f"Margen: {margin_pct}%"},
        {"label": "Notas de venta", "value": current_tickets, "change": ticket_change, "isPositive": current_tickets >= prev_tickets, "icon": "receipt_long", "currency": False},
    ]

    result = {
        "kpiCards": kpi_cards,
        "trendData": trend_data,
        "prevTrendData": [
            {
                "day": _format_dashboard_period_label(t["period"], group_unit),
                "sales": float(t["sales"]),
                "ganancia": float(t["profit"]),
                "tickets": int(t["tickets"]),
            }
            for t in data.get("prev_trend", [])
        ],
        "topClientes": top_clientes,
        "marginPercent": margin_pct,
        "topProveedores": top_proveedores,
        "topProductsVolumen": top_products_volumen,
        "topProductsGanancia": top_products_ganancia,
        "topProveedoresVolumen": top_proveedores_volumen,
        "topProveedoresGanancia": top_proveedores_ganancia,
        "rentabilidadMarcas": rentabilidad_marcas,
        "prevSales": prev_sales,
        "prevTickets": prev_tickets,
        "currentSales": current_sales,
        "currentTickets": current_tickets,
        "variationPercent": variation_percent,
        "gananciaActual": ganancia_total,
        "metaGanancia": float(meta_ganancia),
        "cumplimiento": cumplimiento,
        "sixMonthData": six_month_data,
        "sixMonthLabels": six_month_labels,
        "operationalAlerts": operational_alerts,
        "criticalProducts": critical_products,
        "noRotationProducts": no_rotation_products,
        "inventoryValuation": {
            "cost": round(float(inventory_value_row["costo"] or 0), 2),
            "sale": round(float(inventory_value_row["venta"] or 0), 2),
        },
        "reorderSummary": {
            "items": int(reorder_row["items"] or 0),
            "estimatedCost": round(float(reorder_row["estimated_cost"] or 0), 2),
        },
        "paymentSummary": payment_summary,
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
        ],
        "trendData": [],
        "prevTrendData": [],
        "topClientes": [],
        "marginPercent": 0,
        "topProveedores": [],
        "topProductsVolumen": [],
        "topProductsGanancia": [],
        "topProveedoresVolumen": [],
        "topProveedoresGanancia": [],
        "rentabilidadMarcas": [],
        "prevSales": 0,
        "prevTickets": 0,
        "currentSales": 0,
        "currentTickets": 0,
        "variationPercent": 0,
        "gananciaActual": 0,
        "metaGanancia": 0,
        "cumplimiento": 0,
        "sixMonthData": [0, 0, 0, 0, 0, 0],
        "sixMonthLabels": _last_six_month_labels(),
        "operationalAlerts": [],
        "criticalProducts": [],
        "noRotationProducts": [],
        "inventoryValuation": {"cost": 0, "sale": 0},
        "reorderSummary": {"items": 0, "estimatedCost": 0},
        "paymentSummary": [],
        "cashStatus": {"abierta": False, "efectivoEsperado": 0, "ingresosEfectivo": 0, "totalVentas": 0},
        "recentEvents": [],
        "branchPerformance": [],
    }
