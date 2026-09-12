"""Lectura y aplicación de la configuración de seguridad global del superadmin.

La config vive en `configuracion_sistema` bajo la clave `SUPERADMIN_SECURITY_CONFIG`
(la escribe `PUT /superadmin/seguridad/config`). Antes se guardaba pero nunca se
aplicaba; este módulo la hace efectiva en login, emisión de token y cambio de
contraseña.
"""
import json
from datetime import datetime, timezone
from ipaddress import IPv4Address, IPv6Address, ip_address, ip_network

from fastapi import HTTPException

from app.core.timezone import utc_now

SECURITY_CONFIG_KEY = "SUPERADMIN_SECURITY_CONFIG"
SESSION_INVALID_BEFORE_PREFIX = "SESSION_INVALID_BEFORE:"

_DEFAULT_POLITICA = {
    "min_longitud": 8,
    "requerir_mayusculas": True,
    "requerir_numeros": True,
    "requerir_especiales": False,
}
_DEFAULTS = {
    "whitelist_ips": [],
    "whitelist_habilitada": False,
    "twofa_requerido": False,
    "politica_password": _DEFAULT_POLITICA,
    # `sesion_max_duracion` no lleva default aquí: si el superadmin no lo fijó
    # explícitamente, se usa ACCESS_TOKEN_EXPIRE_MINUTES (evita acortar sesiones
    # de golpe en instalaciones que nunca tocaron el panel).
    "sesion_max_duracion": None,
}

# Límites duros para `sesion_max_duracion` (minutos), por si la config viene mal.
SESSION_MIN_MINUTES = 5
SESSION_MAX_MINUTES = 24 * 60


def get_security_config(db) -> dict:
    from app.modules.config.models import ConfiguracionSistema

    row = (
        db.query(ConfiguracionSistema)
        .filter(ConfiguracionSistema.clave == SECURITY_CONFIG_KEY)
        .first()
    )
    data = {}
    if row and row.valor:
        try:
            data = json.loads(row.valor) or {}
        except json.JSONDecodeError:
            data = {}

    cfg = {**_DEFAULTS, **data}
    cfg["politica_password"] = {**_DEFAULT_POLITICA, **(cfg.get("politica_password") or {})}
    cfg["whitelist_ips"] = [str(ip).strip() for ip in (cfg.get("whitelist_ips") or []) if str(ip).strip()]
    # Compatibilidad con configuraciones anteriores: una lista no vacía ya
    # significaba que la whitelist estaba activa.
    cfg["whitelist_habilitada"] = bool(
        data.get("whitelist_habilitada", bool(cfg["whitelist_ips"]))
    )
    cfg["twofa_requerido"] = bool(cfg.get("twofa_requerido", False))
    raw_dur = data.get("sesion_max_duracion", None)  # sólo si el panel lo fijó
    if raw_dur in (None, "", 0, "0"):
        cfg["sesion_max_duracion"] = None
    else:
        try:
            cfg["sesion_max_duracion"] = max(SESSION_MIN_MINUTES, min(int(raw_dur), SESSION_MAX_MINUTES))
        except (TypeError, ValueError):
            cfg["sesion_max_duracion"] = None
    return cfg


def normalizar_whitelist(valores: list[str] | None) -> list[str]:
    """Valida IPs/redes CIDR, normaliza su representación y quita duplicados."""
    normalizadas: list[str] = []
    vistos: set[str] = set()

    for posicion, valor in enumerate(valores or [], start=1):
        texto = str(valor).strip()
        if not texto:
            continue
        try:
            if "/" in texto:
                normalizada = str(ip_network(texto, strict=False))
            else:
                normalizada = str(ip_address(texto))
        except ValueError as exc:
            raise ValueError(f"IP o red CIDR inválida en la línea {posicion}: {texto}") from exc

        if normalizada not in vistos:
            vistos.add(normalizada)
            normalizadas.append(normalizada)

    return normalizadas


def _ip_cliente(client_host: str | None) -> IPv4Address | IPv6Address | None:
    if not client_host:
        return None
    try:
        cliente = ip_address(client_host.strip())
    except ValueError:
        return None
    # Evita que 192.168.1.10 y ::ffff:192.168.1.10 se comporten distinto.
    if isinstance(cliente, IPv6Address) and cliente.ipv4_mapped:
        return cliente.ipv4_mapped
    return cliente


