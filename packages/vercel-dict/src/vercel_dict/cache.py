"""Best-effort caches for vercel-dict: Vercel Runtime Cache and in-memory."""

import json
import os
import time
from typing import Any, Protocol

CACHE_TAG = "vercel-dict"


class Cache(Protocol):
    """A best-effort cache of JSON values. It may forget anything at any time."""

    def get(self, key: str) -> dict[str, Any] | None:
        """Return the cached value, or None on a miss."""
        ...

    def set(self, key: str, value: dict[str, Any], ttl: int) -> None:
        """Store ``value`` for ``ttl`` seconds."""
        ...

    def delete(self, key: str) -> None:
        """Remove ``key``."""
        ...


class MemoryCache:
    """``Cache`` in process memory, JSON round-tripped. Tests and offline."""

    def __init__(self) -> None:
        """Start empty."""
        self.entries: dict[str, tuple[float, str]] = {}
        self.calls: list[str] = []

    def get(self, key: str) -> dict[str, Any] | None:
        """Read an entry unless it expired."""
        self.calls.append("get")
        entry = self.entries.get(key)
        if entry is None or entry[0] < time.time():
            return None
        return json.loads(entry[1])

    def set(self, key: str, value: dict[str, Any], ttl: int) -> None:
        """Write an entry."""
        self.calls.append("set")
        self.entries[key] = (time.time() + ttl, json.dumps(value))

    def delete(self, key: str) -> None:
        """Remove an entry."""
        self.calls.append("delete")
        self.entries.pop(key, None)


class VercelRuntimeCache:
    """``Cache`` on Vercel Runtime Cache (strict: no private in-memory fallback)."""

    def __init__(self) -> None:
        """Create the cache handle."""
        from vercel.cache import RuntimeCache  # noqa: PLC0415  # optional dep

        self._cache = RuntimeCache(strict=True)

    def get(self, key: str) -> dict[str, Any] | None:
        """Read an entry."""
        value = self._cache.get(key)
        return value if isinstance(value, dict) else None

    def set(self, key: str, value: dict[str, Any], ttl: int) -> None:
        """Write an entry with a TTL and the flush tag."""
        self._cache.set(key, value, {"ttl": ttl, "tags": [CACHE_TAG]})

    def delete(self, key: str) -> None:
        """Remove an entry."""
        self._cache.delete(key)


def cache_from_env() -> Cache | None:
    """Pick a cache from ``VERCEL_DICT_CACHE`` (``vercel``, ``memory`` or ``off``).

    Defaults to ``vercel`` on Vercel (``VERCEL`` set) and ``off`` elsewhere.
    """
    mode = os.environ.get("VERCEL_DICT_CACHE") or (
        "vercel" if os.environ.get("VERCEL") else "off"
    )
    if mode == "vercel":
        return VercelRuntimeCache()
    if mode == "memory":
        return MemoryCache()
    if mode == "off":
        return None
    msg = f"VERCEL_DICT_CACHE must be 'vercel', 'memory' or 'off', got {mode!r}"
    raise ValueError(msg)
