from fastapi import APIRouter, Depends, Query
from sqlalchemy import text
from sqlalchemy.orm import Session
from datetime import datetime, timedelta
from cachetools import TTLCache
from threading import Lock
import json

from app.core.database import get_db
from app.core.deps import get_current_user
from app.modules.auth.models import Usuario
from app.modules.inventory.models import Sucursal

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])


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

_cache = TTLCache(maxsize=20, ttl=300)
_cache_lock = Lock()


def _get_period_range(period: str) -> tuple[datetime, datetime]:
    now = datetime.utcnow()
    if period == "today":
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    elif period == "week":
        start = now - timedelta(days=now.weekday())
        start = start.replace(hour=0, minute=0, second=0, microsecond=0)
    elif period == "month":
        start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    elif period == "year":
        start = now.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
    else:
        start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return start, now


def _get_prev_period_range(period: str) -> tuple[datetime, datetime]:
    now = datetime.utcnow()
    if period == "today":
        prev_start = (now - timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        prev_end = prev_start.replace(hour=23, minute=59, second=59)
    elif period == "week":
        prev_start = now - timedelta(days=now.weekday() + 7)
        prev_start = prev_start.replace(hour=0, minute=0, second=0, microsecond=0)
        prev_end = prev_start + timedelta(days=6, hours=23, minutes=59, seconds=59)
    elif period == "month":
        first_of_current = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        prev_end = first_of_current - timedelta(seconds=1)
        prev_start = prev_end.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    elif period == "year":
        prev_start = now.replace(year=now.year - 1, month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
        prev_end = now.replace(year=now.year - 1, month=12, day=31, hour=23, minute=59, second=59)
    else:
        prev_start = (now.replace(day=1) - timedelta(days=1)).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        prev_end = now.replace(day=1) - timedelta(seconds=1)
    return prev_start, prev_end


DASHBOARD_QUERY = """
WITH
preparados_cat AS (
    SELECT id FROM categorias
    WHERE LOWER(nombre) LIKE '%preparado%' OR LOWER(nombre) LIKE '%matizado%'
    LIMIT 1
),
current_sales AS (
    SELECT
        COALESCE(SUM(v.total), 0) AS total,
        COUNT(v.id) AS tickets
    FROM ventas v
    WHERE v.anulada = FALSE
      AND v.creado_en >= :start
      AND v.creado_en <= :end
      AND v.almacen_id = ANY(:almacen_ids)
),
prev_sales AS (
    SELECT
        COALESCE(SUM(v.total), 0) AS total,
        COUNT(v.id) AS tickets
    FROM ventas v
    WHERE v.anulada = FALSE
      AND v.creado_en >= :prev_start
      AND v.creado_en <= :prev_end
      AND v.almacen_id = ANY(:almacen_ids)
),
current_profit AS (
    SELECT COALESCE(SUM((dv.precio_unitario - dv.costo_unitario) * dv.cantidad), 0) AS profit
    FROM detalle_ventas dv
    JOIN ventas v ON dv.venta_id = v.id
    WHERE v.anulada = FALSE
      AND v.creado_en >= :start
      AND v.creado_en <= :end
      AND v.almacen_id = ANY(:almacen_ids)
),
estante_profit AS (
    SELECT COALESCE(SUM(
        CASE
            WHEN (SELECT id FROM preparados_cat) IS NOT NULL AND p.categoria_id = (SELECT id FROM preparados_cat)
                THEN 0
            ELSE (dv.precio_unitario - dv.costo_unitario) * dv.cantidad
        END
    ), 0) AS profit
    FROM detalle_ventas dv
    JOIN ventas v ON dv.venta_id = v.id
    JOIN productos p ON dv.producto_id = p.id
    WHERE v.anulada = FALSE
      AND v.creado_en >= :start
      AND v.creado_en <= :end
      AND v.almacen_id = ANY(:almacen_ids)
),
prev_profit AS (
    SELECT COALESCE(SUM((dv.precio_unitario - dv.costo_unitario) * dv.cantidad), 0) AS profit
    FROM detalle_ventas dv
    JOIN ventas v ON dv.venta_id = v.id
    WHERE v.anulada = FALSE
      AND v.creado_en >= :prev_start
      AND v.creado_en <= :prev_end
      AND v.almacen_id = ANY(:almacen_ids)
),
preparados_count AS (
    SELECT COUNT(DISTINCT dv.venta_id) AS count
    FROM detalle_ventas dv
    JOIN ventas v ON dv.venta_id = v.id
    JOIN productos p ON dv.producto_id = p.id
    WHERE v.anulada = FALSE
      AND v.creado_en >= :start
      AND v.creado_en <= :end
      AND v.almacen_id = ANY(:almacen_ids)
      AND (SELECT id FROM preparados_cat) IS NOT NULL
      AND p.categoria_id = (SELECT id FROM preparados_cat)
),
trend AS (
    SELECT
        date_trunc(:group_unit, v.creado_en) AS period,
        COALESCE(SUM(v.total), 0) AS sales,
        COALESCE(SUM((dv.precio_unitario - dv.costo_unitario) * dv.cantidad), 0) AS profit
    FROM ventas v
    JOIN detalle_ventas dv ON dv.venta_id = v.id
    WHERE v.anulada = FALSE
      AND v.creado_en >= :start
      AND v.creado_en <= :end
      AND v.almacen_id = ANY(:almacen_ids)
    GROUP BY date_trunc(:group_unit, v.creado_en)
    ORDER BY period
),
doughnut AS (
    SELECT
        COALESCE(SUM(CASE WHEN (SELECT id FROM preparados_cat) IS NOT NULL AND p.categoria_id = (SELECT id FROM preparados_cat) THEN dv.subtotal ELSE 0 END), 0) AS preparados_total,
        COALESCE(SUM(CASE WHEN (SELECT id FROM preparados_cat) IS NULL OR p.categoria_id IS DISTINCT FROM (SELECT id FROM preparados_cat) THEN dv.subtotal ELSE 0 END), 0) AS estante_total
    FROM detalle_ventas dv
    JOIN ventas v ON dv.venta_id = v.id
    JOIN productos p ON dv.producto_id = p.id
    WHERE v.anulada = FALSE
      AND v.creado_en >= :start
      AND v.creado_en <= :end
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
      AND v.creado_en <= :end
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
      AND v.creado_en <= :end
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
      AND v.creado_en <= :end
      AND v.almacen_id = ANY(:almacen_ids)
    GROUP BY pr.id, pr.nombre
),
six_month AS (
    SELECT
        date_trunc('month', v.creado_en) AS month,
        COALESCE(SUM(v.total), 0) AS total
    FROM ventas v
    WHERE v.anulada = FALSE
      AND v.creado_en >= :six_month_start
      AND v.creado_en < :now
      AND v.almacen_id = ANY(:almacen_ids)
    GROUP BY date_trunc('month', v.creado_en)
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
    'has_preparados_cat', (SELECT EXISTS (SELECT 1 FROM preparados_cat)),
    'trend', COALESCE((SELECT json_agg(json_build_object('period', period, 'sales', sales, 'profit', profit) ORDER BY period) FROM trend), '[]'::json),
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
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["dashboard"], "No autorizado: dashboard")
    start, end = _get_period_range(period)
    prev_start, prev_end = _get_prev_period_range(period)

    if current_user.sucursal_id:
        from app.modules.inventory.models import Almacen
        almacenes = db.query(Almacen).filter(
            Almacen.sucursal_id == current_user.sucursal_id,
            Almacen.esta_activo == True,
        ).all()
        almacen_ids = [a.id for a in almacenes]
    else:
        from app.modules.inventory.models import Almacen
        almacenes = db.query(Almacen).filter(Almacen.esta_activo == True).all()
        almacen_ids = [a.id for a in almacenes]

    if not almacen_ids:
        return _empty_response()

    sucursal_row = None
    sucursal_meta = None
    if current_user.sucursal_id:
        sucursal_row = db.query(Sucursal).filter(Sucursal.id == current_user.sucursal_id).first()
        if sucursal_row and sucursal_row.meta_ganancia:
            sucursal_meta = float(sucursal_row.meta_ganancia)

    # NOTE: evitamos retornar cache aqui porque el dashboard incluye valores editables
    # (meta/penalizacion) y el UI espera reflejar cambios inmediatamente.

    group_unit = {"today": "day", "week": "day", "month": "week", "year": "month"}[period]
    now = datetime.utcnow()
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
    has_preparados_cat = data["has_preparados_cat"]

    variation_percent = round(((current_sales - prev_sales) / prev_sales * 100) if prev_sales else 0, 1)
    ticket_change = round(((current_tickets - prev_tickets) / prev_tickets * 100), 1) if prev_tickets else 0

    trend_data = []
    for t in data["trend"]:
        trend_data.append({
            "day": t["period"],
            "sales": float(t["sales"]),
            "ganancia": float(t["profit"]),
        })

    doughnut_estante = float(data["doughnut_estante"])
    doughnut_preparados = float(data["doughnut_preparados"])

    if not has_preparados_cat:
        doughnut_estante = current_sales
        doughnut_preparados = 0

    # Penalizacion configurable para preparados. Por defecto 30%.
    penal_pct = 30.0
    if sucursal_row and sucursal_row.penalizacion_preparados_pct is not None:
        penal_pct = float(sucursal_row.penalizacion_preparados_pct)
    penal_pct = max(0.0, min(100.0, penal_pct))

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

    kpi_cards = [
        {"label": "Ventas totales", "value": current_sales, "change": variation_percent, "isPositive": current_sales >= prev_sales, "icon": "trending_up", "currency": True},
        {"label": "Ganancia (ajustada)", "value": ganancia_total_ajustada, "change": profit_change, "isPositive": ganancia_total_ajustada >= prev_profit, "icon": "trending_up", "currency": True, "subtext": f"Margen: {margin_pct}% | Prep. penal {penal_pct}%"},
        {"label": "Notas de venta", "value": current_tickets, "change": ticket_change, "isPositive": current_tickets >= prev_tickets, "icon": "receipt_long", "currency": False},
        {"label": "Preparados realizados", "value": preparados_count, "change": 0, "isPositive": True, "icon": "palette", "currency": False},
    ]

    result = {
        "kpiCards": kpi_cards,
        "trendData": trend_data,
        "topClientes": top_clientes,
        "doughnutData": doughnut_data,
        "marginPercent": margin_pct,
        "topProveedores": top_proveedores,
        "topProductsVolumen": top_products_volumen,
        "topProductsGanancia": top_products_ganancia,
        "topProveedoresVolumen": top_proveedores_volumen,
        "topProveedoresGanancia": top_proveedores_ganancia,
        "prevSales": prev_sales,
        "currentSales": current_sales,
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
        "topClientes": [],
        "doughnutData": {"estante": {"value": 0, "percent": 0}, "preparados": {"value": 0, "percent": 0}},
        "marginPercent": 0,
        "topProveedores": [],
        "topProductsVolumen": [],
        "topProductsGanancia": [],
        "topProveedoresVolumen": [],
        "topProveedoresGanancia": [],
        "prevSales": 0,
        "currentSales": 0,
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
    }
