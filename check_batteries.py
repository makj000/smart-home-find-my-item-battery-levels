#!/usr/bin/env python3

import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from html import escape
from pathlib import Path

import microlog_client
import ewelink_battery


PROJECT_DIR = Path(__file__).resolve().parent
APP_PATH = PROJECT_DIR / "Find My Battery.app"
FIND_MY_APP_PATH = Path("/System/Applications/FindMy.app")
DATABASE_PATH = PROJECT_DIR / "battery_history.sqlite3"
REPORT_PATH = PROJECT_DIR / "battery_report.html"
THRESHOLD = 20
NO_WINDOW_ERROR = "Find My has no accessible window"
NO_JSON_ERROR = "Find My exporter produced no JSON"
NO_ITEMS_ERROR = "No Find My Items were found"
NO_ITEMS_TAB_ERROR = "Find My export has no Items tab before the item list"
FIND_MY_SOURCE = "Find My"
SENSOR_SOURCE = "eWeLink"
STATUS_PATH = PROJECT_DIR / "item_status.json"
# "spare" = fine to run out of power until needed; "lost" = can't be found.
# Both are still tracked/reported but never alerted on.
SILENT_STATUSES = {"spare", "lost"}
VALID_STATUSES = SILENT_STATUSES | {"normal"}


def load_item_status(path=None):
    path = path or STATUS_PATH
    if not path.exists():
        return {}
    statuses = json.loads(path.read_text(encoding="utf-8"))
    invalid = {
        name: status
        for name, status in statuses.items()
        if status not in VALID_STATUSES
    }
    if invalid:
        raise RuntimeError(
            f"Invalid status in {path.name}: {invalid}; "
            f"use one of {sorted(VALID_STATUSES)}"
        )
    return statuses


def activate_find_my(wait_seconds=3.0, restart=False):
    if restart:
        subprocess.run(
            ["/usr/bin/osascript", "-e", 'tell application "Find My" to quit'],
            check=False,
        )
        time.sleep(3.0)
    subprocess.run(
        ["/usr/bin/open", "-g", str(FIND_MY_APP_PATH)],
        check=False,
    )
    time.sleep(wait_seconds)


RETRYABLE_EXPORT_ERRORS = (NO_WINDOW_ERROR, NO_JSON_ERROR, NO_ITEMS_ERROR)


def read_find_my_items(attempts=3, wait_seconds=3.0):
    restart = False
    for attempt in range(attempts):
        activate_find_my(wait_seconds * (attempt + 1), restart=restart)
        try:
            items = parse_items(export_find_my_ui_once())
            if not items:
                raise RuntimeError(NO_ITEMS_ERROR)
            return items
        except (RuntimeError, json.JSONDecodeError) as error:
            retryable = isinstance(error, json.JSONDecodeError) or any(
                text in str(error) for text in RETRYABLE_EXPORT_ERRORS
            )
            if not retryable or attempt == attempts - 1:
                raise
            # The exporter crashes (no output) when Find My exposes a runaway
            # accessibility tree; a fresh Find My process fixes it.
            restart = NO_JSON_ERROR in str(error)


def export_find_my_ui_once():
    with tempfile.TemporaryDirectory() as directory:
        stdout_path = Path(directory) / "find-my.json"
        stderr_path = Path(directory) / "find-my.err"
        completed = subprocess.run(
            [
                "/usr/bin/open",
                "--wait-apps",
                "--stdout",
                str(stdout_path),
                "--stderr",
                str(stderr_path),
                str(APP_PATH),
            ],
            check=False,
        )
        error = stderr_path.read_text(encoding="utf-8").strip()
        if completed.returncode or error:
            raise RuntimeError(error or "Find My exporter failed")
        output = stdout_path.read_text(encoding="utf-8").strip()
        if not output:
            raise RuntimeError(NO_JSON_ERROR)
        return json.loads(output)


def is_items_tab(record):
    # Same rule as find_my_exporter.swift, so this finds the element the exporter pressed.
    text = ", ".join(
        record[key] for key in ("title", "value", "description") if record.get(key)
    ).lower()
    return text == "items" or text.startswith("items,")


