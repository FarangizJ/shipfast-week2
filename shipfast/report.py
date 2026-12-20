"""T8: carrier report."""
from __future__ import annotations

import pandas as pd

REPORT_COLUMNS = ["carrier_code", "carrier_name", "shipments", "delivered", "on_time_rate",
                  "avg_transit_hours", "revenue_usd"]


def is_missing(value):
    """True for None, NaN and NaT."""
    if value is None:
        return True
    try:
        return bool(pd.isna(value))
    except (TypeError, ValueError):
        return False


def carrier_report(clean: pd.DataFrame, metrics: pd.DataFrame, carriers: list[dict], get_rate) -> pd.DataFrame:
    """T8. One row per carrier in carriers.json, sorted by carrier_code. get_rate(date, currency) -> float."""
    # 1. the metrics of every shipment, found by shipment_id
    metrics_by_id = {}
    for row in metrics.to_dict("records"):
        metrics_by_id[row["shipment_id"]] = row

    # 2. the shipments of every carrier (cancelled shipments are left out)
    shipments_by_carrier = {}
    for row in clean.to_dict("records"):
        if row["status"] == "cancelled":
            continue
        code = str(row["carrier_code"]).strip().upper()
        if code not in shipments_by_carrier:
            shipments_by_carrier[code] = []
        shipments_by_carrier[code].append(row)

    # 3. one report row per carrier in carriers.json
    rates = {}                                    # (day, currency) -> rate, so we ask each rate only once
    report_rows = []
    for carrier in sorted(carriers, key=lambda c: c["code"]):
        code = str(carrier["code"]).strip().upper()
        shipments = shipments_by_carrier.get(code, [])

        delivered = 0
        transit_hours_list = []
        on_time_known = 0                         # shipments whose on_time is True or False
        on_time_count = 0                         # shipments that were on time
        revenue = 0.0

        for shipment in shipments:
            m = metrics_by_id.get(shipment["shipment_id"], {})

            if not is_missing(m.get("delivered_at")):
                delivered += 1
                if not is_missing(m.get("transit_hours")):
                    transit_hours_list.append(float(m["transit_hours"]))

            on_time = m.get("on_time")
            if not is_missing(on_time):
                on_time_known += 1
                if on_time:
                    on_time_count += 1

            day = pd.Timestamp(shipment["created_at"]).date()
            currency = shipment["currency"]
            if (day, currency) not in rates:
                rates[(day, currency)] = get_rate(day, currency)
            revenue += float(shipment["cost"]) / rates[(day, currency)]

        on_time_rate = None
        if on_time_known > 0:
            on_time_rate = round(on_time_count / on_time_known, 4)

        avg_transit_hours = None
        if len(transit_hours_list) > 0:
            avg_transit_hours = round(sum(transit_hours_list) / len(transit_hours_list), 2)

        revenue_usd = 0.0
        if len(shipments) > 0:
            revenue_usd = round(revenue, 2)

        report_rows.append({
            "carrier_code": carrier["code"],
            "carrier_name": carrier["name"],
            "shipments": len(shipments),
            "delivered": delivered,
            "on_time_rate": on_time_rate,
            "avg_transit_hours": avg_transit_hours,
            "revenue_usd": revenue_usd,
        })

    # dtype=object keeps None as None (a float column would turn it into NaN)
    report = pd.DataFrame(report_rows, columns=REPORT_COLUMNS, dtype=object)
    report["shipments"] = report["shipments"].astype("int64")
    report["delivered"] = report["delivered"].astype("int64")
    report["revenue_usd"] = report["revenue_usd"].astype(float)
    return report