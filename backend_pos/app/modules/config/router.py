import os
import asyncio
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from urllib.parse import urlparse, unquote
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, UploadFile, File, Request, Form
from fastapi.responses import FileResponse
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

router = APIRouter(prefix="/config", tags=["Configuración del Sistema"])

BACKUP_COOLDOWN = TTLCache(maxsize=100, ttl=60)
RESTORE_COOLDOWN = TTLCache(maxsize=100, ttl=5 * 60)
BACKUP_TZ = ZoneInfo("America/La_Paz")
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


class WhatsAppConfigRequest(BaseModel):
    enabled: bool = False
    mode: str = "manual"
    access_token: str | None = None
    phone_number_id: str | None = None
    api_version: str = "v20.0"
    template_preparado_listo: str = "preparado_listo"
    template_language: str = "es"
    default_country_code: str = "591"


class PoliticaPreciosRequest(BaseModel):
    descuento_maximo_porcentaje: float = 0
    margen_minimo_global_porcentaje: float = 0


WHATSAPP_CONFIG_KEYS = {
    "enabled": "WHATSAPP_ENABLED",
    "mode": "WHATSAPP_MODE",
    "access_token": "WHATSAPP_ACCESS_TOKEN",
    "phone_number_id": "WHATSAPP_PHONE_NUMBER_ID",
    "api_version": "WHATSAPP_API_VERSION",
    "template_preparado_listo": "WHATSAPP_TEMPLATE_PREPARADO_LISTO",
    "template_language": "WHATSAPP_TEMPLATE_LANGUAGE",
    "default_country_code": "WHATSAPP_DEFAULT_COUNTRY_CODE",
}


def _set_config(db: Session, key: str, value: str | None):
    row = db.query(ConfiguracionSistema).filter(ConfiguracionSistema.clave == key).first()
    if not row:
        row = ConfiguracionSistema(clave=key)
        db.add(row)
    row.valor = value or ""


def _get_config_map(db: Session) -> dict[str, str]:
    rows = db.query(ConfiguracionSistema).filter(
        ConfiguracionSistema.clave.in_(WHATSAPP_CONFIG_KEYS.values())
    ).all()
    return {r.clave: r.valor or "" for r in rows}


def _get_config_values(db: Session, keys: list[str]) -> dict[str, str]:
    rows = db.query(ConfiguracionSistema).filter(ConfiguracionSistema.clave.in_(keys)).all()
    return {r.clave: r.valor or "" for r in rows}


def _mask(value: str) -> str:
    if not value:
        return ""
    if len(value) <= 8:
        return "********"
    return f"{value[:4]}...{value[-4:]}"


def _has_any_perm(user: Usuario, required: list[str]) -> bool:
    if user.rol and (user.rol.nombre or '').lower() == 'admin':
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
    if not (user.rol and (user.rol.nombre or '').lower() == 'admin'):
        raise HTTPException(status_code=403, detail=detail)


def get_db_url() -> str:
    return settings.DATABASE_URL or ""


