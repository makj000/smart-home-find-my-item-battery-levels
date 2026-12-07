import sqlite3
import tempfile
import json
import unittest
import urllib.parse
from datetime import datetime
from io import StringIO
from pathlib import Path
from unittest.mock import MagicMock, patch

import check_batteries

ITEMS_TAB = {"role": "AXRadioButton", "title": "Items"}


class BatteryHistoryTest(unittest.TestCase):
    def test_export_find_my_ui_retries_missing_window(self):
        with (
            patch.object(check_batteries, "activate_find_my") as activate,
            patch.object(
                check_batteries,
                "export_find_my_ui_once",
                side_effect=[
                    RuntimeError("Error: Find My has no accessible window."),
                    [ITEMS_TAB, {"description": "Car Keys\nShared with Family Member"}],
                ],
            ),
        ):
            items = check_batteries.read_find_my_items(
                attempts=2,
                wait_seconds=0,
            )

        self.assertEqual(["Car Keys"], [item["name"] for item in items])
        self.assertEqual(2, activate.call_count)

    def test_read_find_my_items_retries_empty_list(self):
        with (
            patch.object(check_batteries, "activate_find_my") as activate,
            patch.object(
                check_batteries,
                "export_find_my_ui_once",
                side_effect=[
                    RuntimeError(check_batteries.NO_JSON_ERROR),
                    [ITEMS_TAB],
                    [ITEMS_TAB, {"description": "Car Keys\nShared with Family Member"}],
                ],
            ),
        ):
            items = check_batteries.read_find_my_items(attempts=3, wait_seconds=0)

        self.assertEqual(["Car Keys"], [item["name"] for item in items])
        self.assertEqual(3, activate.call_count)

    def test_read_find_my_items_restarts_find_my_after_exporter_crash(self):
        with (
            patch.object(check_batteries, "activate_find_my") as activate,
            patch.object(
                check_batteries,
                "export_find_my_ui_once",
                side_effect=[
                    RuntimeError(check_batteries.NO_JSON_ERROR),
                    [ITEMS_TAB, {"description": "Car Keys\nShared with Family Member"}],
                ],
            ),
        ):
            check_batteries.read_find_my_items(attempts=2, wait_seconds=0)

        self.assertEqual(
            [False, True],
            [call.kwargs["restart"] for call in activate.call_args_list],
        )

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
                check_batteries.read_find_my_items(
                    attempts=3,
                    wait_seconds=0,
                )

        self.assertEqual(1, activate.call_count)

    def test_parse_items(self):
        records = [
            ITEMS_TAB,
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
            ITEMS_TAB,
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

    def test_parse_items_ignores_open_detail_card_before_items_tab(self):
        records = [
            {"role": "AXStaticText", "description": "123 Example St, Springfield, CA  94000"},
            {"role": "AXStaticText", "description": "B2 passport bag"},
            {"role": "AXRadioButton", "title": "People"},
            ITEMS_TAB,
            {"role": "AXStaticText", "description": "B2 passport bag, Home , Now, 0 mi"},
        ]
        self.assertEqual(
            ["B2 passport bag"],
            [item["name"] for item in check_batteries.parse_items(records)],
        )

    def test_parse_items_without_items_tab_fails(self):
        with self.assertRaisesRegex(RuntimeError, "no Items tab"):
            check_batteries.parse_items(
                [{"role": "AXStaticText", "description": "Car Keys, Home"}]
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

    def _record(self, day, items):
        check_batteries.record_history(
            [
                {
                    "name": name,
                    "battery_percent": percent,
                    "battery_status": f"Battery charge is {percent} percent.",
                    "last_seen_status": f"{name}, Home, now",
                }
                for name, percent in items
            ],
            datetime.fromisoformat(f"{day}T12:00:00-07:00"),
        )

    def test_report_lists_low_batteries_first_without_silent_items(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "history.sqlite3"
            report = Path(directory) / "report.html"
            with (
                patch.object(check_batteries, "DATABASE_PATH", database),
                patch.object(check_batteries, "REPORT_PATH", report),
                patch.object(
                    check_batteries, "load_item_status", return_value={"Bag": "spare"}
                ),
            ):
                self._record("2026-11-21", [("Keys", 9), ("Bag", 4), ("Wallet", 80)])
                check_batteries.generate_report()

            html = report.read_text(encoding="utf-8")
            low_section = html.split("Low Battery Now")[1].split("Daily Battery Trends")[0]
            self.assertIn("Keys", low_section)
            self.assertNotIn("Bag", low_section)
            self.assertNotIn("Wallet", low_section)
            self.assertLess(html.index("Low Battery Now"), html.index("Daily Battery Trends"))

    def test_report_says_so_when_nothing_is_low(self):
        with tempfile.TemporaryDirectory() as directory:
            with (
                patch.object(check_batteries, "DATABASE_PATH", Path(directory) / "h.sqlite3"),
                patch.object(check_batteries, "REPORT_PATH", Path(directory) / "r.html"),
                patch.object(check_batteries, "load_item_status", return_value={}),
            ):
                self._record("2026-11-21", [("Keys", 80)])
                check_batteries.generate_report()
                html = (Path(directory) / "r.html").read_text(encoding="utf-8")
            self.assertIn("No low batteries.", html)

    def test_report_drops_items_missing_from_the_newest_check(self):
        with tempfile.TemporaryDirectory() as directory:
            report = Path(directory) / "report.html"
            with (
                patch.object(check_batteries, "DATABASE_PATH", Path(directory) / "h.sqlite3"),
                patch.object(check_batteries, "REPORT_PATH", report),
                patch.object(check_batteries, "load_item_status", return_value={}),
            ):
                self._record("2026-11-20", [("B6 - Bag", 9), ("Keys", 50)])
                self._record("2026-11-21", [("Keys", 50)])
                check_batteries.generate_report()

            html = report.read_text(encoding="utf-8")
            self.assertNotIn("B6 - Bag", html)
            self.assertIn("Keys", html)
            self.assertIn("No low batteries.", html)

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
                check_batteries.record_history(
                    [
                        {
                            "name": "B3 - New label",
                            "battery_percent": 55,
                            "battery_status": "Battery charge is 55 percent.",
                            "last_seen_status": "B3 - New label, Home, now",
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
                patch.object(check_batteries, "activate_find_my"),
                patch.object(check_batteries.ewelink_battery, "read_sensors", return_value=[]),
                patch.object(
                    check_batteries,
                    "export_find_my_ui_once",
                    return_value=[ITEMS_TAB,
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
                patch.object(check_batteries, "activate_find_my"),
                patch.object(check_batteries.ewelink_battery, "read_sensors", return_value=[]),
                patch.object(
                    check_batteries,
                    "load_item_status",
                    return_value={"B2": "spare"},
                ),
                patch.object(
                    check_batteries,
                    "export_find_my_ui_once",
                    return_value=[ITEMS_TAB,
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
                patch.object(check_batteries, "activate_find_my"),
                patch.object(check_batteries.ewelink_battery, "read_sensors", return_value=[]),
                patch.object(
                    check_batteries,
                    "load_item_status",
                    return_value={"B2": "lost"},
                ),
                patch.object(
                    check_batteries,
                    "export_find_my_ui_once",
                    return_value=[ITEMS_TAB,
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

    def test_main_records_and_alerts_on_door_sensors(self):
        with tempfile.TemporaryDirectory() as directory:
            report = Path(directory) / "report.html"
            with (
                patch.object(check_batteries, "DATABASE_PATH", Path(directory) / "h.sqlite3"),
                patch.object(check_batteries, "REPORT_PATH", report),
                patch.object(check_batteries, "load_env"),
                patch.object(check_batteries, "activate_find_my"),
                patch.object(check_batteries, "export_find_my_ui_once", return_value=[ITEMS_TAB,
                    {"description": "Car Keys\nShared with Family Member"},
                    {"description": "Battery charge is 80 percent."},
                ]),
                patch.object(check_batteries.ewelink_battery, "read_sensors", return_value=[
                    {"name": "SNZB-04PR2 sunroom door", "online": True, "battery_percent": 15},
                    {"name": "SNZB-04PR2 family room", "online": False, "battery_percent": 100},
                ]),
                patch.object(check_batteries, "send_telegram") as send,
            ):
                result = check_batteries.main()
                names = [row[0] for row in check_batteries.load_history()]
            self.assertEqual(3, result["item_count"])
            self.assertEqual(1, result["low_count"])
            self.assertIn("SNZB-04PR2 sunroom door", names)
            self.assertIn("SNZB-04PR2 family room", names)
            self.assertIn("SNZB-04PR2 sunroom door", report.read_text())
            self.assertIn("SNZB-04PR2 family room", report.read_text())
            self.assertEqual(2, send.call_count)
            self.assertIn("15%", send.call_args_list[0].args[0])
            self.assertIn("family room", send.call_args_list[1].args[0])

    def test_main_records_find_my_when_sensor_read_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            with (
                patch.object(check_batteries, "DATABASE_PATH", Path(directory) / "h.sqlite3"),
                patch.object(check_batteries, "REPORT_PATH", Path(directory) / "report.html"),
                patch.object(check_batteries, "load_env"),
                patch.object(check_batteries, "activate_find_my"),
                patch.object(check_batteries, "export_find_my_ui_once", return_value=[ITEMS_TAB,
                    {"description": "Car Keys\nShared with Family Member"},
                    {"description": "Battery charge is 80 percent."},
                ]),
                patch.object(
                    check_batteries.ewelink_battery,
                    "read_sensors",
                    side_effect=FileNotFoundError("ewelink-oauth.json"),
                ),
                patch.object(check_batteries, "send_telegram") as send,
            ):
                result = check_batteries.main()
                names = [row[0] for row in check_batteries.load_history()]
            self.assertEqual(["Car Keys"], names)
            self.assertEqual("failed", result["sensor_status"])
            self.assertIn("FileNotFoundError", send.call_args.args[0])

    def test_read_sensors_discovers_every_sensor_model(self):
        def thing(name, model, battery=None):
            params = {} if battery is None else {"battery": battery}
            return {"itemData": {"name": name, "productModel": model,
                                 "online": True, "params": params}}

        things = [
            thing("ZBBridge-P", "ZBBridge-P"),
            thing("SNZB-04PR2 10", "SNZB-04PR2", 100),
            thing("Garage door", "SNZB-04PR2", 40),
            thing("Sunroom door SNZB-04PR2 2", "SNZB-04PR2", 90),
        ]
        ewelink = check_batteries.ewelink_battery
        with (
            patch.object(ewelink, "access_token", return_value={"region": "us", "at": "t"}),
            patch.object(ewelink, "credentials", return_value=("id", "secret")),
            patch.object(ewelink, "request", return_value={"thingList": things}),
        ):
            readings = ewelink.read_sensors()
        self.assertEqual(
            ["Garage door (SNZB-04PR2)", "SNZB-04PR2 10", "Sunroom door SNZB-04PR2 2"],
            [reading["name"] for reading in readings],
        )
        self.assertTrue(all(ewelink.is_sensor_name(r["name"]) for r in readings))

    def test_save_token_replaces_file_atomically_with_private_mode(self):
        ewelink = check_batteries.ewelink_battery
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "token.json"
            path.write_text("old")
            with patch.object(ewelink, "TOKEN_PATH", path):
                ewelink.save_token({"rt": "new"})
            self.assertEqual({"rt": "new"}, json.loads(path.read_text()))
            self.assertEqual(0o600, path.stat().st_mode & 0o777)
            self.assertEqual([path.name], [p.name for p in Path(directory).iterdir()])

    def test_main_records_sensors_when_find_my_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            report = Path(directory) / "report.html"
            with (
                patch.object(check_batteries, "DATABASE_PATH", Path(directory) / "h.sqlite3"),
                patch.object(check_batteries, "REPORT_PATH", report),
                patch.object(check_batteries, "load_env"),
                patch.object(
                    check_batteries,
                    "read_find_my_items",
                    side_effect=RuntimeError(check_batteries.NO_ITEMS_ERROR),
                ),
                patch.object(check_batteries.ewelink_battery, "read_sensors", return_value=[
                    {"name": "Sunroom door SNZB-04PR2 2", "online": True, "battery_percent": 90},
                ]),
                patch.object(check_batteries, "send_telegram") as send,
            ):
                result = check_batteries.main()
                names = [row[0] for row in check_batteries.load_history()]
            self.assertEqual(["Sunroom door SNZB-04PR2 2"], names)
            self.assertEqual("failed", result["find_my_status"])
            self.assertIn(check_batteries.NO_ITEMS_ERROR, send.call_args.args[0])
            self.assertIn("Find My read failed", report.read_text())

    def test_main_fails_when_every_source_fails(self):
        with (
            patch.object(check_batteries, "load_env"),
            patch.object(check_batteries, "read_find_my_items", side_effect=RuntimeError("a")),
            patch.object(check_batteries.ewelink_battery, "read_sensors", side_effect=RuntimeError("b")),
            patch.object(check_batteries, "send_telegram"),
            patch.object(check_batteries, "record_history") as record,
            patch.object(check_batteries, "generate_report") as report,
        ):
            with self.assertRaisesRegex(RuntimeError, "Find My: RuntimeError: a"):
                check_batteries.main()
        failures = {"Find My": "RuntimeError: a", "eWeLink": "RuntimeError: b"}
        record.assert_called_once_with([], failures=failures)
        report.assert_called_once_with(failures)

    def test_main_still_records_when_telegram_is_not_configured(self):
        with tempfile.TemporaryDirectory() as directory:
            with (
                patch.object(check_batteries, "DATABASE_PATH", Path(directory) / "h.sqlite3"),
                patch.object(check_batteries, "REPORT_PATH", Path(directory) / "report.html"),
                patch.object(check_batteries, "load_env"),
                patch.dict(check_batteries.os.environ, {}, clear=True),
                patch.object(check_batteries, "read_find_my_items", return_value=[
                    {"name": "Car Keys", "battery_percent": 10,
                     "battery_status": None, "last_seen_status": "Home"},
                ]),
                patch.object(check_batteries.ewelink_battery, "read_sensors", return_value=[]),
            ):
                result = check_batteries.main()
                names = [row[0] for row in check_batteries.load_history()]
        self.assertEqual(["Car Keys"], names)
        self.assertEqual("failed", result["alert_status"])

    def test_report_keeps_failed_source_items_as_stale(self):
        with tempfile.TemporaryDirectory() as directory:
            report = Path(directory) / "report.html"
            with (
                patch.object(check_batteries, "DATABASE_PATH", Path(directory) / "h.sqlite3"),
                patch.object(check_batteries, "REPORT_PATH", report),
            ):
                sensor = {"name": "Family room SNZB-04PR2 1", "battery_percent": 15,
                          "battery_status": None, "last_seen_status": "online"}
                keys = {"name": "Car Keys", "battery_percent": 80,
                        "battery_status": None, "last_seen_status": "Car Keys, Home"}
                removed = dict(sensor, name="Old door SNZB-04PR2 9")
                check_batteries.record_history([removed, keys], datetime(2026, 11, 1, 12))
                check_batteries.record_history([sensor, keys], datetime(2026, 12, 1, 12))
                check_batteries.record_history([keys], datetime(2026, 12, 2, 12))
                check_batteries.generate_report({"eWeLink": "RuntimeError: boom"})
                html = report.read_text()
            self.assertIn("Family room SNZB-04PR2 1", html)
            self.assertIn("stale, last read 2026-12-01", html)
            self.assertIn("eWeLink read failed: RuntimeError: boom", html)
            self.assertNotIn("Old door SNZB-04PR2 9", html)

    def test_send_telegram_fails_loudly_without_token(self):
        with patch.dict(
            check_batteries.os.environ, {"KMA_TELEGRAM_CHAT_ID": "global-chat-id"}, clear=True
        ):
            with self.assertRaisesRegex(RuntimeError, "not configured"):
                check_batteries.send_telegram("hello")

    def test_record_history_stores_source_and_clears_fixed_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "h.sqlite3"
            sensor = {"name": "Family room SNZB-04PR2 1", "battery_percent": 90,
                      "battery_status": None, "last_seen_status": "online"}
            day = datetime(2026, 12, 2, 12)
            with patch.object(check_batteries, "DATABASE_PATH", db):
                check_batteries.record_history([], day, {"eWeLink": "RuntimeError: x"})
                with sqlite3.connect(db) as connection:
                    failures = connection.execute("SELECT * FROM source_failures").fetchall()
                check_batteries.record_history([sensor], day)
                with sqlite3.connect(db) as connection:
                    remaining = connection.execute("SELECT * FROM source_failures").fetchall()
                    sources = connection.execute("SELECT source FROM battery_readings").fetchall()
            self.assertEqual([("2026-12-02", "eWeLink", "RuntimeError: x")], failures)
            self.assertEqual([], remaining)
            self.assertEqual([("eWeLink",)], sources)

    def test_notify_publishes_to_telegram(self):
        response = MagicMock()
        response.__enter__.return_value.status = 200
        with (
            patch.dict(
                check_batteries.os.environ,
                {
                    "BATTERY_LEVEL_TELEGRAM_BOT_TOKEN": "test-token",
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
            ["Battery Check warning\nCar Keys: 15%, Camera Bag: low"],
            payload["text"],
        )


if __name__ == "__main__":
    unittest.main()
