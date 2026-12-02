from datetime import date, datetime

import pytest

from budget.exceptions import ConfigError
from budget.utils import (
    as_date,
    normalize_account_name,
    parse_money,
    sort_key,
    sort_sheet_names,
)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("1000", 1000.0),
        ("1234.56", 1234.56),
        ("1,234.56", 1234.56),
        ("1,000,000.00", 1_000_000.0),
        ("0", 0.0),
        ("-1,500.00", -1500.0),
        ("$1,234.56", 1234.56),
        ("(1,234.56)", -1234.56),
        (1234, 1234.0),
        (12.34, 12.34),
    ],
)
def test_parse_money(value, expected):
    assert parse_money(value) == pytest.approx(expected)


@pytest.mark.parametrize("value", [None, "", "   "])
def test_blank_money_is_none(value):
    assert parse_money(value) is None


@pytest.mark.parametrize("value", ["hello", "$oops", object()])
def test_invalid_money_raises(value):
    with pytest.raises(ValueError, match="parse|Expected"):
        parse_money(value)


@pytest.mark.parametrize(
    "name, expected_result",
    [
        ("my cc", "my credit card"),
        ("CAPSLOCK", "capslock"),
        ("CitiBank HYSA", "citibank high yield savings account"),
    ],
    ids=["converts cc acronym", "capital to lowercase", "converts hysa acronym"],
)
def test_normalize_account_name(name: str, expected_result: str) -> None:
    assert normalize_account_name(name) == expected_result


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (date(2026, 1, 15), date(2026, 1, 15)),
        (datetime(2026, 1, 15, 14, 30), date(2026, 1, 15)),
        ("2026-01-15", date(2026, 1, 15)),
        ("  2026-01-15  ", date(2026, 1, 15)),
        ("2026-01-15T14:30:00", date(2026, 1, 15)),
    ],
)
def test_as_date(value, expected):
    assert as_date(value) == expected


@pytest.mark.parametrize("value", ["", "not-a-date", "01/15/2026"])
def test_as_date_invalid_string_raises(value):
    with pytest.raises(ValueError):
        as_date(value)


@pytest.mark.parametrize("value", [None, 123, object()])
def test_as_date_invalid_type_raises(value):
    with pytest.raises(TypeError, match="Expected date, datetime, or str"):
        as_date(value)


def test_sort_key_orders_chronologically():
    names = ["2/2025", "12/2024", "12/2025", "1/2025", "01/2026"]
    assert sorted(names, key=sort_key) == [
        "12/2024",
        "1/2025",
        "2/2025",
        "12/2025",
        "01/2026",
    ]


@pytest.mark.parametrize(
    "sheet_name",
    [
        "",
        "not-a-month",
        "Balances",
        "2026-01",
        "1/2025/extra",
        "0/2025",
        "13/2025",
        "-1/2025",
        "+1/2025",
        "1/25",
        "1/0000",
        "1/2025\n",
        " 1/2025",
        None,
    ],
)
def test_sort_key_rejects_malformed_sheet_names(sheet_name):
    with pytest.raises(ValueError, match="Invalid sheet name"):
        sort_key(sheet_name)


def test_sort_sheet_names_sorts_valid_and_raises_config_error_on_invalid():
    assert sort_sheet_names(["12/2025", "1/2026", "2/2025"]) == [
        "2/2025",
        "12/2025",
        "1/2026",
    ]
    assert sort_sheet_names([]) == []

    with pytest.raises(ConfigError, match="sheet_pattern"):
        sort_sheet_names(["1/2026", "Summary"])
