"""Empaquetado cifrado de respaldos.

El formato ``.fubackup`` es un TAR cifrado con AES-256-GCM:
magic (8 bytes) + nonce (12 bytes) + ciphertext + tag (16 bytes).

La subida a Google Drive vive en `app/core/rclone_backup.py` (antes había acá
un cliente OAuth2 propio, `GoogleDriveClient`, dado de baja -- ver ese módulo
para el porqué del cambio a rclone)."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import shutil
import tarfile
import tempfile
import time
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
TEMP_SPACE_MARGIN = 64 * 1024 * 1024
BACKUP_TZ = ZoneInfo("America/La_Paz")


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


def _copy_image_snapshot(source: Path, destination: Path) -> None:
    """Copia únicamente archivos regulares para congelar una vista estable."""
    destination.mkdir(parents=True, exist_ok=True)
    for candidate in source.rglob("*"):
        if candidate.is_symlink():
            continue
        relative = candidate.relative_to(source)
        target = destination / relative
        if candidate.is_dir():
            target.mkdir(parents=True, exist_ok=True)
        elif candidate.is_file():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(candidate, target)


def create_encrypted_bundle(
    database_dump: Path,
    product_images_dir: Path,
    encryption_secret: str,
) -> Path:
    """Crea temporalmente un paquete cifrado con BD, imágenes y manifiesto."""
    if not encryption_secret:
        raise ValueError("La clave de cifrado de backups no está configurada")

    estimated_images_bytes = 0
    if product_images_dir.is_dir():
        for candidate in product_images_dir.rglob("*"):
            if candidate.is_file() and not candidate.is_symlink():
                estimated_images_bytes += candidate.stat().st_size

    timestamp = datetime.now(BACKUP_TZ).strftime("%Y%m%d_%H%M%S")
    estimated_payload = database_dump.stat().st_size + estimated_images_bytes
    required_temp_space = estimated_payload * 3 + TEMP_SPACE_MARGIN
    available_temp_space = shutil.disk_usage(tempfile.gettempdir()).free
    if available_temp_space < required_temp_space:
        raise OSError(
            f"Espacio temporal insuficiente para cifrar el backup: se requieren "
            f"aproximadamente {required_temp_space // (1024 ** 2)} MB"
        )
    tar_fd, tar_name = tempfile.mkstemp(prefix="ferreteria_union_", suffix=".tar")
    os.close(tar_fd)
    bundle_path = Path(tempfile.gettempdir()) / f"ferreteria_union_backup_{timestamp}.fubackup"
    tar_path = Path(tar_name)
    snapshot_root = Path(tempfile.mkdtemp(prefix="ferreteria_union_images_"))
    try:
        images_snapshot = snapshot_root / "product-images"
        images_included = product_images_dir.is_dir()
        if images_included:
            _copy_image_snapshot(product_images_dir, images_snapshot)
        image_files = (
            [item for item in images_snapshot.rglob("*") if item.is_file()]
            if images_included
            else []
        )
        images_count = len(image_files)
        images_bytes = sum(item.stat().st_size for item in image_files)
        manifest = {
            "format": "ferreteria-union-backup",
            "version": 1,
            "created_at": datetime.now(BACKUP_TZ).isoformat(),
            "database": {
                "filename": "database.dump",
                "bytes": database_dump.stat().st_size,
                "sha256": _sha256_file(database_dump),
            },
            "product_images": {
                "included": images_included,
                "files": images_count,
                "bytes": images_bytes,
            },
        }
        with tarfile.open(tar_path, "w") as archive:
            archive.add(database_dump, arcname="database.dump", recursive=False)
            if images_included:
                archive.add(
                    images_snapshot,
                    arcname="product-images",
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
        shutil.rmtree(snapshot_root, ignore_errors=True)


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
        if manifest.get("format") != "ferreteria-union-backup" or manifest.get("version") != 1:
            raise ValueError("El manifiesto del backup no corresponde a un formato soportado")
        expected_bytes = manifest.get("database", {}).get("bytes")
        if expected_bytes != database_path.stat().st_size:
            raise ValueError("El tamaño de la base de datos del backup no es válido")
        expected_hash = manifest.get("database", {}).get("sha256")
        if not expected_hash or _sha256_file(database_path) != expected_hash:
            raise ValueError("La integridad de la base de datos del backup no es válida")
        images_manifest = manifest.get("product_images", {})
        images_path = destination / "product-images"
        if bool(images_manifest.get("included")) != images_path.is_dir():
            raise ValueError("El contenido de imágenes no coincide con el manifiesto")
        if images_path.is_dir():
            image_files = [item for item in images_path.rglob("*") if item.is_file() and not item.is_symlink()]
            if images_manifest.get("files") != len(image_files):
                raise ValueError("La cantidad de imágenes no coincide con el manifiesto")
            if images_manifest.get("bytes") != sum(item.stat().st_size for item in image_files):
                raise ValueError("El tamaño de las imágenes no coincide con el manifiesto")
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


def synchronize_directory_snapshot(source: Path, target: Path) -> None:
    """Hace que ``target`` represente exactamente el contenido de ``source``."""
    if not source.is_dir():
        raise ValueError("El directorio de imágenes del backup no existe")
    target.mkdir(parents=True, exist_ok=True)
    for candidate in sorted(target.rglob("*"), key=lambda item: len(item.parts), reverse=True):
        relative = candidate.relative_to(target)
        expected = source / relative
        if candidate.is_symlink():
            candidate.unlink(missing_ok=True)
        elif candidate.is_file() and not expected.is_file():
            candidate.unlink(missing_ok=True)
        elif candidate.is_dir() and not expected.is_dir():
            shutil.rmtree(candidate)
    shutil.copytree(source, target, dirs_exist_ok=True)


