"""T9: idempotent load into PostgreSQL."""
from __future__ import annotations

import pandas as pd
import psycopg

DDL = """
CREATE SCHEMA IF NOT EXISTS shipfast;
CREATE TABLE IF NOT EXISTS shipfast.shipments (
    shipment_id    text PRIMARY KEY,
    customer_phone text,
    carrier_code   text NOT NULL,
    origin_city    text NOT NULL,
    dest_city      text NOT NULL,
    created_at     timestamp NOT NULL,
    promised_date  date,
    weight_kg      numeric(10,3) NOT NULL,
    cost           numeric(14,2) NOT NULL,
    currency       char(3) NOT NULL,
    status         text NOT NULL,
    updated_at     timestamp NOT NULL
);
"""

# Insert a new shipment. If the id already exists, update it
# ONLY when the incoming updated_at is newer than the stored one.
UPSERT = """
INSERT INTO shipfast.shipments
    (shipment_id, customer_phone, carrier_code, origin_city, dest_city, created_at,
     promised_date, weight_kg, cost, currency, status, updated_at)
VALUES
    (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (shipment_id) DO UPDATE SET
    customer_phone = EXCLUDED.customer_phone,
    carrier_code   = EXCLUDED.carrier_code,
    origin_city    = EXCLUDED.origin_city,
    dest_city      = EXCLUDED.dest_city,
    created_at     = EXCLUDED.created_at,
    promised_date  = EXCLUDED.promised_date,
    weight_kg      = EXCLUDED.weight_kg,
    cost           = EXCLUDED.cost,
    currency       = EXCLUDED.currency,
    status         = EXCLUDED.status,
    updated_at     = EXCLUDED.updated_at
WHERE shipfast.shipments.updated_at < EXCLUDED.updated_at
"""


def is_missing(value):
    """True for None, NaN and NaT."""
    if value is None:
        return True
    try:
        return bool(pd.isna(value))
    except (TypeError, ValueError):
        return False


def to_db_row(row):
    """Turn one row of the clean table into a tuple of plain Python values for the database."""
    phone = row["customer_phone"]
    if is_missing(phone):
        phone = None

    promised_date = row["promised_date"]
    if is_missing(promised_date):
        promised_date = None
    elif hasattr(promised_date, "date"):          # a datetime: keep only the date
        promised_date = promised_date.date()

    return (
        row["shipment_id"],
        phone,
        row["carrier_code"],
        row["origin_city"],
        row["dest_city"],
        pd.Timestamp(row["created_at"]).to_pydatetime(),
        promised_date,
        float(row["weight_kg"]),
        row["cost"],
        row["currency"],
        row["status"],
        pd.Timestamp(row["updated_at"]).to_pydatetime(),
    )


def load_shipments(clean, dsn: str) -> None:
    """T9. Create the table if needed and upsert `clean` (re-running must not duplicate; older data never wins)."""
    db_rows = []
    for row in clean.to_dict("records"):
        db_rows.append(to_db_row(row))

    with psycopg.connect(dsn) as connection:
        with connection.cursor() as cursor:
            cursor.execute(DDL)                      # 1. create the schema and the table if needed
            if len(db_rows) > 0:
                cursor.executemany(UPSERT, db_rows)  # 2. upsert every row
        connection.commit()