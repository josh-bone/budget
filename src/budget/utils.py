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
