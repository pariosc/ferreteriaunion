"""Empaquetado cifrado y cliente mínimo de Google Drive para respaldos.

El formato ``.fubackup`` es un TAR cifrado con AES-256-GCM:
magic (8 bytes) + nonce (12 bytes) + ciphertext + tag (16 bytes).
"""

from __future__ import annotations

import base64
import hashlib
import http.client
import io
import json
import os
import tarfile
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes


BACKUP_MAGIC = b"FUBKP001"
NONCE_SIZE = 12
TAG_SIZE = 16
CHUNK_SIZE = 1024 * 1024
BACKUP_TZ = ZoneInfo("America/La_Paz")


class GoogleDriveError(RuntimeError):
    pass


def _derived_key(secret: str) -> bytes:
    if not secret:
        raise ValueError("La clave de cifrado de backups no está configurada")
    return hashlib.sha256(secret.encode("utf-8")).digest()


def encrypt_secret(value: str, application_secret: str) -> str:
    key = base64.urlsafe_b64encode(_derived_key(application_secret))
    return Fernet(key).encrypt(value.encode("utf-8")).decode("ascii")


def decrypt_secret(value: str, application_secret: str) -> str:
    key = base64.urlsafe_b64encode(_derived_key(application_secret))
    try:
        return Fernet(key).decrypt(value.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError) as exc:
        raise ValueError("No se pudo descifrar la conexión guardada de Google Drive") from exc


def encrypt_file(source: Path, destination: Path, secret: str) -> None:
    nonce = os.urandom(NONCE_SIZE)
    encryptor = Cipher(algorithms.AES(_derived_key(secret)), modes.GCM(nonce)).encryptor()
    with source.open("rb") as src, destination.open("wb") as dst:
        dst.write(BACKUP_MAGIC)
        dst.write(nonce)
        while chunk := src.read(CHUNK_SIZE):
            dst.write(encryptor.update(chunk))
        dst.write(encryptor.finalize())
        dst.write(encryptor.tag)


def decrypt_file(source: Path, destination: Path, secret: str) -> None:
    total_size = source.stat().st_size
    header_size = len(BACKUP_MAGIC) + NONCE_SIZE
    if total_size <= header_size + TAG_SIZE:
        raise ValueError("El archivo de backup cifrado está incompleto")
    with source.open("rb") as src:
        if src.read(len(BACKUP_MAGIC)) != BACKUP_MAGIC:
            raise ValueError("Formato .fubackup no reconocido")
        nonce = src.read(NONCE_SIZE)
        src.seek(-TAG_SIZE, os.SEEK_END)
        tag = src.read(TAG_SIZE)
        remaining = total_size - header_size - TAG_SIZE
        src.seek(header_size)
        decryptor = Cipher(algorithms.AES(_derived_key(secret)), modes.GCM(nonce, tag)).decryptor()
        try:
            with destination.open("wb") as dst:
                while remaining:
                    chunk = src.read(min(CHUNK_SIZE, remaining))
                    if not chunk:
                        raise ValueError("El archivo de backup cifrado está truncado")
                    remaining -= len(chunk)
                    dst.write(decryptor.update(chunk))
                dst.write(decryptor.finalize())
        except Exception:
            destination.unlink(missing_ok=True)
            raise


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(CHUNK_SIZE):
            digest.update(chunk)
    return digest.hexdigest()


def create_encrypted_bundle(
    database_dump: Path,
    product_images_dir: Path,
    encryption_secret: str,
) -> Path:
    """Crea temporalmente un paquete cifrado con BD, imágenes y manifiesto."""
    images_count = 0
    images_bytes = 0
    if product_images_dir.is_dir():
        for candidate in product_images_dir.rglob("*"):
            if candidate.is_file() and not candidate.is_symlink():
                images_count += 1
                images_bytes += candidate.stat().st_size

    created_at = datetime.now(BACKUP_TZ).isoformat()
    manifest = {
        "format": "ferreteria-union-backup",
        "version": 1,
        "created_at": created_at,
        "database": {
            "filename": "database.dump",
            "bytes": database_dump.stat().st_size,
            "sha256": _sha256_file(database_dump),
        },
        "product_images": {
            "included": product_images_dir.is_dir(),
            "files": images_count,
            "bytes": images_bytes,
        },
    }

    timestamp = datetime.now(BACKUP_TZ).strftime("%Y%m%d_%H%M%S")
    tar_fd, tar_name = tempfile.mkstemp(prefix="ferreteria_union_", suffix=".tar")
    os.close(tar_fd)
    bundle_path = Path(tempfile.gettempdir()) / f"ferreteria_union_backup_{timestamp}.fubackup"
    tar_path = Path(tar_name)
    try:
        with tarfile.open(tar_path, "w") as archive:
            archive.add(database_dump, arcname="database.dump", recursive=False)
            if product_images_dir.is_dir():
                archive.add(
                    product_images_dir,
                    arcname="product-images",
                    filter=lambda item: None if item.issym() or item.islnk() else item,
                )
            manifest_bytes = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
            info = tarfile.TarInfo("manifest.json")
            info.size = len(manifest_bytes)
            info.mtime = int(time.time())
            archive.addfile(info, io.BytesIO(manifest_bytes))
        encrypt_file(tar_path, bundle_path, encryption_secret)
        return bundle_path
    except Exception:
        bundle_path.unlink(missing_ok=True)
        raise
    finally:
        tar_path.unlink(missing_ok=True)


