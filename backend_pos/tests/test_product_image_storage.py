import io
import tempfile
import unittest
from pathlib import Path

from fastapi import HTTPException
from PIL import Image
from PIL.PngImagePlugin import PngInfo

from app.modules.inventory.image_storage import (
    _path_for_image_url,
    cleanup_unreferenced_images,
    content_addressed_image_url,
    detect_image_extension,
    is_reusable_product_image_url,
    normalize_product_image,
    store_product_image,
)


class _FakeQuery:
    def __init__(self, table: str, references: set[tuple[str, str]]):
        self.table = table
        self.references = references
        self.image_url = ""

    def filter(self, expression):
        self.image_url = expression.right.value
        return self

    def first(self):
        return object() if (self.table, self.image_url) in self.references else None


class _FakeSession:
    def __init__(self, references: set[tuple[str, str]]):
        self.references = references
        self.bind = type("Bind", (), {"dialect": type("Dialect", (), {"name": "sqlite"})()})()

    def get_bind(self):
        return self.bind

    def query(self, column):
        return _FakeQuery(column.class_.__tablename__, self.references)


def _png_bytes(*, color=(20, 100, 180), metadata: str | None = None) -> bytes:
    output = io.BytesIO()
    pnginfo = None
    if metadata is not None:
        pnginfo = PngInfo()
        pnginfo.add_text("Comment", metadata)
    Image.new("RGB", (80, 60), color).save(output, format="PNG", pnginfo=pnginfo)
    return output.getvalue()


class ProductImageStorageTests(unittest.TestCase):
    def test_same_visual_image_reuses_content_addressed_file(self):
        plain, extension = normalize_product_image(_png_bytes())
        with_metadata, _ = normalize_product_image(_png_bytes(metadata="different source bytes"))
        self.assertEqual(plain, with_metadata)

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first_url, first_created = store_product_image(plain, extension, root)
            second_url, second_created = store_product_image(with_metadata, extension, root)

            self.assertTrue(first_created)
            self.assertFalse(second_created)
            self.assertEqual(first_url, second_url)
            self.assertEqual(len(list(root.glob("img-*.webp"))), 1)

    def test_different_images_receive_different_urls(self):
        first, extension = normalize_product_image(_png_bytes(color=(255, 0, 0)))
        second, _ = normalize_product_image(_png_bytes(color=(0, 0, 255)))
        self.assertNotEqual(
            content_addressed_image_url(first, extension),
            content_addressed_image_url(second, extension),
        )

    def test_corrupt_existing_file_is_repaired(self):
        normalized, extension = normalize_product_image(_png_bytes())
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            image_url = content_addressed_image_url(normalized, extension)
            destination = _path_for_image_url(image_url, root)
            self.assertIsNotNone(destination)
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(b"corrupt")

            stored_url, created = store_product_image(normalized, extension, root)

            self.assertTrue(created)
            self.assertEqual(stored_url, image_url)
            self.assertEqual(destination.read_bytes(), normalized)

    def test_rejects_invalid_image_and_unsafe_url(self):
        with self.assertRaises(HTTPException):
            normalize_product_image(b"not-an-image")
        self.assertIsNone(_path_for_image_url("/static/productos/../secret", Path("/tmp")))
        self.assertEqual(detect_image_extension(_png_bytes()[:32], "image/png"), "png")

    def test_library_accepts_existing_local_or_http_images_only(self):
        normalized, extension = normalize_product_image(_png_bytes())
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            image_url, _ = store_product_image(normalized, extension, root)
            self.assertTrue(is_reusable_product_image_url(image_url, root))
            self.assertFalse(is_reusable_product_image_url("/static/productos/missing.webp", root))
            self.assertTrue(is_reusable_product_image_url("https://cdn.example.test/product.webp", root))
            self.assertFalse(is_reusable_product_image_url("javascript:alert(1)", root))

    def test_cleanup_preserves_shared_file_and_removes_only_orphan(self):
        shared, extension = normalize_product_image(_png_bytes(color=(0, 200, 0)))
        orphan, _ = normalize_product_image(_png_bytes(color=(200, 0, 0)))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            shared_url, _ = store_product_image(shared, extension, root)
            orphan_url, _ = store_product_image(orphan, extension, root)
            session = _FakeSession({("productos", shared_url)})

            deleted = cleanup_unreferenced_images(session, [shared_url, orphan_url], root)

            self.assertEqual(deleted, [orphan_url])
            self.assertTrue(_path_for_image_url(shared_url, root).is_file())
            self.assertFalse(_path_for_image_url(orphan_url, root).exists())


if __name__ == "__main__":
    unittest.main()
