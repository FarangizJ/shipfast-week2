"""T1–T3: parsing helpers. Rules: TASKS.md and DATASET.md."""
from __future__ import annotations

import datetime as dt
import re
from decimal import Decimal


def parse_amount(value) -> Decimal | None:
    """T1. A money string (or int/Decimal) -> Decimal with exactly 2 decimals, None if empty, ValueError if invalid."""
    # 1. input is empty or already a number
    if value is None:
        return None
    if isinstance(value, int):
        return Decimal(value).quantize(Decimal("0.01"))
    if isinstance(value, Decimal):
        result = value.quantize(Decimal("0.01"))
        if result != value:
            raise ValueError(f"more than 2 decimals: {value!r}")
        return result 

    # 2. text version, and the "no value" words
    text = str(value).strip()
    if text.lower() in {"", "-", "n/a", "na", "null", "none"}:
        return None

    # 3. remove spaces, $ and currency words
    text = re.sub(r"\s", "", text)
    text = text.replace("$", "")
    text = re.sub(r"so'm|som|uzs|usd|kzt", "", text, flags =re.IGNORECASE)

    # 4. sign, then only digits, dots and commas may remain
    negative = text.startswith("-")
    if negative: 
        text = text[1:]
    if not re.fullmatch(r"[0-9.,]+", text): 
        raise ValueError(f"invalid amount: {value!r}")

    # 5. which separator is the decimal point? 
    has_dot  = "." in text
    has_comma = "," in text
    if has_dot and has_comma:
        decimal_sep = "." if text.rfind(".") > text.rfind(",") else ","
        thousands_sep = "," if decimal_sep == "." else "."
        whole, fraction = text.rsplit(decimal_sep, 1)
        groups = whole.split(thousands_sep)
        if len(fraction) not in (1, 2) :
            raise ValueError(f"invalid amount: {value!r}")
    elif has_dot or has_comma:
        sep = "." if has_dot else ","
        parts = text.split(sep)
        if len(parts) == 2 and len(parts[1]) in (1, 2):
           whole, fraction = parts
           groups = [whole]
        else:
            fraction = ""
            groups = parts
    else:
        fraction = ""
        groups = [text]

    # 6. check thousand grouping, build the exact Decimal
    if len(groups) > 1:
       first_group_ok = 1 <= len(groups[0]) <= 3
       later_groups_ok = True
       for group in groups[1:]:
           if len(group) != 3:
               later_groups_ok = False
       if not (first_group_ok and later_groups_ok) :
           raise ValueError(f"invalid amount: {value!r}")
    whole = "".join(groups)
    if not whole.isdigit():
       raise ValueError(f"invalid amount: {value!r}")
    result = Decimal(whole + "." + fraction.ljust(2, "0"))
    return -result if negative else result
     
def _build(year, month, day, clock) -> dt.datetime:
    """Helper: 'HH:MM' or 'HH:MM:SS' plus year, month, day -> datetime. Impossible dates raise ValueError."""
    fmt = "%Y-%m-%d %H:%M:%S" if clock.count(":") == 2 else "%Y-%m-%d %H:%M"
    return dt.datetime.strptime(f"{year}-{month}-{day} {clock}", fmt)


def parse_datetime(value) -> dt.datetime | None:
    """T2. Any supported timestamp -> NAIVE datetime in Tashkent local time (UTC+5). None if empty."""
    if value is None:
        return None
    text = str(value).strip()
    if not text: 
        return None

    #Unix epoch seconds (UTC), 9-11 digits
    if re.fullmatch(r"[0-9]{9,11}", text):
        return dt.datetime(1970, 1, 1) + dt.timedelta(seconds=int(text), hours = 5)

    # YYYY-MM-DD HH:MM[:SS] or with T, optional Z or +HH:MM offset
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})[ T](\d{2}:\d{2}(?::\d{2})?)(Z|[+-]\d{2}:\d{2})?", text)
    if m:
        year, month, day, clock, zone = m.groups()
        local = _build(year, month, day, clock)
        if zone is None:
            return local
        offset = dt.timedelta(0)
        if zone != "Z":
            offset = dt.timedelta(hours=int(zone[1:3]), minutes=int(zone[4:6]))
            if zone[0] == "-":
                offset = -offset
        return local - offset + dt.timedelta(hours=5)

    # DD.MM.YYYY HH:MM[:SS]
    m = re.fullmatch(r"(\d{2})\.(\d{2})\.(\d{4}) (\d{2}:\d{2}(?::\d{2})?)", text)
    if m:
        day, month, year, clock = m.groups()
        return _build(year, month, day, clock)

    # MM/DD/YYYY HH:MM[:SS]  (US export)
    m = re.fullmatch(r"(\d{2})/(\d{2})/(\d{4}) (\d{2}:\d{2}(?::\d{2})?)", text)
    if m:
        month, day, year, clock = m.groups()
        return _build(year, month, day, clock)

    raise ValueError(f"invalid datetime: {value!r}")

def parse_date(value) -> dt.date | None:
    """T2. YYYY-MM-DD, DD.MM.YYYY or MM/DD/YYYY -> date. None if empty."""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", text)
    if m:
        year, month, day = m.groups()
        return dt.date(int(year), int(month), int(day))
    m = re.fullmatch(r"(\d{2})\.(\d{2})\.(\d{4})", text)
    if m:
        day, month, year = m.groups()
        return dt.date(int(year), int(month), int(day))
    m = re.fullmatch(r"(\d{2})/(\d{2})/(\d{4})", text)
    if m:
        month, day, year = m.groups()
        return dt.date(int(year), int(month), int(day))
    raise ValueError(f"invalid date: {value!r}")


def parse_weight(value) -> float | None:
    """T3. '1.5', '1,5', '2.25 kg', '1500g' -> kilograms rounded to 3 decimals. None if empty."""
    if value is None:
        return None
    text = str(value).strip().lower()
    if not text:
        return None
    m = re.fullmatch(r"(\d+(?:[.,]\d+)?)\s*(kg|g)?", text)
    if not m:
        raise ValueError(f"invalid weight: {value!r}")
    number = float(m.group(1).replace(",", "."))
    if m.group(2) == "g":
        number = number / 1000
    return round(number, 3)


def normalize_phone(value) -> str | None:
    """T3. Any Uzbek phone spelling -> '+998XXXXXXXXX', or None if it isn't a valid Uzbek number."""
    if value is None:
        return None
    digits = "".join(ch for ch in str(value) if ch in "0123456789")
    if len(digits) == 12 and digits.startswith("998"):
        return "+" + digits
    if len(digits) == 9:
        return "+998" + digits
    if len(digits) == 10 and digits.startswith("8"):
        return "+998" + digits[-9:]
    return None

