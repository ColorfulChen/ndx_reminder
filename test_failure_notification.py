import json
import unittest
import urllib.parse
from unittest.mock import patch

from scripts.notify_failure import send_failure_notification


class FakeResponse:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None

    def read(self):
        return json.dumps(self.body).encode()


class FailureNotificationTests(unittest.TestCase):
    def test_sends_failure_details_and_run_link(self):
        response = FakeResponse({"code": 0})
        with patch("scripts.notify_failure.urllib.request.urlopen", return_value=response) as opener:
            send_failure_notification(
                "test-key",
                "https://github.com/example/repo/actions/runs/123",
                "daily-check",
                "2",
            )

        request = opener.call_args.args[0]
        self.assertTrue(request.full_url.endswith("/test-key.send"))
        self.assertEqual(opener.call_args.kwargs["timeout"], 15)
        payload = urllib.parse.parse_qs(request.data.decode())
        self.assertEqual(payload["title"], ["纳指定投程序运行失败"])
        self.assertIn("daily-check", payload["desp"][0])
        self.assertIn("https://github.com/example/repo/actions/runs/123", payload["desp"][0])

    def test_rejects_unsuccessful_server_response(self):
        response = FakeResponse({"code": 1})
        with patch("scripts.notify_failure.urllib.request.urlopen", return_value=response):
            with self.assertRaises(RuntimeError):
                send_failure_notification("test-key", "run-url", "workflow", "1")


if __name__ == "__main__":
    unittest.main()
