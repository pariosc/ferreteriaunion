import unittest
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from app.modules.config.router import (
    BACKUP_MAX_ATTEMPTS_PER_DAY,
    BACKUP_RETRY_MINUTES,
    BackupSettingsRequest,
    _automatic_backup_retry_allowed,
    _load_drive_config,
    _validate_backup_settings,
)
from app.core.config import settings


BACKUP_TZ = ZoneInfo("America/La_Paz")


class BackupSchedulerRetryTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 9, 13, 22, 0, tzinfo=BACKUP_TZ)
        self.today = self.now.strftime("%Y-%m-%d")

    def test_first_attempt_of_day_is_allowed(self):
        self.assertTrue(_automatic_backup_retry_allowed({}, self.now))

    def test_successful_daily_backup_is_not_repeated(self):
        self.assertFalse(_automatic_backup_retry_allowed({"last_auto_run_date": self.today}, self.now))

    def test_failure_waits_before_retrying(self):
        cfg = {
            "attempts_date": self.today,
            "attempts_count": 1,
            "last_attempt_at": (self.now - timedelta(minutes=BACKUP_RETRY_MINUTES - 1)).isoformat(),
        }
        self.assertFalse(_automatic_backup_retry_allowed(cfg, self.now))
        cfg["last_attempt_at"] = (self.now - timedelta(minutes=BACKUP_RETRY_MINUTES)).isoformat()
        self.assertTrue(_automatic_backup_retry_allowed(cfg, self.now))

    def test_daily_attempt_limit_stops_retrying(self):
        cfg = {"attempts_date": self.today, "attempts_count": BACKUP_MAX_ATTEMPTS_PER_DAY}
        self.assertFalse(_automatic_backup_retry_allowed(cfg, self.now))


class BackupSettingsTests(unittest.TestCase):
    def test_automatic_backup_requires_encryption_key_even_without_drive(self):
        with tempfile.TemporaryDirectory() as temp_name, patch.object(
            settings, "BACKUP_ALLOWED_ROOTS", str(Path(temp_name))
        ), patch.object(settings, "BACKUP_ENCRYPTION_KEY", ""), patch.object(settings, "BACKUP_ENCRYPTION_KEY_FILE", ""):
            request = BackupSettingsRequest(enabled=True, directory=temp_name, google_drive_enabled=False)
            with self.assertRaises(HTTPException) as raised:
                _validate_backup_settings(request)
            self.assertEqual(raised.exception.status_code, 400)

    def test_disabled_backup_can_be_saved_without_encryption_key(self):
        with tempfile.TemporaryDirectory() as temp_name, patch.object(
            settings, "BACKUP_ALLOWED_ROOTS", str(Path(temp_name))
        ), patch.object(settings, "BACKUP_ENCRYPTION_KEY", ""), patch.object(settings, "BACKUP_ENCRYPTION_KEY_FILE", ""):
            request = BackupSettingsRequest(enabled=False, directory=temp_name, google_drive_enabled=False)
            validated = _validate_backup_settings(request)
            self.assertEqual(validated.time, "22:00")
            self.assertEqual(validated.days, list(range(7)))

    @patch("app.modules.config.router._get_config_values")
    def test_load_drive_config_returns_none_when_disabled(self, get_config_values):
        get_config_values.return_value = {"BACKUP_GOOGLE_DRIVE_ENABLED": "false"}
        self.assertIsNone(_load_drive_config(object()))

    @patch("app.modules.config.router._get_config_values")
    def test_load_drive_config_returns_remote_and_carpeta_when_enabled(self, get_config_values):
        get_config_values.return_value = {
            "BACKUP_GOOGLE_DRIVE_ENABLED": "true",
            "BACKUP_GOOGLE_DRIVE_REMOTE": "gdrive",
            "BACKUP_GOOGLE_DRIVE_CARPETA": "backups",
        }
        self.assertEqual(_load_drive_config(object()), ("gdrive", "backups"))


if __name__ == "__main__":
    unittest.main()
