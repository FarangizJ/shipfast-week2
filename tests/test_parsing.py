from decimal import Decimal

from shipfast.parsing import parse_amount

def test_amount_space_and_comma():
    assert parse_amount("1 250,50") == Decimal("1250.50")

def test_amount_dollar_sign():
    assert parse_amount("$12.50") == Decimal("12.50")

def test_amount_no_value():
    assert parse_amount("N/A") is None

def test_amount_thousands_comma():
    assert parse_amount("125,000") == Decimal("125000.00")
