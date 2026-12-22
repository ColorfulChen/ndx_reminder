import unittest

from scripts.notify_ci import build_ci_message


class CiNotificationTests(unittest.TestCase):
    def test_message_includes_latest_date_percentile_and_run_link(self):
        dates = [f"2026-01-{day:02d}" for day in range(1, 11)]
        closes = list(range(1, 11))

        title, description = build_ci_message(
            dates,
            closes,
            "https://github.com/example/repo/actions/runs/123",
        )

        self.assertEqual(title, "纳指定投 CI 推送测试")
        self.assertIn("NDX 最新数据日期：2026-01-10", description)
        self.assertIn("NDX 价格分位：90.0%", description)
        self.assertIn("https://github.com/example/repo/actions/runs/123", description)

    def test_empty_history_is_an_error(self):
        with self.assertRaises(ValueError):
            build_ci_message([], [], "run-url")


if __name__ == "__main__":
    unittest.main()
