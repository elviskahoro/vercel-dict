"""A ``modal.Dict``-like store on Vercel primitives: Blob (durable) + Runtime Cache.

Layout. Every ``put`` writes a new immutable blob
``vercel-dict/<name>/<key hash>/<saved_at_ns>.bin`` holding a framed entry
(``dict_core.encode_entry``) whose payload is JSON ``{"key", "value", "ttl_ns"}``.
Blob reads go through a CDN and overwrites can be served stale, so versions are never
overwritten; a read lists the key's folder and takes the newest
(``dict_core.newest_wins``). Older versions are deleted lazily on read.

Runtime Cache (optional, best effort) holds the newest entry per key for ``cache_ttl``
seconds so a warm read makes no Blob calls. Blob is the only source of truth; a cache
error or miss just means "ask Blob". A write on another instance can leave a cached
value stale for up to ``cache_ttl``.

Values must be JSON-serializable (no pickle: the store may be shared, and unpickling
untrusted bytes executes code). Keys are strings. Two keys with the same 64-bit hash
would shadow each other; that is not handled.

The pure-compute pieces live in ``dict_core`` (Mojo when built, Python otherwise).
"""

import base64
import json
import logging
import re
import time
from collections.abc import Iterator
from typing import Any

from . import _core as dict_core
from .cache import Cache, cache_from_env
from .stores import BlobStore, store_from_env

logger = logging.getLogger(__name__)

PREFIX = "vercel-dict"
_NAME = re.compile(r"[A-Za-z0-9._-]{1,64}\Z")
_MAX_CACHE_BYTES = 1_500_000  # Runtime Cache drops items over 2 MB; stay under
_NS_PER_S = 1_000_000_000
_MISSING = object()


