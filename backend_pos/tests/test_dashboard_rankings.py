import unittest

from app.modules.reports.dashboard_router import _ranking_percentage


class DashboardRankingPercentageTests(unittest.TestCase):
    def test_zero_maximum_returns_zero(self):
        self.assertEqual(_ranking_percentage(0, 0), 0.0)

    def test_negative_maximum_returns_zero(self):
        self.assertEqual(_ranking_percentage(-5, -5), 0.0)

    def test_positive_values_are_scaled(self):
        self.assertEqual(_ranking_percentage(25, 100), 25.0)

    def test_negative_value_does_not_render_negative_progress(self):
        self.assertEqual(_ranking_percentage(-10, 100), 0.0)


if __name__ == "__main__":
    unittest.main()
