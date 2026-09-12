import os
import asyncio
import html
import json
import secrets
import shutil
import subprocess
import tempfile
import threading
from datetime import datetime
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo
from urllib.parse import urlencode, urlparse, unquote
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, UploadFile, File, Request, Form
from fastapi.responses import FileResponse, HTMLResponse
from cachetools import TTLCache
from app.core.deps import get_current_user
from app.core.config import settings
from app.core.security import verify_password
from app.core.timezone import utc_now
from app.modules.auth.models import Usuario
from sqlalchemy.orm import Session
from app.core.database import get_db, SessionLocal
from app.core.websocket_manager import manager
from pydantic import BaseModel
from app.modules.config.models import ConfiguracionSistema
from app.core.scope import assert_superadmin, is_admin, is_superadmin, require_user_cuenta_admin
from app.modules.config.system_shutdown import (
    get_shutdown_status,
    save_shutdown_status,
)
from app.modules.config.backup_service import (
    GoogleDriveClient,
    GoogleDriveError,
    create_encrypted_bundle,
    decrypt_secret,
    encrypt_secret,
    extract_encrypted_bundle,
    retention_partition,
)

router = APIRouter(prefix="/config", tags=["Configuración del Sistema"])

BACKUP_COOLDOWN = TTLCache(maxsize=100, ttl=60)
RESTORE_COOLDOWN = TTLCache(maxsize=100, ttl=5 * 60)
GOOGLE_OAUTH_STATES = TTLCache(maxsize=100, ttl=10 * 60)
GOOGLE_OAUTH_STATES_LOCK = threading.Lock()
BACKUP_TZ = ZoneInfo("America/La_Paz")
LOCAL_BACKUP_KEEP = 3
BACKUP_CONFIG_KEYS = {
    "enabled": "BACKUP_AUTOMATICO_ENABLED",
    "directory": "BACKUP_AUTOMATICO_DIRECTORY",
    "time": "BACKUP_AUTOMATICO_TIME",
    "days": "BACKUP_AUTOMATICO_DAYS",
    "last_run_date": "BACKUP_AUTOMATICO_LAST_RUN_DATE",
    "last_auto_run_date": "BACKUP_AUTOMATICO_LAST_AUTO_RUN_DATE",
    "last_run_at": "BACKUP_AUTOMATICO_LAST_RUN_AT",
    "last_status": "BACKUP_AUTOMATICO_LAST_STATUS",
    "last_error": "BACKUP_AUTOMATICO_LAST_ERROR",
    "drive_enabled": "BACKUP_GOOGLE_DRIVE_ENABLED",
    "drive_refresh_token": "BACKUP_GOOGLE_DRIVE_REFRESH_TOKEN",
    "drive_account": "BACKUP_GOOGLE_DRIVE_ACCOUNT",
    "drive_folder_id": "BACKUP_GOOGLE_DRIVE_FOLDER_ID",
    "drive_last_upload_at": "BACKUP_GOOGLE_DRIVE_LAST_UPLOAD_AT",
    "drive_last_status": "BACKUP_GOOGLE_DRIVE_LAST_STATUS",
    "drive_last_error": "BACKUP_GOOGLE_DRIVE_LAST_ERROR",
}


def _resolve_backup_path(path: str) -> Path:
    try:
        return Path(path).expanduser().resolve(strict=False)
    except RuntimeError:
        raise HTTPException(status_code=400, detail="Ruta de respaldo inválida")


def _validate_backup_directory(directory: str) -> str:
    target = _resolve_backup_path(directory)
    allowed_roots = [_resolve_backup_path(root) for root in settings.backup_allowed_roots_list]
    if not allowed_roots:
        raise HTTPException(status_code=500, detail="No hay rutas permitidas para respaldos")
    if not any(target == root or root in target.parents for root in allowed_roots):
        allowed = ", ".join(str(root) for root in allowed_roots)
        raise HTTPException(status_code=400, detail=f"La ruta de respaldo debe estar dentro de: {allowed}")
    return str(target)


class AdminPasswordRequest(BaseModel):
    password: str


class BackupSettingsRequest(BaseModel):
    enabled: bool = False
    directory: str = "/app/backups"
    time: str = "22:00"
    days: list[int] = [0, 1, 2, 3, 4, 5, 6]
    google_drive_enabled: bool | None = None


class PoliticaPreciosRequest(BaseModel):
    descuento_maximo_porcentaje: float = 0
    margen_minimo_global_porcentaje: float = 0
    margen_objetivo_global_porcentaje: float = 0
    redondeo_precio_sugerido: Literal["centavos", "entero", "cincuenta", "noventa"] = "centavos"


class SystemShutdownRequest(BaseModel):
    action: Literal["shutdown_now", "schedule", "reopen"]
    schedule_days: list[int] | None = None
    turn_on_time: str | None = None
    turn_off_time: str | None = None


