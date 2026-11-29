import argparse
import logging
from dataclasses import replace
from typing import Any, Callable

import pandas as pd
from dotenv import load_dotenv
from googleapiclient.discovery import Resource

from budget.analyze import build_budget
from budget.balances_db import (
    import_balance_history,
    insert_balance_snapshots,
    insert_simplefin_transactions,
)
from budget.config import ConfigError, get_env, load_toml
from budget.display import print_section
from budget.retirement_forecast import (
    RetirementForecastConfig,
    RetirementForecastResult,
    run_retirement_forecast,
)
from budget.sheets import build_service, fetch_cells, get_balances_df, list_sheet_names
from budget.simplefin import claim_setup_token, get_accounts, get_transactions
from budget.utils import sort_key

logger = logging.getLogger(__name__)


def parse_cli_arguments():
    """Parse and return command-line arguments for the budget CLI.

    Returns:
        argparse.Namespace: Parsed CLI arguments and subcommand options.
    """
    parser = argparse.ArgumentParser(
        description="Fetch budget data from Google Sheets or run the retirement forecast."
    )
    subparsers = parser.add_subparsers(dest="command")

    sheets_parser = subparsers.add_parser(
        "sheets",
        help="Fetch and display monthly budget data.",
    )
    sheets_parser.set_defaults(command="sheets")

    forecast_parser = subparsers.add_parser(
        "retirement-forecast",
        help="Run the retirement Monte Carlo forecast.",
    )
    forecast_parser.add_argument(
        "--csv-path",
        help="Path to the historical returns/inflation CSV.",
    )

    claim_parser = subparsers.add_parser(
        "simplefin-claim",
        help="Claim a SimpleFIN setup token and print the access URL.",
    )
    claim_parser.add_argument("setup_token", help="One-time SimpleFIN setup token.")

    simplefin_parser = subparsers.add_parser(
        "simplefin",
        help="Fetch and display current SimpleFIN account balances.",
    )
    simplefin_parser.add_argument(
        "--list-raw-ids",
        action="store_true",
        help="List account IDs from SimpleFIN without requiring a config mapping.",
    )
    transactions_parser = subparsers.add_parser(
        "transactions",
        help="Fetch and save recent SimpleFIN transactions.",
    )
    transactions_parser.add_argument(
        "--start-date", help="Inclusive start date (YYYY-MM-DD)."
    )
    transactions_parser.add_argument(
        "--end-date", help="Exclusive end date (YYYY-MM-DD)."
    )

    subparsers.add_parser(
        "snapshot",
        help="Fetch current SimpleFIN balances and save a daily snapshot.",
    )
    subparsers.add_parser(
        "import-balances",
        help="Import historical balances from the Balances sheet into SQLite.",
    )
    forecast_parser.add_argument(
        "--initial-balance",
        type=float,
        help="Override the resolved retirement balance.",
    )
    forecast_parser.add_argument(
        "--monthly-contribution",
        type=float,
        help="Override the resolved monthly retirement contribution.",
    )
    forecast_parser.add_argument(
        "--account-patterns",
        help="Comma-separated account name patterns to match in the latest SQLite balance snapshot.",
    )
    forecast_parser.add_argument(
        "--contribution-patterns",
        help="Comma-separated label patterns to match in the latest budget.",
    )
    forecast_parser.add_argument(
        "--contribution-fields",
        help="Comma-separated exact labels to sum from the latest budget.",
    )
    forecast_parser.add_argument(
        "--summary-keys",
        help="Comma-separated summary keys to check before scanning budget rows.",
    )

    parser.add_argument(
        "--log-level",
        default="INFO",
        help="Set the logging level (e.g. DEBUG, INFO, WARNING)",
    )
    return parser.parse_args()


def claim_simplefin_token(setup_token) -> None:
    """Claim a SimpleFIN setup token and print the resulting access URL.

    Args:
        setup_token: One-time SimpleFIN setup token string.
    """
    access_url = claim_setup_token(setup_token)
    print("SimpleFIN access URL (store it securely as SIMPLEFIN_ACCESS_URL):")
    print(access_url)
    print("For example, add it to your private environment configuration.")
    return


