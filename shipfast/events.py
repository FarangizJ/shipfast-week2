"""T5–T6: tracking events and delivery metrics."""
from __future__ import annotations

import datetime as dt
import json
import pathlib

import pandas as pd

from .parsing import parse_date, parse_datetime

EVENT_FIELDS = ["event_id", "shipment_id", "type", "ts"]
METRIC_COLUMNS = ["shipment_id", "delivered_at", "transit_hours", "on_time"]


def is_empty(value):
    """True for None and for text that is only spaces."""
    if value is None:
        return True
    if isinstance(value, str) and value.strip() == "":
        return True
    return False


def read_events(folder) -> tuple[pd.DataFrame, dict]:
    """T5. Read every *.jsonl file in folder -> (events DataFrame, stats dict)."""
    # the .jsonl files, in file-name order
    files = []
    for path in pathlib.Path(folder).glob("*.jsonl"):
        if path.is_file():
            files.append(path)
    files.sort(key=lambda p: p.name)

    lines = 0          # non-blank lines
    bad_lines = 0
    duplicates = 0
    seen = set()       # event ids already kept
    rows = []          # the good events

    for path in files:
        with open(path, encoding="utf-8", errors="replace") as file:
            for line in file:
                if line.strip() == "":
                    continue                      # blank lines are not counted
                lines += 1

                # bad line 1: not valid JSON
                try:
                    obj = json.loads(line)
                except ValueError:
                    bad_lines += 1
                    continue

                # bad line 2: JSON that is not an object
                if not isinstance(obj, dict):
                    bad_lines += 1
                    continue

                # bad line 3: a field is missing or empty
                has_empty_field = False
                for field in EVENT_FIELDS:
                    if is_empty(obj.get(field)):
                        has_empty_field = True
                if has_empty_field:
                    bad_lines += 1
                    continue

                # bad line 4: ts can not be parsed
                try:
                    ts = parse_datetime(obj["ts"])
                except (ValueError, TypeError):
                    ts = None
                if ts is None:
                    bad_lines += 1
                    continue

                # duplicate: keep only the first event with this id
                event_id = str(obj["event_id"])
                if event_id in seen:
                    duplicates += 1
                    continue
                seen.add(event_id)

                rows.append((event_id, str(obj["shipment_id"]), str(obj["type"]), ts))

    events = pd.DataFrame(rows, columns=EVENT_FIELDS)
    events["ts"] = pd.to_datetime(events["ts"])
    events = events.sort_values(["ts", "event_id"]).reset_index(drop=True)

    stats = {
        "files": len(files),
        "lines": lines,
        "bad_lines": bad_lines,
        "duplicates": duplicates,
        "events": len(events),
    }
    return events, stats


def to_date(value):
    """Turn a promised_date cell into a date, or None if it is missing."""
    if value is None or value is pd.NaT:
        return None
    if isinstance(value, float) and value != value:     # NaN
        return None
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    return parse_date(str(value))


def delivery_metrics(clean: pd.DataFrame, events: pd.DataFrame) -> pd.DataFrame:
    """T6. One row per clean shipment: shipment_id, delivered_at, transit_hours, on_time."""
    # 1. for every shipment, the list of its "delivered" timestamps
    delivered = {}
    if len(events) > 0:
        delivered_events = events[events["type"] == "delivered"]
        for shipment_id, ts in zip(delivered_events["shipment_id"], delivered_events["ts"]):
            if shipment_id not in delivered:
                delivered[shipment_id] = []
            delivered[shipment_id].append(pd.Timestamp(ts))

    # 2. one result row per clean shipment
    results = []
    for row in clean.to_dict("records"):
        shipment_id = row["shipment_id"]
        created_at = pd.Timestamp(row["created_at"])

        delivered_at = None
        transit_hours = None
        on_time = None

        if row["status"] != "cancelled":
            # ignore events before created_at (broken device clocks)
            good_times = []
            for ts in delivered.get(shipment_id, []):
                if ts >= created_at:
                    good_times.append(ts)

            if len(good_times) > 0:
                first = min(good_times)                      # the earliest one
                delivered_at = first.to_pydatetime()
                seconds = (first - created_at).total_seconds()
                transit_hours = round(seconds / 3600, 2)

                promised_date = to_date(row["promised_date"])
                if promised_date is not None:
                    on_time = delivered_at.date() <= promised_date

        results.append((shipment_id, delivered_at, transit_hours, on_time))

    results.sort(key=lambda r: r[0])
    return pd.DataFrame(results, columns=METRIC_COLUMNS, dtype=object)