"""Package wrapper for the top‑level Flask application.

The test suite expects ``budget.app`` to expose the Flask ``app`` instance.
The actual application is defined in the repository root ``app.py``. This module
simply imports and re‑exports that ``app`` object so ``import budget.app`` works
without duplicating the full implementation.
"""

# The project root (where ``app.py`` lives) is added to ``sys.path`` when the
# test runner executes from the repository root, so a plain import works.
"""Package wrapper for the top‑level Flask application.

The test suite expects ``budget.app`` to expose the Flask ``app`` instance.
The actual application is defined in the repository root ``app.py``. This module
simply imports and re‑exports that ``app`` object so ``import budget.app`` works
without duplicating the full implementation.
"""

# The project root (where ``app.py`` lives) is added to ``sys.path`` when the
# test runner executes from the repository root, so a plain import works.
# However, because ``src`` is on the import path, ``import app`` tries to find a
# top‑level module named ``app`` inside ``src``, which does not exist. To load
# the real Flask application defined at the repository root, we load it by file
# location.

from pathlib import Path
import importlib.util

# Resolve the path to the repository‑level ``app.py`` (two directories up).
_root_app_path = Path(__file__).resolve().parents[2] / "app.py"
_spec = importlib.util.spec_from_file_location("budget_root_app", _root_app_path)
_root_module = importlib.util.module_from_spec(_spec)
assert _spec and _spec.loader, f"Cannot load {_root_app_path}"
_spec.loader.exec_module(_root_module)

# Re‑export the Flask app instance expected by the tests.
app = _root_module.app  # noqa: F401

