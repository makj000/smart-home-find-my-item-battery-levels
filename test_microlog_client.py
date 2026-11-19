import json
import os
import unittest
from io import StringIO
from unittest.mock import MagicMock, patch

import microlog_client


class MicrologClientTest(unittest.TestCase):
    def test_emit_event_posts_sanitized_payload(self):
        response = MagicMock()
        response.__enter__.return_value.status = 201
        with (
            patch.dict(
                os.environ,
                {
                    "MICROLOG_API_KEY": "test-key",
                    "MICROLOG_BASE_URL": "https://logs.example/api/v1/",
                    "MICROLOG_LOGBOX_NAME": "automation",
                },
                clear=True,
            ),
            patch.object(
                microlog_client.urllib.request,
                "urlopen",
                return_value=response,
            ) as urlopen,
        ):
            sent = microlog_client.emit_event(
                "find-my-battery",
                "INFO",
                "battery_check_completed",
                {"duration_ms": 1200, "item_count": 3},
            )

        self.assertTrue(sent)
        request = urlopen.call_args.args[0]
        payload = json.loads(request.data)
        self.assertEqual(
            "https://logs.example/api/v1/logs/write",
            request.full_url,
        )
        self.assertEqual("Bearer test-key", request.get_header("Authorization"))
        self.assertEqual(5, urlopen.call_args.kwargs["timeout"])
        self.assertEqual(
            {
                "log_message": (
                    "[INFO] event=battery_check_completed duration_ms=1200 "
                    "item_count=3"
                ),
                "logbox_name": "automation",
                "tags": {
                    "app": "find-my-battery",
                    "topic": "scheduled-run",
                    "client": "gydd.com",
                },
            },
            payload,
        )

    def test_emit_event_rejects_unsafe_field(self):
        with (
            patch.dict(
                os.environ,
                {
                    "MICROLOG_API_KEY": "test-key",
                    "MICROLOG_BASE_URL": "https://logs.example/api/v1",
                },
                clear=True,
            ),
            patch.object(
                microlog_client.urllib.request,
                "urlopen",
            ) as urlopen,
        ):
            sent = microlog_client.emit_event(
                "find-my-battery",
                "ERROR",
                "battery_check_failed",
                {"item": "person@example.com"},
            )

        self.assertFalse(sent)
        urlopen.assert_not_called()

    def test_emit_event_hides_transport_error_details(self):
        stderr = StringIO()
        with (
            patch.dict(
                os.environ,
                {
                    "MICROLOG_API_KEY": "test-key",
                    "MICROLOG_BASE_URL": "https://logs.example/api/v1",
                },
                clear=True,
            ),
            patch.object(
                microlog_client.urllib.request,
                "urlopen",
                side_effect=RuntimeError("private response body"),
            ),
            patch("sys.stderr", stderr),
        ):
            sent = microlog_client.emit_event(
                "find-my-battery",
                "ERROR",
                "battery_check_failed",
                {"error_type": "RuntimeError"},
            )

        self.assertFalse(sent)
        self.assertIn("RuntimeError", stderr.getvalue())
        self.assertNotIn("private response body", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
