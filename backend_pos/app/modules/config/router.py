import os
import asyncio
import logging
import secrets
import shutil
import subprocess
import tempfile
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo
from urllib.parse import urlparse, unquote
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, UploadFile, File, Request, Form
from fastapi.responses import FileResponse, HTMLResponse
from cachetools import TTLCache
from app.core.deps import get_current_user
from app.core.config import settings
from app.core.security import verify_password
from app.core.timezone import utc_now
from app.modules.auth.models import Usuario
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.core.database import get_db, SessionLocal, engine
from app.core.websocket_manager import manager
from app.core.audit import LogAuditoria
from pydantic import BaseModel
from app.modules.config.models import ConfiguracionSistema
from app.core.scope import assert_superadmin, is_admin, is_superadmin, require_user_cuenta_admin
from app.modules.config.system_shutdown import (
    get_shutdown_status,
    save_shutdown_status,
)
from app.modules.config.backup_service import (
    create_encrypted_bundle,
    extract_encrypted_bundle,
    retention_partition,
    synchronize_directory_snapshot,
)
from app.core.rclone_backup import (
    RcloneError,
    crear_remote_desde_token,
    delete_remote_file,
    list_remote_backups,
    test_remote as test_rclone_remote,
    upload_backup_file as upload_backup_file_rclone,
)

router = APIRouter(prefix="/config", tags=["Configuración del Sistema"])
logger = logging.getLogger(__name__)

BACKUP_COOLDOWN = TTLCache(maxsize=100, ttl=60)
RESTORE_COOLDOWN = TTLCache(maxsize=100, ttl=5 * 60)
RESTORE_IN_PROGRESS = threading.Event()
BACKUP_TZ = ZoneInfo("America/La_Paz")
LOCAL_BACKUP_KEEP = 3
LOCAL_ENCRYPTED_BACKUP_KEEP = 3
BACKUP_RETRY_MINUTES = 30
BACKUP_MAX_ATTEMPTS_PER_DAY = 3
BACKUP_ADVISORY_LOCK_ID = 0x46554241434B5550
BACKUP_CONFIG_KEYS = {
    "enabled": "BACKUP_AUTOMATICO_ENABLED",
    "directory": "BACKUP_AUTOMATICO_DIRECTORY",
    "time": "BACKUP_AUTOMATICO_TIME",
    "days": "BACKUP_AUTOMATICO_DAYS",
    "last_run_date": "BACKUP_AUTOMATICO_LAST_RUN_DATE",
    "last_auto_run_date": "BACKUP_AUTOMATICO_LAST_AUTO_RUN_DATE",
    "last_auto_local_run_date": "BACKUP_AUTOMATICO_LAST_AUTO_LOCAL_RUN_DATE",
    "last_run_at": "BACKUP_AUTOMATICO_LAST_RUN_AT",
    "last_status": "BACKUP_AUTOMATICO_LAST_STATUS",
    "last_error": "BACKUP_AUTOMATICO_LAST_ERROR",
    "last_attempt_at": "BACKUP_AUTOMATICO_LAST_ATTEMPT_AT",
    "attempts_date": "BACKUP_AUTOMATICO_ATTEMPTS_DATE",
    "attempts_count": "BACKUP_AUTOMATICO_ATTEMPTS_COUNT",
    "drive_enabled": "BACKUP_GOOGLE_DRIVE_ENABLED",
    "drive_remote": "BACKUP_GOOGLE_DRIVE_REMOTE",
    "drive_carpeta": "BACKUP_GOOGLE_DRIVE_CARPETA",
    "drive_last_upload_at": "BACKUP_GOOGLE_DRIVE_LAST_UPLOAD_AT",
    "drive_last_status": "BACKUP_GOOGLE_DRIVE_LAST_STATUS",
    "drive_last_error": "BACKUP_GOOGLE_DRIVE_LAST_ERROR",
}


def is_restore_in_progress() -> bool:
    return RESTORE_IN_PROGRESS.is_set()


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


