"""Both dict_core backends must return identical results (Mojo parity vs Python)."""

import importlib
import os
from types import ModuleType

import pytest
import vercel_dict._core as dict_core
from hypothesis import (
    given,
    strategies as st,
)
from vercel_dict._core import _pure

try:
    mojo = importlib.import_module("vercel_dict._core._dict_core_mojo")
except ImportError:
    if os.environ.get("REQUIRE_MOJO") == "1":
        raise
    mojo = None

BACKENDS = [pytest.param(_pure, id="python")]
if mojo is not None:
    BACKENDS.append(pytest.param(mojo, id="mojo"))

needs_mojo = pytest.mark.skipif(mojo is None, reason="Mojo extension not built")
ints = st.integers(0, 2**63 - 1)
texts = st.text(alphabet=st.characters(blacklist_categories=("Cs",)), max_size=200)


def path(h: str, ts: int, prefix: str = "p") -> str:
    return f"{prefix}/{h}/{ts:020d}.bin"


@pytest.mark.parametrize("impl", BACKENDS)
def test_known_vectors(impl: ModuleType) -> None:
    assert impl.hash_key("hello") == "a430d84680aabd0b"
    assert impl.hash_key("") == "cbf29ce484222325"
    assert (
        impl.blob_path("ns", "hello", 5)
        == "ns/a430d84680aabd0b/00000000000000000005.bin"
    )
    framed = impl.encode_entry(258, b"xy")
    assert framed == b"VD1\x00\x00\x00\x00\x00\x00\x00\x01\x02xy"
    assert impl.decode_entry(framed) == (258, b"xy")
    assert impl.is_expired(10, 5, 16)
    assert not impl.is_expired(10, 5, 15)
    assert not impl.is_expired(0, 0, 10**18)


@pytest.mark.parametrize("impl", BACKENDS)
def test_newest_wins_rules(impl: ModuleType) -> None:
    h1, h2 = "0" * 16, "f" * 16
    listing = [
        path(h1, 1),
        path(h1, 3),
        path(h1, 2),
        path(h2, 9),
        "junk",
        "a/b/c.bin",
        path(h1, 3, "a"),
    ]
    assert impl.newest_wins(listing) == {h1: path(h1, 3, "p"), h2: path(h2, 9)}
    assert impl.newest_wins([]) == {}


@pytest.mark.parametrize("impl", BACKENDS)
@pytest.mark.parametrize(
    "bad",
    [b"", b"VD1", b"XX1\x00" + bytes(8), b"VD1\x00\x80" + bytes(7)],
)
def test_decode_rejects_bad_frames(impl: ModuleType, bad: bytes) -> None:
    with pytest.raises(Exception):  # noqa: B017, PT011  # Mojo raises a generic error
        impl.decode_entry(bad)


@needs_mojo
@given(texts)
def test_parity_hash(key: str) -> None:
    assert mojo.hash_key(key) == _pure.hash_key(key)


@needs_mojo
@given(texts, texts, ints)
def test_parity_blob_path(prefix: str, key: str, ts: int) -> None:
    assert mojo.blob_path(prefix, key, ts) == _pure.blob_path(prefix, key, ts)


@needs_mojo
@given(ints, st.binary(max_size=300))
def test_parity_entry_roundtrip(ts: int, payload: bytes) -> None:
    framed = _pure.encode_entry(ts, payload)
    assert mojo.encode_entry(ts, payload) == framed
    assert mojo.decode_entry(framed) == _pure.decode_entry(framed) == (ts, payload)


@needs_mojo
@given(st.binary(max_size=40))
def test_parity_decode_garbage(data: bytes) -> None:
    try:
        expected = _pure.decode_entry(data)
    except ValueError:
        with pytest.raises(Exception):  # noqa: B017, PT011
            mojo.decode_entry(data)
    else:
        assert mojo.decode_entry(data) == expected


listing = st.lists(
    st.builds(
        path,
        st.sampled_from(["0" * 16, "a" * 16, "0123456789abcdef"]),
        st.integers(0, 12),
        st.sampled_from(["p", "q/r", "é"]),
    )
    | texts,
    max_size=60,
)


@needs_mojo
@given(listing)
def test_parity_newest_wins(paths: list[str]) -> None:
    assert mojo.newest_wins(paths) == _pure.newest_wins(paths)


@needs_mojo
@given(ints, ints, ints)
def test_parity_is_expired(saved: int, ttl: int, now: int) -> None:
    assert mojo.is_expired(saved, ttl, now) == _pure.is_expired(saved, ttl, now)


def test_public_api_falls_back(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VERCEL_DICT_BACKEND", "python")
    importlib.reload(dict_core)
    try:
        assert dict_core.BACKEND == "python"
        with pytest.raises(ValueError, match="saved_at_ns"):
            dict_core.blob_path("p", "k", -1)
    finally:
        monkeypatch.delenv("VERCEL_DICT_BACKEND")
        importlib.reload(dict_core)


@needs_mojo
@pytest.mark.parametrize("choice", ["auto", "mojo"])
def test_selection_policy(monkeypatch: pytest.MonkeyPatch, choice: str) -> None:
    monkeypatch.setenv("VERCEL_DICT_BACKEND", choice)
    importlib.reload(dict_core)
    try:
        assert dict_core.BACKEND == "mojo"
        wins = dict_core.MOJO_WINS if choice == "auto" else set(dict_core.FUNCTIONS)
        assert {k for k, v in dict_core.IMPLEMENTATION.items() if v == "mojo"} == wins
        assert dict_core.decode_entry(dict_core.encode_entry(7, b"x")) == (7, b"x")
        assert dict_core.hash_key("hello") == "a430d84680aabd0b"
    finally:
        monkeypatch.delenv("VERCEL_DICT_BACKEND")
        importlib.reload(dict_core)
