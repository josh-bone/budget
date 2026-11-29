import os
import tomllib
from pathlib import Path
from typing import Any

from budget.exceptions import ConfigError


def get_env(key: str) -> str:
    """Retrieve a required environment variable.

    Args:
        key: Name of the environment variable to look up.

    Returns:
        The stripped string value of the environment variable.

    Raises:
        ConfigError: If the environment variable is unset or empty.
    """
    value: str = os.environ.get(key, "").strip()
    if not value:
        raise ConfigError(
            f"Error: environment variable '{key}' is not set.\nDid you forget to run `source .env`?"
        )
    return value


def load_toml() -> dict[str, Any]:
    """Load the TOML configuration file specified by ``BUDGET_CONFIG``.

    Returns:
        A dictionary containing the parsed TOML configuration.

    Raises:
        ConfigError: If the ``BUDGET_CONFIG`` environment variable is not set.
        FileNotFoundError: If the configuration file does not exist at the
            configured path.
    """
    config_path_str: str | None = os.environ.get("BUDGET_CONFIG")
    if config_path_str is None:
        raise ConfigError("Error: BUDGET_CONFIG environment variable is not set.")
    config_path: Path = Path(config_path_str)
    if not config_path.exists():
        raise FileNotFoundError(f"Error: config file not found at {config_path}")
    with open(config_path, "rb") as f:
        res: dict = tomllib.load(f)
        return res
