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
