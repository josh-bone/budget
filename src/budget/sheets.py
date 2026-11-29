"""
sheets.py — Google Sheets access layer.
"""

import os
import re

import httplib2
import pandas as pd
from google_auth_httplib2 import AuthorizedHttp
from googleapiclient.discovery import Resource

from budget.utils import parse_money

try:
    from google.oauth2 import service_account
    from googleapiclient.discovery import build
except ImportError:
    raise ImportError(
        "Missing dependencies. Run:\n"
        "  pip install google-auth google-auth-httplib2 google-api-python-client"
    )
_FETCH_TIMEOUT = int(
    os.environ.get("BUDGET_FETCH_TIMEOUT", 15)
)  # per-request socket timeout (seconds)

SCOPES = ["https://www.googleapis.com/auth/spreadsheets.readonly"]


def build_service(key_file: str, timeout: int = 15) -> Resource:
    """Build an authenticated Google Sheets API service.

    Args:
        key_file: Path to the service account JSON key file.
        timeout: Socket timeout in seconds for HTTP requests. Defaults to 15.

    Returns:
        An authorized Google Sheets API v4 Resource.
    """
    creds = service_account.Credentials.from_service_account_file(
        key_file, scopes=SCOPES
    )
    authed_http = AuthorizedHttp(creds, http=httplib2.Http(timeout=timeout))
    return build("sheets", "v4", http=authed_http)


def get_balances_df(service: Resource, spreadsheet_id: str) -> pd.DataFrame:
    """Fetch the 'Balances' sheet as a DataFrame.

    Args:
        service: Authorized Google Sheets API Resource.
        spreadsheet_id: ID of the Google Spreadsheet.

    Returns:
        A DataFrame containing the contents of the 'Balances' sheet, or an
        empty DataFrame if the sheet has no values. If an 'Amount' column is
        present, its values are parsed as floats (or None on parse failure).
    """
    sheet = "Balances"
    response = (
        service.spreadsheets()
        .values()
        .get(
            spreadsheetId=spreadsheet_id,
            range=sheet,
        )
        .execute()
    )
    values = response.get("values", [])

    if not values:
        return pd.DataFrame()

    columns = values[0]
    # The Sheets API omits trailing empty cells, so rows with an empty
    # Notes / Usage cell can be shorter than the header row.
    rows = [
        list(row[: len(columns)]) + [None] * max(0, len(columns) - len(row))
        for row in values[1:]
    ]
    df = pd.DataFrame(rows, columns=columns)

    if "Amount" in df.columns:
        df["Amount"] = df["Amount"].map(_parse_money_or_na)

    return df


def list_sheet_names(
    service: Resource, spreadsheet_id: str, pattern: str | None = None
) -> list[str]:
    """Return tab names in the spreadsheet, optionally filtered by regex.

    Args:
        service: Authorized Google Sheets API Resource.
        spreadsheet_id: ID of the Google Spreadsheet.
        pattern: Optional regular expression pattern. If provided, only tab
            names that fully match the pattern are returned.

    Returns:
        List of matching sheet tab names.
    """
    meta = service.spreadsheets().get(spreadsheetId=spreadsheet_id).execute()
    names = [s["properties"]["title"] for s in meta["sheets"]]
    if pattern:
        rx = re.compile(pattern)
        names = [n for n in names if rx.fullmatch(n)]
    return names


def parse_value(v: str | None) -> float | None:
    """Parse a monetary string value into a float.

    Args:
        v: Raw cell value string or None.

    Returns:
        Parsed float value, or None if the input is empty or None.
    """
    return parse_money(v)


def _parse_money_or_na(value: object) -> float | None:
    """Parse a monetary value into a float, returning None on ValueError.

    Args:
        value: Raw cell value to parse.

    Returns:
        Parsed float value, or None if parsing raises ValueError.
    """
    try:
        return parse_money(value)
    except ValueError:
        return None


def fetch_cells(
    service: Resource, spreadsheet_id: str, sheet: str, cell_refs: list[str]
) -> dict[str, float | None]:
    """Fetch a list of individual cell references in a single batch request.

    Args:
        service: Authorized Google Sheets API Resource.
        spreadsheet_id: ID of the Google Spreadsheet.
        sheet: Name of the sheet tab to read from.
        cell_refs: List of A1-notation cell references (e.g. ['B2', 'C5']).

    Returns:
        Dictionary mapping each cell reference to its parsed float value, or
        None if the cell is empty or missing.
    """
    quoted_sheet = "'" + sheet.replace("'", "''") + "'"
    ranges = [f"{quoted_sheet}!{ref}" for ref in cell_refs]
    result = (
        service.spreadsheets()
        .values()
        .batchGet(spreadsheetId=spreadsheet_id, ranges=ranges)
        .execute()
    )
    values: dict[str, float | None] = {}
    for i, ref in enumerate(cell_refs):
        range_data = result["valueRanges"][i]
        try:
            values[ref] = parse_value(range_data["values"][0][0])
        except (KeyError, IndexError):
            values[ref] = None
    return values
