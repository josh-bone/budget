"""
cache.py — Simple in-memory cache for budget data.

Avoids hitting the Sheets API on every page load.
TTL is controlled by the BUDGET_CACHE_TTL env var (seconds, default 300).
"""

import logging
import os
import threading
import time
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)

DEFAULT_TTL = 300  # 5 minutes


def _get_ttl() -> int:
    """Return the cache TTL in seconds from the environment.

    Reads ``BUDGET_CACHE_TTL`` from ``os.environ`` and falls back to
    ``DEFAULT_TTL`` if the variable is unset or not a valid integer.

    Returns:
        The cache time-to-live in seconds.
    """
    try:
        return int(os.environ.get("BUDGET_CACHE_TTL", DEFAULT_TTL))
    except ValueError:
        return DEFAULT_TTL


@dataclass
class _CacheEntry:
    data: dict
    fetched_at: float = field(default_factory=time.monotonic)

    def is_fresh(self, ttl: int) -> bool:
        """Check whether this cache entry is still within the given TTL.

        Args:
            ttl: Maximum age in seconds for the entry to be considered fresh.

        Returns:
            True if the entry's age is less than ``ttl``, False otherwise.
        """
        return (time.monotonic() - self.fetched_at) < ttl


class BudgetCache:
    def __init__(self):
        """Initialize an empty BudgetCache with a reentrant lock."""
        self._entry: _CacheEntry | None = None
        # Per-process single-flight lock. Gunicorn workers each have their own cache.
        self.lock = threading.RLock()

    def get(self) -> dict | None:
        """Return cached budget data if it exists and is still fresh.

        Returns:
            The cached budget data dictionary if present and within the TTL,
            or None otherwise.
        """
        ttl: int = _get_ttl()
        entry: _CacheEntry | None = self._entry
        if entry and entry.is_fresh(ttl):
            age = int(time.monotonic() - entry.fetched_at)
            logger.info(f"Cache hit (age {age}s, TTL {ttl}s)")
            return entry.data
        return None

    def set(self, data: dict) -> None:
        """Store budget data in the cache with the current timestamp.

        Args:
            data: The budget data dictionary to cache.
        """
        self._entry = _CacheEntry(data=data)
        logger.info(f"Cache updated with {len(data)} month(s)")

    def invalidate(self) -> None:
        """Clear the cached budget data."""
        self._entry = None
        logger.info("Cache invalidated")

    @property
    def fetched_at(self) -> float | None:
        """Return the monotonic timestamp when the current entry was fetched.

        Returns:
            The monotonic timestamp of the cached entry, or None if the cache
            is empty.
        """
        entry: _CacheEntry | None = self._entry
        return entry.fetched_at if entry else None


# Module-level singleton — shared across all requests in the process
budget_cache = BudgetCache()