def process_simplefin_cli(args) -> None:
    """Handle the `simplefin` and `snapshot` CLI subcommands.

    Args:
        args: Parsed CLI arguments namespace.
    """
    accounts = get_accounts(include_unmapped=bool(getattr(args, "list_raw_ids", False)))
    if args.command == "snapshot":
        # A daily fetch is a snapshot of what SimpleFIN returned today.
        # Its per-account ``date`` is the institution's balance as-of date,
        # which can remain unchanged across many fetches and would cause
        # each run to overwrite the previous snapshot.
        snapshots = [
            {"name": account["name"], "balance": account["balance"]}
            for account in accounts
        ]
        insert_balance_snapshots(snapshots, source="simplefin")
        print(f"Saved balance snapshot for {len(accounts)} account(s).")
        return
    if not accounts:
        print("No mapped SimpleFIN accounts found.")
        return
    if getattr(args, "list_raw_ids", False):
        for account in accounts:
            print(f"{account['id']}\t{account['name']}")
        return
    print(f"{'Account':<36} {'Balance':>14}")
    for account in accounts:
        print(f"{account['name']:<36} ${float(account['balance']):>13,.2f}")
    return


def import_balance_history_cli(key_file, spreadsheet_id) -> None:
    """Import historical balances from Google Sheets into SQLite.

    Args:
        key_file: Path to the Google service account key JSON file.
        spreadsheet_id: ID of the target Google Spreadsheet.
    """
    logger.info("Fetching balance history from Google Sheets...")
    service: Resource = build_service(key_file)
    balances = get_balances_df(service, spreadsheet_id)
    imported, skipped = import_balance_history(balances)
    logger.info("Balance import complete: %d imported, %d skipped.", imported, skipped)


def run_retirement_forecast_cli(
    args, spreadsheet_id, key_file, sheet_pattern, cells_config, summary_config
) -> None:
    """Run and display the retirement Monte Carlo forecast.

    Args:
        args: Parsed CLI arguments namespace.
        spreadsheet_id: ID of the target Google Spreadsheet.
        key_file: Path to the Google service account key JSON file.
        sheet_pattern: Optional regex pattern for filtering sheet names.
        cells_config: Mapping of budget sections to cell reference mappings.
        summary_config: Configuration dictionary for budget summary calculations.
    """
    forecast_config = RetirementForecastConfig()
    if args.csv_path:
        forecast_config = replace(forecast_config, csv_path=args.csv_path)

    service: Resource = build_service(key_file)
    sheet_names: list[str] = list_sheet_names(
        service, spreadsheet_id, pattern=sheet_pattern
    )
    sheet_names.sort(key=sort_key)
    latest_sheet = sheet_names[-1] if sheet_names else None
    latest_budget = None
    if latest_sheet and cells_config:
        all_refs = list(
            dict.fromkeys(
                ref for labels in cells_config.values() for ref in labels.values()
            )
        )
        if all_refs:
            logger.info(f"Fetching latest budget sheet '{latest_sheet}'...")
            cell_values = fetch_cells(service, spreadsheet_id, latest_sheet, all_refs)
            latest_budget: dict = build_budget(
                cells_config, cell_values, summary_config
            )

    account_patterns = (
        tuple(s.strip() for s in args.account_patterns.split(",") if s.strip())
        if args.account_patterns
        else None
    )
    contribution_patterns = (
        tuple(s.strip() for s in args.contribution_patterns.split(",") if s.strip())
        if args.contribution_patterns
        else None
    )
    contribution_fields = (
        tuple(s.strip() for s in args.contribution_fields.split(",") if s.strip())
        if args.contribution_fields
        else None
    )
    summary_keys = (
        tuple(s.strip() for s in args.summary_keys.split(",") if s.strip())
        if args.summary_keys
        else None
    )

    result: RetirementForecastResult = run_retirement_forecast(
        config=forecast_config,
        initial_balance=args.initial_balance
        if args.initial_balance is not None
        else None,
        monthly_contribution=args.monthly_contribution
        if args.monthly_contribution is not None
        else None,
        latest_budget=latest_budget,
        account_patterns=account_patterns,
        contribution_patterns=contribution_patterns,
        contribution_fields=contribution_fields,
        summary_keys=summary_keys,
    )

    print("\nRETIREMENT FORECAST")
    print(f"Initial balance: ${result.initial_balance:,.2f}")
    print(f"Monthly contribution: ${result.monthly_contribution:,.2f}")
    print(
        f"P(real terminal wealth >= ${result.config.target_real_balance:,.0f}) = "
        f"{result.probability_of_reaching_target:.1%}"
    )
    print(result.summary.to_string())


