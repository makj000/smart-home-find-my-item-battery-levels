# Find My Battery Monitor

Maintain a local macOS application that checks battery levels for Items in
Apple's Find My app and for the Sonoff SNZB door sensors on the eWeLink account.

## Goal

Use battery history to predict when an Item will need a battery replacement,
so a spare battery can be charged and ready beforehand. Charging takes several
hours, so the system should eventually provide advance notice rather than
waiting until an Item has already reached the low-battery threshold.

Prediction is a future requirement and is not part of the current
implementation.

## Behavior

1. Run once daily at 12:00 PM local time when the Mac is running.
2. Open Find My and select the Items tab.
3. Read item names and battery information through macOS Accessibility APIs.
4. Read every SNZB door sensor's battery and online state from the eWeLink
   cloud device-list API. Sensors are discovered by product model, so new
   sensors are monitored automatically.
5. Report all detected battery levels.
6. Send a Telegram notification when a battery is at or below 20%, Find My
   explicitly reports a low-battery status, or a sensor is offline.
7. Repeat the low-battery notification during every daily check while the Item
   remains low. Do not suppress repeated alerts across days.
8. Store one reading per item per day in SQLite.
9. Generate a self-contained HTML report showing battery changes over time.
10. Read Find My and eWeLink independently. A failure in one is logged, sent
    to Telegram with its error message, and shown as a failure line in the
    report; the other source is still recorded.

## Architecture

- `Find My Battery.app` is the stable, permission-bearing Accessibility
  exporter.
- `find_my_exporter.swift` exports accessible Find My UI elements as JSON.
- `check_batteries.py` parses the JSON, records history, sends notifications,
  and generates the report.
- `ewelink_battery.py` reads the door sensors from the eWeLink cloud. The app
  credential is in `~/.config/kma/ewelink.env`; the OAuth token is in
  `~/.config/kma/ewelink-oauth.json`. Re-authorize with
  `/usr/bin/python3 ewelink_battery.py --authorize`.
- Notifications are sent through Telegram, using the global chat ID from
  `~/.config/kma/telegram.env` and the bot token `BATTERY_LEVEL_TELEGRAM_BOT_TOKEN`
  (bot "Battery Level") from the ignored project `.env`. A missing token or chat ID
  raises an error instead of silently skipping the alert.
- `battery_history.sqlite3` stores daily history.
- `battery_report.html` is the generated trend report.
- `install-launch-agent.sh` generates and installs the daily 12:00 PM schedule.

## Critical Constraint

Do not rebuild or replace `Find My Battery.app` for parser, threshold, storage,
notification, or report changes. Rebuilding changes its code signature and
invalidates its macOS Accessibility permission.

Make routine behavior changes only in `check_batteries.py`. Rebuild the app
only when the Accessibility export format itself must change, and expect the
user to remove and re-add the app in:

`System Settings > Privacy & Security > Accessibility`

## Current Limitations

- Find My does not expose a public API, so this relies on local UI automation.
- Find My may expose a percentage for only some Items. Record other Items as
  `not reported`; do not invent a value.
- UI changes in macOS may require updates to the Python parser or, as a last
  resort, the Swift exporter.

## Verification

Run:

```bash
/usr/bin/python3 -m unittest -v test_check_batteries.py
./run.sh
```

Confirm:

- The command exits successfully.
- `logs/error.log` gets no new lines after a scheduled run.
- `battery_history.sqlite3` contains today's readings.
- `battery_report.html` displays the latest values and daily trend charts.
