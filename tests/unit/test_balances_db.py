import pandas as pd

from budget.analyze import pivot_on_account
from budget.balances_db import (
    get_balance_history,
    import_balance_history,
    insert_balance_snapshots,
)

BALANCE_COLUMNS = ["Date", "Account", "Amount", "Source"]


def test_empty_database_has_expected_columns(tmp_path):
    history = get_balance_history(db_path=tmp_path / "balances.sqlite")

    assert history.empty
    assert list(history.columns) == BALANCE_COLUMNS


def test_insert_is_idempotent_per_account_and_date(tmp_path):
    db_path = tmp_path / "balances.sqlite"
    insert_balance_snapshots(
        [{"name": "Checking", "balance": "12.50"}],
        "2026-01-02",
        db_path=db_path,
        source="manual",
    )
    insert_balance_snapshots(
        [{"Account": "Checking", "Amount": 15}],
        "2026-01-02",
        db_path=db_path,
        source="manual",
    )

    history = get_balance_history(db_path=db_path)
    assert len(history) == 1
    assert history.iloc[0].to_dict() == {
        "Date": "2026-01-02",
        "Account": "Checking",
        "Amount": 15.0,
        "Source": "manual",
    }


def test_history_is_date_ordered_and_works_with_account_pivot(tmp_path):
    db_path = tmp_path / "balances.sqlite"
    insert_balance_snapshots(
        [
            {"Account": "Checking", "Amount": 20, "Date": "2026-02-01"},
            {"Account": "Savings", "Amount": 30, "Date": "2026-01-01"},
            {"Account": "Checking", "Amount": 10, "Date": "2026-01-01"},
        ],
        db_path=db_path,
    )

    history = get_balance_history(db_path=db_path)
    assert list(history.columns) == BALANCE_COLUMNS
    assert history["Date"].tolist() == ["2026-01-01", "2026-01-01", "2026-02-01"]
    pivot = pivot_on_account(history)
    assert pivot.loc["2026-01-01", "Checking"] == 10
    assert pivot.loc["2026-02-01", "Checking"] == 20


def test_import_sheet_history_skips_incomplete_rows_and_last_duplicate_wins(tmp_path):
    db_path = tmp_path / "balances.sqlite"
    balances = pd.DataFrame(
        [
            {
                "Date": "1/2/2026",
                "Account": "Checking",
                "Amount": 10,
                "Notes / Usage": "",
            },
            {
                "Date": "1/2/2026",
                "Account": "Checking",
                "Amount": 15,
                "Notes / Usage": "updated",
            },
            {"Date": "1/2/2026", "Account": "Savings", "Amount": None},
            {"Date": "", "Account": "Checking", "Amount": 30},
            {"Date": "not a date", "Account": "Checking", "Amount": 30},
        ]
    )

    assert import_balance_history(balances, db_path=db_path) == (2, 3)
    # Reimporting is safe and retains the final sheet row for the duplicate.
    assert import_balance_history(balances, db_path=db_path) == (2, 3)
    history = get_balance_history(db_path=db_path)
    assert history.to_dict("records") == [
        {
            "Date": "2026-01-02",
            "Account": "Checking",
            "Amount": 15.0,
            "Source": "manual",
        }
    ]

    pivot = pivot_on_account(history)
    assert pivot.loc["2026-01-02", "Checking"] == 15


def test_database_path_xdg_fallback_and_memory_connect(monkeypatch, tmp_path):
    from budget.balances_db import _connect, _database_path

    monkeypatch.delenv("BUDGET_DB_PATH", raising=False)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    assert _database_path(None) == str(tmp_path / "xdg" / "budget" / "balances.sqlite3")

    conn = _connect(":memory:")
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 11
    conn.close()


def test_legacy_schema_migration_and_aliases_and_get_transactions(tmp_path):
    import sqlite3
    from budget.balances_db import (
        _connect,
        get_transactions,
        insert_simplefin_transactions,
    )

    db_path = tmp_path / "legacy.sqlite3"
    raw = sqlite3.connect(db_path)
    raw.execute(
        "CREATE TABLE accounts (id TEXT PRIMARY KEY, name TEXT NOT NULL, owner TEXT)"
    )
    raw.execute(
        "INSERT INTO accounts (id, name, owner) VALUES ('a1', 'Checking', 'Alice')"
    )
    raw.execute(
        "CREATE TABLE transactions (account_id TEXT NOT NULL, transaction_id TEXT NOT NULL, posted_date TEXT, amount REAL NOT NULL, description TEXT NOT NULL, pending INTEGER NOT NULL DEFAULT 0, transacted_at TEXT)"
    )
    raw.execute(
        "CREATE TABLE balance_snapshots (account TEXT NOT NULL, date TEXT NOT NULL, amount REAL NOT NULL, source TEXT NOT NULL DEFAULT 'manual', PRIMARY KEY (account, date))"
    )
    raw.execute(
        "INSERT INTO balance_snapshots (account, date, amount) VALUES ('Old Checking', '2026-01-01', 100.0)"
    )
    raw.commit()
    raw.close()

    conn = _connect(db_path)
    assert conn.execute(
        "SELECT owner FROM account_owners WHERE account_id='a1'"
    ).fetchone() == ("Alice",)
    conn.execute(
        "INSERT INTO account_aliases (account_key, alias) VALUES ('a1', 'Old Checking')"
    )
    conn.execute(
        "INSERT INTO account_aliases (account_key, alias) VALUES ('missing', 'Orphan')"
    )
    conn.commit()
    conn.close()

    history = get_balance_history(db_path=db_path)
    assert history.loc[0, "Account"] == "Checking"

    insert_simplefin_transactions(
        [
            {
                "id": "a1",
                "name": "Checking",
                "transactions": [
                    {
                        "id": "t1",
                        "posted": 1767225600,
                        "amount": -10,
                        "description": "Coffee",
                    }
                ],
            }
        ],
        db_path=db_path,
    )
    tx_df = get_transactions(db_path=db_path)
    assert len(tx_df) == 1
    assert tx_df.loc[0, "Account"] == "Checking"


def test_validation_errors_in_balances_db(tmp_path):
    import pytest
    from budget.balances_db import insert_simplefin_transactions

    db_path = tmp_path / "val.sqlite3"
    with pytest.raises(ValueError, match="account and amount"):
        insert_balance_snapshots([{"name": "Checking"}], db_path=db_path)

    # Unparseable amount in import_balance_history is skipped
    df = pd.DataFrame(
        [{"Date": "2026-01-01", "Account": "Checking", "Amount": "not-money"}]
    )
    assert import_balance_history(df, db_path=db_path) == (0, 1)

    with pytest.raises(ValueError, match="id and name"):
        insert_simplefin_transactions([{"id": "a1"}], db_path=db_path)

    with pytest.raises(ValueError, match="id, posted, amount, and description"):
        insert_simplefin_transactions(
            [{"id": "a1", "name": "Checking", "transactions": [{"id": "t1"}]}],
            db_path=db_path,
        )