def extract_encrypted_bundle(bundle: Path, destination: Path, encryption_secret: str) -> dict[str, Any]:
    tar_path = destination / "backup.tar"
    decrypt_file(bundle, tar_path, encryption_secret)
    try:
        with tarfile.open(tar_path, "r") as archive:
            root = destination.resolve()
            members = archive.getmembers()
            for member in members:
                target = (destination / member.name).resolve()
                if target != root and root not in target.parents:
                    raise ValueError("El backup contiene una ruta insegura")
                if member.issym() or member.islnk():
                    raise ValueError("El backup contiene enlaces no permitidos")
            archive.extractall(destination, members=members, filter="data")
        manifest_path = destination / "manifest.json"
        database_path = destination / "database.dump"
        if not manifest_path.is_file() or not database_path.is_file():
            raise ValueError("El paquete no contiene la base de datos o su manifiesto")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        expected_hash = manifest.get("database", {}).get("sha256")
        if not expected_hash or _sha256_file(database_path) != expected_hash:
            raise ValueError("La integridad de la base de datos del backup no es válida")
        return manifest
    finally:
        tar_path.unlink(missing_ok=True)


def parse_backup_datetime(name: str) -> datetime | None:
    prefix = "ferreteria_union_backup_"
    suffix = ".fubackup"
    if not name.startswith(prefix) or not name.endswith(suffix):
        return None
    try:
        return datetime.strptime(name[len(prefix):-len(suffix)], "%Y%m%d_%H%M%S")
    except ValueError:
        return None