def parse_items(records):
    # The window lists the map and any open item detail card (with its address) before
    # the People/Devices/Items tabs; only the rows after the Items tab are the item list.
    tab_index = next((i for i, record in enumerate(records) if is_items_tab(record)), None)
    if tab_index is None:
        raise RuntimeError(NO_ITEMS_TAB_ERROR)
    items = []
    current_item = None
    for record in records[tab_index + 1:]:
        texts = [
            value
            for key in ("description", "value", "title")
            if (value := record.get(key))
        ]
        for text in texts:
            if record.get("role") == "AXStaticText" or "Shared with" in text:
                first_line = text.splitlines()[0].strip(", ")
                current_item = first_line.split(",", 1)[0].strip()
                items.append(
                    {
                        "name": current_item,
                        "battery_percent": None,
                        "battery_status": None,
                        "last_seen_status": first_line,
                    }
                )
                continue
            if current_item and "battery" in text.lower():
                match = re.search(r"(\d{1,3})\s*(?:%|percent)", text, re.I)
                if match and int(match.group(1)) <= 100:
                    items[-1]["battery_percent"] = int(match.group(1))
                items[-1]["battery_status"] = text
    return items


def ensure_schema(connection):
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS battery_readings (
            item_name TEXT NOT NULL,
            checked_at TEXT NOT NULL,
            reading_date TEXT NOT NULL,
            battery_percent INTEGER,
            battery_status TEXT,
            PRIMARY KEY (item_name, reading_date)
        )
        """
    )
    columns = {
        row[1]
        for row in connection.execute("PRAGMA table_info(battery_readings)")
    }
    if "last_seen_status" not in columns:
        connection.execute(
            "ALTER TABLE battery_readings ADD COLUMN last_seen_status TEXT"
        )
    if "source" not in columns:
        connection.execute("ALTER TABLE battery_readings ADD COLUMN source TEXT")
        connection.execute(
            "UPDATE battery_readings SET source = CASE WHEN upper(item_name) LIKE ? "
            "THEN ? ELSE ? END",
            (f"%{ewelink_battery.SENSOR_MODEL_PREFIX}%", SENSOR_SOURCE, FIND_MY_SOURCE),
        )
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS source_failures (
            reading_date TEXT NOT NULL,
            source TEXT NOT NULL,
            error TEXT NOT NULL,
            PRIMARY KEY (reading_date, source)
        )
        """
    )
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS battery_observations (
            observed_at TEXT NOT NULL,
            note TEXT NOT NULL,
            PRIMARY KEY (observed_at, note)
        )
        """
    )


def record_history(items, checked_at=None, failures=None):
    checked_at = checked_at or datetime.now().astimezone()
    reading_date = checked_at.date().isoformat()
    failures = failures or {}
    with sqlite3.connect(DATABASE_PATH) as connection:
        ensure_schema(connection)
        for source in (FIND_MY_SOURCE, SENSOR_SOURCE):
            if source in failures:
                connection.execute(
                    "INSERT OR REPLACE INTO source_failures VALUES (?, ?, ?)",
                    (reading_date, source, failures[source]),
                )
            else:
                connection.execute(
                    "DELETE FROM source_failures WHERE reading_date = ? AND source = ?",
                    (reading_date, source),
                )
        for item in items:
            connection.execute(
                """
                INSERT INTO battery_readings (
                    item_name,
                    checked_at,
                    reading_date,
                    battery_percent,
                    battery_status,
                    last_seen_status,
                    source
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(item_name, reading_date) DO UPDATE SET
                    checked_at = excluded.checked_at,
                    battery_percent = excluded.battery_percent,
                    battery_status = excluded.battery_status,
                    last_seen_status = excluded.last_seen_status,
                    source = excluded.source
                """,
                (
                    item["name"],
                    checked_at.isoformat(timespec="seconds"),
                    reading_date,
                    item["battery_percent"],
                    item["battery_status"],
                    item.get("last_seen_status"),
                    item_source(item["name"]),
                ),
            )


def record_observation(note, observed_at=None):
    observed_at = observed_at or datetime.now().astimezone()
    with sqlite3.connect(DATABASE_PATH) as connection:
        ensure_schema(connection)
        connection.execute(
            """
            INSERT OR IGNORE INTO battery_observations (observed_at, note)
            VALUES (?, ?)
            """,
            (observed_at.isoformat(timespec="seconds"), note),
        )


def load_history():
    with sqlite3.connect(DATABASE_PATH) as connection:
        ensure_schema(connection)
        return connection.execute(
            """
            SELECT
                item_name,
                reading_date,
                battery_percent,
                battery_status,
                last_seen_status
            FROM battery_readings
            ORDER BY item_name, reading_date
            """
        ).fetchall()


def load_observations():
    with sqlite3.connect(DATABASE_PATH) as connection:
        ensure_schema(connection)
        return connection.execute(
            """
            SELECT observed_at, note
            FROM battery_observations
            ORDER BY observed_at DESC, note
            """
        ).fetchall()


def item_dom_id(item_name):
    normalized = re.sub(r"[^a-z0-9]+", "-", item_name.lower()).strip("-")
    digest = hashlib.sha1(item_name.encode("utf-8")).hexdigest()[:8]
    return f"{normalized or 'item'}-{digest}"


def item_prefix(item_name):
    if ewelink_battery.is_sensor_name(item_name):
        return item_name
    match = re.match(r"^([A-Za-z]+\d*)\b", item_name)
    if match:
        return match.group(1).upper()
    return item_name


def better_same_day_reading(existing, candidate):
    if existing is None:
        return candidate
    existing_low = is_low_reading(existing[2], existing[3])
    candidate_low = is_low_reading(candidate[2], candidate[3])
    if candidate_low != existing_low:
        return candidate if candidate_low else existing
    if (candidate[2] is not None) != (existing[2] is not None):
        return candidate if candidate[2] is not None else existing
    if candidate[3] and not existing[3]:
        return candidate
    return existing


def consolidate_by_prefix(grouped):
    consolidated = {}
    for readings in grouped.values():
        for row in readings:
            prefix = item_prefix(row[0])
            group = consolidated.setdefault(
                prefix,
                {
                    "display_name": row[0],
                    "latest_name_date": row[1],
                    "readings_by_date": {},
                },
            )
            if row[1] >= group["latest_name_date"]:
                group["display_name"] = row[0]
                group["latest_name_date"] = row[1]
            group["readings_by_date"][row[1]] = better_same_day_reading(
                group["readings_by_date"].get(row[1]),
                row,
            )

    return {
        group["display_name"]: [
            (
                group["display_name"],
                date,
                row[2],
                row[3],
                row[4],
            )
            for date, row in sorted(group["readings_by_date"].items())
        ]
        for group in consolidated.values()
    }


def reading_label(percent, status):
    if percent is not None:
        return f"{percent}%"
    return status or "not reported"


def is_low_reading(percent, status):
    return (
        percent is not None and percent <= THRESHOLD
    ) or (
        status is not None and "low battery" in status.lower()
    )


def combined_chart_svg(grouped):
    series = {
        name: [
            (date, percent, status)
            for _, date, percent, status, _ in readings
        ]
        for name, readings in grouped.items()
    }
    series = {name: readings for name, readings in series.items() if readings}
    if not series:
        return '<p class="unknown">No battery readings are recorded.</p>'

    dates = sorted(
        {date for readings in series.values() for date, _, _ in readings}
    )
    start_date = datetime.strptime(dates[0], "%Y-%m-%d").date()
    end_date = datetime.strptime(dates[-1], "%Y-%m-%d").date()
    total_days = max((end_date - start_date).days, 1)
    colors = [
        "#1677ff",
        "#e04b3f",
        "#2f9e44",
        "#9c36b5",
        "#f08c00",
        "#0b7285",
        "#d6336c",
        "#5f3dc4",
    ]
    width = 1130
    left, top, right, bottom = 170, 30, 178, 58
    lane_gap = 42
    height = max(220, top + bottom + lane_gap * max(len(series) - 1, 1))
    plot_width = width - left - right

    def x(date):
        reading_date = datetime.strptime(date, "%Y-%m-%d").date()
        return left + plot_width * (
            (reading_date - start_date).days / total_days
        )

    def y(index):
        if len(series) == 1:
            return top + lane_gap / 2
        return top + index * lane_gap

    def label_text(name, low_count):
        suffix = f" ({low_count} low)" if low_count else ""
        text = f"{name}{suffix}"
        return text if len(text) <= 24 else f"{text[:21]}..."

    def low_episodes(readings):
        episodes = []
        current = []
        previous_date = None
        for date, percent, status in readings:
            reading_date = datetime.strptime(date, "%Y-%m-%d").date()
            if not is_low_reading(percent, status):
                if current:
                    episodes.append(current)
                current = []
                previous_date = None
                continue
            if (
                previous_date is not None
                and reading_date != previous_date + timedelta(days=1)
            ):
                if current:
                    episodes.append(current)
                current = []
            current.append((date, percent, status))
            previous_date = reading_date
        if current:
            episodes.append(current)
        return episodes

    def low_runs(readings):
        return [episode for episode in low_episodes(readings) if len(episode) > 1]

    def cycle_summary_values(readings):
        starts = [
            datetime.strptime(episode[0][0], "%Y-%m-%d").date()
            for episode in low_episodes(readings)
        ]
        periods = [
            (starts[index] - starts[index - 1]).days
            for index in range(1, len(starts))
        ]
        if not periods:
            return "--", "--"
        last = periods[-1]
        previous = periods[:-1]
        average = (
            str(round(sum(previous) / len(previous)))
            if previous
            else "--"
        )
        return str(last), average

    grid = []
    observed_dates = set(dates)
    tick_step = max(1, total_days // 7)
    tick_dates = []
    tick_date = start_date
    while tick_date <= end_date:
        tick_dates.append(tick_date)
        tick_date += timedelta(days=tick_step)
    if tick_dates[-1] != end_date:
        tick_dates.append(end_date)
    for tick_date in tick_dates:
        line_x = x(tick_date.isoformat())
        grid.append(
            f'<line x1="{line_x:.1f}" y1="{top - 12}" '
            f'x2="{line_x:.1f}" y2="{height - bottom + 12}" '
            f'class="{"observed-date" if tick_date.isoformat() in observed_dates else ""}" />'
        )

    lines = []
    for index, (name, readings) in enumerate(sorted(series.items())):
        color = colors[index % len(colors)]
        item_id = item_dom_id(name)
        line_y = y(index)
        low_count = sum(
            1 for _, percent, status in readings
            if is_low_reading(percent, status)
        )
        last_period, average_period = cycle_summary_values(readings)
        blobs = []
        low_run_dates = set()
        for run in low_runs(readings):
            run_start_date = run[0][0]
            run_end_date = run[-1][0]
            low_run_dates.update(date for date, _, _ in run)
            start_x = x(run_start_date) - 8
            end_x = x(run_end_date) + 8
            blobs.append(
                f'<rect class="low-run" x="{start_x:.1f}" '
                f'y="{line_y - 8:.1f}" width="{end_x - start_x:.1f}" '
                f'height="16" rx="8" style="fill:{color}">'
                f"<title>{escape(name)} - {escape(run_start_date)} to "
                f"{escape(run_end_date)}: low battery run</title></rect>"
            )
        circles = []
        for date, percent, status in readings:
            low = is_low_reading(percent, status)
            in_low_run = date in low_run_dates
            if in_low_run:
                marker_class = "low-reading in-low-run"
                radius = 4
                marker_style = f"fill:{color};stroke:{color}"
            elif low:
                marker_class = "low-reading"
                radius = 6
                marker_style = f"fill:{color};stroke:{color}"
            else:
                marker_class = "reading"
                radius = 2.5
                marker_style = f"fill:{color}"
            circles.append(
                f'<circle class="{marker_class}" '
                f'cx="{x(date):.1f}" cy="{line_y:.1f}" r="{radius}" '
                f'style="{marker_style}">'
                f"<title>{escape(name)} - {escape(date)}: "
                f"{escape(reading_label(percent, status))}</title>"
                f"</circle>"
            )
        lines.append(
            f'<g class="series" data-item="{escape(item_id)}">'
            f'<line class="lane" x1="{left}" y1="{line_y:.1f}" '
            f'x2="{width - right}" y2="{line_y:.1f}" />'
            f'<text class="item-label" x="{left - 10}" '
            f'y="{line_y + 4:.1f}" text-anchor="end" '
            f'style="fill:{color}">'
            f"<title>{escape(name)}</title>"
            f"{escape(label_text(name, low_count))}</text>"
            f'<text class="cycle-label" x="{width - right + 48}" '
            f'y="{line_y + 4:.1f}" text-anchor="middle">'
            f"{escape(last_period)}</text>"
            f'<text class="cycle-label" x="{width - right + 114}" '
            f'y="{line_y + 4:.1f}" text-anchor="middle">'
            f"{escape(average_period)}</text>"
            f"{''.join(blobs)}{''.join(circles)}</g>"
        )

    date_labels = []
    for tick_date in tick_dates:
        date = tick_date.isoformat()
        date_labels.append(
            f'<text class="date" x="{x(date):.1f}" y="{height - 18}" '
            f'text-anchor="middle">{escape(date[5:])}</text>'
        )
    hover_dates = escape(
        json.dumps(
            [
                {
                    "date": date,
                    "x": round(x(date), 1),
                }
                for date in dates
            ]
        )
    )
    return f"""
    <svg class="battery-chart" viewBox="0 0 {width} {height}" role="img"
      data-dates="{hover_dates}">
      <text class="cycle-heading" x="{width - right + 48}" y="14"
        text-anchor="middle">Last</text>
      <text class="cycle-heading" x="{width - right + 114}" y="14"
        text-anchor="middle">Avg Prev</text>
      <g class="grid">{''.join(grid)}</g>
      {''.join(lines)}
      {''.join(date_labels)}
      <g class="hover-date" aria-hidden="true">
        <line x1="0" y1="{top - 12}" x2="0" y2="{height - bottom + 12}" />
        <rect x="-42" y="{top - 30}" width="84" height="22" rx="5" />
        <text x="0" y="{top - 15}" text-anchor="middle"></text>
      </g>
      <rect class="hover-capture" x="{left}" y="{top - 12}"
        width="{plot_width}" height="{height - bottom - top + 24}" />
    </svg>
    """


def item_source(item_name):
    return SENSOR_SOURCE if ewelink_battery.is_sensor_name(item_name) else FIND_MY_SOURCE


def generate_report(failures=None):
    failures = failures or {}
    grouped = {}
    history = load_history()
    for row in history:
        grouped.setdefault(row[0], []).append(row)
    grouped = consolidate_by_prefix(grouped)
    # An item missing from the newest check is gone from its source, so drop it, unless
    # that source failed today: then keep its last reading and mark it stale.
    newest_date = max((row[1] for row in history), default=None)
    source_newest = {}
    for name, readings in grouped.items():
        source = item_source(name)
        source_newest[source] = max(source_newest.get(source, ""), readings[-1][1])
    grouped = {
        name: readings
        for name, readings in grouped.items()
        if readings[-1][1] == newest_date
        or (
            item_source(name) in failures
            and readings[-1][1] == source_newest[item_source(name)]
        )
    }

    statuses = load_item_status()
    low_rows = []
    latest_rows = []
    for item_name, readings in grouped.items():
        latest = readings[-1]
        level = (
            f"{latest[2]}%"
            if latest[2] is not None
            else latest[3] or "not reported"
        )
        last_seen = latest[4] or "not reported"
        if latest[1] != newest_date:
            last_seen = f"stale, last read {latest[1]} ({item_source(item_name)} read failed)"
        item_status = statuses.get(item_name, "normal")
        status_class = (
            "unknown"
            if item_status in SILENT_STATUSES
            else "low"
            if latest[2] is not None and latest[2] <= THRESHOLD
            else ""
        )
        status_label = item_status if item_status in SILENT_STATUSES else ""
        if item_status not in SILENT_STATUSES and is_low_reading(latest[2], latest[3]):
            low_rows.append(
                f"""
            <tr class="item-hover" data-item="{escape(item_dom_id(item_name))}">
              <td>{escape(item_name)}</td>
              <td class="low">{escape(level)}</td>
              <td>{escape(last_seen)}</td>
            </tr>
            """
            )
        latest_rows.append(
            f"""
            <tr class="item-hover" data-item="{escape(item_dom_id(item_name))}">
              <td>{escape(item_name)}</td>
              <td class="{status_class}">{escape(level)}</td>
              <td class="status-{status_label}">{escape(status_label)}</td>
              <td>{escape(last_seen)}</td>
            </tr>
            """
        )
    observation_rows = [
        f"""
        <tr>
          <td>{escape(observed_at)}</td>
          <td>{escape(note)}</td>
        </tr>
        """
        for observed_at, note in load_observations()
    ]

    low_table = (
        "<table><thead><tr><th>Item</th><th>Battery</th>"
        "<th>Item detail</th></tr></thead>"
        f"<tbody>{''.join(low_rows)}</tbody></table>"
        if low_rows
        else "<p>No low batteries.</p>"
    )
    failure_lines = "".join(
        f'<p class="failure">{escape(source)} read failed: {escape(message)}</p>'
        for source, message in failures.items()
    )
    generated = datetime.now().astimezone().strftime("%Y-%m-%d %I:%M %p %Z")
    REPORT_PATH.write_text(
        f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Battery Check History</title>
<style>
body {{ font: 16px -apple-system, sans-serif; margin: 32px auto;
  max-width: 900px; padding: 0 20px; color: #1d1d1f; }}
header {{ border-bottom: 1px solid #ddd; margin-bottom: 24px; }}
section {{ border: 1px solid #ddd; border-radius: 12px; margin: 18px 0;
  padding: 20px; }}
h2 {{ margin: 0; }}
.low {{ color: #c00; }}
.failure {{ color: #c00; font-weight: 600; }}
.unknown {{ color: #666; }}
.status-spare {{ color: #666; font-weight: 600; }}
.status-lost {{ color: #666; font-weight: 600; }}
svg {{ width: 100%; height: auto; }}
.grid line {{ stroke: #e5e5e5; }}
.date, .item-label, .cycle-label, .cycle-heading {{ fill: #666; font-size: 12px; }}
.cycle-heading {{ font-weight: 700; }}
.cycle-label {{ font-variant-numeric: tabular-nums; }}
.lane {{ stroke: #ddd; stroke-width: 1; }}
.low-run {{ opacity: 0.82; }}
.reading {{ stroke: #fff; stroke-width: 1.5; }}
.low-reading {{ stroke-width: 2; }}
.low-reading.in-low-run {{ stroke-width: 0; }}
.hover-date {{ opacity: 0; pointer-events: none; }}
.battery-chart.show-hover-date .hover-date {{ opacity: 1; }}
.hover-date line {{ stroke: #111; stroke-width: 1.5; }}
.hover-date rect {{ fill: #111; }}
.hover-date text {{ fill: #fff; font-size: 12px; font-weight: 600; }}
.hover-capture {{ fill: transparent; }}
.series circle {{ transition: opacity 120ms, r 120ms; }}
.series {{ transition: opacity 120ms; }}
body.has-highlight .series {{ opacity: 0.14; }}
body.has-highlight .series.highlight {{ opacity: 1; }}
body.has-highlight .series.highlight circle {{ r: 6; }}
table {{ border-collapse: collapse; width: 100%; }}
th, td {{ border-bottom: 1px solid #ddd; padding: 10px; text-align: left; }}
@media (max-width: 600px) {{
  body {{ margin: 10px auto; padding: 0 8px; font-size: 14px; }}
  h1 {{ font-size: 1.3rem; }}
  section {{ margin: 10px 0; padding: 10px; }}
  .battery-chart {{ max-width: 100%; height: auto; }}
  th, td {{ padding: 5px 6px; font-size: 13px; overflow-wrap: anywhere; }}
}}
tr.item-hover {{ cursor: pointer; }}
tr.item-hover.highlight {{ background: #fff4cc; }}
</style>
</head>
<body>
<header>
  <h1>Battery Check History</h1>
  <p>Generated {escape(generated)}. Low threshold: {THRESHOLD}%.</p>
  {failure_lines}
</header>
<section>
  <h2>Low Battery Now</h2>
  {low_table}
</section>
<section>
  <h2>Daily Battery Trends</h2>
  {combined_chart_svg(grouped)}
</section>
<section>
  <h2>Latest Readings</h2>
  <table>
    <thead>
      <tr><th>Item</th><th>Battery</th><th>Status</th><th>Item detail</th></tr>
    </thead>
    <tbody>{''.join(latest_rows)}</tbody>
  </table>
</section>
<section>
  <h2>Observations</h2>
  <table>
    <thead><tr><th>Observed At</th><th>Note</th></tr></thead>
    <tbody>{''.join(observation_rows)}</tbody>
  </table>
</section>
<script>
const body = document.body;
const highlighted = () => document.querySelectorAll(".highlight");
function setHighlight(item) {{
  body.classList.add("has-highlight");
  highlighted().forEach((element) => element.classList.remove("highlight"));
  document.querySelectorAll(`[data-item="${{item}}"]`).forEach((element) => {{
    element.classList.add("highlight");
  }});
}}
function clearHighlight() {{
  body.classList.remove("has-highlight");
  highlighted().forEach((element) => element.classList.remove("highlight"));
}}
document.querySelectorAll(".item-hover").forEach((element) => {{
  element.addEventListener("mouseenter", () => {{
    setHighlight(element.dataset.item);
  }});
  element.addEventListener("mouseleave", clearHighlight);
}});
document.querySelectorAll(".battery-chart").forEach((chart) => {{
  const dates = JSON.parse(chart.dataset.dates);
  const hover = chart.querySelector(".hover-date");
  const label = hover.querySelector("text");
  function nearestDate(svgX) {{
    return dates.reduce((best, candidate) => {{
      return Math.abs(candidate.x - svgX) < Math.abs(best.x - svgX)
        ? candidate
        : best;
    }}, dates[0]);
  }}
  chart.querySelector(".hover-capture").addEventListener("pointermove", (event) => {{
    const point = chart.createSVGPoint();
    point.x = event.clientX;
    point.y = event.clientY;
    const svgPoint = point.matrixTransform(chart.getScreenCTM().inverse());
    const nearest = nearestDate(svgPoint.x);
    hover.setAttribute("transform", `translate(${{nearest.x}} 0)`);
    label.textContent = nearest.date;
    chart.classList.add("show-hover-date");
  }});
  chart.addEventListener("pointerleave", () => {{
    chart.classList.remove("show-hover-date");
  }});
}});
</script>
</body>
</html>
""",
        encoding="utf-8",
    )


