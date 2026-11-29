import pytest
import os
from budget.app import app


@pytest.fixture
def flask_client(db_path):
    """Provide a Flask test client for the app.
    The actual Flask app is defined in ``budget.app``. We set ``TESTING``
    mode to True and return the Flask test client instance.
    The test creates a temporary SQLite database at ``db_path``; we point the
    application to it via the ``BUDGET_DB_PATH`` environment variable so the
    API endpoint reads the data inserted by the test.
    """
    # Point the budget code to the temporary DB used by the test.
    os.environ["BUDGET_DB_PATH"] = str(db_path)
    app.config.update({"TESTING": True})
    with app.test_client() as client:
        yield client
    # Clean up the env var after the test.
    os.environ.pop("BUDGET_DB_PATH", None)
