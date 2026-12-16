"""Pure-compute core of vercel-dict with a Mojo backend and a Python fallback.

``VERCEL_DICT_BACKEND`` selects the backend: ``auto`` (default: Mojo for the functions
where it measured faster, Python for the rest, and Python for everything when the
extension is missing), ``mojo`` (every function in Mojo; fail loudly if unavailable) or
``python``. ``BACKEND`` reports the module loaded and ``IMPLEMENTATION`` maps each
function to the backend it uses. Benchmarks (docs/mojo-spike.md): Mojo wins on hashing
and listing resolution, ties on decoding, and loses on encoding and TTL checks, where
the interop cost exceeds the work. Mojo cannot call the Vercel SDK, so Blob and
Runtime Cache I/O stay in Python; only these pure functions have two implementations.
"""

import os
from types import ModuleType

from . import _pure

INT63_MAX = _pure.INT63_MAX


# Functions where Mojo beat Python in scripts/bench_dict_core.py.
MOJO_WINS = frozenset({"hash_key", "blob_path", "decode_entry", "newest_wins"})
FUNCTIONS = (
    "hash_key",
    "blob_path",
    "encode_entry",
    "decode_entry",
    "newest_wins",
    "is_expired",
)


def _load() -> tuple[str, ModuleType, str]:
    choice = os.environ.get("VERCEL_DICT_BACKEND", "auto").lower()
    if choice not in {"auto", "mojo", "python"}:
        msg = f"VERCEL_DICT_BACKEND must be auto, mojo or python, not {choice!r}"
        raise ValueError(msg)
    if choice != "python":
        try:
            from . import _dict_core_mojo  # noqa: PLC0415  # optional compiled backend
        except ImportError:
            if choice == "mojo":
                raise
        else:
            return "mojo", _dict_core_mojo, choice
    return "python", _pure, choice


BACKEND, _mojo, _choice = _load()
IMPLEMENTATION = {
    name: "mojo"
    if BACKEND == "mojo" and (_choice == "mojo" or name in MOJO_WINS)
    else "python"
    for name in FUNCTIONS
}
_impl = {name: _mojo if IMPLEMENTATION[name] == "mojo" else _pure for name in FUNCTIONS}


def _check_int(name: str, value: int) -> None:
    if type(value) is not int or not 0 <= value <= INT63_MAX:
        msg = f"{name} must be an int in [0, 2**63 - 1]"
        raise ValueError(msg)


def hash_key(key: str) -> str:
    """FNV-1a 64-bit of the key as 16 lowercase hex digits."""
    return _impl["hash_key"].hash_key(key)


def blob_path(prefix: str, key: str, saved_at_ns: int) -> str:
    """Immutable blob name ``<prefix>/<key hash>/<saved_at_ns:020d>.bin``."""
    _check_int("saved_at_ns", saved_at_ns)
    return _impl["blob_path"].blob_path(prefix, key, saved_at_ns)


def encode_entry(saved_at_ns: int, payload: bytes) -> bytes:
    """Frame a payload with a magic and its saved_at timestamp."""
    _check_int("saved_at_ns", saved_at_ns)
    if type(payload) is not bytes:
        msg = "payload must be bytes"
        raise TypeError(msg)
    return _impl["encode_entry"].encode_entry(saved_at_ns, payload)


def decode_entry(data: bytes) -> tuple[int, bytes]:
    """Inverse of ``encode_entry``; raises ValueError on a bad frame."""
    if type(data) is not bytes:
        msg = "data must be bytes"
        raise TypeError(msg)
    try:
        return _impl["decode_entry"].decode_entry(data)
    except ValueError:
        raise
    except Exception as exc:  # Mojo errors surface as a generic exception
        raise ValueError(str(exc)) from exc


def newest_wins(paths: list[str]) -> dict[str, str]:
    """Map each key hash to its newest blob path in a listing."""
    return _impl["newest_wins"].newest_wins(paths)


def is_expired(saved_at_ns: int, ttl_ns: int, now_ns: int) -> bool:
    """True when a positive TTL has strictly elapsed since saved_at."""
    _check_int("saved_at_ns", saved_at_ns)
    _check_int("ttl_ns", ttl_ns)
    _check_int("now_ns", now_ns)
    return _impl["is_expired"].is_expired(saved_at_ns, ttl_ns, now_ns)