class DriveBackupConfigRequest(BaseModel):
    enabled: bool = False
    remote: str = ""
    carpeta: str = ""


class DriveAuthorizeRequest(BaseModel):
    remote: str
    token: str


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


def _safe_int(value: str | int | None, default: int = 0) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return default


def _automatic_backup_retry_allowed(cfg: dict, now: datetime) -> bool:
    today = now.strftime("%Y-%m-%d")
    if cfg.get("last_auto_run_date") == today:
        return False
    attempts_count = cfg.get("attempts_count", 0) if cfg.get("attempts_date") == today else 0
    if attempts_count >= BACKUP_MAX_ATTEMPTS_PER_DAY:
        return False
    last_attempt_at = cfg.get("last_attempt_at")
    if not last_attempt_at:
        return True
    try:
        last_attempt = datetime.fromisoformat(str(last_attempt_at))
        if last_attempt.tzinfo is None:
            last_attempt = last_attempt.replace(tzinfo=BACKUP_TZ)
        elapsed_minutes = (now - last_attempt.astimezone(BACKUP_TZ)).total_seconds() / 60
        return elapsed_minutes >= BACKUP_RETRY_MINUTES
    except ValueError:
        return True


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


def _load_drive_config(db: Session) -> tuple[str, str] | None:
    """Devuelve (remote, carpeta) si la subida a Drive está habilitada y
    configurada, o None si está apagada/incompleta."""
    cfg = _get_config_values(db, [
        BACKUP_CONFIG_KEYS["drive_enabled"],
        BACKUP_CONFIG_KEYS["drive_remote"],
        BACKUP_CONFIG_KEYS["drive_carpeta"],
    ])
    if cfg.get(BACKUP_CONFIG_KEYS["drive_enabled"], "false").lower() != "true":
        return None
    remote = cfg.get(BACKUP_CONFIG_KEYS["drive_remote"], "")
    if not remote:
        return None
    return remote, cfg.get(BACKUP_CONFIG_KEYS["drive_carpeta"], "")


def _acquire_backup_job_lock():
    connection = engine.connect()
    try:
        acquired = bool(connection.execute(
            text("SELECT pg_try_advisory_lock(:lock_id)"),
            {"lock_id": BACKUP_ADVISORY_LOCK_ID},
        ).scalar())
        if not acquired:
            connection.close()
            return None
        return connection
    except Exception:
        connection.close()
        raise


def _release_backup_job_lock(connection) -> None:
    if connection is None:
        return
    try:
        connection.execute(
            text("SELECT pg_advisory_unlock(:lock_id)"),
            {"lock_id": BACKUP_ADVISORY_LOCK_ID},
        )
    except Exception:
        pass
    finally:
        connection.close()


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
    if (data.enabled or data.google_drive_enabled is True) and not settings.backup_encryption_secret:
        raise HTTPException(
            status_code=400,
            detail="Configure BACKUP_ENCRYPTION_KEY antes de activar respaldos automáticos",
        )
    data.directory = _validate_backup_directory(data.directory.strip())
    data.time = f"{hour:02d}:{minute:02d}"
    data.days = days
    return data


