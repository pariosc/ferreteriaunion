import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from app.modules.config.backup_service import (
    _copy_image_snapshot,
    create_encrypted_bundle,
    decrypt_secret,
    encrypt_secret,
    extract_encrypted_bundle,
    retention_partition,
    synchronize_directory_snapshot,
)
from app.core.rclone_backup import (
    RcloneError,
    crear_remote_desde_token,
    delete_remote_file,
    list_remote_backups,
    test_remote,
    upload_backup_file,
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

    def test_image_restore_replaces_snapshot_and_removes_stale_files(self):
        with tempfile.TemporaryDirectory() as temp_name:
            root = Path(temp_name)
            source = root / "source"
            target = root / "target"
            (source / "nested").mkdir(parents=True)
            target.mkdir()
            (source / "nested" / "actual.webp").write_bytes(b"new")
            (target / "stale.webp").write_bytes(b"stale")

            synchronize_directory_snapshot(source, target)

            self.assertFalse((target / "stale.webp").exists())
            self.assertEqual((target / "nested" / "actual.webp").read_bytes(), b"new")

    def test_bundle_uses_stable_image_snapshot(self):
        with tempfile.TemporaryDirectory() as temp_name:
            root = Path(temp_name)
            database = root / "source.dump"
            database.write_bytes(b"postgres-custom-dump")
            images = root / "images"
            images.mkdir()
            source_image = images / "producto.webp"
            source_image.write_bytes(b"before")

            def copy_then_change(source: Path, destination: Path):
                _copy_image_snapshot(source, destination)
                source_image.write_bytes(b"after")

            with patch("app.modules.config.backup_service._copy_image_snapshot", side_effect=copy_then_change):
                bundle = create_encrypted_bundle(database, images, "recovery-secret")
            try:
                destination = root / "restored"
                destination.mkdir()
                extract_encrypted_bundle(bundle, destination, "recovery-secret")
                self.assertEqual((destination / "product-images" / "producto.webp").read_bytes(), b"before")
                self.assertEqual(source_image.read_bytes(), b"after")
            finally:
                bundle.unlink(missing_ok=True)


class RcloneBackupTests(unittest.TestCase):
    """La subida a Google Drive reemplazó un cliente OAuth2 propio por rclone
    (ver app/core/rclone_backup.py para el porqué). Estos tests reemplazan a
    los antiguos GoogleDriveUploadTests, mockeando el subproceso `rclone`."""

    def test_crear_remote_desde_token_rejects_invalid_json(self):
        with self.assertRaises(RcloneError):
            crear_remote_desde_token("gdrive", "esto no es json")

    def test_crear_remote_desde_token_calls_rclone_config_create(self):
        with patch("app.core.rclone_backup.subprocess.run") as run:
            run.return_value = SimpleNamespace(returncode=0, stdout="", stderr="")
            crear_remote_desde_token("gdrive", '{"access_token": "x"}')
        args = run.call_args.args[0]
        self.assertEqual(args[:3], ["rclone", "config", "create"])
        self.assertIn("gdrive", args)
        self.assertIn("--non-interactive", args)

    def test_upload_backup_file_invokes_rclone_copy(self):
        with patch("app.core.rclone_backup.subprocess.run") as run:
            run.return_value = SimpleNamespace(returncode=0, stdout="", stderr="")
            upload_backup_file("gdrive", "carpeta", "/tmp/backup.fubackup")
        args = run.call_args.args[0]
        self.assertEqual(args[:3], ["rclone", "copy", "/tmp/backup.fubackup"])
        self.assertEqual(args[3], "gdrive:carpeta")

    def test_upload_backup_file_sin_carpeta_usa_raiz_del_remote(self):
        with patch("app.core.rclone_backup.subprocess.run") as run:
            run.return_value = SimpleNamespace(returncode=0, stdout="", stderr="")
            upload_backup_file("gdrive", "", "/tmp/backup.fubackup")
        args = run.call_args.args[0]
        self.assertEqual(args[3], "gdrive:")

    def test_list_remote_backups_parses_lsjson_and_skips_dirs(self):
        payload = json.dumps([
            {"Name": "a.fubackup", "IsDir": False},
            {"Name": "subdir", "IsDir": True},
        ])
        with patch("app.core.rclone_backup.subprocess.run") as run:
            run.return_value = SimpleNamespace(returncode=0, stdout=payload, stderr="")
            result = list_remote_backups("gdrive", "carpeta")
        self.assertEqual(result, [{"id": "a.fubackup", "name": "a.fubackup"}])

    def test_list_remote_backups_carpeta_vacia_no_falla(self):
        with patch("app.core.rclone_backup.subprocess.run") as run:
            run.return_value = SimpleNamespace(returncode=0, stdout="", stderr="")
            self.assertEqual(list_remote_backups("gdrive", "carpeta"), [])

    def test_delete_remote_file_builds_correct_path(self):
        with patch("app.core.rclone_backup.subprocess.run") as run:
            run.return_value = SimpleNamespace(returncode=0, stdout="", stderr="")
            delete_remote_file("gdrive", "carpeta", "a.fubackup")
        args = run.call_args.args[0]
        self.assertEqual(args, ["rclone", "deletefile", "gdrive:carpeta/a.fubackup"])

    def test_delete_remote_file_sin_carpeta(self):
        with patch("app.core.rclone_backup.subprocess.run") as run:
            run.return_value = SimpleNamespace(returncode=0, stdout="", stderr="")
            delete_remote_file("gdrive", "", "a.fubackup")
        args = run.call_args.args[0]
        self.assertEqual(args, ["rclone", "deletefile", "gdrive:a.fubackup"])

    def test_run_rclone_raises_on_nonzero_exit(self):
        with patch("app.core.rclone_backup.subprocess.run") as run:
            run.return_value = SimpleNamespace(returncode=1, stdout="", stderr="boom")
            with self.assertRaises(RcloneError):
                test_remote("gdrive", "")

    def test_run_rclone_missing_binary(self):
        with patch("app.core.rclone_backup.subprocess.run", side_effect=FileNotFoundError()):
            with self.assertRaises(RcloneError):
                test_remote("gdrive", "")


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
