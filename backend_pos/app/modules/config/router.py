import os
import subprocess
import tempfile
from datetime import datetime
from urllib.parse import urlparse, unquote
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Request, Form
from fastapi.responses import FileResponse
from cachetools import TTLCache
from app.core.deps import get_current_user
from app.core.config import settings
from app.core.security import verify_password
from app.modules.auth.models import Usuario
from sqlalchemy.orm import Session
from app.core.database import get_db
from pydantic import BaseModel
from app.modules.config.models import ConfiguracionSistema

router = APIRouter(prefix="/config", tags=["Configuración del Sistema"])

BACKUP_COOLDOWN = TTLCache(maxsize=100, ttl=60)
RESTORE_COOLDOWN = TTLCache(maxsize=100, ttl=5 * 60)


class AdminPasswordRequest(BaseModel):
    password: str


class WhatsAppConfigRequest(BaseModel):
    enabled: bool = False
    mode: str = "manual"
    access_token: str | None = None
    phone_number_id: str | None = None
    api_version: str = "v20.0"
    template_preparado_listo: str = "preparado_listo"
    template_language: str = "es"
    default_country_code: str = "591"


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
    return obtener_config_whatsapp(db, current_user)


def get_pg_dump_path() -> str:
    return os.getenv("PG_DUMP_PATH", "pg_dump")


def get_pg_restore_path() -> str:
    return os.getenv("PG_RESTORE_PATH", "pg_restore")


def get_psql_path() -> str:
    return os.getenv("PSQL_PATH", "psql")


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

    db_url = get_db_url()
    if not db_url:
        raise HTTPException(500, detail="DATABASE_URL no está configurada en el entorno")

    conn_args, env = parse_postgres_dsn(db_url)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"saavedra_colors_backup_{timestamp}.dump"
    temp_dir = tempfile.gettempdir()
    filepath = os.path.join(temp_dir, filename)

    try:
        result = subprocess.run(
            [
                get_pg_dump_path(),
                "-f", filepath,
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

    if not os.path.exists(filepath) or os.path.getsize(filepath) == 0:
        raise HTTPException(500, detail="pg_dump no generó archivo o está vacío")

    BACKUP_COOLDOWN[admin_id] = True

    return FileResponse(
        filepath,
        media_type="application/octet-stream",
        filename=filename,
    )


@router.post("/restore")
async def restaurar_backup(
    request: Request,
    file: UploadFile = File(...),
    password: str = Form(...),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
): 
    _require_admin(current_user, "Solo el administrador puede restaurar respaldos")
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
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    temp_file = os.path.join(temp_dir, f"restore_{timestamp}.dump")

    try:
        content = await file.read()
        with open(temp_file, "wb") as f:
            f.write(content)
    except Exception as e:
        raise HTTPException(500, detail=f"Error al guardar archivo temporal: {str(e)}")

    try:
        probe_cmd = [get_psql_path(), "-c", "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = current_database() AND pid <> pg_backend_pid();"] + conn_args
        subprocess.run(probe_cmd, capture_output=True, text=True, timeout=60, env=env)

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

        result = subprocess.run(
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
        "restored_at": datetime.now().isoformat(),
    }
