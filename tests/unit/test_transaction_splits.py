import importlib.util
from pathlib import Path

from budget.balances_db import _connect
from budget.categorizer import categorize_unassigned

_APP_PATH = Path(__file__).resolve().parents[2] / "app.py"
_APP_SPEC = importlib.util.spec_from_file_location("budget_web_app", _APP_PATH)
assert _APP_SPEC is not None and _APP_SPEC.loader is not None
web_app = importlib.util.module_from_spec(_APP_SPEC)
_APP_SPEC.loader.exec_module(web_app)


def _setup_db(tmp_path, monkeypatch):
    db_path = tmp_path / "splits.sqlite3"
    conn = _connect(db_path)
    conn.execute("INSERT INTO accounts (id, name) VALUES ('acc1', 'Checking')")
    groceries_id = conn.execute(
        "INSERT INTO categories (name) VALUES ('Groceries')"
    ).lastrowid
    clothes_id = conn.execute(
        "INSERT INTO categories (name) VALUES ('Clothes')"
    ).lastrowid
    transfer_id = conn.execute(
        "INSERT INTO categories (name, is_transfer) VALUES ('Transfer', 1)"
    ).lastrowid
    conn.execute(
        "INSERT INTO transactions (account_id, transaction_id, posted_date, amount, description, pending, category_id) "
        "VALUES ('acc1', 'tx1', '2026-03-10', -100.0, 'TARGET 000123', 0, ?)",
        (groceries_id,),
    )
    conn.execute(
        "INSERT INTO transactions (account_id, transaction_id, posted_date, amount, description, pending) "
        "VALUES ('acc1', 'tx_pending', '2026-03-11', -50.0, 'PENDING STORE', 1)"
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(web_app, "_connect", lambda: _connect(db_path))
    monkeypatch.setitem(web_app.app.config, "TESTING", True)
    return db_path, groceries_id, clothes_id, transfer_id


def test_split_crud_validation_and_cascade(tmp_path, monkeypatch):
    db_path, groceries_id, clothes_id, _ = _setup_db(tmp_path, monkeypatch)
    client = web_app.app.test_client()

    # Initial GET returns empty splits
    resp = client.get("/api/transactions/acc1/tx1/splits")
    assert resp.status_code == 200
    assert resp.get_json()["splits"] == []

    # Reject single split
    resp = client.post(
        "/transactions/acc1/tx1/splits",
        json={"splits": [{"category_id": groceries_id, "amount": -100.0, "note": ""}]},
    )
    assert resp.status_code == 400

    # Reject mismatched sum
    resp = client.post(
        "/transactions/acc1/tx1/splits",
        json={
            "splits": [
                {"category_id": groceries_id, "amount": -60.0, "note": "Food"},
                {"category_id": clothes_id, "amount": -30.0, "note": "Shirt"},
            ]
        },
    )
    assert resp.status_code == 400
    assert "must sum" in resp.get_json()["error"]

    # Reject unknown category
    resp = client.post(
        "/transactions/acc1/tx1/splits",
        json={
            "splits": [
                {"category_id": 999999, "amount": -60.0, "note": ""},
                {"category_id": clothes_id, "amount": -40.0, "note": ""},
            ]
        },
    )
    assert resp.status_code == 400

    # Valid split with notes
    resp = client.post(
        "/transactions/acc1/tx1/splits",
        json={
            "splits": [
                {"category_id": groceries_id, "amount": -65.0, "note": "Weekly food"},
                {"category_id": clothes_id, "amount": -35.0, "note": "Kids shoes"},
            ]
        },
    )
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["is_split"] is True
    assert len(body["splits"]) == 2
    assert body["splits"][0]["note"] == "Weekly food"
    assert body["splits"][1]["amount"] == -35.0

    # Parent transaction should have category_id=NULL and is_manual_category=1
    conn = _connect(db_path)
    tx_row = conn.execute(
        "SELECT category_id, is_manual_category FROM transactions WHERE account_id='acc1' AND transaction_id='tx1'"
    ).fetchone()
    assert tx_row == (None, 1)

    # Categorizer must not overwrite split transactions even if is_manual_category were 0
    conn.execute(
        "INSERT INTO categorization_rules (name, category_id, priority, conditions) "
        "VALUES ('Target Rule', ?, 1, '{\"description_contains\": \"TARGET\"}')",
        (groceries_id,),
    )
    conn.commit()
    assert categorize_unassigned(conn) == 0
    conn.close()

    # Unsplit via DELETE restores rule categorization
    resp = client.delete("/transactions/acc1/tx1/splits")
    assert resp.status_code == 200
    assert resp.get_json()["is_split"] is False

    # Re-split and verify ON DELETE CASCADE when parent transaction is deleted
    resp = client.post(
        "/transactions/acc1/tx1/splits",
        json={
            "splits": [
                {"category_id": groceries_id, "amount": -65.0, "note": ""},
                {"category_id": clothes_id, "amount": -35.0, "note": ""},
            ]
        },
    )
    assert resp.status_code == 200
    conn = _connect(db_path)
    conn.execute(
        "DELETE FROM transactions WHERE account_id='acc1' AND transaction_id='tx1'"
    )
    conn.commit()
    remaining = conn.execute("SELECT COUNT(*) FROM transaction_splits").fetchone()[0]
    conn.close()
    assert remaining == 0


def test_split_spend_filtering_and_trends(tmp_path, monkeypatch):
    _, groceries_id, clothes_id, transfer_id = _setup_db(tmp_path, monkeypatch)
    client = web_app.app.test_client()

    # Split Target (-100) into Groceries (-65) and Clothes (-25) and Transfer (-10)
    resp = client.post(
        "/transactions/acc1/tx1/splits",
        json={
            "splits": [
                {"category_id": groceries_id, "amount": -65.0, "note": "Produce"},
                {"category_id": clothes_id, "amount": -25.0, "note": "Socks"},
                {"category_id": transfer_id, "amount": -10.0, "note": "Cash back"},
            ]
        },
    )
    assert resp.status_code == 200

    # Spend API excludes Transfer split (-10) and allocates 65 to Groceries, 25 to Clothes
    spend = client.get("/api/transactions/spend?month=2026-03&pending=0").get_json()
    by_name = {item["name"]: item["amount"] for item in spend["breakdown"]}
    assert by_name == {"Groceries": 65.0, "Clothes": 25.0}
    assert spend["total"] == 90.0

    # Filtering /transactions by Clothes finds the split Target transaction
    page_html = client.get(f"/transactions?category_id={clothes_id}").data.decode(
        "utf-8"
    )
    assert "TARGET 000123" in page_html
    assert "Produce" in page_html
    assert "Socks" in page_html

    # Monthly trends exclude the Transfer split (-10) and include 90 + 0 (pending excluded)
    trends = web_app.load_sqlite_monthly_trends()
    assert trends["months"] == ["2026-03"]
    assert trends["expenses"] == [90.0]

    # Pending transaction can also be split
    resp = client.post(
        "/transactions/acc1/tx_pending/splits",
        json={
            "splits": [
                {"category_id": groceries_id, "amount": -30.0, "note": ""},
                {"category_id": clothes_id, "amount": -20.0, "note": ""},
            ]
        },
    )
    assert resp.status_code == 200