def retention_partition(files: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Conserva la unión de 7 días, 4 semanas ISO y 3 meses, una copia por periodo."""
    dated = [(item, parse_backup_datetime(str(item.get("name", "")))) for item in files]
    dated = [(item, stamp) for item, stamp in dated if stamp is not None]
    dated.sort(key=lambda pair: pair[1], reverse=True)

    keep_ids: set[str] = set()
    seen_days: set[tuple[int, int]] = set()
    seen_weeks: set[tuple[int, int]] = set()
    seen_months: set[tuple[int, int]] = set()
    for item, stamp in dated:
        item_id = str(item.get("id", ""))
        day_key = (stamp.year, stamp.timetuple().tm_yday)
        iso = stamp.isocalendar()
        week_key = (iso.year, iso.week)
        month_key = (stamp.year, stamp.month)
        if len(seen_days) < 7 and day_key not in seen_days:
            seen_days.add(day_key)
            keep_ids.add(item_id)
        if len(seen_weeks) < 4 and week_key not in seen_weeks:
            seen_weeks.add(week_key)
            keep_ids.add(item_id)
        if len(seen_months) < 3 and month_key not in seen_months:
            seen_months.add(month_key)
            keep_ids.add(item_id)

    keep = [item for item, _ in dated if str(item.get("id", "")) in keep_ids]
    delete = [item for item, _ in dated if str(item.get("id", "")) not in keep_ids]
    return keep, delete


class GoogleDriveClient:
    TOKEN_URL = "https://oauth2.googleapis.com/token"
    DRIVE_API = "https://www.googleapis.com/drive/v3"
    DRIVE_UPLOAD_API = "https://www.googleapis.com/upload/drive/v3"

    @classmethod
    def exchange_authorization_code(
        cls,
        client_id: str,
        client_secret: str,
        redirect_uri: str,
        code: str,
    ) -> dict[str, Any]:
        payload = urllib.parse.urlencode({
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": redirect_uri,
            "code": code,
            "grant_type": "authorization_code",
        }).encode("utf-8")
        return cls._json_request(
            cls.TOKEN_URL,
            method="POST",
            body=payload,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )

    @classmethod
    def account_email(cls, access_token: str) -> str:
        profile = cls._json_request(
            "https://openidconnect.googleapis.com/v1/userinfo",
            token=access_token,
        )
        return str(profile.get("email", ""))

    def __init__(self, client_id: str, client_secret: str, refresh_token: str):
        self.client_id = client_id
        self.client_secret = client_secret
        self.refresh_token = refresh_token
        self.access_token = self._refresh_access_token()

    @staticmethod
    def _json_request(
        url: str,
        *,
        method: str = "GET",
        token: str | None = None,
        body: bytes | None = None,
        headers: dict[str, str] | None = None,
        timeout: int = 60,
    ) -> dict[str, Any]:
        request_headers = dict(headers or {})
        if token:
            request_headers["Authorization"] = f"Bearer {token}"
        request = urllib.request.Request(url, data=body, headers=request_headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                payload = response.read()
                return json.loads(payload) if payload else {}
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:1000]
            raise GoogleDriveError(f"Google Drive respondió {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise GoogleDriveError(f"No se pudo conectar con Google Drive: {exc.reason}") from exc

    def _refresh_access_token(self) -> str:
        payload = urllib.parse.urlencode({
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "refresh_token": self.refresh_token,
            "grant_type": "refresh_token",
        }).encode("utf-8")
        data = self._json_request(
            self.TOKEN_URL,
            method="POST",
            body=payload,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        token = data.get("access_token")
        if not token:
            raise GoogleDriveError("Google no devolvió un token de acceso")
        return str(token)

    def ensure_folder(self, stored_folder_id: str | None, name: str = "Ferreteria Union Backups") -> str:
        if stored_folder_id:
            try:
                folder = self._json_request(
                    f"{self.DRIVE_API}/files/{urllib.parse.quote(stored_folder_id)}?fields=id,trashed",
                    token=self.access_token,
                )
                if not folder.get("trashed"):
                    return stored_folder_id
            except GoogleDriveError:
                pass
        escaped = name.replace("'", "\\'")
        query = urllib.parse.urlencode({
            "q": f"name = '{escaped}' and mimeType = 'application/vnd.google-apps.folder' and trashed = false",
            "spaces": "drive",
            "fields": "files(id,name)",
            "pageSize": "10",
        })
        found = self._json_request(f"{self.DRIVE_API}/files?{query}", token=self.access_token).get("files", [])
        if found:
            return str(found[0]["id"])
        metadata = json.dumps({"name": name, "mimeType": "application/vnd.google-apps.folder"}).encode("utf-8")
        created = self._json_request(
            f"{self.DRIVE_API}/files?fields=id",
            method="POST",
            token=self.access_token,
            body=metadata,
            headers={"Content-Type": "application/json; charset=UTF-8"},
        )
        return str(created["id"])

    def upload(self, path: Path, folder_id: str) -> dict[str, Any]:
        metadata = json.dumps({
            "name": path.name,
            "parents": [folder_id],
            "appProperties": {"source": "ferreteria-union", "format": "fubackup-v1"},
        }).encode("utf-8")
        session_request = urllib.request.Request(
            f"{self.DRIVE_UPLOAD_API}/files?uploadType=resumable&fields=id,name,size,createdTime",
            data=metadata,
            headers={
                "Authorization": f"Bearer {self.access_token}",
                "Content-Type": "application/json; charset=UTF-8",
                "X-Upload-Content-Type": "application/octet-stream",
                "X-Upload-Content-Length": str(path.stat().st_size),
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(session_request, timeout=60) as response:
                session_url = response.headers.get("Location")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:1000]
            raise GoogleDriveError(f"No se pudo iniciar la subida ({exc.code}): {detail}") from exc
        except urllib.error.URLError as exc:
            raise GoogleDriveError(f"No se pudo iniciar la subida: {exc.reason}") from exc
        if not session_url:
            raise GoogleDriveError("Google Drive no devolvió una sesión de subida")

        parsed = urllib.parse.urlparse(session_url)
        connection = http.client.HTTPSConnection(parsed.hostname, parsed.port or 443, timeout=300)
        request_path = parsed.path + (f"?{parsed.query}" if parsed.query else "")
        try:
            connection.putrequest("PUT", request_path)
            connection.putheader("Authorization", f"Bearer {self.access_token}")
            connection.putheader("Content-Type", "application/octet-stream")
            connection.putheader("Content-Length", str(path.stat().st_size))
            connection.endheaders()
            with path.open("rb") as stream:
                while chunk := stream.read(CHUNK_SIZE):
                    connection.send(chunk)
            response = connection.getresponse()
            payload = response.read()
            if response.status not in {200, 201}:
                detail = payload.decode("utf-8", errors="replace")[:1000]
                raise GoogleDriveError(f"Falló la subida ({response.status}): {detail}")
            return json.loads(payload)
        except (OSError, http.client.HTTPException) as exc:
            raise GoogleDriveError(f"La subida a Google Drive se interrumpió: {exc}") from exc
        finally:
            connection.close()

    def list_backups(self, folder_id: str) -> list[dict[str, Any]]:
        files: list[dict[str, Any]] = []
        page_token = ""
        while True:
            params = {
                "q": f"'{folder_id}' in parents and trashed = false",
                "spaces": "drive",
                "fields": "nextPageToken,files(id,name,size,createdTime)",
                "orderBy": "createdTime desc",
                "pageSize": "1000",
            }
            if page_token:
                params["pageToken"] = page_token
            data = self._json_request(
                f"{self.DRIVE_API}/files?{urllib.parse.urlencode(params)}",
                token=self.access_token,
            )
            files.extend(data.get("files", []))
            page_token = str(data.get("nextPageToken", ""))
            if not page_token:
                return [item for item in files if parse_backup_datetime(str(item.get("name", "")))]

    def delete_file(self, file_id: str) -> None:
        self._json_request(
            f"{self.DRIVE_API}/files/{urllib.parse.quote(file_id)}",
            method="DELETE",
            token=self.access_token,
        )
