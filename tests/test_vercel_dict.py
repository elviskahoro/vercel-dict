"""vercel_dict.Dict on a directory store: behaviour, caching and TTL."""

import time
from pathlib import Path

import pytest
import vercel_dict._core as dict_core
from vercel_dict import Dict, DirectoryBlobStore, MemoryCache, cache_from_env


@pytest.fixture
def store(tmp_path: Path) -> DirectoryBlobStore:
    return DirectoryBlobStore(tmp_path)


def make(store: DirectoryBlobStore, **kwargs: object) -> Dict:
    kwargs.setdefault("cache", None)
    return Dict("t", store=store, **kwargs)  # type: ignore[arg-type]


def test_put_get_roundtrip(store: DirectoryBlobStore) -> None:
    d = make(store)
    d["a"] = {"x": [1, 2, {"y": None}]}
    d.put("b", "text")
    assert d["a"] == {"x": [1, 2, {"y": None}]}
    assert d.get("b") == "text"
    assert d.get("missing", 5) == 5
    assert "a" in d
    assert "zzz" not in d
    assert len(d) == 2
    assert sorted(d.keys()) == ["a", "b"]
    assert dict(d.items()) == {"a": {"x": [1, 2, {"y": None}]}, "b": "text"}


def test_overwrite_newest_wins_and_old_versions_are_reclaimed(
    store: DirectoryBlobStore,
) -> None:
    d = make(store)
    for i in range(3):
        d["k"] = i
    key_hash = dict_core.hash_key("k")
    assert len(store.list(f"vercel-dict/t/{key_hash}/")) == 3
    assert d["k"] == 2
    assert len(store.list(f"vercel-dict/t/{key_hash}/")) == 1


def test_delete_and_pop(store: DirectoryBlobStore) -> None:
    d = make(store)
    d["a"] = 1
    assert d.pop("a") == 1
    assert "a" not in d
    assert d.pop("a", "dflt") == "dflt"
    with pytest.raises(KeyError):
        d.pop("a")
    d["b"] = 2
    del d["b"]
    with pytest.raises(KeyError):
        d["b"]
    with pytest.raises(KeyError):
        del d["b"]


def test_clear_and_isolated_names(store: DirectoryBlobStore) -> None:
    one, two = Dict("one", store=store, cache=None), Dict("two", store=store)
    one["k"], two["k"] = 1, 2
    one.clear()
    assert len(one) == 0
    assert two["k"] == 2


def test_ttl_expiry_default_and_per_put(
    store: DirectoryBlobStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    d = make(store, ttl=10)
    d["short"] = 1
    d.put("long", 2, ttl=1000)
    d.put("forever", 3, ttl=0)
    real = time.time_ns
    monkeypatch.setattr(time, "time_ns", lambda: real() + 11 * 1_000_000_000)
    assert d.get("short") is None
    assert d["long"] == 2
    assert d["forever"] == 3
    assert sorted(d.keys()) == ["forever", "long"]
    # the expired blob was reclaimed on read
    assert store.list(f"vercel-dict/t/{dict_core.hash_key('short')}/") == []


def test_cache_serves_reads_without_blob_calls(store: DirectoryBlobStore) -> None:
    cache = MemoryCache()
    d = Dict("t", store=store, cache=cache)
    d["k"] = {"v": 1}
    store.calls.clear()
    assert d["k"] == {"v": 1}
    assert store.calls == []  # warm read: no Blob operations at all
    cache.entries.clear()  # evicted: falls back to Blob and refills
    assert d["k"] == {"v": 1}
    assert "get" in store.calls
    store.calls.clear()
    assert d["k"] == {"v": 1}
    assert store.calls == []


def test_cache_failure_falls_back_to_blob(store: DirectoryBlobStore) -> None:
    class Broken(MemoryCache):
        def get(self, key: str) -> None:  # noqa: ARG002  # overrides Cache.get
            msg = "down"
            raise RuntimeError(msg)

        def set(self, key: str, value: dict, ttl: int) -> None:  # noqa: ARG002  # overrides Cache.set
            msg = "down"
            raise RuntimeError(msg)

    d = Dict("t", store=store, cache=Broken())
    d["k"] = 1
    assert d["k"] == 1


def test_delete_invalidates_cache(store: DirectoryBlobStore) -> None:
    d = Dict("t", store=store, cache=MemoryCache())
    d["k"] = 1
    d.pop("k")
    assert d.get("k") is None


def test_validation(store: DirectoryBlobStore) -> None:
    with pytest.raises(ValueError, match="name"):
        Dict("bad/name", store=store)
    with pytest.raises(TypeError):
        make(store).put(1, "x")  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="JSON"):
        make(store).put("k", object())


def test_cache_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.delenv("VERCEL_DICT_CACHE", raising=False)
    assert cache_from_env() is None
    monkeypatch.setenv("VERCEL_DICT_CACHE", "memory")
    assert isinstance(cache_from_env(), MemoryCache)
    monkeypatch.setenv("VERCEL_DICT_CACHE", "nope")
    with pytest.raises(ValueError, match="VERCEL_DICT_CACHE"):
        cache_from_env()
