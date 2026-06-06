import unittest
from datetime import datetime
from types import SimpleNamespace
from uuid import UUID, uuid4

from fastapi import HTTPException

from app.core.scope import assert_sucursal_access, is_admin, require_user_sucursal
from app.core.timezone import local_day_to_utc_range, utc_to_local_iso


class BusinessRuleTests(unittest.TestCase):
    def user(self, *, role="vendedor", sucursal_id=None):
        return SimpleNamespace(
            rol=SimpleNamespace(nombre=role),
            sucursal_id=sucursal_id,
        )

    def test_local_day_range_uses_bolivia_day_in_utc(self):
        start, end = local_day_to_utc_range("2026-06-03")

        self.assertEqual(start, datetime(2026, 6, 3, 4, 0, 0))
        self.assertEqual(end, datetime(2026, 6, 4, 4, 0, 0))

    def test_utc_to_local_iso_outputs_bolivia_offset(self):
        result = utc_to_local_iso(datetime(2026, 6, 3, 4, 30, 0))

        self.assertEqual(result, "2026-06-03T00:30:00-04:00")

    def test_admin_bypasses_sucursal_scope(self):
        admin = self.user(role="admin", sucursal_id=None)

        self.assertTrue(is_admin(admin))
        assert_sucursal_access(admin, uuid4())

    def test_non_admin_requires_assigned_sucursal(self):
        with self.assertRaises(HTTPException) as ctx:
            require_user_sucursal(self.user(sucursal_id=None))

        self.assertEqual(ctx.exception.status_code, 403)

    def test_non_admin_cannot_access_other_sucursal(self):
        own = UUID("00000000-0000-0000-0000-000000000001")
        other = UUID("00000000-0000-0000-0000-000000000002")

        with self.assertRaises(HTTPException) as ctx:
            assert_sucursal_access(self.user(sucursal_id=own), other)

        self.assertEqual(ctx.exception.status_code, 403)

    def test_non_admin_can_access_own_sucursal(self):
        own = UUID("00000000-0000-0000-0000-000000000001")

        assert_sucursal_access(self.user(sucursal_id=own), own)


if __name__ == "__main__":
    unittest.main()