def ip_permitida(cfg: dict, client_host: str | None) -> bool:
    whitelist = cfg.get("whitelist_ips") or []
    habilitada = bool(cfg.get("whitelist_habilitada", bool(whitelist)))
    if not habilitada:
        return True
    if not whitelist:
        # Configuración inconsistente: fallar cerrado para usuarios normales.
        return False

    cliente = _ip_cliente(client_host)
    if cliente is None:
        return False

    for regla in whitelist:
        try:
            texto = str(regla).strip()
            if "/" in texto:
                red = ip_network(texto, strict=False)
                if cliente.version == red.version and cliente in red:
                    return True
            else:
                permitida = ip_address(texto)
                if isinstance(permitida, IPv6Address) and permitida.ipv4_mapped:
                    permitida = permitida.ipv4_mapped
                if cliente == permitida:
                    return True
        except ValueError:
            # Una regla legacy/corrupta nunca debe abrir el acceso.
            continue
    return False


def validar_ip_usuario(db, user, client_host: str | None) -> None:
    """Aplica la whitelist global, preservando el acceso de emergencia SA."""
    from app.core.scope import is_superadmin

    if is_superadmin(user):
        return
    if not ip_permitida(get_security_config(db), client_host):
        raise HTTPException(status_code=403, detail="Acceso no permitido desde esta dirección IP.")


def validar_password(cfg: dict, password: str) -> None:
    """Valida `password` contra la política; lanza 400 con el detalle si falla."""
    politica = cfg.get("politica_password") or _DEFAULT_POLITICA
    faltantes = []
    minimo = int(politica.get("min_longitud", 8) or 8)
    if len(password or "") < minimo:
        faltantes.append(f"al menos {minimo} caracteres")
    if politica.get("requerir_mayusculas") and not any(c.isupper() for c in (password or "")):
        faltantes.append("una letra mayúscula")
    if politica.get("requerir_numeros") and not any(c.isdigit() for c in (password or "")):
        faltantes.append("un número")
    if politica.get("requerir_especiales") and not any((not c.isalnum()) for c in (password or "")):
        faltantes.append("un carácter especial")
    if faltantes:
        raise HTTPException(
            status_code=400,
            detail="La contraseña no cumple la política: debe tener " + ", ".join(faltantes) + ".",
        )


# ─── Invalidación de sesiones por usuario (kill switch server-side) ───────────

def sesiones_invalidadas_epoch(db, usuario_id) -> int | None:
    """Epoch (s) antes del cual los tokens de `usuario_id` ya no son válidos."""
    from app.modules.config.models import ConfiguracionSistema

    row = (
        db.query(ConfiguracionSistema)
        .filter(ConfiguracionSistema.clave == f"{SESSION_INVALID_BEFORE_PREFIX}{usuario_id}")
        .first()
    )
    if not row or not row.valor:
        return None
    try:
        return int(float(row.valor))
    except (TypeError, ValueError):
        try:
            return int(datetime.fromisoformat(row.valor).replace(tzinfo=timezone.utc).timestamp())
        except ValueError:
            return None


def invalidar_sesiones_usuario(db, usuario_id) -> int:
    """Marca ahora como corte: todo token de `usuario_id` emitido antes queda muerto."""
    from app.modules.config.models import ConfiguracionSistema

    clave = f"{SESSION_INVALID_BEFORE_PREFIX}{usuario_id}"
    ahora = int(utc_now().timestamp())
    row = db.query(ConfiguracionSistema).filter(ConfiguracionSistema.clave == clave).first()
    if not row:
        row = ConfiguracionSistema(
            clave=clave,
            descripcion="Invalida los tokens del usuario emitidos antes de esta marca (epoch)",
        )
        db.add(row)
    row.valor = str(ahora)
    db.commit()
    return ahora


def token_esta_invalidado(db, usuario_id, token_iat) -> bool:
    if token_iat is None:
        return False
    corte = sesiones_invalidadas_epoch(db, usuario_id)
    if corte is None:
        return False
    try:
        return int(token_iat) < corte
    except (TypeError, ValueError):
        return False
