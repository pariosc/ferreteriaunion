import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from app.modules.config.backup_service import (
    create_encrypted_bundle,
    decrypt_secret,
    encrypt_secret,
    extract_encrypted_bundle,
    retention_partition,
)


class BackupEncryptionTests(unittest.TestCase):
    def test_bundle_roundtrip_includes_database_images_and_manifest(self):
        with tempfile.TemporaryDirectory() as temp_name:
            root = Path(temp_name)
            database = root / "source.dump"
            database.write_bytes(b"postgres-custom-dump" * 100)
            images = root / "images"
            images.mkdir()
            (images / "producto.webp").write_bytes(b"image-data")

            bundle = create_encrypted_bundle(database, images, "recovery-secret")
            try:
                destination = root / "restored"
                destination.mkdir()
                manifest = extract_encrypted_bundle(bundle, destination, "recovery-secret")
                self.assertEqual((destination / "database.dump").read_bytes(), database.read_bytes())
                self.assertEqual((destination / "product-images" / "producto.webp").read_bytes(), b"image-data")
                self.assertEqual(manifest["version"], 1)
                self.assertEqual(manifest["product_images"]["files"], 1)
            finally:
                bundle.unlink(missing_ok=True)

    def test_stored_oauth_secret_roundtrip(self):
        encrypted = encrypt_secret("refresh-token", "application-secret")
        self.assertNotIn("refresh-token", encrypted)
        self.assertEqual(decrypt_secret(encrypted, "application-secret"), "refresh-token")


class BackupRetentionTests(unittest.TestCase):
    def test_retention_unifies_daily_weekly_monthly_without_duplicates(self):
        newest = datetime(2026, 9, 4, 22, 0, 0)
        files = []
        for index in range(100):
            stamp = newest - timedelta(days=index)
            files.append({
                "id": str(index),
                "name": f"ferreteria_union_backup_{stamp:%Y%m%d_%H%M%S}.fubackup",
            })
        # Una ejecución adicional el día más reciente debe expirar.
        files.append({"id": "duplicate", "name": "ferreteria_union_backup_20260904_210000.fubackup"})

        kept, deleted = retention_partition(files)
        kept_ids = {item["id"] for item in kept}
        deleted_ids = {item["id"] for item in deleted}

        self.assertIn("0", kept_ids)
        self.assertIn("duplicate", deleted_ids)
        self.assertLessEqual(len(kept), 14)
        self.assertEqual(len(kept) + len(deleted), len(files))


if __name__ == "__main__":
    unittest.main()