def handle_sheet(
    cells_config, key_file, spreadsheet_id, sheet_pattern, summary_config
) -> None:
    """Fetch and print monthly budget data from matching Google Sheets.

    Args:
        cells_config: Mapping of budget sections to cell reference mappings.
        key_file: Path to the Google service account key JSON file.
        spreadsheet_id: ID of the target Google Spreadsheet.
        sheet_pattern: Optional regex pattern for filtering sheet names.
        summary_config: Configuration dictionary for budget summary calculations.

    Raises:
        ConfigError: If no cell sections or cell references are configured.
    """
    if not cells_config:
        raise ConfigError("Error: no [cells.*] sections found in config.toml")

    all_refs = list(
        dict.fromkeys(
            ref for labels in cells_config.values() for ref in labels.values()
        )
    )

    if not all_refs:
        raise ConfigError("Error: no cell references defined in config.toml")

    logger.info("Connecting to Google Sheets...")
    service: Resource = build_service(key_file)

    for sheet in list_sheet_names(service, spreadsheet_id, pattern=sheet_pattern):
        logger.info(f"Fetching {len(all_refs)} cell(s) from sheet '{sheet}'...")
        cell_values: dict[str, float | None] = fetch_cells(
            service, spreadsheet_id, sheet, all_refs
        )
        budget: dict = build_budget(cells_config, cell_values, summary_config)

        print(f"\n{'═' * 45}")
        print(f"  {sheet}")
        print(f"{'═' * 45}")

        for section_name, rows in budget.items():
            print_section(section_name, rows)


def main():
    """Entry point for the budget CLI application.

    Raises:
        ConfigError: If an unknown command is specified.
    """
    args = parse_cli_arguments()

    logging.basicConfig(level=getattr(logging, args.log_level.upper()))

    load_dotenv()

    # ----- Load shared resources -------------------------------------------------
    key_file: str = get_env("GOOGLE_SERVICE_ACCOUNT_KEY")
    spreadsheet_id: str = get_env("SPREADSHEET_ID")
    config: dict[str, Any] = load_toml()
    cells_config = config.get("cells", {})
    summary_config = config.get("summary", {})
    sheet_pattern = config.get("spreadsheet", {}).get("sheet_pattern")

    # ----- Define command handlers ------------------------------------------------
    def handle_simplefin_claim() -> None:
        claim_simplefin_token(args.setup_token)

    def handle_simplefin_and_snapshot() -> None:
        process_simplefin_cli(args)

    def handle_transactions() -> None:
        accounts: pd.DataFrame = get_transactions(
            start_date=args.start_date, end_date=args.end_date
        )
        count: int = insert_simplefin_transactions(accounts)
        print(f"Saved {count} transaction(s) across {len(accounts)} mapped account(s).")

    def handle_import_balances() -> None:
        import_balance_history_cli(key_file, spreadsheet_id)

    def handle_sheets() -> None:
        handle_sheet(
            cells_config, key_file, spreadsheet_id, sheet_pattern, summary_config
        )

    def handle_retirement_forecast() -> None:
        run_retirement_forecast_cli(
            args, spreadsheet_id, key_file, sheet_pattern, cells_config, summary_config
        )

    # ----- Map commands to their handlers ----------------------------------------
    handlers: dict[str | None, Callable[[], None]] = {
        "simplefin-claim": handle_simplefin_claim,
        "simplefin": handle_simplefin_and_snapshot,
        "snapshot": handle_simplefin_and_snapshot,
        "transactions": handle_transactions,
        "import-balances": handle_import_balances,
        "sheets": handle_sheets,
        "retirement-forecast": handle_retirement_forecast,
        None: handle_sheets,
    }

    # Execute the appropriate handler
    handler = handlers.get(args.command)
    if handler:
        handler()
        return

    # If we reach here, the command is unknown
    raise ConfigError(f"Unknown command: {args.command}")


if __name__ == "__main__":
    main()