def _set_config(db: Session, key: str, value: str | None):
    row = db.query(ConfiguracionSistema).filter(ConfiguracionSistema.clave == key).first()
    if not row:
        row = ConfiguracionSistema(clave=key)
        db.add(row)
    row.valor = value or ""


def _get_config_values(db: Session, keys: list[str]) -> dict[str, str]:
    rows = db.query(ConfiguracionSistema).filter(ConfiguracionSistema.clave.in_(keys)).all()
    return {r.clave: r.valor or "" for r in rows}


def _has_any_perm(user: Usuario, required: list[str]) -> bool:
    if user.rol and (user.rol.nombre or '').lower() in {'admin', 'superadmin'}:
        return True
    perms = getattr(getattr(user, 'rol', None), 'permisos', None)
    if not perms:
        return False
    codes = {p.codigo for p in perms}
    return any(c in codes for c in required)


def _require_any_perm(user: Usuario, required: list[str], detail: str):
    if not _has_any_perm(user, required):
        raise HTTPException(status_code=403, detail=detail)


def _require_admin(user: Usuario, detail: str = "No autorizado"):
    if not (is_admin(user) or is_superadmin(user)):
        raise HTTPException(status_code=403, detail=detail)


def _require_superadmin(user: Usuario, detail: str = "No autorizado"):
    assert_superadmin(user)


def get_db_url() -> str:
    return settings.DATABASE_URL or ""


def _google_oauth_configured() -> bool:
    return bool(settings.GOOGLE_DRIVE_CLIENT_ID and settings.GOOGLE_DRIVE_CLIENT_SECRET)


PRECIOS_CONFIG_KEYS = {
    "descuento_maximo_porcentaje": "DESCUENTO_MAXIMO_PORCENTAJE",
    "margen_minimo_global_porcentaje": "MARGEN_MINIMO_GLOBAL_PORCENTAJE",
    "margen_objetivo_global_porcentaje": "MARGEN_OBJETIVO_GLOBAL_PORCENTAJE",
    "redondeo_precio_sugerido": "REDONDEO_PRECIO_SUGERIDO",
}


