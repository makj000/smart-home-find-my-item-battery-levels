import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import check_batteries


class MicrologIntegrationTest(unittest.TestCase):
    def test_run_emits_sanitized_completion_event(self):
        with (
            patch.object(
                check_batteries,
                "main",
                return_value={
                    "alert_status": "not_needed",
                    "item_count": 8,
                    "low_count": 0,
                    "report_status": "ok",
                },
            ),
            patch.object(
                check_batteries.microlog_client,
                "emit_event",
            ) as emit_event,
        ):
            check_batteries.run()

        app, level, event, fields = emit_event.call_args.args
        self.assertEqual("find-my-battery", app)
        self.assertEqual("INFO", level)
        self.assertEqual("battery_check_completed", event)
        self.assertEqual(8, fields["item_count"])
        self.assertEqual(0, fields["low_count"])
        self.assertIsInstance(fields["duration_ms"], int)

    def test_run_emits_failure_and_preserves_error(self):
        with (
            patch.object(
                check_batteries,
                "main",
                side_effect=RuntimeError("private item detail"),
            ),
            patch.object(
                check_batteries.microlog_client,
                "emit_event",
            ) as emit_event,
        ):
            with self.assertRaisesRegex(RuntimeError, "private item detail"):
                check_batteries.run()

        app, level, event, fields = emit_event.call_args.args
        self.assertEqual("find-my-battery", app)
        self.assertEqual("ERROR", level)
        self.assertEqual("battery_check_failed", event)
        self.assertEqual("RuntimeError", fields["error_type"])
        self.assertNotIn("private item detail", str(fields))

    def test_project_env_overrides_global_env(self):
        with tempfile.TemporaryDirectory() as directory:
            global_env = Path(directory) / "global.env"
            project_env = Path(directory) / "project.env"
            global_env.write_text("MICROLOG_API_KEY=global\n", encoding="utf-8")
            project_env.write_text("MICROLOG_API_KEY=project\n", encoding="utf-8")
            with patch.dict(os.environ, {}, clear=True):
                check_batteries.load_env(global_env)
                check_batteries.load_env(project_env, override=True)
                self.assertEqual("project", os.environ["MICROLOG_API_KEY"])


if __name__ == "__main__":
    unittest.main()
