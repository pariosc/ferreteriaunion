import os
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from fastapi.responses import Response, FileResponse
from sqlalchemy.orm import Session
from app.core.deps import get_db, get_current_user
from app.modules.auth.models import Usuario

router = APIRouter(prefix="/config", tags=["Configuración del Sistema"])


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


def get_db_url() -> str:
    return os.getenv("DATABASE_URL", "")


def get_pg_dump_path() -> str:
    return os.getenv("PG_DUMP_PATH", "pg_dump")


@router.get("/backup")
def descargar_backup(
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    _require_any_perm(current_user, ["configuracion"], "No autorizado: configuracion")
    """Genera y descarga un respaldo SQL completo de la base de datos usando pg_dump."""
    db_url = get_db_url()
    if not db_url:
        raise HTTPException(500, detail="DATABASE_URL no está configurada en el entorno")

    if not db_url.startswith("postgresql"):
        raise HTTPException(500, detail="Esta función solo está disponible para PostgreSQL")

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"saavedra_colors_backup_{timestamp}.sql"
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
            ] + db_url.replace("postgresql://", "-d ").replace(":", " -h ").replace("@", " -U ").split(),
            capture_output=True,
            text=True,
            timeout=300,
        )
    except FileNotFoundError:
        raise HTTPException(500, detail="pg_dump no está instalado o no se encontró en PATH")
    except subprocess.TimeoutExpired:
        raise HTTPException(504, detail="El respaldo tardó demasiado. Intente más tarde.")

    if result.returncode != 0:
        return Response(
            content=f"-- ERROR al generar respaldo: {result.stderr}\n",
            media_type="application/sql",
            headers={"Content-Disposition": f"attachment; filename=error_backup.sql"},
        )

    if not os.path.exists(filepath) or os.path.getsize(filepath) == 0:
        raise HTTPException(500, detail="pg_dump no generó archivo o está vacío")

    return FileResponse(
        filepath,
        media_type="application/octet-stream",
        filename=filename,
    )


@router.post("/restore")
async def restaurar_backup(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
): 
    _require_any_perm(current_user, ["configuracion"], "No autorizado: configuracion")
    """Restaura la base de datos desde un archivo SQL generado por pg_dump."""
    if not file.filename:
        raise HTTPException(400, detail="Nombre de archivo no proporcionado")

    filename = file.filename or "backup.sql"
    if not filename.endswith('.sql'):
        raise HTTPException(400, detail="Solo se permiten archivos .sql")

    if file.size and file.size > 100 * 1024 * 1024:
        raise HTTPException(413, detail="El archivo es demasiado grande (máx. 100 MB)")

    db_url = get_db_url()
    if not db_url:
        raise HTTPException(500, detail="DATABASE_URL no está configurada")

    temp_dir = tempfile.gettempdir()
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    temp_file = os.path.join(temp_dir, f"restore_{timestamp}.sql")

    try:
        content = await file.read()
        with open(temp_file, "wb") as f:
            f.write(content)
    except Exception as e:
        raise HTTPException(500, detail=f"Error al guardar archivo temporal: {str(e)}")

    try:
        restore_cmd = [
            "psql",
            "-f", temp_file,
        ] + db_url.replace("postgresql://", "").replace(":", " -h ").replace("@", " -U ").replace("/", " -d ").split()

        result = subprocess.run(
            restore_cmd,
            capture_output=True,
            text=True,
            timeout=300,
        )
    except FileNotFoundError:
        raise HTTPException(500, detail="psql no está instalado o no se encontró en PATH")
    except subprocess.TimeoutExpired:
        raise HTTPException(504, detail="La restauración tardó demasiado")
    finally:
        if os.path.exists(temp_file):
            os.remove(temp_file)

    if result.returncode != 0:
        raise HTTPException(500, detail=f"Error al restaurar: {result.stderr[:500]}")

    return {
        "status": "ok",
        "message": "Base de datos restaurada correctamente",
        "filename": file.filename,
        "restored_at": datetime.now().isoformat(),
    }
