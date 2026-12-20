"""T4: shipment cleaning."""
from __future__ import annotations

import datetime as dt
import json
import pathlib

import pandas as pd

from .parsing import normalize_phone, parse_amount, parse_date, parse_datetime, parse_weight  # noqa: F401

CLEAN_COLUMNS = ["shipment_id", "customer_phone", "carrier_code", "origin_city", "dest_city", "created_at",
                 "promised_date", "weight_kg", "cost", "currency", "status", "updated_at"]

VALID_STATUSES = {"created", "in_transit", "delivered", "cancelled", "lost"}


def load_reference(data_dir) -> tuple[list[dict], dict]:
    """Given: returns (carriers, cities) from carriers.json and cities.json."""
    d = pathlib.Path(data_dir)
    carriers = json.loads((d / "carriers.json").read_text(encoding="utf-8"))["carriers"]
    cities = json.loads((d / "cities.json").read_text(encoding="utf-8"))
    return carriers, cities


def read_shipments(path) -> pd.DataFrame:
    """Given: every column as a string, empty cells as "" (not NaN)."""
    return pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8")


def get_text(row, name):
    """Return the cell of a row as text ("" if it is missing)."""
    value = row.get(name, "")
    if value is None:
        return ""
    return str(value)


def normalize_status(text):
    """trim, lower-case, '-' and ' ' become '_', 'canceled' becomes 'cancelled'."""
    status = text.strip().lower()
    status = status.replace("-", "_")
    status = status.replace(" ", "_")
    if status == "canceled":
        status = "cancelled"
    return status


def get_updated_at(row):
    """Parse updated_at; if it is broken, use the smallest possible date."""
    try:
        value = parse_datetime(get_text(row, "updated_at"))
    except ValueError:
        value = None
    if value is None:
        return dt.datetime.min
    return value


def clean_shipments(raw: pd.DataFrame, carriers: list[dict], cities: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    """T4. Returns (clean, rejects). See TASKS.md for the exact rules, columns and order."""
    # --- lookup tables -------------------------------------------------
    carrier_codes = set()
    for carrier in carriers:
        carrier_codes.add(str(carrier["code"]).strip().upper())

    city_lookup = {}                      # lower-case name -> canonical name
    for canonical in cities:
        city_lookup.setdefault(canonical.strip().casefold(), canonical)
    for canonical, aliases in cities.items():
        for alias in aliases:
            city_lookup.setdefault(alias.strip().casefold(), canonical)

    rows = raw.to_dict("records")         # a list with one dictionary per row

    rejects = []                          # (row number, shipment_id, reason)
    latest = {}                           # shipment_id -> (updated_at, position in rows)

    # --- step 1 and 2: missing ids, then keep the latest version -------
    for position in range(len(rows)):
        row = rows[position]
        row_number = position + 1
        shipment_id = get_text(row, "shipment_id").strip()
        if shipment_id == "":
            rejects.append((row_number, "", "MISSING_ID"))
            continue
        updated_at = get_updated_at(row)
        if shipment_id not in latest or updated_at >= latest[shipment_id][0]:
            latest[shipment_id] = (updated_at, position)   # >= : the later row wins a tie

    # --- step 3: validate the kept rows, in the order of the task ------
    records = []
    for shipment_id in sorted(latest):
        updated_at, position = latest[shipment_id]
        row = rows[position]
        row_number = position + 1

        # 1. BAD_DATE
        try:
            created_at = parse_datetime(get_text(row, "created_at"))
            promised_date = parse_date(get_text(row, "promised_date"))
        except ValueError:
            rejects.append((row_number, shipment_id, "BAD_DATE"))
            continue
        if created_at is None:
            rejects.append((row_number, shipment_id, "BAD_DATE"))
            continue

        # 2. BAD_WEIGHT
        try:
            weight = parse_weight(get_text(row, "weight_kg"))
        except ValueError:
            weight = None
        if weight is None or weight <= 0:
            rejects.append((row_number, shipment_id, "BAD_WEIGHT"))
            continue

        # 3. BAD_COST
        try:
            cost = parse_amount(get_text(row, "cost"))
        except ValueError:
            cost = None
        if cost is None or cost <= 0:
            rejects.append((row_number, shipment_id, "BAD_COST"))
            continue

        # 4. UNKNOWN_CARRIER
        carrier_code = get_text(row, "carrier_code").strip().upper()
        if carrier_code not in carrier_codes:
            rejects.append((row_number, shipment_id, "UNKNOWN_CARRIER"))
            continue

        # 5. UNKNOWN_CITY
        origin_city = city_lookup.get(get_text(row, "origin_city").strip().casefold())
        dest_city = city_lookup.get(get_text(row, "dest_city").strip().casefold())
        if origin_city is None or dest_city is None:
            rejects.append((row_number, shipment_id, "UNKNOWN_CITY"))
            continue

        # 6. BAD_STATUS
        status = normalize_status(get_text(row, "status"))
        if status not in VALID_STATUSES:
            rejects.append((row_number, shipment_id, "BAD_STATUS"))
            continue

        # the row is good: keep it
        records.append({
            "shipment_id": shipment_id,
            "customer_phone": normalize_phone(get_text(row, "customer_phone")),
            "carrier_code": carrier_code,
            "origin_city": origin_city,
            "dest_city": dest_city,
            "created_at": created_at,
            "promised_date": promised_date,
            "weight_kg": float(weight),
            "cost": cost,
            "currency": get_text(row, "currency").strip().upper(),
            "status": status,
            "updated_at": updated_at,
        })

    # --- build the two tables ------------------------------------------
    clean = pd.DataFrame(records, columns=CLEAN_COLUMNS, dtype=object)
    if len(records) > 0:
        clean["created_at"] = pd.to_datetime(clean["created_at"])
        clean["updated_at"] = pd.to_datetime(clean["updated_at"])
        clean["weight_kg"] = clean["weight_kg"].astype(float)
    clean = clean.sort_values("shipment_id").reset_index(drop=True)

    rejects_table = pd.DataFrame(rejects, columns=["row", "shipment_id", "reason"])
    rejects_table["row"] = rejects_table["row"].astype(int)
    rejects_table = rejects_table.sort_values("row").reset_index(drop=True)
    return clean, rejects_table