def _backup_settings_response(db: Session) -> dict:
    cfg = _get_config_values(db, list(BACKUP_CONFIG_KEYS.values()))
    now = datetime.now(BACKUP_TZ)
    attempts_date = cfg.get(BACKUP_CONFIG_KEYS["attempts_date"], "") or None
    attempts_count = _safe_int(cfg.get(BACKUP_CONFIG_KEYS["attempts_count"])) if attempts_date == now.strftime("%Y-%m-%d") else 0
    enabled = cfg.get(BACKUP_CONFIG_KEYS["enabled"], "false").lower() == "true"
    directory = cfg.get(BACKUP_CONFIG_KEYS["directory"], "/app/backups") or "/app/backups"
    last_run_at = cfg.get(BACKUP_CONFIG_KEYS["last_run_at"], "") or None
    stale = enabled and not last_run_at
    if enabled and last_run_at:
        try:
            parsed_last_run = datetime.fromisoformat(last_run_at)
            if parsed_last_run.tzinfo is None:
                parsed_last_run = parsed_last_run.replace(tzinfo=BACKUP_TZ)
            stale = now - parsed_last_run.astimezone(BACKUP_TZ) > timedelta(hours=26)
        except ValueError:
            stale = True

    def latest_metadata(pattern: str) -> dict | None:
        try:
            target = Path(_validate_backup_directory(directory))
            files = sorted(
                target.glob(pattern),
                key=lambda item: (item.stat().st_mtime, item.name),
                reverse=True,
            )
            if not files:
                return None
            latest = files[0]
            return {
                "name": latest.name,
                "size": latest.stat().st_size,
                "updated_at": datetime.fromtimestamp(latest.stat().st_mtime, BACKUP_TZ).isoformat(),
            }
        except (OSError, HTTPException):
            return None

    return {
        "enabled": enabled,
        "directory": directory,
        "time": cfg.get(BACKUP_CONFIG_KEYS["time"], "22:00") or "22:00",
        "days": list(range(7)),
        "last_run_date": cfg.get(BACKUP_CONFIG_KEYS["last_run_date"], "") or None,
        "last_auto_run_date": cfg.get(BACKUP_CONFIG_KEYS["last_auto_run_date"], "") or None,
        "last_auto_local_run_date": cfg.get(BACKUP_CONFIG_KEYS["last_auto_local_run_date"], "") or None,
        "last_run_at": last_run_at,
        "last_status": cfg.get(BACKUP_CONFIG_KEYS["last_status"], "") or None,
        "last_error": cfg.get(BACKUP_CONFIG_KEYS["last_error"], "") or None,
        "last_attempt_at": cfg.get(BACKUP_CONFIG_KEYS["last_attempt_at"], "") or None,
        "attempts_date": attempts_date,
        "attempts_count": attempts_count,
        "google_drive_enabled": cfg.get(BACKUP_CONFIG_KEYS["drive_enabled"], "false").lower() == "true",
        "google_drive_remote": cfg.get(BACKUP_CONFIG_KEYS["drive_remote"], "") or None,
        "google_drive_carpeta": cfg.get(BACKUP_CONFIG_KEYS["drive_carpeta"], "") or None,
        "google_drive_connected": bool(cfg.get(BACKUP_CONFIG_KEYS["drive_remote"], "")),
        "google_drive_last_upload_at": cfg.get(BACKUP_CONFIG_KEYS["drive_last_upload_at"], "") or None,
        "google_drive_last_status": cfg.get(BACKUP_CONFIG_KEYS["drive_last_status"], "") or None,
        "google_drive_last_error": cfg.get(BACKUP_CONFIG_KEYS["drive_last_error"], "") or None,
        "encryption_configured": bool(settings.backup_encryption_secret),
        "restore_enabled": bool(settings.ENABLE_DB_RESTORE),
        "retention": {"local": 3, "daily": 7, "weekly": 4, "monthly": 3},
        "local_latest_dump": latest_metadata("ferreteria_union_backup_*.dump"),
        "local_latest_encrypted": latest_metadata("ferreteria_union_backup_*.fubackup"),
        "stale": stale,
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
    partial_filepath = target_dir / f".{filepath.name}.{secrets.token_hex(6)}.partial"

    try:
        result = subprocess.run(
            [
                get_pg_dump_path(),
                "-f", str(partial_filepath),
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
        partial_filepath.unlink(missing_ok=True)
        raise HTTPException(500, detail="pg_dump no está instalado o no se encontró en PATH")
    except subprocess.TimeoutExpired:
        partial_filepath.unlink(missing_ok=True)
        raise HTTPException(504, detail="El respaldo tardó demasiado. Intente más tarde.")

    if result.returncode != 0:
        partial_filepath.unlink(missing_ok=True)
        stderr_preview = (result.stderr or "")[:500]
        raise HTTPException(500, detail=f"Error al generar respaldo: {stderr_preview}")
    if not partial_filepath.exists() or partial_filepath.stat().st_size == 0:
        partial_filepath.unlink(missing_ok=True)
        raise HTTPException(500, detail="pg_dump no generó archivo o está vacío")
    os.replace(partial_filepath, filepath)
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


def _prune_local_encrypted_backups(directory: str, keep: int = LOCAL_ENCRYPTED_BACKUP_KEEP) -> list[str]:
    target_dir = Path(_validate_backup_directory(directory))
    candidates = sorted(
        target_dir.glob("ferreteria_union_backup_*.fubackup"),
        key=lambda item: (item.stat().st_mtime, item.name),
        reverse=True,
    )
    removed: list[str] = []
    for old_backup in candidates[keep:]:
        old_backup.unlink(missing_ok=True)
        removed.append(str(old_backup))
    return removed


def _copy_file_atomically(source: Path, destination: Path) -> None:
    partial = destination.with_name(f".{destination.name}.{secrets.token_hex(6)}.partial")
    try:
        shutil.copy2(source, partial)
        os.replace(partial, destination)
    finally:
        partial.unlink(missing_ok=True)


def _verify_encrypted_backup(bundle: Path) -> None:
    verify_dir = Path(tempfile.mkdtemp(prefix="ferreteria_backup_verify_"))
    try:
        extract_encrypted_bundle(bundle, verify_dir, settings.backup_encryption_secret)
    finally:
        shutil.rmtree(verify_dir, ignore_errors=True)


def _create_pre_restore_backup(directory: str) -> dict:
    filepath, size = _generate_backup_file(directory)
    encrypted_path: str | None = None
    if settings.backup_encryption_secret:
        bundle = create_encrypted_bundle(
            Path(filepath),
            Path(settings.BACKUP_PRODUCT_IMAGES_DIR),
            settings.backup_encryption_secret,
        )
        target = Path(directory) / bundle.name
        try:
            _verify_encrypted_backup(bundle)
            _copy_file_atomically(bundle, target)
            encrypted_path = str(target)
        finally:
            bundle.unlink(missing_ok=True)
        _prune_local_encrypted_backups(directory)
    _prune_local_backups(directory)
    return {"path": filepath, "size": size, "encrypted_path": encrypted_path}


def _upload_backup_to_drive(db: Session, bundle: Path) -> dict:
    if not settings.backup_encryption_secret:
        raise RcloneError("BACKUP_ENCRYPTION_KEY no está configurada")
    cfg = _load_drive_config(db)
    if cfg is None:
        raise RcloneError("Google Drive todavía no está configurado")
    remote, carpeta = cfg
    upload_backup_file_rclone(remote, carpeta, str(bundle))
    remote_files = list_remote_backups(remote, carpeta)
    kept, expired = retention_partition(remote_files)
    for item in expired:
        delete_remote_file(remote, carpeta, str(item["name"]))
    now = datetime.now(BACKUP_TZ)
    _set_config(db, BACKUP_CONFIG_KEYS["drive_last_upload_at"], now.isoformat())
    _set_config(db, BACKUP_CONFIG_KEYS["drive_last_status"], "ok")
    _set_config(db, BACKUP_CONFIG_KEYS["drive_last_error"], "")
    db.commit()
    return {
        "status": "ok",
        "filename": bundle.name,
        "size": bundle.stat().st_size,
        "retained": len(kept),
        "deleted": len(expired),
    }


def _run_configured_backup(db: Session, cfg: dict, automatic: bool = False) -> dict:
    if not settings.backup_encryption_secret:
        raise HTTPException(
            status_code=500,
            detail="BACKUP_ENCRYPTION_KEY no está configurada; no se puede crear el respaldo completo",
        )
    filepath, size = _generate_backup_file(cfg["directory"])
    local_bundle = create_encrypted_bundle(
        Path(filepath),
        Path(settings.BACKUP_PRODUCT_IMAGES_DIR),
        settings.backup_encryption_secret,
    )
    local_bundle_target = Path(cfg["directory"]) / local_bundle.name
    try:
        _verify_encrypted_backup(local_bundle)
        _copy_file_atomically(local_bundle, local_bundle_target)
    finally:
        local_bundle.unlink(missing_ok=True)
    removed = _prune_local_backups(cfg["directory"])
    removed_encrypted = _prune_local_encrypted_backups(cfg["directory"])
    now = datetime.now(BACKUP_TZ)
    today = now.strftime("%Y-%m-%d")
    if automatic:
        _set_config(db, BACKUP_CONFIG_KEYS["last_auto_local_run_date"], today)
        db.commit()
    drive_result: dict = {"enabled": bool(cfg.get("google_drive_enabled")), "status": "disabled"}
    overall_status = "ok"
    error_message = ""
    if cfg.get("google_drive_enabled"):
        try:
            drive_result = {"enabled": True, **_upload_backup_to_drive(db, local_bundle_target)}
        except Exception as exc:
            error_message = str(exc)[:500]
            overall_status = "partial"
            drive_result = {"enabled": True, "status": "error", "error": error_message}
            _set_config(db, BACKUP_CONFIG_KEYS["drive_last_status"], "error")
            _set_config(db, BACKUP_CONFIG_KEYS["drive_last_error"], error_message)

    now = datetime.now(BACKUP_TZ)
    _set_config(db, BACKUP_CONFIG_KEYS["last_run_date"], today)
    if automatic and overall_status == "ok":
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
        "local_encrypted_retained": LOCAL_ENCRYPTED_BACKUP_KEEP,
        "local_encrypted_deleted": len(removed_encrypted),
        "encrypted_path": str(local_bundle_target),
        "google_drive": drive_result,
    }


def _retry_google_drive_for_local_backup(db: Session, cfg: dict) -> dict:
    directory = Path(_validate_backup_directory(cfg["directory"]))
    bundles = sorted(
        directory.glob("ferreteria_union_backup_*.fubackup"),
        key=lambda item: (item.stat().st_mtime, item.name),
        reverse=True,
    )
    if not bundles:
        raise RcloneError("No existe un backup local cifrado para reintentar la subida")
    bundle = bundles[0]
    try:
        drive_result = {"enabled": True, **_upload_backup_to_drive(db, bundle)}
        now = datetime.now(BACKUP_TZ)
        today = now.strftime("%Y-%m-%d")
        _set_config(db, BACKUP_CONFIG_KEYS["last_auto_run_date"], today)
        _set_config(db, BACKUP_CONFIG_KEYS["last_run_date"], today)
        _set_config(db, BACKUP_CONFIG_KEYS["last_run_at"], now.isoformat())
        _set_config(db, BACKUP_CONFIG_KEYS["last_status"], "ok")
        _set_config(db, BACKUP_CONFIG_KEYS["last_error"], "")
        db.commit()
        return {
            "status": "ok",
            "encrypted_path": str(bundle),
            "google_drive": drive_result,
            "drive_retry": True,
        }
    except Exception as exc:
        error_message = str(exc)[:500]
        now = datetime.now(BACKUP_TZ)
        _set_config(db, BACKUP_CONFIG_KEYS["drive_last_status"], "error")
        _set_config(db, BACKUP_CONFIG_KEYS["drive_last_error"], error_message)
        _set_config(db, BACKUP_CONFIG_KEYS["last_run_at"], now.isoformat())
        _set_config(db, BACKUP_CONFIG_KEYS["last_status"], "partial")
        _set_config(db, BACKUP_CONFIG_KEYS["last_error"], error_message)
        db.commit()
        return {
            "status": "partial",
            "encrypted_path": str(bundle),
            "google_drive": {"enabled": True, "status": "error", "error": error_message},
            "drive_retry": True,
        }


def _run_configured_backup_in_new_session(cfg: dict, automatic: bool = False) -> dict:
    db = SessionLocal()
    try:
        return _run_configured_backup(db, cfg, automatic)
    finally:
        db.close()


def _retry_google_drive_in_new_session(cfg: dict) -> dict:
    db = SessionLocal()
    try:
        return _retry_google_drive_for_local_backup(db, cfg)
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


@router.get("/backup/latest")
def obtener_ultimo_backup(
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_superadmin(current_user, "Solo el superadmin puede consultar respaldos")
    cfg = _backup_settings_response(db)
    directory = Path(cfg["directory"])
    files = sorted(directory.glob("ferreteria_union_backup_*.fubackup"), key=lambda item: item.stat().st_mtime, reverse=True)
    if not files:
        raise HTTPException(status_code=404, detail="Todavía no existe un backup cifrado disponible")
    latest = files[0]
    return {"name": latest.name, "size": latest.stat().st_size, "updated_at": datetime.fromtimestamp(latest.stat().st_mtime, BACKUP_TZ).isoformat()}


@router.get("/backup/download/{filename}")
def descargar_backup_cifrado(
    filename: str,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_superadmin(current_user, "Solo el superadmin puede descargar respaldos")
    if Path(filename).name != filename or not filename.endswith(".fubackup"):
        raise HTTPException(status_code=400, detail="Nombre de backup inválido")
    directory = Path(_backup_settings_response(db)["directory"])
    target = directory / filename
    if not target.is_file():
        raise HTTPException(status_code=404, detail="Backup no encontrado")
    return FileResponse(target, media_type="application/octet-stream", filename=target.name)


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
    if data.google_drive_enabled is True and not current_cfg.get(BACKUP_CONFIG_KEYS["drive_remote"], ""):
        raise HTTPException(status_code=400, detail="Configure primero el remote de Google Drive en la pestaña de Drive")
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


@router.get("/backup/drive")
def obtener_backup_drive(
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_superadmin(current_user, "Solo el superadmin puede ver la configuración de Drive")
    return _backup_settings_response(db)


@router.put("/backup/drive")
def guardar_backup_drive(
    data: DriveBackupConfigRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_superadmin(current_user, "Solo el superadmin puede modificar la configuración de Drive")
    remote = (data.remote or "").strip()
    if data.enabled and not remote:
        raise HTTPException(status_code=400, detail="Debe indicar el nombre del remote de rclone (ej: gdrive)")
    _set_config(db, BACKUP_CONFIG_KEYS["drive_enabled"], "true" if data.enabled else "false")
    _set_config(db, BACKUP_CONFIG_KEYS["drive_remote"], remote)
    _set_config(db, BACKUP_CONFIG_KEYS["drive_carpeta"], (data.carpeta or "").strip())
    db.commit()
    background_tasks.add_task(manager.broadcast, "config_actualizada", {"tipo": "backup_drive", "usuario_id": str(current_user.id)})
    return _backup_settings_response(db)


@router.post("/backup/drive/authorize")
def autorizar_backup_drive(
    data: DriveAuthorizeRequest,
    current_user: Usuario = Depends(get_current_user),
):
    """Crea el remote de rclone a partir del token que el usuario obtuvo corriendo
    `rclone authorize "drive"` en su propia computadora -- sin necesitar terminal
    en el servidor. No toca `enabled`/`carpeta`; eso se guarda por separado con
    PUT /backup/drive."""
    _require_superadmin(current_user, "Solo el superadmin puede autorizar Google Drive")
    try:
        crear_remote_desde_token(data.remote, data.token)
    except RcloneError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"status": "ok"}


@router.post("/backup/drive/test")
def probar_backup_drive(
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_superadmin(current_user, "Solo el superadmin puede probar la conexión con Drive")
    cfg = _get_config_values(db, [
        BACKUP_CONFIG_KEYS["drive_remote"],
        BACKUP_CONFIG_KEYS["drive_carpeta"],
    ])
    remote = cfg.get(BACKUP_CONFIG_KEYS["drive_remote"], "")
    carpeta = cfg.get(BACKUP_CONFIG_KEYS["drive_carpeta"], "")
    if not remote:
        raise HTTPException(status_code=400, detail="Configure primero el nombre del remote de rclone")
    try:
        test_rclone_remote(remote, carpeta)
    except RcloneError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"status": "ok"}



@router.post("/backup/run-configured")
def generar_backup_configurado(
    body: AdminPasswordRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_superadmin(current_user, "Solo el superadmin puede generar respaldos")
    if not verify_password(body.password, str(current_user.password_hash)):
        raise HTTPException(status_code=403, detail="Contraseña de administrador incorrecta")
    settings_data = _backup_settings_response(db)
    job_lock = _acquire_backup_job_lock()
    if job_lock is None:
        raise HTTPException(status_code=409, detail="Ya hay otro backup en ejecución")
    try:
        result = _run_configured_backup(db, settings_data)
        background_tasks.add_task(
            manager.broadcast_superadmins,
            "config_actualizada",
            {"tipo": "backup_manual", "status": result["status"]},
        )
        return result
    except Exception as exc:
        now = datetime.now(BACKUP_TZ)
        _set_config(db, BACKUP_CONFIG_KEYS["last_run_date"], now.strftime("%Y-%m-%d"))
        _set_config(db, BACKUP_CONFIG_KEYS["last_run_at"], now.isoformat())
        _set_config(db, BACKUP_CONFIG_KEYS["last_status"], "error")
        _set_config(db, BACKUP_CONFIG_KEYS["last_error"], str(exc)[:500])
        db.commit()
        if isinstance(exc, HTTPException):
            raise
        raise HTTPException(status_code=500, detail=f"No se pudo generar el backup: {str(exc)[:500]}")
    finally:
        _release_backup_job_lock(job_lock)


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
    backup_cfg = _backup_settings_response(db)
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
    job_lock = None
    maintenance_started = False
    safety_backup: dict | None = None
    try:
        if extension == ".fubackup":
            if not settings.backup_encryption_secret:
                raise HTTPException(500, detail="BACKUP_ENCRYPTION_KEY no está configurada para descifrar este backup")
            extracted_dir = work_dir / "extracted"
            extracted_dir.mkdir()
            try:
                await asyncio.to_thread(
                    extract_encrypted_bundle,
                    uploaded_file,
                    extracted_dir,
                    settings.backup_encryption_secret,
                )
            except Exception as exc:
                raise HTTPException(400, detail=f"El paquete cifrado no es válido: {str(exc)[:500]}")
            restore_file = extracted_dir / "database.dump"

        list_cmd = [get_pg_restore_path(), "--list", str(restore_file)]
        archive_probe = await asyncio.to_thread(
            subprocess.run,
            list_cmd,
            capture_output=True,
            text=True,
            timeout=60,
            env=env,
        )
        if archive_probe.returncode != 0:
            raise HTTPException(
                400,
                detail=f"El archivo no es un backup PostgreSQL válido: {(archive_probe.stderr or '')[:500]}",
            )

        job_lock = _acquire_backup_job_lock()
        if job_lock is None:
            raise HTTPException(status_code=409, detail="Hay otro backup o restauración en ejecución")
        lock_backend_pid = int(job_lock.execute(text("SELECT pg_backend_pid()")).scalar())
        RESTORE_IN_PROGRESS.set()
        maintenance_started = True
        safety_backup = await asyncio.to_thread(_create_pre_restore_backup, backup_cfg["directory"])
        engine.dispose(close=True)

        terminate_sql = (
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE datname = current_database() "
            f"AND pid NOT IN (pg_backend_pid(), {lock_backend_pid});"
        )
        probe_cmd = [get_psql_path(), "-c", terminate_sql] + conn_args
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
            "--single-transaction",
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
            await asyncio.to_thread(synchronize_directory_snapshot, images_source, images_target)
            restored_images = True

        engine.dispose(close=True)
        audit_db = SessionLocal()
        try:
            audit_db.add(LogAuditoria(
                usuario_id=current_user.id,
                accion="RESTORE",
                tabla_afectada="sistema",
                registro_id=(file.filename or "backup")[:50],
                datos_nuevos={
                    "archivo": file.filename,
                    "imagenes_restauradas": restored_images,
                    "backup_seguridad": safety_backup,
                },
                ip_origen=request.client.host if request.client else None,
            ))
            audit_db.commit()
        except Exception:
            audit_db.rollback()
            logger.exception("La restauración terminó, pero no se pudo guardar su auditoría")
        finally:
            audit_db.close()
    except FileNotFoundError:
        raise HTTPException(500, detail="pg_restore/psql no está instalado o no se encontró en PATH")
    except subprocess.TimeoutExpired:
        raise HTTPException(504, detail="La restauración tardó demasiado")
    finally:
        engine.dispose(close=True)
        if maintenance_started:
            RESTORE_IN_PROGRESS.clear()
        _release_backup_job_lock(job_lock)
        shutil.rmtree(work_dir, ignore_errors=True)

    RESTORE_COOLDOWN[admin_id] = True

    return {
        "status": "ok",
        "message": "Base de datos restaurada correctamente",
        "filename": file.filename,
        "product_images_restored": restored_images,
        "safety_backup": safety_backup,
        "restored_at": utc_now().isoformat(),
    }


async def backup_scheduler_loop():
    while True:
        db = SessionLocal()
        job_lock = None
        cancelled = False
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
            if not _automatic_backup_retry_allowed(cfg, now):
                continue
            job_lock = _acquire_backup_job_lock()
            if job_lock is None:
                continue
            try:
                fresh_cfg = _backup_settings_response(db)
                if not fresh_cfg["enabled"] or fresh_cfg.get("last_auto_run_date") == today:
                    continue
                attempts_count = fresh_cfg.get("attempts_count", 0) if fresh_cfg.get("attempts_date") == today else 0
                if attempts_count >= BACKUP_MAX_ATTEMPTS_PER_DAY:
                    continue
                _set_config(db, BACKUP_CONFIG_KEYS["last_attempt_at"], now.isoformat())
                _set_config(db, BACKUP_CONFIG_KEYS["attempts_date"], today)
                _set_config(db, BACKUP_CONFIG_KEYS["attempts_count"], str(attempts_count + 1))
                db.commit()
                if fresh_cfg.get("last_auto_local_run_date") == today and fresh_cfg.get("google_drive_enabled"):
                    result = await asyncio.to_thread(_retry_google_drive_in_new_session, fresh_cfg)
                else:
                    result = await asyncio.to_thread(_run_configured_backup_in_new_session, fresh_cfg, True)
                await manager.broadcast_superadmins(
                    "config_actualizada",
                    {"tipo": "backup_auto", "status": result["status"]},
                )
            except Exception as exc:
                _set_config(db, BACKUP_CONFIG_KEYS["last_run_date"], today)
                _set_config(db, BACKUP_CONFIG_KEYS["last_run_at"], now.isoformat())
                _set_config(db, BACKUP_CONFIG_KEYS["last_status"], "error")
                _set_config(db, BACKUP_CONFIG_KEYS["last_error"], str(exc)[:500])
                db.commit()
                await manager.broadcast_superadmins(
                    "config_actualizada",
                    {"tipo": "backup_auto_error", "error": str(exc)[:500]},
                )
        except asyncio.CancelledError:
            cancelled = True
            raise
        except Exception:
            logger.exception("El scheduler de backups falló; se reintentará en el siguiente ciclo")
        finally:
            _release_backup_job_lock(job_lock)
            db.close()
            if not cancelled:
                await asyncio.sleep(60)