def load_env(path, override=False):
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip("\"'")
        if override or key not in os.environ:
            os.environ[key] = value


def send_telegram(text):
    token = os.environ.get("BATTERY_LEVEL_TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("KMA_TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        raise RuntimeError("Telegram bot token or chat ID is not configured")
    request = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=urllib.parse.urlencode({"chat_id": chat_id, "text": text}).encode("utf-8"),
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=15) as response:
        if response.status >= 400:
            raise RuntimeError(f"Telegram publish failed: HTTP {response.status}")


def notify(low_items):
    summary = ", ".join(
        f"{item['name']}: "
        f"{item['battery_percent']}%"
        if item["battery_percent"] is not None
        else f"{item['name']}: low"
        for item in low_items
    )
    send_telegram(f"Battery Check warning\n{summary}")


def sensor_items(readings):
    return [
        {
            "name": reading["name"],
            "battery_percent": reading["battery_percent"],
            "battery_status": None,
            "last_seen_status": "online" if reading["online"] else "offline",
            "is_sensor": True,
        }
        for reading in readings
    ]


def error_text(error):
    return f"{type(error).__name__}: {error}"[:300]


def read_source(source, read, failures):
    try:
        return read()
    except Exception as error:
        failures[source] = error_text(error)
        print(f"Warning: {source} read failed: {failures[source]}", file=sys.stderr)
        try:
            send_telegram(f"Battery Check {source} read failed\n{failures[source]}")
        except Exception as alert_error:
            print(f"Warning: {source} failure alert failed: {alert_error}", file=sys.stderr)
        return []


