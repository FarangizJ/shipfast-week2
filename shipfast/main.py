"""T10: the pipeline.

    python -m shipfast.main --data data --out out --api-url http://localhost:8000 --api-key dev-key [--dsn ...]
"""
from __future__ import annotations

import argparse
import csv
import json
import pathlib
import sys
from collections import Counter

import pandas as pd

from .api import ApiClient
from .cleaning import clean_shipments, load_reference, read_shipments
from .events import delivery_metrics, read_events
from .report import carrier_report

DATETIME_FORMAT = "%Y-%m-%d %H:%M:%S"
DATE_FORMAT = "%Y-%m-%d"


def is_missing(value):
    """True for None, NaN and NaT."""
    if value is None:
        return True
    try:
        return bool(pd.isna(value))
    except (TypeError, ValueError):
        return False


def fmt_text(value):
    """Text, or an empty cell for None."""
    if is_missing(value):
        return ""
    return str(value)


def fmt_datetime(value):
    """YYYY-MM-DD HH:MM:SS, or an empty cell."""
    if is_missing(value):
        return ""
    return pd.Timestamp(value).strftime(DATETIME_FORMAT)


def fmt_date(value):
    """YYYY-MM-DD, or an empty cell."""
    if is_missing(value):
        return ""
    return pd.Timestamp(value).strftime(DATE_FORMAT)


def fmt_number(value, decimals):
    """A number with a fixed number of decimals, or an empty cell."""
    if is_missing(value):
        return ""
    return f"{float(value):.{decimals}f}"


def fmt_bool(value):
    """true / false, or an empty cell."""
    if is_missing(value):
        return ""
    if value:
        return "true"
    return "false"


def write_csv(path, header, rows):
    """Write a CSV file: the header line, then the rows."""
    with open(path, "w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--api-url", required=True)
    ap.add_argument("--api-key", required=True)
    ap.add_argument("--dsn", help="optional: also load the clean shipments into PostgreSQL")
    a = ap.parse_args(argv)

    data_dir = pathlib.Path(a.data)
    out_dir = pathlib.Path(a.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. read the reference data and the shipments, and clean them (T4)
    carriers, cities = load_reference(data_dir)
    raw = read_shipments(data_dir / "shipments.csv")
    clean, rejects = clean_shipments(raw, carriers, cities)

    # 2. read the events (T5) and compute the delivery metrics (T6)
    events, event_stats = read_events(data_dir / "events")
    metrics = delivery_metrics(clean, events)

    # 3. build the carrier report with the rates from the API (T7, T8)
    client = ApiClient(a.api_url, a.api_key)
    report = carrier_report(clean, metrics, carriers, client.get_rate)

    # 4. download all customers (T7)
    customers = client.get_all_customers()

    # 5. only if --dsn is given: load the clean shipments into PostgreSQL (T9)
    if a.dsn:
        from .load import load_shipments
        load_shipments(clean, a.dsn)

    # ---- write the five output files ----------------------------------
    clean_rows = []
    for r in clean.to_dict("records"):
        clean_rows.append([
            r["shipment_id"], fmt_text(r["customer_phone"]), r["carrier_code"], r["origin_city"],
            r["dest_city"], fmt_datetime(r["created_at"]), fmt_date(r["promised_date"]),
            fmt_number(r["weight_kg"], 3), fmt_number(r["cost"], 2), r["currency"], r["status"],
            fmt_datetime(r["updated_at"]),
        ])
    write_csv(out_dir / "clean_shipments.csv", list(clean.columns), clean_rows)

    reject_rows = []
    for r in rejects.to_dict("records"):
        reject_rows.append([int(r["row"]), r["shipment_id"], r["reason"]])
    write_csv(out_dir / "rejects.csv", ["row", "shipment_id", "reason"], reject_rows)

    metric_rows = []
    for r in metrics.to_dict("records"):
        metric_rows.append([
            r["shipment_id"], fmt_datetime(r["delivered_at"]), fmt_number(r["transit_hours"], 2),
            fmt_bool(r["on_time"]),
        ])
    write_csv(out_dir / "delivery_metrics.csv", list(metrics.columns), metric_rows)

    report_rows = []
    for r in report.to_dict("records"):
        report_rows.append([
            r["carrier_code"], r["carrier_name"], int(r["shipments"]), int(r["delivered"]),
            fmt_number(r["on_time_rate"], 4), fmt_number(r["avg_transit_hours"], 2),
            fmt_number(r["revenue_usd"], 2),
        ])
    write_csv(out_dir / "carrier_report.csv", list(report.columns), report_rows)

    reasons = Counter(rejects["reason"])             # only the reasons that occur
    summary = {
        "rows_read": len(raw),
        "clean": len(clean),
        "rejected": len(rejects),
        "rejects_by_reason": dict(sorted(reasons.items())),
        "events": event_stats,
        "customers": len(customers),
    }
    with open(out_dir / "summary.json", "w", encoding="utf-8") as file:
        json.dump(summary, file, indent=2)

    return 0


if __name__ == "__main__":
    sys.exit(main())