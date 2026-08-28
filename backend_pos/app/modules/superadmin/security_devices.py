import hashlib
import json
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.timezone import utc_now
from app.modules.auth.models import Usuario
from app.modules.config.models import ConfiguracionSistema


SECURITY_DEVICES_KEY = "SUPERADMIN_SECURITY_DEVICES"
SECURITY_REVOKED_DEVICES_KEY = "SUPERADMIN_REVOKED_SECURITY_DEVICES"


def _device_type(user_agent: str) -> str:
    value = user_agent.lower()
    if "mobile" in value or "android" in value or "iphone" in value:
        return "mobile"
    if "tablet" in value or "ipad" in value:
        return "tablet"
    if value:
        return "desktop"
    return "unknown"


def _device_name(user_agent: str) -> str:
    value = user_agent.lower()
    if "firefox" in value:
        browser = "Firefox"
    elif "edg/" in value:
        browser = "Edge"
    elif "chrome" in value or "chromium" in value:
        browser = "Chrome"
    elif "safari" in value:
        browser = "Safari"
    else:
        browser = "Navegador"

    if "windows" in value:
        system = "Windows"
    elif "linux" in value:
        system = "Linux"
    elif "android" in value:
        system = "Android"
    elif "iphone" in value or "ipad" in value:
        system = "iOS"
    elif "mac os" in value or "macintosh" in value:
        system = "macOS"
    else:
        system = "Sistema desconocido"
    return f"{browser} en {system}"


def _device_id(usuario_id: UUID, ip: str, user_agent: str) -> str:
    raw = f"{usuario_id}:{ip}:{user_agent}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:24]


def _get_row(db: Session, key: str) -> ConfiguracionSistema | None:
    return db.query(ConfiguracionSistema).filter(ConfiguracionSistema.clave == key).first()


def _load_devices(db: Session) -> list[dict]:
    row = _get_row(db, SECURITY_DEVICES_KEY)
    if not row or not row.valor:
        return []
    try:
        data = json.loads(row.valor)
    except json.JSONDecodeError:
        return []
    return data if isinstance(data, list) else []


def _save_devices(db: Session, devices: list[dict]) -> None:
    row = _get_row(db, SECURITY_DEVICES_KEY)
    if not row:
        row = ConfiguracionSistema(
            clave=SECURITY_DEVICES_KEY,
            descripcion="Dispositivos recientes detectados por inicio de sesion",
        )
        db.add(row)
    row.valor = json.dumps(devices[:100], ensure_ascii=True)


def _load_revoked(db: Session) -> set[str]:
    row = _get_row(db, SECURITY_REVOKED_DEVICES_KEY)
    if not row or not row.valor:
        return set()
    try:
        data = json.loads(row.valor)
    except json.JSONDecodeError:
        return set()
    return set(data) if isinstance(data, list) else set()


def _save_revoked(db: Session, revoked: set[str]) -> None:
    row = _get_row(db, SECURITY_REVOKED_DEVICES_KEY)
    if not row:
        row = ConfiguracionSistema(
            clave=SECURITY_REVOKED_DEVICES_KEY,
            descripcion="Dispositivos desvinculados con tokens invalidados",
        )
        db.add(row)
    row.valor = json.dumps(sorted(revoked), ensure_ascii=True)


def register_login_device(db: Session, user: Usuario, ip: str, user_agent: str) -> None:
    now = utc_now().isoformat()
    user_agent = user_agent or ""
    device_id = _device_id(user.id, ip, user_agent)
    devices = [device for device in _load_devices(db) if device.get("id") != device_id]
    devices.insert(0, {
        "id": device_id,
        "nombre": _device_name(user_agent),
        "tipo": _device_type(user_agent),
        "ultima_actividad": now,
        "ip": ip,
        "usuario": user.nombre_usuario,
        "usuario_id": str(user.id),
        "agente_usuario": user_agent,
    })
    _save_devices(db, devices)
    revoked = _load_revoked(db)
    if device_id in revoked:
        revoked.remove(device_id)
        _save_revoked(db, revoked)
    db.commit()


def list_devices(db: Session) -> list[dict]:
    return _load_devices(db)


def unlink_device(db: Session, device_id: str) -> bool:
    devices = _load_devices(db)
    filtered = [device for device in devices if device.get("id") != device_id]
    if len(filtered) == len(devices):
        return False
    _save_devices(db, filtered)
    revoked = _load_revoked(db)
    revoked.add(device_id)
    _save_revoked(db, revoked)
    db.commit()
    return True


def is_device_revoked(db: Session, usuario_id: UUID, ip: str, user_agent: str) -> bool:
    return _device_id(usuario_id, ip, user_agent or "") in _load_revoked(db)
