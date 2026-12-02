import sys
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest

from budget.cli import handle_sheet, main, run_retirement_forecast_cli
from budget.config import ConfigError
from budget.retirement_forecast import RetirementForecastConfig


def test_simplefin_empty_accounts_prints_message(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["budget", "simplefin"])
    with patch("budget.cli.get_accounts", return_value=[]):
        main()
    assert "No mapped SimpleFIN accounts found." in capsys.readouterr().out


def test_handle_sheet_raises_when_no_cells_or_refs():
    with pytest.raises(ConfigError, match="no \\[cells.\\*\\] sections"):
        handle_sheet({}, "key.json", "sheet_id", None, {})

    with pytest.raises(ConfigError, match="no cell references"):
        handle_sheet({"income": {}}, "key.json", "sheet_id", None, {})


def test_sheets_command_fetches_and_prints(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["budget", "sheets"])
    config = {
        "cells": {"income": {"Salary": "B2"}},
        "summary": {"gross_income": "Salary"},
        "spreadsheet": {"sheet_pattern": r"^\d{4}-\d{2}$"},
    }
    fake_budget = {
        "income": [{"label": "Salary", "cell": "B2", "value": 5000.0}],
        "summary": {
            "gross_income": 5000.0,
            "net_income": None,
            "total_expenses": 0.0,
            "disposable": None,
        },
    }
    with (
        patch("budget.cli.get_env", side_effect=["key.json", "sheet_id"]),
        patch("budget.cli.load_toml", return_value=config),
        patch("budget.cli.build_service", return_value="svc"),
        patch("budget.cli.list_sheet_names", return_value=["2026-01"]),
        patch("budget.cli.fetch_cells", return_value={"B2": 5000.0}) as fetch,
        patch("budget.cli.build_budget", return_value=fake_budget),
        patch("budget.cli.print_section") as printer,
    ):
        main()

    fetch.assert_called_once_with("svc", "sheet_id", "2026-01", ["B2"])
    assert printer.call_count == 2
    assert "2026-01" in capsys.readouterr().out


def test_retirement_forecast_command_with_all_options(monkeypatch, capsys, tmp_path):
    csv_path = tmp_path / "balances.csv"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "budget",
            "retirement-forecast",
            "--csv-path",
            str(csv_path),
            "--initial-balance",
            "100000",
            "--monthly-contribution",
            "1500",
            "--account-patterns",
            "401k, ira",
            "--contribution-patterns",
            "contrib",
            "--contribution-fields",
            "Roth, Traditional",
            "--summary-keys",
            "disposable",
        ],
    )
    config = {
        "cells": {"income": {"Salary": "B2"}},
        "summary": {"gross_income": "Salary"},
        "spreadsheet": {"sheet_pattern": None},
    }
    fake_result = SimpleNamespace(
        config=RetirementForecastConfig(
            csv_path=csv_path, target_real_balance=1_000_000.0
        ),
        initial_balance=100000.0,
        monthly_contribution=1500.0,
        probability_of_reaching_target=0.85,
        summary=pd.DataFrame({"year": [1], "p50": [120000.0]}),
    )

    with (
        patch("budget.cli.get_env", side_effect=["key.json", "sheet_id"]),
        patch("budget.cli.load_toml", return_value=config),
        patch("budget.cli.build_service", return_value="svc"),
        patch(
            "budget.cli.list_sheet_names", return_value=["1/2026", "12/2025", "2/2026"]
        ),
        patch("budget.cli.fetch_cells", return_value={"B2": 5000.0}) as fetch,
        patch("budget.cli.build_budget", return_value={"summary": {}}),
        patch("budget.cli.run_retirement_forecast", return_value=fake_result) as run_fc,
    ):
        main()

    fetch.assert_called_once_with("svc", "sheet_id", "2/2026", ["B2"])
    kwargs = run_fc.call_args.kwargs
    assert kwargs["config"].csv_path == str(csv_path)
    assert kwargs["initial_balance"] == 100000.0
    assert kwargs["monthly_contribution"] == 1500.0
    assert kwargs["account_patterns"] == ("401k", "ira")
    assert kwargs["contribution_patterns"] == ("contrib",)
    assert kwargs["contribution_fields"] == ("Roth", "Traditional")
    assert kwargs["summary_keys"] == ("disposable",)
    out = capsys.readouterr().out
    assert "RETIREMENT FORECAST" in out
    assert "$100,000.00" in out
    assert "85.0%" in out


def test_run_retirement_forecast_cli_without_sheets_or_optional_args(capsys):
    args = SimpleNamespace(
        csv_path=None,
        initial_balance=None,
        monthly_contribution=None,
        account_patterns=None,
        contribution_patterns=None,
        contribution_fields=None,
        summary_keys=None,
    )
    fake_result = SimpleNamespace(
        config=RetirementForecastConfig(target_real_balance=500_000.0),
        initial_balance=50000.0,
        monthly_contribution=500.0,
        probability_of_reaching_target=0.5,
        summary=pd.DataFrame({"year": [1], "p50": [60000.0]}),
    )
    with (
        patch("budget.cli.build_service", return_value="svc"),
        patch("budget.cli.list_sheet_names", return_value=["1/2026"]),
        patch("budget.cli.run_retirement_forecast", return_value=fake_result) as run_fc,
    ):
        run_retirement_forecast_cli(
            args, "sheet_id", "key.json", None, {"income": {}}, {}
        )

    kwargs = run_fc.call_args.kwargs
    assert kwargs["latest_budget"] is None
    assert kwargs["initial_balance"] is None
    assert kwargs["monthly_contribution"] is None
    assert kwargs["account_patterns"] is None
    assert "RETIREMENT FORECAST" in capsys.readouterr().out


def test_run_retirement_forecast_cli_raises_config_error_on_malformed_sheet_name():
    args = SimpleNamespace(
        csv_path=None,
        initial_balance=None,
        monthly_contribution=None,
        account_patterns=None,
        contribution_patterns=None,
        contribution_fields=None,
        summary_keys=None,
    )
    with (
        patch("budget.cli.build_service", return_value="svc"),
        patch("budget.cli.list_sheet_names", return_value=["1/2026", "Summary"]),
        patch("budget.cli.fetch_cells") as fetch,
        patch("budget.cli.run_retirement_forecast") as run_fc,
        pytest.raises(ConfigError, match="sheet_pattern"),
    ):
        run_retirement_forecast_cli(
            args, "sheet_id", "key.json", None, {"income": {"Salary": "B2"}}, {}
        )

    fetch.assert_not_called()
    run_fc.assert_not_called()


def test_main_unknown_command_raises_config_error(monkeypatch):
    fake_args = SimpleNamespace(command="bogus", log_level="INFO")
    with (
        patch("budget.cli.parse_cli_arguments", return_value=fake_args),
        patch("budget.cli.load_dotenv"),
        patch("budget.cli.get_env", side_effect=["key.json", "sheet_id"]),
        patch("budget.cli.load_toml", return_value={}),
        pytest.raises(ConfigError, match="Unknown command: bogus"),
    ):
        main()
