import json
from datetime import date, datetime, time, timedelta, timezone
from uuid import UUID

from cachetools import TTLCache
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.scope import is_admin, is_superadmin
from app.core.timezone import TZ, utc_now, utc_to_local_iso
from app.modules.auth.models import Usuario
from app.modules.config.models import ConfiguracionSistema


SYSTEM_SHUTDOWN_KEY_PREFIX = "SYSTEM_SHUTDOWN:"
SYSTEM_SHUTDOWN_CACHE = TTLCache(maxsize=1000, ttl=2)


def _config_key(cuenta_admin_id: UUID | str) -> str:
    return f"{SYSTEM_SHUTDOWN_KEY_PREFIX}{cuenta_admin_id}"


def _parse_time(value: str | None) -> time | None:
    try:
        return datetime.strptime(value or "", "%H:%M").time()
    except ValueError:
        return None


def _schedule_days(value) -> list[int]:
    if not isinstance(value, list):
        return []
    return sorted({int(day) for day in value if isinstance(day, int) and 0 <= day <= 6})


def _interval_for_day(day: date, turn_on: time, turn_off: time) -> tuple[datetime, datetime]:
    start = datetime.combine(day, turn_on, tzinfo=TZ)
    end_day = day + timedelta(days=1) if turn_off < turn_on else day
    end = datetime.combine(end_day, turn_off, tzinfo=TZ)
    return start, end


def _is_schedule_open(current: datetime, days: list[int], turn_on: time, turn_off: time) -> bool:
    local_current = current.astimezone(TZ)
    # Revisar también el día anterior para horarios nocturnos que cruzan medianoche.
    for candidate in (local_current.date(), local_current.date() - timedelta(days=1)):
        if candidate.weekday() not in days:
            continue
        start, end = _interval_for_day(candidate, turn_on, turn_off)
        if start <= local_current < end:
            return True
    return False


def _next_schedule_transition(
    current: datetime,
    days: list[int],
    turn_on: time,
    turn_off: time,
) -> tuple[datetime | None, str | None]:
    local_current = current.astimezone(TZ)
    boundaries: set[datetime] = set()
    for offset in range(-1, 15):
        candidate = local_current.date() + timedelta(days=offset)
        if candidate.weekday() not in days:
            continue
        start, end = _interval_for_day(candidate, turn_on, turn_off)
        if start > local_current:
            boundaries.add(start)
        if end > local_current:
            boundaries.add(end)

    for boundary in sorted(boundaries):
        before = _is_schedule_open(boundary - timedelta(seconds=1), days, turn_on, turn_off)
        after = _is_schedule_open(boundary + timedelta(seconds=1), days, turn_on, turn_off)
        if before != after:
            return boundary, "turn_on" if after else "turn_off"
    return None, None


def resolve_shutdown_status(raw: dict | None, now: datetime | None = None) -> dict:
    data = raw if isinstance(raw, dict) else {}
    mode = data.get("mode") if data.get("mode") in {"open", "closed", "recurring"} else "open"
    days = _schedule_days(data.get("schedule_days"))
    turn_on = _parse_time(data.get("turn_on_time"))
    turn_off = _parse_time(data.get("turn_off_time"))
    current = now or utc_now()
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    else:
        current = current.astimezone(timezone.utc)

    if mode == "recurring" and (not days or turn_on is None or turn_off is None or turn_on == turn_off):
        mode = "open"

    schedule_open = mode == "recurring" and _is_schedule_open(current, days, turn_on, turn_off)
    effective_closed = mode == "closed" or (mode == "recurring" and not schedule_open)
    next_transition, next_action = (None, None)
    if mode == "recurring":
        next_transition, next_action = _next_schedule_transition(current, days, turn_on, turn_off)

    return {
        "mode": mode,
        "effective_closed": effective_closed,
        "schedule_days": days,
        "turn_on_time": data.get("turn_on_time") if mode == "recurring" else None,
        "turn_off_time": data.get("turn_off_time") if mode == "recurring" else None,
        "next_transition_at": utc_to_local_iso(next_transition) if next_transition else None,
        "next_transition_action": next_action,
        "updated_at": data.get("updated_at"),
        "updated_by": data.get("updated_by"),
        "server_now": utc_to_local_iso(current),
    }


def get_shutdown_status(db: Session, cuenta_admin_id: UUID | str) -> dict:
    key = _config_key(cuenta_admin_id)
    cached = SYSTEM_SHUTDOWN_CACHE.get(key)
    if cached is None:
        row = db.query(ConfiguracionSistema).filter(ConfiguracionSistema.clave == key).first()
        try:
            cached = json.loads(row.valor) if row and row.valor else {}
        except (TypeError, ValueError, json.JSONDecodeError):
            cached = {}
        SYSTEM_SHUTDOWN_CACHE[key] = cached
    return resolve_shutdown_status(cached)


def save_shutdown_status(
    db: Session,
    cuenta_admin_id: UUID | str,
    *,
    mode: str,
    updated_by: str,
    schedule_days: list[int] | None = None,
    turn_on_time: str | None = None,
    turn_off_time: str | None = None,
) -> dict:
    key = _config_key(cuenta_admin_id)
    payload = {
        "mode": mode,
        "schedule_days": schedule_days or [],
        "turn_on_time": turn_on_time,
        "turn_off_time": turn_off_time,
        "updated_at": utc_now().isoformat(),
        "updated_by": updated_by,
    }
    row = db.query(ConfiguracionSistema).filter(ConfiguracionSistema.clave == key).first()
    if row is None:
        row = ConfiguracionSistema(
            clave=key,
            descripcion="Cierre temporal del sistema para vendedores de la cuenta",
        )
        db.add(row)
    row.valor = json.dumps(payload)
    db.commit()
    SYSTEM_SHUTDOWN_CACHE.pop(key, None)
    return get_shutdown_status(db, cuenta_admin_id)


def assert_system_available(db: Session, user: Usuario) -> None:
    """Bloquea vendedores cuando su cuenta está cerrada; admin siempre entra."""
    if is_admin(user) or is_superadmin(user) or not user.cuenta_admin_id:
        return
    shutdown = get_shutdown_status(db, user.cuenta_admin_id)
    if not shutdown["effective_closed"]:
        return
    raise HTTPException(
        status_code=423,
        detail={
            "code": "SYSTEM_SHUTDOWN",
            "message": "El sistema está cerrado temporalmente para vendedores.",
            "next_transition_at": shutdown["next_transition_at"],
            "next_transition_action": shutdown["next_transition_action"],
        },
    )
