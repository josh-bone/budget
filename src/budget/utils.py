from datetime import date, datetime

ACCOUNT_ABBREVIATIONS = {
    " cc": " credit card",
    " hysa": " high yield savings account",
    " hsa": " health savings account",
    " fsa": " flexible spending account",
}


def sort_key(sheet_name: str):
    """Sort 'M/YYYY' tab names chronologically."""
    try:
        parts = sheet_name.split("/")
        return (int(parts[1]), int(parts[0]))
    except (IndexError, ValueError):
        return (0, 0)


def parse_money(value: object) -> float | None:
    """Parse a money value, accepting common currency and accounting notation."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if not isinstance(value, str):
        raise ValueError(
            f"Expected a money string or number, got {type(value).__name__}."
        )
    text: str = value.strip()
    if not text:
        return None
    text = text.replace("$", "").replace(",", "")
    if text.startswith("(") and text.endswith(")"):
        text = "-" + text[1:-1]
    try:
        return float(text)
    except ValueError:
        raise ValueError(f"Cannot parse money value {value!r}.") from None


def normalize_account_name(original_name: str) -> str:
    """Convert account names to a standardized lowercase format without abbreviations"""
    updated: str = original_name.strip().lower()
    for k, v in ACCOUNT_ABBREVIATIONS.items():
        updated = updated.replace(k, v)
    return updated


def as_date(value: date | datetime | str) -> date:
    """Normalize a date, datetime, or ISO date/datetime string to a ``date``.

    Args:
        value: Date value to normalize.

    Returns:
        The corresponding ``datetime.date`` instance.

    Raises:
        TypeError: If ``value`` is not a ``date``, ``datetime``, or ``str``.
        ValueError: If a string cannot be parsed as an ISO date or datetime.
    """
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        text = value.strip()
        try:
            return date.fromisoformat(text)
        except ValueError:
            return datetime.fromisoformat(text).date()
    raise TypeError(f"Expected date, datetime, or str, got {type(value).__name__}")
