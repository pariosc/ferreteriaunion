from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo


TZ = ZoneInfo("America/La_Paz")


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def local_day_to_utc_range(value: str | date) -> tuple[datetime, datetime]:
    if isinstance(value, str):
        local_date = datetime.strptime(value, "%Y-%m-%d").date()
    else:
        local_date = value

    local_start = datetime.combine(local_date, time.min, tzinfo=TZ)
    next_local_start = local_start + timedelta(days=1)
    return (
        local_start.astimezone(timezone.utc).replace(tzinfo=None),
        next_local_start.astimezone(timezone.utc).replace(tzinfo=None),
    )


def local_period_to_dates(period: str, ref: date | None = None) -> tuple[date, date]:
    """Traduce un periodo de negocio (today|week|month|year) a un rango de fechas
    locales [desde, hasta] inclusivo, usando la semana que empieza el lunes.

    Fuente unica de verdad para dashboard y reportes; evita que el frontend
    recalcule fechas con semantica divergente.
    """
    today = ref or datetime.now(TZ).date()
    if period == "today":
        start = today
    elif period == "week":
        start = today - timedelta(days=today.weekday())
    elif period == "year":
        start = today.replace(month=1, day=1)
    else:  # month (default)
        start = today.replace(day=1)
    return start, today


def utc_to_local_iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        utc_dt = value.replace(tzinfo=timezone.utc)
    else:
        utc_dt = value.astimezone(timezone.utc)
    return utc_dt.astimezone(TZ).isoformat()


def utc_to_local_date(value: datetime) -> date:
    if value.tzinfo is None:
        utc_dt = value.replace(tzinfo=timezone.utc)
    else:
        utc_dt = value.astimezone(timezone.utc)
    return utc_dt.astimezone(TZ).date()
