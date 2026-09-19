"""Subida de respaldos a Google Drive vía rclone.

Se eligió rclone en vez de un OAuth2 propio (ver la clase `GoogleDriveClient`
que existía antes en `backup_service.py`, dada de baja) porque exigía tener
dominio público + HTTPS ya funcionando antes de poder conectar (el callback
OAuth no acepta IP ni localhost en VPS) y crear un proyecto en Google Cloud
Console por cliente instalado. rclone usa su propia app registrada, así que el
login de Google nunca pasa por Google Cloud Console y funciona desde el día
uno, incluso antes de tener dominio.

La autorización (login de Google) SÍ requiere un navegador real, y un
servidor/VPS no tiene uno -- pero no hace falta terminal en el servidor: el
usuario corre `rclone authorize "drive"` en su PROPIA computadora (ahí sí hay
navegador), pega el token JSON que eso le imprime en el panel de Superadmin,
y `crear_remote_desde_token()` de acá abajo arma el remote de rclone en el
servidor sin sesión interactiva (`rclone config create --non-interactive`).

rclone debe estar instalado en la imagen (ver Dockerfile) y su configuración
(`rclone.conf`) vive en un volumen persistente montado en /root/.config/rclone
-- compartido entre `backend` (donde corren los endpoints de autorizar/probar,
y la subida síncrona de "Generar ahora") y `backup-worker` (donde corre el
scheduler automático), para que ambos vean el mismo remote autorizado.

Retención remota: a diferencia de la integración con Google Drive API directa
que sí tenía `list_backups()`/`delete_file()` con IDs propios de Drive, acá
`list_remote_backups()` usa `rclone lsjson` y el NOMBRE del archivo como
identificador (ya incluye el timestamp, es único) para poder reusar
`retention_partition()` de `backup_service.py` sin cambios.
"""
import json
import subprocess
from typing import Any


class RcloneError(Exception):
    pass


def _destino(remote: str, carpeta: str) -> str:
    carpeta = (carpeta or "").strip().strip("/")
    return f"{remote}:{carpeta}" if carpeta else f"{remote}:"


def _run_rclone(args: list, timeout: int) -> str:
    try:
        result = subprocess.run(
            ["rclone", *args],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except FileNotFoundError:
        raise RcloneError("rclone no está instalado en el servidor")
    except subprocess.TimeoutExpired:
        raise RcloneError(f"rclone no respondió en {timeout}s")
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()[:500]
        raise RcloneError(detail or f"rclone terminó con código {result.returncode}")
    return result.stdout


def crear_remote_desde_token(remote: str, token_json: str) -> None:
    """Crea (o reemplaza) un remote de Drive a partir del token que imprime
    `rclone authorize "drive"` corrido por el usuario en su propia computadora.
    No necesita sesión interactiva -- por eso se puede exponer como endpoint web."""
    if not remote or not remote.strip():
        raise RcloneError("Falta el nombre del remote")
    token_json = (token_json or "").strip()
    if not token_json:
        raise RcloneError("Falta el token de autorización")
    try:
        json.loads(token_json)
    except ValueError:
        raise RcloneError("El token pegado no es JSON válido -- copiá el bloque completo que imprime 'rclone authorize'")
    _run_rclone(
        ["config", "create", remote.strip(), "drive", "scope=drive.file", f"token={token_json}", "--non-interactive"],
        timeout=20,
    )


def test_remote(remote: str, carpeta: str) -> None:
    """Confirma que el remote existe (rclone.conf ya autorizado con ese nombre)
    y crea la carpeta destino si todavía no existe -- mismo comportamiento real
    que tendría la subida, para que "Probar conexión" no mienta."""
    if not remote:
        raise RcloneError("Falta el nombre del remote de rclone")
    _run_rclone(["lsd", f"{remote}:"], timeout=20)
    _run_rclone(["mkdir", _destino(remote, carpeta)], timeout=20)


def upload_backup_file(remote: str, carpeta: str, filepath: str) -> None:
    _run_rclone(["copy", filepath, _destino(remote, carpeta), "--no-traverse"], timeout=1800)


def list_remote_backups(remote: str, carpeta: str) -> list[dict[str, Any]]:
    """Lista los archivos en la carpeta remota, en la misma forma
    {"id", "name"} que espera `retention_partition()` -- rclone no tiene un
    "id" de Drive, así que se usa el nombre del archivo (único, incluye el
    timestamp) como identificador en ambos campos."""
    salida = _run_rclone(["lsjson", _destino(remote, carpeta)], timeout=60)
    if not salida.strip():
        return []
    try:
        items = json.loads(salida)
    except ValueError:
        raise RcloneError("rclone lsjson devolvió una respuesta no válida")
    return [{"id": item["Name"], "name": item["Name"]} for item in items if not item.get("IsDir")]


def delete_remote_file(remote: str, carpeta: str, filename: str) -> None:
    destino = _destino(remote, carpeta)
    ruta = f"{destino}/{filename}" if not destino.endswith(":") else f"{destino}{filename}"
    _run_rclone(["deletefile", ruta], timeout=30)
