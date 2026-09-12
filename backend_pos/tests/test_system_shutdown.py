import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi import HTTPException

from app.modules.config.system_shutdown import (
    assert_system_available,
    resolve_shutdown_status,
)


class SystemShutdownStatusTests(unittest.TestCase):
    def setUp(self):
        # 2026-09-07 es lunes; 14:00 UTC equivale a 10:00 en Bolivia.
        self.now = datetime(2026, 9, 7, 14, 0, tzinfo=timezone.utc)

    def test_open_by_default(self):
        status = resolve_shutdown_status({}, self.now)
        self.assertEqual(status["mode"], "open")
        self.assertFalse(status["effective_closed"])

    def test_immediate_shutdown_is_effective(self):
        status = resolve_shutdown_status({"mode": "closed"}, self.now)
        self.assertTrue(status["effective_closed"])

    def test_recurring_schedule_is_open_inside_selected_day_hours(self):
        status = resolve_shutdown_status(
            {
                "mode": "recurring",
                "schedule_days": [0, 1, 2, 3, 4],
                "turn_on_time": "08:00",
                "turn_off_time": "20:00",
            },
            self.now,
        )
        self.assertFalse(status["effective_closed"])
        self.assertEqual(status["next_transition_action"], "turn_off")

    def test_recurring_schedule_is_closed_after_turn_off(self):
        status = resolve_shutdown_status(
            {
                "mode": "recurring",
                "schedule_days": [0],
                "turn_on_time": "08:00",
                "turn_off_time": "20:00",
            },
            datetime(2026, 9, 8, 2, 0, tzinfo=timezone.utc),  # lunes 22:00 Bolivia
        )
        self.assertTrue(status["effective_closed"])
        self.assertEqual(status["next_transition_action"], "turn_on")

    def test_unselected_day_is_closed(self):
        status = resolve_shutdown_status(
            {
                "mode": "recurring",
                "schedule_days": [0],
                "turn_on_time": "08:00",
                "turn_off_time": "20:00",
            },
            datetime(2026, 9, 8, 14, 0, tzinfo=timezone.utc),  # martes 10:00 Bolivia
        )
        self.assertTrue(status["effective_closed"])

    def test_overnight_schedule_remains_open_after_midnight(self):
        status = resolve_shutdown_status(
            {
                "mode": "recurring",
                "schedule_days": [0],
                "turn_on_time": "20:00",
                "turn_off_time": "02:00",
            },
            datetime(2026, 9, 8, 5, 0, tzinfo=timezone.utc),  # martes 01:00 Bolivia
        )
        self.assertFalse(status["effective_closed"])
        self.assertEqual(status["next_transition_action"], "turn_off")

    def test_admin_is_never_blocked(self):
        admin = SimpleNamespace(
            rol=SimpleNamespace(nombre="admin"),
            cuenta_admin_id="account-1",
        )
        with patch("app.modules.config.system_shutdown.get_shutdown_status") as get_status:
            assert_system_available(MagicMock(), admin)
            get_status.assert_not_called()

    def test_seller_is_blocked_when_shutdown_is_effective(self):
        seller = SimpleNamespace(
            rol=SimpleNamespace(nombre="vendedor"),
            cuenta_admin_id="account-1",
        )
        with patch(
            "app.modules.config.system_shutdown.get_shutdown_status",
            return_value={
                "effective_closed": True,
                "next_transition_at": None,
                "next_transition_action": None,
            },
        ):
            with self.assertRaises(HTTPException) as raised:
                assert_system_available(MagicMock(), seller)
        self.assertEqual(raised.exception.status_code, 423)
        self.assertEqual(raised.exception.detail["code"], "SYSTEM_SHUTDOWN")


if __name__ == "__main__":
    unittest.main()
