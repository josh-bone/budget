import builtins
import sys

import pytest

from budget.display import print_section


def test_print_section_summary_with_values_and_missing(capsys):
    print_section(
        "summary",
        {
            "gross_income": 5000.0,
            "net_income": 3800.5,
            "total_expenses": None,
            "disposable": 1200,
        },
    )
    out = capsys.readouterr().out
    assert "SUMMARY" in out
    assert "$5,000.00" in out
    assert "$3,800.50" in out
    assert "—" in out
    assert "$1,200.00" in out


def test_print_section_table_with_none_value(capsys):
    print_section(
        "expenses",
        [
            {"label": "Rent", "cell": "B5", "value": "$1,500.00"},
            {"label": "Other", "cell": "B6", "value": None},
        ],
    )
    out = capsys.readouterr().out
    assert "EXPENSES" in out
    assert "Rent" in out
    assert "$1,500.00" in out
    assert "Other" in out
    assert "B6" in out


def test_print_section_missing_tabulate_raises_import_error(monkeypatch):
    real_import = builtins.__import__

    def fake_import(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "tabulate":
            raise ImportError("No module named 'tabulate'")
        return real_import(name, globals, locals, fromlist, level)

    monkeypatch.delitem(sys.modules, "tabulate", raising=False)
    monkeypatch.setattr(builtins, "__import__", fake_import)

    with pytest.raises(ImportError, match="pip install tabulate"):
        print_section("summary", {})