def main():
    load_env(Path.home() / ".config/kma/telegram.env")
    load_env(Path.home() / ".config/kma/microlog.env")
    load_env(PROJECT_DIR / ".env", override=True)
    failures = {}
    find_my_items = read_source(FIND_MY_SOURCE, read_find_my_items, failures)
    sensors = read_source(
        SENSOR_SOURCE, lambda: sensor_items(ewelink_battery.read_sensors()), failures
    )
    if len(failures) == 2:
        record_history([], failures=failures)
        generate_report(failures)
        raise RuntimeError("; ".join(f"{s}: {m}" for s, m in failures.items()))
    items = find_my_items + sensors

    record_history(items, failures=failures)
    generate_report(failures)

    statuses = load_item_status()
    low_items = []
    for item in items:
        level = (
            f"{item['battery_percent']}%"
            if item["battery_percent"] is not None
            else item["battery_status"] or "not reported"
        )
        print(f"{item['name']}: {level}")
        if statuses.get(item["name"]) in SILENT_STATUSES:
            continue
        if (
            item["battery_percent"] is not None
            and item["battery_percent"] <= THRESHOLD
        ) or (
            item["battery_percent"] is None
            and item["battery_status"]
            and "low" in item["battery_status"].lower()
        ):
            low_items.append(item)

    offline_sensors = [
        item["name"] for item in items
        if item.get("is_sensor") and item["last_seen_status"] == "offline"
    ]

    if low_items or offline_sensors:
        try:
            if low_items:
                notify(low_items)
            if offline_sensors:
                send_telegram("Battery Check sensor offline\n" + ", ".join(offline_sensors))
            alert_status = "sent"
        except Exception as error:
            print(f"Warning: battery alert failed: {error}", file=sys.stderr)
            alert_status = "failed"
    else:
        print(f"No batteries are at or below {THRESHOLD}%.")
        alert_status = "not_needed"
    print(f"Report: {REPORT_PATH}")

    return {
        "alert_status": alert_status,
        "item_count": len(items),
        "low_count": len(low_items),
        "report_status": "ok",
        "find_my_status": "failed" if FIND_MY_SOURCE in failures else "ok",
        "sensor_status": "failed" if SENSOR_SOURCE in failures else "ok",
    }


def run():
    started = time.monotonic()
    try:
        summary = main()
    except Exception as error:
        try:
            send_telegram(f"Battery Check failed\n{error_text(error)}")
        except Exception as alert_error:
            print(f"Warning: failure alert failed: {alert_error}", file=sys.stderr)
        microlog_client.emit_event(
            "find-my-battery",
            "ERROR",
            "battery_check_failed",
            {
                "duration_ms": int((time.monotonic() - started) * 1000),
                "error_type": type(error).__name__,
            },
        )
        raise

    microlog_client.emit_event(
        "find-my-battery",
        "WARNING"
        if summary["alert_status"] == "failed"
        or "failed" in (summary["find_my_status"], summary["sensor_status"])
        else "INFO",
        "battery_check_completed",
        {
            "duration_ms": int((time.monotonic() - started) * 1000),
            **summary,
        },
    )


if __name__ == "__main__":
    try:
        run()
    except Exception as error:
        print(f"Error: {error}", file=sys.stderr)
        sys.exit(1)
