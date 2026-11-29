import pytest
from budget.balances_db import _connect, insert_balance_snapshots, get_balance_history


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "balances.sqlite"


def setup_accounts(db_path):
    conn = _connect(db_path)
    try:
        # Insert canonical accounts with account_type values
        conn.executemany(
            "INSERT INTO accounts (id, name, account_type) VALUES (?, ?, ?)",
            [
                ("1", "Checking", "checking"),
                ("2", "Credit Card", "credit"),
                ("3", "Savings", "savings"),
                ("4", "Untyped", NULL),
            ],
        )
        conn.commit()
    finally:
        conn.close()


def test_classification_and_totals(db_path):
    # Prepare accounts with types
    setup_accounts(db_path)
    # Insert snapshots for a single date
    insert_balance_snapshots(
        [
            {"name": "Checking", "balance": "1000"},
            {"name": "Credit Card", "balance": "-250"},
            {"name": "Savings", "balance": "500"},
            {"name": "Untyped", "balance": "200"},
        ],
        "2026-02-01",
        db_path=db_path,
        source="manual",
    )
    # Retrieve with classification enabled
    history = get_balance_history(db_path=db_path, include_group=True)
    # Verify groups are assigned correctly
    grp = {row["Account"]: row["Group"] for _, row in history.iterrows()}
    assert grp["Checking"] == "Asset"
    assert grp["Savings"] == "Asset"
    assert grp["Credit Card"] == "Liability"
    assert grp["Untyped"] == "Unclassified"
    # Compute totals based on classification
    assets = sum(
        row["Amount"] for _, row in history.iterrows() if row["Group"] == "Asset"
    )
    liabilities = sum(
        -row["Amount"] if row["Amount"] < 0 else row["Amount"]
        for _, row in history.iterrows()
        if row["Group"] == "Liability"
    )
    net_worth = assets - liabilities
    assert assets == 1500  # 1000 + 500
    assert liabilities == 250
    assert net_worth == 1250


def test_trend_endpoint_returns_three_series(flask_client, db_path):
    # Set up accounts and snapshots on two dates
    setup_accounts(db_path)
    insert_balance_snapshots(
        [
            {"name": "Checking", "balance": "1000"},
            {"name": "Credit Card", "balance": "-200"},
        ],
        "2026-01-01",
        db_path=db_path,
        source="manual",
    )
    insert_balance_snapshots(
        [
            {"name": "Checking", "balance": "1200"},
            {"name": "Credit Card", "balance": "-300"},
        ],
        "2026-02-01",
        db_path=db_path,
        source="manual",
    )
    # Call the API endpoint
    resp = flask_client.get("/api/balances/trend?source=manual")
    assert resp.status_code == 200
    data = resp.get_json()
    # Two points expected – one per date
    assert len(data) == 2
    first, second = data
    # First day calculations
    assert first["date"] == "2026-01-01"
    assert first["assets"] == 1000
    assert first["liabilities"] == 200
    assert first["net_worth"] == 800
    # Second day calculations
    assert second["date"] == "2026-02-01"
    assert second["assets"] == 1200
    assert second["liabilities"] == 300
    assert second["net_worth"] == 900