class Dict:
    """A persistent string-keyed dict of JSON values (``modal.Dict``-like)."""

    def __init__(
        self,
        name: str,
        *,
        store: BlobStore | None = None,
        cache: Cache | None = None,
        ttl: float | None = None,
        cache_ttl: int = 30,
    ) -> None:
        """Open the dict ``name``.

        ``store`` and ``cache`` default to the environment (``store_from_env`` and
        ``cache_from_env``; ``VERCEL_DICT_CACHE=off`` disables the cache). ``ttl``
        (seconds) is the default entry lifetime; ``None`` keeps entries until deleted.
        """
        if not _NAME.match(name):
            msg = f"name must match {_NAME.pattern}, got {name!r}"
            raise ValueError(msg)
        self.name = name
        self._store = store if store is not None else store_from_env()
        self._cache = cache if cache is not None else cache_from_env()
        self._ttl = ttl
        self._cache_ttl = cache_ttl
        self._prefix = f"{PREFIX}/{name}"
        self._last_ns = 0

    @classmethod
    def from_name(cls, name: str, **kwargs: Any) -> "Dict":  # noqa: ANN401
        """Open the dict ``name`` (``modal.Dict.from_name`` spelling)."""
        return cls(name, **kwargs)

    # -- internals ---------------------------------------------------------------

    def _now_ns(self) -> int:
        """A strictly increasing nanosecond timestamp for this instance."""
        self._last_ns = max(time.time_ns(), self._last_ns + 1)
        return self._last_ns

    def _cache_key(self, key_hash: str) -> str:
        return f"{self._prefix}/{key_hash}"

    def _cache_get(self, key_hash: str) -> tuple[str, bytes] | None:
        if self._cache is None:
            return None
        try:
            value = self._cache.get(self._cache_key(key_hash))
            if value and value.get("v") == 1:
                return value["path"], base64.b64decode(value["data"])
        except Exception:  # best effort: any cache failure is a miss
            logger.debug("Runtime Cache read failed", exc_info=True)
        return None

    def _cache_set(self, key_hash: str, path: str, data: bytes) -> None:
        if self._cache is None or len(data) > _MAX_CACHE_BYTES * 3 // 4:
            return
        value = {"v": 1, "path": path, "data": base64.b64encode(data).decode()}
        try:
            self._cache.set(self._cache_key(key_hash), value, self._cache_ttl)
        except Exception:  # best effort
            logger.debug("Runtime Cache write failed", exc_info=True)

    def _cache_delete(self, key_hash: str) -> None:
        if self._cache is None:
            return
        try:
            self._cache.delete(self._cache_key(key_hash))
        except Exception:  # best effort
            logger.debug("Runtime Cache delete failed", exc_info=True)

    def _decode(self, data: bytes) -> tuple[int, dict[str, Any]] | None:
        """Frame + payload -> (saved_at_ns, payload), or None if unreadable/expired."""
        try:
            saved_at, raw = dict_core.decode_entry(data)
            payload = json.loads(raw)
        except ValueError:
            logger.warning("Unreadable entry in dict %r", self.name)
            return None
        ttl_ns = payload.get("ttl_ns") or 0
        if dict_core.is_expired(saved_at, ttl_ns, time.time_ns()):
            return None
        return saved_at, payload

    def _versions(self, key_hash: str) -> list[str]:
        """Pathnames of every stored version of one key."""
        return [
            blob.pathname for blob in self._store.list(f"{self._prefix}/{key_hash}/")
        ]

    def _load(self, key: str) -> dict[str, Any] | None:
        """The live payload for ``key``, or None."""
        key_hash = dict_core.hash_key(key)
        cached = self._cache_get(key_hash)
        if cached is not None:
            decoded = self._decode(cached[1])
            if decoded is not None and decoded[1].get("key") == key:
                return decoded[1]
            self._cache_delete(key_hash)
        paths = self._versions(key_hash)
        newest = dict_core.newest_wins(paths).get(key_hash)
        if newest is None:
            return None
        data = self._store.get(newest)
        stale = [p for p in paths if p != newest]
        if stale:  # lazily drop superseded versions
            self._store.delete(stale)
        if data is None:
            return None
        decoded = self._decode(data)
        if decoded is None or decoded[1].get("key") != key:
            if decoded is None:  # expired or corrupt: reclaim it
                self._store.delete([newest])
            return None
        self._cache_set(key_hash, newest, data)
        return decoded[1]

    def _entries(self) -> Iterator[tuple[str, Any]]:
        """Every live ``(key, value)``; expired entries are skipped and reclaimed."""
        paths = [b.pathname for b in self._store.list(f"{self._prefix}/")]
        for key_hash, path in dict_core.newest_wins(paths).items():
            data = self._store.get(path)
            decoded = None if data is None else self._decode(data)
            if decoded is None:
                self._store.delete(self._versions(key_hash))
                continue
            yield decoded[1]["key"], decoded[1]["value"]

    # -- public API --------------------------------------------------------------

    def put(self, key: str, value: Any, *, ttl: float | None = None) -> None:  # noqa: ANN401
        """Store ``value`` under ``key``; ``ttl`` (seconds) overrides the default."""
        if not isinstance(key, str):
            msg = "keys must be str"
            raise TypeError(msg)
        life = self._ttl if ttl is None else ttl
        payload = json.dumps(
            {
                "key": key,
                "value": value,
                "ttl_ns": None if life is None else int(life * _NS_PER_S),
            },
            separators=(",", ":"),
        ).encode()
        saved_at = self._now_ns()
        data = dict_core.encode_entry(saved_at, payload)
        path = dict_core.blob_path(self._prefix, key, saved_at)
        self._store.put(path, data)
        key_hash = dict_core.hash_key(key)
        self._cache_set(key_hash, path, data)

    def get(self, key: str, default: Any = None) -> Any:  # noqa: ANN401
        """Return the value for ``key``, or ``default``."""
        payload = self._load(key)
        return default if payload is None else payload["value"]

    def pop(self, key: str, default: Any = _MISSING) -> Any:  # noqa: ANN401
        """Remove ``key``, returning its value; ``KeyError`` if absent, no default."""
        payload = self._load(key)
        key_hash = dict_core.hash_key(key)
        self._store.delete(self._versions(key_hash))
        self._cache_delete(key_hash)
        if payload is not None:
            return payload["value"]
        if default is _MISSING:
            raise KeyError(key)
        return default

    def contains(self, key: str) -> bool:
        """Whether ``key`` is present and not expired."""
        return self._load(key) is not None

    def keys(self) -> list[str]:
        """All live keys."""
        return [key for key, _ in self._entries()]

    def values(self) -> list[Any]:
        """All live values."""
        return [value for _, value in self._entries()]

    def items(self) -> list[tuple[str, Any]]:
        """All live ``(key, value)`` pairs."""
        return list(self._entries())

    def clear(self) -> None:
        """Delete every entry."""
        blobs = self._store.list(f"{self._prefix}/")
        self._store.delete([b.pathname for b in blobs])
        for key_hash in {p.pathname.rsplit("/", 2)[-2] for p in blobs}:
            self._cache_delete(key_hash)

    def __getitem__(self, key: str) -> Any:  # noqa: ANN401
        """``d[key]``; ``KeyError`` if absent."""
        payload = self._load(key)
        if payload is None:
            raise KeyError(key)
        return payload["value"]

    def __setitem__(self, key: str, value: Any) -> None:  # noqa: ANN401
        """``d[key] = value``."""
        self.put(key, value)

    def __delitem__(self, key: str) -> None:
        """``del d[key]``; ``KeyError`` if absent."""
        self.pop(key)

    def __contains__(self, key: object) -> bool:
        """``key in d``."""
        return isinstance(key, str) and self.contains(key)

    def __len__(self) -> int:
        """Number of live entries."""
        return sum(1 for _ in self._entries())

    def __iter__(self) -> Iterator[str]:
        """Iterate live keys."""
        return iter(self.keys())
