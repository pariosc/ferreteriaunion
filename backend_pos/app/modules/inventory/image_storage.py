from __future__ import annotations

import hashlib
import io
import os
import tempfile
from pathlib import Path
from typing import Iterable

from fastapi import HTTPException
from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import text
from sqlalchemy.orm import Session


IMAGE_MAX_BYTES = 5 * 1024 * 1024
IMAGE_MAX_DIMENSION = 1600
IMAGE_URL_PREFIX = "/static/productos/"
ALLOWED_IMAGE_TYPES = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
}


def product_images_dir() -> Path:
    return Path(__file__).resolve().parents[2] / "static" / "productos"


def detect_image_extension(header: bytes, content_type: str | None) -> str | None:
    if header.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if header[:4] == b"RIFF" and header[8:12] == b"WEBP":
        return "webp"
    return None


def normalize_product_image(payload: bytes) -> tuple[bytes, str]:
    """Validate an image and produce deterministic, metadata-free WebP bytes."""
    try:
        with Image.open(io.BytesIO(payload)) as source:
            source.verify()
        with Image.open(io.BytesIO(payload)) as source:
            image = ImageOps.exif_transpose(source).convert("RGB")
            image.thumbnail((IMAGE_MAX_DIMENSION, IMAGE_MAX_DIMENSION), Image.Resampling.LANCZOS)
            output = io.BytesIO()
            image.save(output, format="WEBP", quality=86, method=6)
            normalized = output.getvalue()
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="La imagen está dañada o no es válida") from exc
    if not normalized or len(normalized) > IMAGE_MAX_BYTES:
        raise HTTPException(status_code=413, detail="No se pudo optimizar la imagen dentro de 5 MB")
    return normalized, "webp"


def content_addressed_image_url(payload: bytes, extension: str = "webp") -> str:
    digest = hashlib.sha256(payload).hexdigest()
    return f"{IMAGE_URL_PREFIX}img-{digest}.{extension}"


def _path_for_image_url(image_url: str, static_dir: Path | None = None) -> Path | None:
    if not image_url.startswith(IMAGE_URL_PREFIX):
        return None
    filename = image_url.removeprefix(IMAGE_URL_PREFIX)
    if not filename or filename != Path(filename).name:
        return None
    root = (static_dir or product_images_dir()).resolve()
    candidate = (root / filename).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        return None
    return candidate


def is_reusable_product_image_url(image_url: str, static_dir: Path | None = None) -> bool:
    """Accept stored local images and safe remote URLs; reject stale/unsafe references."""
    path = _path_for_image_url(image_url, static_dir)
    if path is not None:
        return path.is_file()
    return image_url.startswith("https://") or image_url.startswith("http://")


def store_product_image(
    payload: bytes,
    extension: str = "webp",
    static_dir: Path | None = None,
) -> tuple[str, bool]:
    """Store normalized bytes once and return (shared URL, file_created)."""
    root = (static_dir or product_images_dir()).resolve()
    root.mkdir(parents=True, exist_ok=True)
    expected_digest = hashlib.sha256(payload).hexdigest()
    image_url = content_addressed_image_url(payload, extension)
    destination = _path_for_image_url(image_url, root)
    if destination is None:
        raise ValueError("No se pudo resolver la ruta segura de la imagen")
    if destination.is_file():
        current_digest = hashlib.sha256(destination.read_bytes()).hexdigest()
        if current_digest == expected_digest:
            return image_url, False

    temporary_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=root,
            prefix=".image-upload-",
            suffix=f".{extension}",
            delete=False,
        ) as temporary:
            temporary.write(payload)
            temporary.flush()
            os.fsync(temporary.fileno())
            temporary_path = temporary.name
        # Atomic publication. Concurrent uploads of the same content may replace
        # one another, but always with the exact same normalized bytes.
        os.replace(temporary_path, destination)
        temporary_path = None
    finally:
        if temporary_path and os.path.exists(temporary_path):
            os.remove(temporary_path)
    return image_url, True


def _advisory_lock_key(image_url: str) -> int:
    raw = hashlib.sha256(image_url.encode("utf-8")).digest()[:8]
    return int.from_bytes(raw, byteorder="big", signed=True)


def lock_image_urls(db: Session, image_urls: Iterable[str | None]) -> None:
    """Serialize image reference changes and orphan cleanup in PostgreSQL."""
    if db.get_bind().dialect.name != "postgresql":
        return
    urls = sorted({url for url in image_urls if url and url.startswith(IMAGE_URL_PREFIX)})
    for image_url in urls:
        db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _advisory_lock_key(image_url)})


def cleanup_unreferenced_images(
    db: Session,
    image_urls: Iterable[str | None],
    static_dir: Path | None = None,
) -> list[str]:
    """Delete local images only after locking and proving there are no DB references."""
    from app.modules.catalog.models import CatalogoProducto
    from app.modules.inventory.models import Producto

    urls = sorted({url for url in image_urls if url and url.startswith(IMAGE_URL_PREFIX)})
    if not urls:
        return []
    lock_image_urls(db, urls)
    deleted: list[str] = []
    for image_url in urls:
        product_reference = db.query(Producto.id).filter(Producto.imagen_url == image_url).first()
        catalog_reference = db.query(CatalogoProducto.id).filter(CatalogoProducto.imagen_url == image_url).first()
        if product_reference or catalog_reference:
            continue
        path = _path_for_image_url(image_url, static_dir)
        if path and path.is_file():
            try:
                path.unlink()
                deleted.append(image_url)
            except OSError:
                continue
    return deleted
