import tempfile
import unittest
import urllib.parse
from datetime import datetime
from io import StringIO
from pathlib import Path
from unittest.mock import MagicMock, patch

import check_batteries


class BatteryHistoryTest(unittest.TestCase):
    def test_export_find_my_ui_retries_missing_window(self):
        with (
            patch.object(check_batteries, "activate_find_my") as activate,
            patch.object(
                check_batteries,
                "export_find_my_ui_once",
                side_effect=[
                    RuntimeError("Error: Find My has no accessible window."),
                    [{"description": "Car Keys\nShared with Family Member"}],
                ],
            ),
        ):
            records = check_batteries.export_find_my_ui(
                attempts=2,
                wait_seconds=0,
            )

        self.assertEqual(
            [{"description": "Car Keys\nShared with Family Member"}],
            records,
        )
        self.assertEqual(2, activate.call_count)

    def test_export_find_my_ui_does_not_retry_unrelated_errors(self):
        with (
            patch.object(check_batteries, "activate_find_my") as activate,
            patch.object(
                check_batteries,
                "export_find_my_ui_once",
                side_effect=RuntimeError("Accessibility permission is required."),
            ),
        ):
            with self.assertRaisesRegex(RuntimeError, "Accessibility"):
                check_batteries.export_find_my_ui(
                    attempts=3,
                    wait_seconds=0,
                )

        self.assertEqual(1, activate.call_count)

    def test_parse_items(self):
        records = [
            {
                "description": (
                    "Car Keys, Home, 2 days ago\nShared with Family Member"
                )
            },
            {"description": "Battery charge is 15 percent."},
            {
                "description": (
                    "Camera Bag, No location found\n"
                    "Shared with Family Member"
                )
            },
        ]
        self.assertEqual(
            [
                {
                    "name": "Car Keys",
                    "battery_percent": 15,
                    "battery_status": "Battery charge is 15 percent.",
                    "last_seen_status": "Car Keys, Home, 2 days ago",
                },
                {
                    "name": "Camera Bag",
                    "battery_percent": None,
                    "battery_status": None,
                    "last_seen_status": "Camera Bag, No location found",
                },
            ],
            check_batteries.parse_items(records),
        )

    def test_parse_items_unshared_item(self):
        records = [
            {
                "description": "B6 - backpack, Home , Yesterday",
                "role": "AXStaticText",
                "value": "",
            },
            {"description": "Battery charge is 15 percent."},
        ]
        self.assertEqual(
            [
                {
                    "name": "B6 - backpack",
                    "battery_percent": 15,
                    "battery_status": "Battery charge is 15 percent.",
                    "last_seen_status": "B6 - backpack, Home , Yesterday",
                },
            ],
            check_batteries.parse_items(records),
        )

    def test_report_shows_spare_and_lost_status(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "history.sqlite3"
            report = Path(directory) / "report.html"
            with (
                patch.object(check_batteries, "DATABASE_PATH", database),
                patch.object(check_batteries, "REPORT_PATH", report),
                patch.object(
                    check_batteries,
                    "load_item_status",
                    return_value={"Keys": "spare", "Bag": "lost"},
                ),
            ):
                check_batteries.record_history(
                    [
                        {
                            "name": name,
                            "battery_percent": 5,
                            "battery_status": "Battery charge is 5 percent.",
                            "last_seen_status": f"{name}, Home, now",
                        }
                        for name in ("Keys", "Bag", "Wallet")
                    ],
                    datetime.fromisoformat("2026-06-13T18:00:00-07:00"),
                )
                check_batteries.generate_report()

            html = report.read_text(encoding="utf-8")
            self.assertIn('<td class="status-spare">spare</td>', html)
            self.assertIn('<td class="status-lost">lost</td>', html)
            self.assertEqual(html.count('<td class="status-">'), 1)
            self.assertEqual(html.count('<td class="unknown">5%</td>'), 2)
            self.assertIn('<td class="low">5%</td>', html)

    def test_history_and_report(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "history.sqlite3"
            report = Path(directory) / "report.html"
            with (
                patch.object(check_batteries, "DATABASE_PATH", database),
                patch.object(check_batteries, "REPORT_PATH", report),
            ):
                check_batteries.record_history(
                    [
                        {
                            "name": "Keys",
                            "battery_percent": 9,
                            "battery_status": "Battery charge is 9 percent.",
                            "last_seen_status": "Keys, Home, 3 days ago",
                        }
                    ],
                    datetime.fromisoformat("2026-06-13T18:00:00-07:00"),
                )
                check_batteries.record_history(
                    [
                        {
                            "name": "Keys",
                            "battery_percent": 8,
                            "battery_status": "Battery charge is 8 percent.",
                            "last_seen_status": "Keys, Home, 1 day ago",
                        }
                    ],
                    datetime.fromisoformat("2026-06-14T18:00:00-07:00"),
                )
                check_batteries.record_history(
                    [
                        {
                            "name": "B3 - Old label",
                            "battery_percent": None,
                            "battery_status": None,
                            "last_seen_status": "B3 - Old label, Home, now",
                        }
                    ],
                    datetime.fromisoformat("2026-06-13T18:00:00-07:00"),
                )
                check_batteries.record_history(
                    [
                        {
                            "name": "B3 - New label",
                            "battery_percent": 55,
                            "battery_status": "Battery charge is 55 percent.",
                            "last_seen_status": "B3 - New label, Home, now",
                        }
                    ],
                    datetime.fromisoformat("2026-06-14T18:00:00-07:00"),
                )
                check_batteries.record_history(
                    [
                        {
                            "name": "B4",
                            "battery_percent": None,
                            "battery_status": None,
                            "last_seen_status": "B4, Home, now",
                        }
                    ],
                    datetime.fromisoformat("2026-06-21T18:00:00-07:00"),
                )
                check_batteries.record_history(
                    [
                        {
                            "name": "Keys",
                            "battery_percent": 7,
                            "battery_status": "Battery charge is 7 percent.",
                            "last_seen_status": "Keys, Home, now",
                        }
                    ],
                    datetime.fromisoformat("2026-06-21T18:00:00-07:00"),
                )
                check_batteries.record_observation(
                    "Keys and Wallet became low around the same time.",
                    datetime.fromisoformat("2026-06-13T19:00:00-07:00"),
                )
                check_batteries.generate_report()
                contents = report.read_text()
                self.assertIn("Daily Battery Trends", contents)
                self.assertIn("Keys", contents)
                self.assertIn("9%", contents)
                self.assertIn("Keys, Home, now", contents)
                self.assertIn("Keys and Wallet became low", contents)
                self.assertIn(
                    f'data-item="{check_batteries.item_dom_id("Keys")}"',
                    contents,
                )
                self.assertIn("Keys (3 low)", contents)
                self.assertIn('class="low-run"', contents)
                self.assertIn('class="low-reading in-low-run"', contents)
                self.assertIn('class="lane"', contents)
                self.assertIn('class="cycle-label"', contents)
                self.assertIn('class="cycle-heading"', contents)
                self.assertIn("Last", contents)
                self.assertIn("Avg Prev", contents)
                self.assertIn(">8</text>", contents)
                self.assertNotIn("Last: 8d | Avg prev: --", contents)
                self.assertIn('class="battery-chart"', contents)
                self.assertNotIn('class="legend"', contents)
                self.assertIn('class="item-label"', contents)
                self.assertIn('style="fill:', contents)
                self.assertIn('data-dates=', contents)
                self.assertIn("show-hover-date", contents)
                self.assertIn("nearestDate", contents)
                self.assertIn("B3 - New label", contents)
                self.assertNotIn("B3 - Old label", contents)
                self.assertIn("setHighlight", contents)
                self.assertEqual(1, contents.count("<svg"))

    def test_history_migrates_last_seen_column(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "history.sqlite3"
            with patch.object(check_batteries, "DATABASE_PATH", database):
                check_batteries.record_history(
                    [
                        {
                            "name": "Keys",
                            "battery_percent": None,
                            "battery_status": None,
                            "last_seen_status": "Keys, Home, now",
                        }
                    ],
                    datetime.fromisoformat("2026-06-13T18:00:00-07:00"),
                )
                rows = check_batteries.load_history()

        self.assertEqual("Keys, Home, now", rows[0][4])

    def test_main_warns_when_alert_fails_after_recording(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "history.sqlite3"
            report = Path(directory) / "report.html"
            stderr = StringIO()
            with (
                patch.object(check_batteries, "DATABASE_PATH", database),
                patch.object(check_batteries, "REPORT_PATH", report),
                patch.object(check_batteries, "load_env"),
                patch.object(
                    check_batteries,
                    "export_find_my_ui",
                    return_value=[
                        {
                            "description": (
                                "Car Keys\nShared with Family Member"
                            )
                        },
                        {"description": "Battery charge is 15 percent."},
                    ],
                ),
                patch.object(
                    check_batteries,
                    "notify",
                    side_effect=RuntimeError("rate limited"),
                ),
                patch("sys.stderr", stderr),
            ):
                check_batteries.main()

            self.assertTrue(report.exists())
            self.assertIn("battery alert failed", stderr.getvalue())

    def test_main_skips_alert_for_exempt_item(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "history.sqlite3"
            report = Path(directory) / "report.html"
            with (
                patch.object(check_batteries, "DATABASE_PATH", database),
                patch.object(check_batteries, "REPORT_PATH", report),
                patch.object(check_batteries, "load_env"),
                patch.object(
                    check_batteries,
                    "load_item_status",
                    return_value={"B2": "spare"},
                ),
                patch.object(
                    check_batteries,
                    "export_find_my_ui",
                    return_value=[
                        {"description": "B2\nShared with Family Member"},
                        {"description": "Battery charge is 5 percent."},
                    ],
                ),
                patch.object(check_batteries, "notify") as notify,
            ):
                check_batteries.main()

            notify.assert_not_called()

    def test_main_skips_alert_for_lost_item(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "history.sqlite3"
            report = Path(directory) / "report.html"
            with (
                patch.object(check_batteries, "DATABASE_PATH", database),
                patch.object(check_batteries, "REPORT_PATH", report),
                patch.object(check_batteries, "load_env"),
                patch.object(
                    check_batteries,
                    "load_item_status",
                    return_value={"B2": "lost"},
                ),
                patch.object(
                    check_batteries,
                    "export_find_my_ui",
                    return_value=[
                        {"description": "B2\nShared with Family Member"},
                        {"description": "Battery charge is 5 percent."},
                    ],
                ),
                patch.object(check_batteries, "notify") as notify,
            ):
                check_batteries.main()

            notify.assert_not_called()

    def test_load_item_status_rejects_unknown_status(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "item_status.json"
            path.write_text('{"B2": "lsot"}', encoding="utf-8")
            with self.assertRaises(RuntimeError):
                check_batteries.load_item_status(path)

    def test_load_item_status_missing_file_is_empty(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "item_status.json"
            self.assertEqual(check_batteries.load_item_status(path), {})

    def test_notify_publishes_to_telegram(self):
        response = MagicMock()
        response.__enter__.return_value.status = 200
        with (
            patch.dict(
                check_batteries.os.environ,
                {
                    "BOAT_BATTERY_TELEGRAM_BOT_TOKEN": "test-token",
                    "KMA_TELEGRAM_CHAT_ID": "global-chat-id",
                },
                clear=True,
            ),
            patch.object(
                check_batteries.urllib.request,
                "urlopen",
                return_value=response,
            ) as urlopen,
        ):
            check_batteries.notify(
                [
                    {
                        "name": "Car Keys",
                        "battery_percent": 15,
                        "battery_status": (
                            "Battery charge is 15 percent."
                        ),
                    },
                    {
                        "name": "Camera Bag",
                        "battery_percent": None,
                        "battery_status": "Low Battery",
                    },
                ]
            )

        request = urlopen.call_args.args[0]
        self.assertEqual(
            "https://api.telegram.org/bottest-token/sendMessage",
            request.full_url,
        )
        self.assertEqual("POST", request.get_method())
        payload = urllib.parse.parse_qs(request.data.decode("utf-8"))
        self.assertEqual(["global-chat-id"], payload["chat_id"])
        self.assertEqual(
            ["Find My battery warning\nCar Keys: 15%, Camera Bag: low"],
            payload["text"],
        )


if __name__ == "__main__":
    unittest.main()