@router.get("/system-shutdown")
def obtener_cierre_sistema(
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    cuenta_admin_id = require_user_cuenta_admin(current_user)
    return get_shutdown_status(db, cuenta_admin_id)


@router.put("/system-shutdown")
def actualizar_cierre_sistema(
    data: SystemShutdownRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_admin(current_user, "Solo un administrador puede cerrar o reabrir el sistema")
    cuenta_admin_id = require_user_cuenta_admin(current_user)

    mode = "open"
    schedule_days: list[int] = []
    turn_on_time = None
    turn_off_time = None
    if data.action == "shutdown_now":
        mode = "closed"
    elif data.action == "schedule":
        schedule_days = sorted(set(data.schedule_days or []))
        if not schedule_days or any(day < 0 or day > 6 for day in schedule_days):
            raise HTTPException(status_code=400, detail="Seleccione al menos un día válido")
        try:
            on_value = datetime.strptime(data.turn_on_time or "", "%H:%M").time()
            off_value = datetime.strptime(data.turn_off_time or "", "%H:%M").time()
        except ValueError:
            raise HTTPException(status_code=400, detail="Las horas deben usar el formato HH:MM")
        if on_value == off_value:
            raise HTTPException(status_code=400, detail="La hora de encendido y apagado deben ser diferentes")
        turn_on_time = on_value.strftime("%H:%M")
        turn_off_time = off_value.strftime("%H:%M")
        mode = "recurring"

    result = save_shutdown_status(
        db,
        cuenta_admin_id,
        mode=mode,
        updated_by=str(current_user.id),
        schedule_days=schedule_days,
        turn_on_time=turn_on_time,
        turn_off_time=turn_off_time,
    )
    background_tasks.add_task(
        manager.broadcast_cuenta,
        str(cuenta_admin_id),
        "system_shutdown_updated",
        result,
    )
    return result


def _get_precios_config_map(db: Session) -> dict[str, str]:
    rows = db.query(ConfiguracionSistema).filter(
        ConfiguracionSistema.clave.in_(PRECIOS_CONFIG_KEYS.values())
    ).all()
    return {r.clave: r.valor or "" for r in rows}


@router.get("/precios")
def obtener_politica_precios(
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["configuracion", "ventas", "inventario"], "No autorizado")
    cfg = _get_precios_config_map(db)
    return {
        "descuento_maximo_porcentaje": float(cfg.get("DESCUENTO_MAXIMO_PORCENTAJE", "0") or "0"),
        "margen_minimo_global_porcentaje": float(cfg.get("MARGEN_MINIMO_GLOBAL_PORCENTAJE", "0") or "0"),
        "margen_objetivo_global_porcentaje": float(cfg.get("MARGEN_OBJETIVO_GLOBAL_PORCENTAJE", "0") or "0"),
        "redondeo_precio_sugerido": cfg.get("REDONDEO_PRECIO_SUGERIDO", "centavos") or "centavos",
    }


@router.put("/precios")
def guardar_politica_precios(
    data: PoliticaPreciosRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_admin(current_user, "Solo el administrador puede modificar la política de precios")
    if data.descuento_maximo_porcentaje < 0 or data.descuento_maximo_porcentaje > 100:
        raise HTTPException(status_code=400, detail="Descuento máximo debe estar entre 0 y 100")
    if data.margen_minimo_global_porcentaje < 0:
        raise HTTPException(status_code=400, detail="Margen mínimo no puede ser negativo")
    if data.margen_objetivo_global_porcentaje < 0 or data.margen_objetivo_global_porcentaje > 1000:
        raise HTTPException(status_code=400, detail="Margen objetivo debe estar entre 0 y 1000")
    _set_config(db, "DESCUENTO_MAXIMO_PORCENTAJE", str(data.descuento_maximo_porcentaje))
    _set_config(db, "MARGEN_MINIMO_GLOBAL_PORCENTAJE", str(data.margen_minimo_global_porcentaje))
    _set_config(db, "MARGEN_OBJETIVO_GLOBAL_PORCENTAJE", str(data.margen_objetivo_global_porcentaje))
    _set_config(db, "REDONDEO_PRECIO_SUGERIDO", data.redondeo_precio_sugerido)
    db.commit()
    background_tasks.add_task(manager.broadcast, "politica_precios_actualizada", {"usuario_id": str(current_user.id)})
    background_tasks.add_task(manager.broadcast, "precios_actualizados", {"tipo": "politica", "usuario_id": str(current_user.id)})
    return obtener_politica_precios(db, current_user)


def get_pg_dump_path() -> str:
    return os.getenv("PG_DUMP_PATH", "pg_dump")


def get_pg_restore_path() -> str:
    return os.getenv("PG_RESTORE_PATH", "pg_restore")


def get_psql_path() -> str:
    return os.getenv("PSQL_PATH", "psql")


def _validate_backup_settings(data: BackupSettingsRequest) -> BackupSettingsRequest:
    if not data.directory or not data.directory.strip():
        raise HTTPException(status_code=400, detail="La ruta de respaldo es obligatoria")
    if "\x00" in data.directory:
        raise HTTPException(status_code=400, detail="Ruta inválida")
    try:
        hour, minute = [int(x) for x in data.time.split(":", 1)]
    except Exception:
        raise HTTPException(status_code=400, detail="Hora inválida. Use formato HH:MM")
    if hour < 0 or hour > 23 or minute < 0 or minute > 59:
        raise HTTPException(status_code=400, detail="Hora inválida. Use formato HH:MM")
    # La política acordada es una sola ejecución diaria.
    days = list(range(7))
    if data.google_drive_enabled is True:
        if not _google_oauth_configured():
            raise HTTPException(status_code=400, detail="Complete las credenciales OAuth de Google Drive en el servidor")
        if not settings.BACKUP_ENCRYPTION_KEY:
            raise HTTPException(status_code=400, detail="Configure BACKUP_ENCRYPTION_KEY antes de activar Google Drive")
    data.directory = _validate_backup_directory(data.directory.strip())
    data.time = f"{hour:02d}:{minute:02d}"
    data.days = days
    return data


def _backup_settings_response(db: Session) -> dict:
    cfg = _get_config_values(db, list(BACKUP_CONFIG_KEYS.values()))
    now = datetime.now(BACKUP_TZ)
    return {
        "enabled": (cfg.get(BACKUP_CONFIG_KEYS["enabled"], "false").lower() == "true"),
        "directory": cfg.get(BACKUP_CONFIG_KEYS["directory"], "/app/backups") or "/app/backups",
        "time": cfg.get(BACKUP_CONFIG_KEYS["time"], "22:00") or "22:00",
        "days": list(range(7)),
        "last_run_date": cfg.get(BACKUP_CONFIG_KEYS["last_run_date"], "") or None,
        "last_auto_run_date": cfg.get(BACKUP_CONFIG_KEYS["last_auto_run_date"], "") or None,
        "last_run_at": cfg.get(BACKUP_CONFIG_KEYS["last_run_at"], "") or None,
        "last_status": cfg.get(BACKUP_CONFIG_KEYS["last_status"], "") or None,
        "last_error": cfg.get(BACKUP_CONFIG_KEYS["last_error"], "") or None,
        "google_drive_enabled": cfg.get(BACKUP_CONFIG_KEYS["drive_enabled"], "false").lower() == "true",
        "google_drive_available": _google_oauth_configured(),
        "google_drive_connected": bool(cfg.get(BACKUP_CONFIG_KEYS["drive_refresh_token"], "")),
        "google_drive_account": cfg.get(BACKUP_CONFIG_KEYS["drive_account"], "") or None,
        "google_drive_last_upload_at": cfg.get(BACKUP_CONFIG_KEYS["drive_last_upload_at"], "") or None,
        "google_drive_last_status": cfg.get(BACKUP_CONFIG_KEYS["drive_last_status"], "") or None,
        "google_drive_last_error": cfg.get(BACKUP_CONFIG_KEYS["drive_last_error"], "") or None,
        "encryption_configured": bool(settings.BACKUP_ENCRYPTION_KEY),
        "retention": {"local": 3, "daily": 7, "weekly": 4, "monthly": 3},
        "server_now": now.isoformat(),
        "server_time": now.strftime("%H:%M"),
        "server_weekday": now.weekday(),
    }


def _generate_backup_file(directory: str, validate_directory: bool = True) -> tuple[str, int]:
    db_url = get_db_url()
    if not db_url:
        raise HTTPException(500, detail="DATABASE_URL no está configurada en el entorno")

    target_dir = Path(_validate_backup_directory(directory) if validate_directory else directory).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    if not target_dir.is_dir():
        raise HTTPException(500, detail="La ruta configurada no es un directorio")

    conn_args, env = parse_postgres_dsn(db_url)
    timestamp = datetime.now(BACKUP_TZ).strftime("%Y%m%d_%H%M%S")
    filepath = target_dir / f"ferreteria_union_backup_{timestamp}.dump"

    try:
        result = subprocess.run(
            [
                get_pg_dump_path(),
                "-f", str(filepath),
                "-Fc",
                "--no-owner",
                "--no-acl",
            ] + conn_args,
            capture_output=True,
            text=True,
            timeout=300,
            env=env,
        )
    except FileNotFoundError:
        raise HTTPException(500, detail="pg_dump no está instalado o no se encontró en PATH")
    except subprocess.TimeoutExpired:
        raise HTTPException(504, detail="El respaldo tardó demasiado. Intente más tarde.")

    if result.returncode != 0:
        stderr_preview = (result.stderr or "")[:500]
        raise HTTPException(500, detail=f"Error al generar respaldo: {stderr_preview}")
    if not filepath.exists() or filepath.stat().st_size == 0:
        raise HTTPException(500, detail="pg_dump no generó archivo o está vacío")
    return str(filepath), filepath.stat().st_size


def _append_bytes(path: str, content: bytes) -> None:
    with open(path, "ab") as f:
        f.write(content)


def _remove_file(path: str) -> None:
    if os.path.exists(path):
        os.remove(path)


def parse_postgres_dsn(db_url: str) -> tuple[list[str], dict[str, str]]:
    parsed = urlparse(db_url)
    if parsed.scheme not in {"postgresql", "postgres"}:
        raise HTTPException(500, detail="Formato de DATABASE_URL no soportado")

    dbname = parsed.path.lstrip("/")
    if not dbname:
        raise HTTPException(500, detail="DATABASE_URL no contiene nombre de base de datos")

    args = [
        "-h", parsed.hostname or "localhost",
        "-p", str(parsed.port or 5432),
        "-U", unquote(parsed.username or ""),
        "-d", dbname,
    ]
    env = os.environ.copy()
    if parsed.password:
        env["PGPASSWORD"] = unquote(parsed.password)
    return args, env


def _prune_local_backups(directory: str, keep: int = LOCAL_BACKUP_KEEP) -> list[str]:
    target_dir = Path(_validate_backup_directory(directory))
    candidates = sorted(
        target_dir.glob("ferreteria_union_backup_*.dump"),
        key=lambda item: (item.stat().st_mtime, item.name),
        reverse=True,
    )
    removed: list[str] = []
    for old_backup in candidates[keep:]:
        old_backup.unlink(missing_ok=True)
        removed.append(str(old_backup))
    return removed


def _drive_client_and_folder(db: Session) -> tuple[GoogleDriveClient, str]:
    cfg = _get_config_values(db, list(BACKUP_CONFIG_KEYS.values()))
    encrypted_token = cfg.get(BACKUP_CONFIG_KEYS["drive_refresh_token"], "")
    if not encrypted_token:
        raise GoogleDriveError("Google Drive todavía no está conectado")
    try:
        refresh_token = decrypt_secret(encrypted_token, settings.SECRET_KEY)
    except ValueError as exc:
        raise GoogleDriveError(str(exc)) from exc
    client = GoogleDriveClient(
        settings.GOOGLE_DRIVE_CLIENT_ID,
        settings.GOOGLE_DRIVE_CLIENT_SECRET,
        refresh_token,
    )
    folder_id = client.ensure_folder(cfg.get(BACKUP_CONFIG_KEYS["drive_folder_id"], "") or None)
    if folder_id != cfg.get(BACKUP_CONFIG_KEYS["drive_folder_id"], ""):
        _set_config(db, BACKUP_CONFIG_KEYS["drive_folder_id"], folder_id)
        db.commit()
    return client, folder_id


def _upload_backup_to_google_drive(db: Session, database_dump: Path) -> dict:
    if not _google_oauth_configured():
        raise GoogleDriveError("Las credenciales OAuth de Google Drive no están configuradas")
    if not settings.BACKUP_ENCRYPTION_KEY:
        raise GoogleDriveError("BACKUP_ENCRYPTION_KEY no está configurada")
    client, folder_id = _drive_client_and_folder(db)
    bundle = create_encrypted_bundle(
        database_dump,
        Path(settings.BACKUP_PRODUCT_IMAGES_DIR),
        settings.BACKUP_ENCRYPTION_KEY,
    )
    try:
        uploaded = client.upload(bundle, folder_id)
        remote_files = client.list_backups(folder_id)
        kept, expired = retention_partition(remote_files)
        for item in expired:
            client.delete_file(str(item["id"]))
        now = datetime.now(BACKUP_TZ)
        _set_config(db, BACKUP_CONFIG_KEYS["drive_last_upload_at"], now.isoformat())
        _set_config(db, BACKUP_CONFIG_KEYS["drive_last_status"], "ok")
        _set_config(db, BACKUP_CONFIG_KEYS["drive_last_error"], "")
        db.commit()
        return {
            "status": "ok",
            "file_id": uploaded.get("id"),
            "filename": uploaded.get("name", bundle.name),
            "size": int(uploaded.get("size") or bundle.stat().st_size),
            "retained": len(kept),
            "deleted": len(expired),
        }
    finally:
        bundle.unlink(missing_ok=True)


def _run_configured_backup(db: Session, cfg: dict, automatic: bool = False) -> dict:
    filepath, size = _generate_backup_file(cfg["directory"])
    removed = _prune_local_backups(cfg["directory"])
    drive_result: dict = {"enabled": bool(cfg.get("google_drive_enabled")), "status": "disabled"}
    overall_status = "ok"
    error_message = ""
    if cfg.get("google_drive_enabled"):
        try:
            drive_result = {"enabled": True, **_upload_backup_to_google_drive(db, Path(filepath))}
        except Exception as exc:
            error_message = str(exc)[:500]
            overall_status = "partial"
            drive_result = {"enabled": True, "status": "error", "error": error_message}
            _set_config(db, BACKUP_CONFIG_KEYS["drive_last_status"], "error")
            _set_config(db, BACKUP_CONFIG_KEYS["drive_last_error"], error_message)

    now = datetime.now(BACKUP_TZ)
    today = now.strftime("%Y-%m-%d")
    _set_config(db, BACKUP_CONFIG_KEYS["last_run_date"], today)
    if automatic:
        _set_config(db, BACKUP_CONFIG_KEYS["last_auto_run_date"], today)
    _set_config(db, BACKUP_CONFIG_KEYS["last_run_at"], now.isoformat())
    _set_config(db, BACKUP_CONFIG_KEYS["last_status"], overall_status)
    _set_config(db, BACKUP_CONFIG_KEYS["last_error"], error_message)
    db.commit()
    return {
        "status": overall_status,
        "path": filepath,
        "size": size,
        "local_retained": LOCAL_BACKUP_KEEP,
        "local_deleted": len(removed),
        "google_drive": drive_result,
    }


def _run_configured_backup_in_new_session(cfg: dict, automatic: bool = False) -> dict:
    db = SessionLocal()
    try:
        return _run_configured_backup(db, cfg, automatic)
    finally:
        db.close()


@router.post("/backup")
def descargar_backup(
    request: Request,
    body: AdminPasswordRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
): 
    _require_superadmin(current_user, "Solo el superadmin puede descargar respaldos")
    if not verify_password(body.password, str(current_user.password_hash)):
        raise HTTPException(status_code=403, detail="Contraseña de administrador incorrecta")
    admin_id = str(current_user.id)
    if BACKUP_COOLDOWN.get(admin_id):
        raise HTTPException(status_code=429, detail="Espere 60 segundos entre respaldos")
    # Cerrar sesión de BD antes de operar con pg_dump
    db.close()
    filepath, _ = _generate_backup_file(tempfile.gettempdir(), validate_directory=False)

    BACKUP_COOLDOWN[admin_id] = True
    background_tasks.add_task(_remove_file, filepath)

    return FileResponse(
        filepath,
        media_type="application/octet-stream",
        filename=os.path.basename(filepath),
    )


@router.get("/backup/settings")
def obtener_backup_settings(
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_superadmin(current_user, "Solo el superadmin puede ver configuración de respaldos")
    return _backup_settings_response(db)


@router.put("/backup/settings")
def guardar_backup_settings(
    data: BackupSettingsRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_superadmin(current_user, "Solo el superadmin puede modificar configuración de respaldos")
    data = _validate_backup_settings(data)
    current_cfg = _get_config_values(db, list(BACKUP_CONFIG_KEYS.values()))
    if data.google_drive_enabled is True and not current_cfg.get(BACKUP_CONFIG_KEYS["drive_refresh_token"], ""):
        raise HTTPException(status_code=400, detail="Conecte primero la cuenta de Google Drive")
    try:
        Path(data.directory).expanduser().mkdir(parents=True, exist_ok=True)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"No se pudo crear/acceder a la ruta: {exc}")
    _set_config(db, BACKUP_CONFIG_KEYS["enabled"], "true" if data.enabled else "false")
    _set_config(db, BACKUP_CONFIG_KEYS["directory"], data.directory)
    _set_config(db, BACKUP_CONFIG_KEYS["time"], data.time)
    _set_config(db, BACKUP_CONFIG_KEYS["days"], ",".join(str(d) for d in data.days))
    if data.google_drive_enabled is not None:
        _set_config(db, BACKUP_CONFIG_KEYS["drive_enabled"], "true" if data.google_drive_enabled else "false")
    db.commit()
    background_tasks.add_task(manager.broadcast, "config_actualizada", {"tipo": "backup", "usuario_id": str(current_user.id)})
    return _backup_settings_response(db)


@router.get("/backup/google-drive/connect")
def conectar_google_drive(
    request: Request,
    current_user: Usuario = Depends(get_current_user),
):
    _require_superadmin(current_user, "Solo el superadmin puede conectar Google Drive")
    if not _google_oauth_configured():
        raise HTTPException(status_code=503, detail="Configure GOOGLE_DRIVE_CLIENT_ID y GOOGLE_DRIVE_CLIENT_SECRET")
    redirect_uri = settings.GOOGLE_DRIVE_REDIRECT_URI or str(request.url_for("google_drive_callback"))
    origin = request.headers.get("origin", "")
    if origin not in settings.allowed_origins_list:
        origin = settings.allowed_origins_list[0] if settings.allowed_origins_list else ""
    state = secrets.token_urlsafe(32)
    with GOOGLE_OAUTH_STATES_LOCK:
        GOOGLE_OAUTH_STATES[state] = {
            "user_id": str(current_user.id),
            "origin": origin,
            "redirect_uri": redirect_uri,
        }
    query = urlencode({
        "client_id": settings.GOOGLE_DRIVE_CLIENT_ID,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "openid email https://www.googleapis.com/auth/drive.file",
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "true",
        "state": state,
    })
    return {"authorization_url": f"https://accounts.google.com/o/oauth2/v2/auth?{query}"}


def _oauth_result_page(title: str, message: str, origin: str = "", success: bool = False) -> HTMLResponse:
    safe_title = html.escape(title)
    safe_message = html.escape(message)
    event = json.dumps({"type": "ferreteria-google-drive", "success": success})
    target_origin = json.dumps(origin or "*")
    page = f"""<!doctype html><html lang=\"es\"><head><meta charset=\"utf-8\">
    <title>{safe_title}</title></head><body style=\"font-family:sans-serif;padding:2rem\">
    <h2>{safe_title}</h2><p>{safe_message}</p><p>Puede cerrar esta ventana.</p>
    <script>if(window.opener){{window.opener.postMessage({event},{target_origin});if({str(success).lower()}){{setTimeout(()=>window.close(),800);}}}}</script>
    </body></html>"""
    return HTMLResponse(page, status_code=200 if success else 400)


@router.get("/backup/google-drive/callback", name="google_drive_callback")
def google_drive_callback(
    state: str = "",
    code: str = "",
    error: str = "",
    db: Session = Depends(get_db),
):
    with GOOGLE_OAUTH_STATES_LOCK:
        state_data = GOOGLE_OAUTH_STATES.pop(state, None) if state else None
    if not state_data:
        return _oauth_result_page("Conexión vencida", "Vuelva a iniciar la conexión desde el panel de backups.")
    origin = str(state_data.get("origin", ""))
    if error:
        return _oauth_result_page("Conexión cancelada", f"Google devolvió: {error}", origin)
    if not code:
        return _oauth_result_page("Conexión incompleta", "Google no devolvió el código de autorización.", origin)
    try:
        initiator = db.query(Usuario).filter(Usuario.id == state_data["user_id"]).first()
        if not initiator or not is_superadmin(initiator):
            raise GoogleDriveError("El superadmin que inició la conexión ya no está autorizado")
        tokens = GoogleDriveClient.exchange_authorization_code(
            settings.GOOGLE_DRIVE_CLIENT_ID,
            settings.GOOGLE_DRIVE_CLIENT_SECRET,
            str(state_data["redirect_uri"]),
            code,
        )
        refresh_token = str(tokens.get("refresh_token", ""))
        access_token = str(tokens.get("access_token", ""))
        if not refresh_token or not access_token:
            raise GoogleDriveError("Google no devolvió autorización permanente; intente conectar nuevamente")
        account = GoogleDriveClient.account_email(access_token)
        client = GoogleDriveClient(
            settings.GOOGLE_DRIVE_CLIENT_ID,
            settings.GOOGLE_DRIVE_CLIENT_SECRET,
            refresh_token,
        )
        folder_id = client.ensure_folder(None)
        _set_config(db, BACKUP_CONFIG_KEYS["drive_refresh_token"], encrypt_secret(refresh_token, settings.SECRET_KEY))
        _set_config(db, BACKUP_CONFIG_KEYS["drive_account"], account)
        _set_config(db, BACKUP_CONFIG_KEYS["drive_folder_id"], folder_id)
        _set_config(db, BACKUP_CONFIG_KEYS["drive_last_status"], "connected")
        _set_config(db, BACKUP_CONFIG_KEYS["drive_last_error"], "")
        db.commit()
        return _oauth_result_page("Google Drive conectado", f"Cuenta conectada: {account or 'autorizada'}", origin, True)
    except Exception as exc:
        db.rollback()
        return _oauth_result_page("No se pudo conectar Google Drive", str(exc)[:500], origin)


@router.post("/backup/google-drive/disconnect")
def desconectar_google_drive(
    body: AdminPasswordRequest,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_superadmin(current_user, "Solo el superadmin puede desconectar Google Drive")
    if not verify_password(body.password, str(current_user.password_hash)):
        raise HTTPException(status_code=403, detail="Contraseña de administrador incorrecta")
    for key in ("drive_refresh_token", "drive_account", "drive_folder_id", "drive_last_upload_at", "drive_last_error"):
        _set_config(db, BACKUP_CONFIG_KEYS[key], "")
    _set_config(db, BACKUP_CONFIG_KEYS["drive_enabled"], "false")
    _set_config(db, BACKUP_CONFIG_KEYS["drive_last_status"], "disconnected")
    db.commit()
    return _backup_settings_response(db)


@router.post("/backup/run-configured")
def generar_backup_configurado(
    body: AdminPasswordRequest,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_superadmin(current_user, "Solo el superadmin puede generar respaldos")
    if not verify_password(body.password, str(current_user.password_hash)):
        raise HTTPException(status_code=403, detail="Contraseña de administrador incorrecta")
    settings_data = _backup_settings_response(db)
    try:
        return _run_configured_backup(db, settings_data)
    except HTTPException:
        raise
    except Exception as exc:
        now = datetime.now(BACKUP_TZ)
        _set_config(db, BACKUP_CONFIG_KEYS["last_run_date"], now.strftime("%Y-%m-%d"))
        _set_config(db, BACKUP_CONFIG_KEYS["last_run_at"], now.isoformat())
        _set_config(db, BACKUP_CONFIG_KEYS["last_status"], "error")
        _set_config(db, BACKUP_CONFIG_KEYS["last_error"], str(exc)[:500])
        db.commit()
        raise HTTPException(status_code=500, detail=f"No se pudo generar el backup: {str(exc)[:500]}")


@router.post("/restore")
async def restaurar_backup(
    request: Request,
    file: UploadFile = File(...),
    password: str = Form(...),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
): 
    _require_superadmin(current_user, "Solo el superadmin puede restaurar respaldos")
    if not settings.ENABLE_DB_RESTORE:
        raise HTTPException(status_code=403, detail="Restauración deshabilitada en este servidor")
    if not verify_password(password, str(current_user.password_hash)):
        raise HTTPException(status_code=403, detail="Contraseña de administrador incorrecta")
    admin_id = str(current_user.id)
    if RESTORE_COOLDOWN.get(admin_id):
        raise HTTPException(status_code=429, detail="Espere 5 minutos entre restauraciones")
    # Cerrar sesión de BD antes de matar conexiones con pg_terminate_backend
    db.close()
    """Restaura la base de datos desde un respaldo PostgreSQL en formato custom."""
    if not file.filename:
        raise HTTPException(400, detail="Nombre de archivo no proporcionado")

    filename = file.filename or "backup.dump"
    extension = Path(filename).suffix.lower()
    if extension not in {".dump", ".backup", ".fubackup"}:
        raise HTTPException(400, detail="Solo se permiten archivos .dump, .backup o .fubackup")

    max_bytes = settings.BACKUP_RESTORE_MAX_BYTES
    if file.size and file.size > max_bytes:
        raise HTTPException(413, detail=f"El archivo es demasiado grande (máx. {max_bytes // (1024 ** 2)} MB)")

    db_url = get_db_url()
    if not db_url:
        raise HTTPException(500, detail="DATABASE_URL no está configurada")

    conn_args, env = parse_postgres_dsn(db_url)

    timestamp = utc_now().strftime("%Y%m%d_%H%M%S")
    work_dir = Path(tempfile.mkdtemp(prefix=f"ferreteria_restore_{timestamp}_"))
    uploaded_file = work_dir / f"uploaded{extension}"

    try:
        bytes_written = 0
        while chunk := await file.read(1024 * 1024):
            bytes_written += len(chunk)
            if bytes_written > max_bytes:
                raise HTTPException(413, detail=f"El archivo es demasiado grande (máx. {max_bytes // (1024 ** 2)} MB)")
            await asyncio.to_thread(_append_bytes, str(uploaded_file), chunk)
    except HTTPException:
        shutil.rmtree(work_dir, ignore_errors=True)
        raise
    except Exception as e:
        shutil.rmtree(work_dir, ignore_errors=True)
        raise HTTPException(500, detail=f"Error al guardar archivo temporal: {str(e)}")

    restore_file = uploaded_file
    restored_images = False
    try:
        if extension == ".fubackup":
            if not settings.BACKUP_ENCRYPTION_KEY:
                raise HTTPException(500, detail="BACKUP_ENCRYPTION_KEY no está configurada para descifrar este backup")
            extracted_dir = work_dir / "extracted"
            extracted_dir.mkdir()
            try:
                await asyncio.to_thread(
                    extract_encrypted_bundle,
                    uploaded_file,
                    extracted_dir,
                    settings.BACKUP_ENCRYPTION_KEY,
                )
            except Exception as exc:
                raise HTTPException(400, detail=f"El paquete cifrado no es válido: {str(exc)[:500]}")
            restore_file = extracted_dir / "database.dump"

        probe_cmd = [get_psql_path(), "-c", "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = current_database() AND pid <> pg_backend_pid();"] + conn_args
        probe = await asyncio.to_thread(subprocess.run, probe_cmd, capture_output=True, text=True, timeout=60, env=env)
        if probe.returncode != 0:
            raise HTTPException(500, detail=f"No se pudieron preparar las conexiones: {(probe.stderr or '')[:500]}")

        # Reuse conn_args but remove -d flag for pg_restore
        restore_conn_args = []
        i = 0
        while i < len(conn_args):
            if conn_args[i] in ("-h", "-p", "-U"):
                restore_conn_args.extend([conn_args[i], conn_args[i+1]])
                i += 2
            else:
                i += 1

        dbname = urlparse(db_url).path.lstrip("/")
        restore_cmd = [
            get_pg_restore_path(),
            "--clean",
            "--if-exists",
            "--exit-on-error",
            "--no-owner",
            "--no-acl",
            "-d", dbname,
            str(restore_file),
        ] + restore_conn_args

        result = await asyncio.to_thread(
            subprocess.run,
            restore_cmd,
            capture_output=True,
            text=True,
            timeout=300,
            env=env,
        )
        if result.returncode != 0:
            stderr_preview = (result.stderr or "")[:500]
            raise HTTPException(500, detail=f"Error al restaurar el respaldo: {stderr_preview}")

        images_source = work_dir / "extracted" / "product-images"
        if extension == ".fubackup" and images_source.is_dir():
            images_target = Path(settings.BACKUP_PRODUCT_IMAGES_DIR)
            images_target.mkdir(parents=True, exist_ok=True)
            await asyncio.to_thread(shutil.copytree, images_source, images_target, dirs_exist_ok=True)
            restored_images = True
    except FileNotFoundError:
        raise HTTPException(500, detail="pg_restore/psql no está instalado o no se encontró en PATH")
    except subprocess.TimeoutExpired:
        raise HTTPException(504, detail="La restauración tardó demasiado")
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)

    RESTORE_COOLDOWN[admin_id] = True

    return {
        "status": "ok",
        "message": "Base de datos restaurada correctamente",
        "filename": file.filename,
        "product_images_restored": restored_images,
        "restored_at": utc_now().isoformat(),
    }


async def backup_scheduler_loop():
    while True:
        db = SessionLocal()
        try:
            cfg = _backup_settings_response(db)
            if not cfg["enabled"]:
                continue
            now = datetime.now(BACKUP_TZ)
            if now.weekday() not in cfg["days"]:
                continue
            try:
                target_hour, target_minute = [int(x) for x in str(cfg["time"]).split(":", 1)]
            except Exception:
                target_hour, target_minute = 22, 0
            current_minutes = now.hour * 60 + now.minute
            target_minutes = target_hour * 60 + target_minute
            if current_minutes < target_minutes:
                continue
            today = now.strftime("%Y-%m-%d")
            if cfg.get("last_auto_run_date") == today:
                continue
            try:
                result = await asyncio.to_thread(_run_configured_backup_in_new_session, cfg, True)
                await manager.broadcast("config_actualizada", {"tipo": "backup_auto", **result})
            except Exception as exc:
                _set_config(db, BACKUP_CONFIG_KEYS["last_run_date"], today)
                _set_config(db, BACKUP_CONFIG_KEYS["last_auto_run_date"], today)
                _set_config(db, BACKUP_CONFIG_KEYS["last_run_at"], now.isoformat())
                _set_config(db, BACKUP_CONFIG_KEYS["last_status"], "error")
                _set_config(db, BACKUP_CONFIG_KEYS["last_error"], str(exc)[:500])
                db.commit()
                await manager.broadcast("config_actualizada", {"tipo": "backup_auto_error", "error": str(exc)[:500]})
        finally:
            db.close()
            await asyncio.sleep(60)