@router.get("/whatsapp")
def obtener_config_whatsapp(
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_admin(current_user, "Solo el administrador puede ver configuración de WhatsApp")
    cfg = _get_config_map(db)
    token = cfg.get("WHATSAPP_ACCESS_TOKEN", settings.WHATSAPP_ACCESS_TOKEN)
    return {
        "enabled": (cfg.get("WHATSAPP_ENABLED", str(settings.WHATSAPP_ENABLED)).lower() == "true"),
        "mode": cfg.get("WHATSAPP_MODE", settings.WHATSAPP_MODE),
        "access_token_masked": _mask(token),
        "has_access_token": bool(token),
        "phone_number_id": cfg.get("WHATSAPP_PHONE_NUMBER_ID", settings.WHATSAPP_PHONE_NUMBER_ID),
        "api_version": cfg.get("WHATSAPP_API_VERSION", settings.WHATSAPP_API_VERSION),
        "template_preparado_listo": cfg.get("WHATSAPP_TEMPLATE_PREPARADO_LISTO", settings.WHATSAPP_TEMPLATE_PREPARADO_LISTO),
        "template_language": cfg.get("WHATSAPP_TEMPLATE_LANGUAGE", settings.WHATSAPP_TEMPLATE_LANGUAGE),
        "default_country_code": cfg.get("WHATSAPP_DEFAULT_COUNTRY_CODE", settings.WHATSAPP_DEFAULT_COUNTRY_CODE),
    }


@router.put("/whatsapp")
def guardar_config_whatsapp(
    data: WhatsAppConfigRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_admin(current_user, "Solo el administrador puede modificar configuración de WhatsApp")
    if data.mode not in {"manual", "api", "disabled"}:
        raise HTTPException(status_code=400, detail="Modo de WhatsApp inválido")
    _set_config(db, "WHATSAPP_ENABLED", "true" if data.enabled else "false")
    _set_config(db, "WHATSAPP_MODE", data.mode)
    if data.access_token is not None and data.access_token.strip():
        _set_config(db, "WHATSAPP_ACCESS_TOKEN", data.access_token.strip())
    _set_config(db, "WHATSAPP_PHONE_NUMBER_ID", (data.phone_number_id or "").strip())
    _set_config(db, "WHATSAPP_API_VERSION", (data.api_version or "v20.0").strip())
    _set_config(db, "WHATSAPP_TEMPLATE_PREPARADO_LISTO", (data.template_preparado_listo or "preparado_listo").strip())
    _set_config(db, "WHATSAPP_TEMPLATE_LANGUAGE", (data.template_language or "es").strip())
    _set_config(db, "WHATSAPP_DEFAULT_COUNTRY_CODE", (data.default_country_code or "591").strip())
    db.commit()
    background_tasks.add_task(manager.broadcast, "config_actualizada", {"tipo": "whatsapp", "usuario_id": str(current_user.id)})
    return obtener_config_whatsapp(db, current_user)


PRECIOS_CONFIG_KEYS = {
    "descuento_maximo_porcentaje": "DESCUENTO_MAXIMO_PORCENTAJE",
    "margen_minimo_global_porcentaje": "MARGEN_MINIMO_GLOBAL_PORCENTAJE",
}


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
    _set_config(db, "DESCUENTO_MAXIMO_PORCENTAJE", str(data.descuento_maximo_porcentaje))
    _set_config(db, "MARGEN_MINIMO_GLOBAL_PORCENTAJE", str(data.margen_minimo_global_porcentaje))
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
    days = sorted(set(int(d) for d in data.days))
    if not days or any(d < 0 or d > 6 for d in days):
        raise HTTPException(status_code=400, detail="Seleccione al menos un día válido")
    data.directory = _validate_backup_directory(data.directory.strip())
    data.time = f"{hour:02d}:{minute:02d}"
    data.days = days
    return data


def _backup_settings_response(db: Session) -> dict:
    cfg = _get_config_values(db, list(BACKUP_CONFIG_KEYS.values()))
    now = datetime.now(BACKUP_TZ)
    days_raw = cfg.get(BACKUP_CONFIG_KEYS["days"], "0,1,2,3,4,5,6") or "0,1,2,3,4,5,6"
    try:
        days = [int(x) for x in days_raw.split(",") if x != ""]
    except ValueError:
        days = [0, 1, 2, 3, 4, 5, 6]
    return {
        "enabled": (cfg.get(BACKUP_CONFIG_KEYS["enabled"], "false").lower() == "true"),
        "directory": cfg.get(BACKUP_CONFIG_KEYS["directory"], "/app/backups") or "/app/backups",
        "time": cfg.get(BACKUP_CONFIG_KEYS["time"], "22:00") or "22:00",
        "days": days,
        "last_run_date": cfg.get(BACKUP_CONFIG_KEYS["last_run_date"], "") or None,
        "last_auto_run_date": cfg.get(BACKUP_CONFIG_KEYS["last_auto_run_date"], "") or None,
        "last_run_at": cfg.get(BACKUP_CONFIG_KEYS["last_run_at"], "") or None,
        "last_status": cfg.get(BACKUP_CONFIG_KEYS["last_status"], "") or None,
        "last_error": cfg.get(BACKUP_CONFIG_KEYS["last_error"], "") or None,
        "server_now": now.isoformat(),
        "server_time": now.strftime("%H:%M"),
        "server_weekday": now.weekday(),
    }


def _generate_backup_file(directory: str) -> tuple[str, int]:
    db_url = get_db_url()
    if not db_url:
        raise HTTPException(500, detail="DATABASE_URL no está configurada en el entorno")

    target_dir = Path(_validate_backup_directory(directory))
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


@router.post("/backup")
def descargar_backup(
    request: Request,
    body: AdminPasswordRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
): 
    _require_admin(current_user, "Solo el administrador puede descargar respaldos")
    if not verify_password(body.password, str(current_user.password_hash)):
        raise HTTPException(status_code=403, detail="Contraseña de administrador incorrecta")
    admin_id = str(current_user.id)
    if BACKUP_COOLDOWN.get(admin_id):
        raise HTTPException(status_code=429, detail="Espere 60 segundos entre respaldos")
    # Cerrar sesión de BD antes de operar con pg_dump
    db.close()
    filepath, _ = _generate_backup_file(tempfile.gettempdir())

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
    _require_admin(current_user, "Solo el administrador puede ver configuración de respaldos")
    return _backup_settings_response(db)


@router.put("/backup/settings")
def guardar_backup_settings(
    data: BackupSettingsRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_admin(current_user, "Solo el administrador puede modificar configuración de respaldos")
    data = _validate_backup_settings(data)
    try:
        Path(data.directory).expanduser().mkdir(parents=True, exist_ok=True)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"No se pudo crear/acceder a la ruta: {exc}")
    _set_config(db, BACKUP_CONFIG_KEYS["enabled"], "true" if data.enabled else "false")
    _set_config(db, BACKUP_CONFIG_KEYS["directory"], data.directory)
    _set_config(db, BACKUP_CONFIG_KEYS["time"], data.time)
    _set_config(db, BACKUP_CONFIG_KEYS["days"], ",".join(str(d) for d in data.days))
    db.commit()
    background_tasks.add_task(manager.broadcast, "config_actualizada", {"tipo": "backup", "usuario_id": str(current_user.id)})
    return _backup_settings_response(db)


@router.post("/backup/run-configured")
def generar_backup_configurado(
    body: AdminPasswordRequest,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_admin(current_user, "Solo el administrador puede generar respaldos")
    if not verify_password(body.password, str(current_user.password_hash)):
        raise HTTPException(status_code=403, detail="Contraseña de administrador incorrecta")
    settings_data = _backup_settings_response(db)
    db.close()
    filepath, size = _generate_backup_file(settings_data["directory"])
    db2 = SessionLocal()
    try:
        now = datetime.now(BACKUP_TZ)
        _set_config(db2, BACKUP_CONFIG_KEYS["last_run_date"], now.strftime("%Y-%m-%d"))
        _set_config(db2, BACKUP_CONFIG_KEYS["last_run_at"], now.isoformat())
        _set_config(db2, BACKUP_CONFIG_KEYS["last_status"], "ok")
        _set_config(db2, BACKUP_CONFIG_KEYS["last_error"], "")
        db2.commit()
    finally:
        db2.close()
    return {"status": "ok", "path": filepath, "size": size}


@router.post("/restore")
async def restaurar_backup(
    request: Request,
    file: UploadFile = File(...),
    password: str = Form(...),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
): 
    _require_admin(current_user, "Solo el administrador puede restaurar respaldos")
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
    if not (filename.endswith('.dump') or filename.endswith('.backup')):
        raise HTTPException(400, detail="Solo se permiten archivos .dump o .backup")

    if file.size and file.size > 100 * 1024 * 1024:
        raise HTTPException(413, detail="El archivo es demasiado grande (máx. 100 MB)")

    db_url = get_db_url()
    if not db_url:
        raise HTTPException(500, detail="DATABASE_URL no está configurada")

    conn_args, env = parse_postgres_dsn(db_url)

    temp_dir = tempfile.gettempdir()
    timestamp = utc_now().strftime("%Y%m%d_%H%M%S")
    temp_file = os.path.join(temp_dir, f"restore_{timestamp}.dump")

    try:
        bytes_written = 0
        while chunk := await file.read(1024 * 1024):
            bytes_written += len(chunk)
            if bytes_written > 100 * 1024 * 1024:
                raise HTTPException(413, detail="El archivo es demasiado grande (máx. 100 MB)")
            await asyncio.to_thread(_append_bytes, temp_file, chunk)
    except Exception as e:
        raise HTTPException(500, detail=f"Error al guardar archivo temporal: {str(e)}")

    try:
        probe_cmd = [get_psql_path(), "-c", "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = current_database() AND pid <> pg_backend_pid();"] + conn_args
        await asyncio.to_thread(subprocess.run, probe_cmd, capture_output=True, text=True, timeout=60, env=env)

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
            "--no-owner",
            "--no-acl",
            "-d", dbname,
            temp_file,
        ] + restore_conn_args

        result = await asyncio.to_thread(
            subprocess.run,
            restore_cmd,
            capture_output=True,
            text=True,
            timeout=300,
            env=env,
        )
    except FileNotFoundError:
        raise HTTPException(500, detail="pg_restore/psql no está instalado o no se encontró en PATH")
    except subprocess.TimeoutExpired:
        raise HTTPException(504, detail="La restauración tardó demasiado")
    finally:
        if os.path.exists(temp_file):
            os.remove(temp_file)

    if result.returncode != 0:
        stderr_preview = (result.stderr or "")[:500]
        raise HTTPException(500, detail=f"Error al restaurar el respaldo: {stderr_preview}")

    RESTORE_COOLDOWN[admin_id] = True

    return {
        "status": "ok",
        "message": "Base de datos restaurada correctamente",
        "filename": file.filename,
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
                filepath, size = await asyncio.to_thread(_generate_backup_file, cfg["directory"])
                _set_config(db, BACKUP_CONFIG_KEYS["last_run_date"], today)
                _set_config(db, BACKUP_CONFIG_KEYS["last_auto_run_date"], today)
                _set_config(db, BACKUP_CONFIG_KEYS["last_run_at"], now.isoformat())
                _set_config(db, BACKUP_CONFIG_KEYS["last_status"], "ok")
                _set_config(db, BACKUP_CONFIG_KEYS["last_error"], "")
                db.commit()
                await manager.broadcast("config_actualizada", {"tipo": "backup_auto", "path": filepath, "size": size})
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
