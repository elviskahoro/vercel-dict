"""Pure-Python backend: the reference behaviour the Mojo backend must match exactly."""

import re

MAGIC = b"VD1\x00"
HEADER_LEN = 12
_SIGN_BIT = 0x80
INT63_MAX = (1 << 63) - 1
_FNV_OFFSET = 14695981039346656037
_FNV_PRIME = 1099511628211
_TAIL = re.compile(rb"/([0-9a-f]{16})/([0-9]{20})\.bin\Z")


def hash_key(key: str) -> str:
    """FNV-1a 64-bit of the UTF-8 key as 16 lowercase hex digits."""
    h = _FNV_OFFSET
    for b in key.encode("utf-8"):
        h = ((h ^ b) * _FNV_PRIME) & 0xFFFFFFFFFFFFFFFF
    return f"{h:016x}"


def blob_path(prefix: str, key: str, saved_at_ns: int) -> str:
    """Immutable blob name: ``<prefix>/<key hash>/<saved_at_ns, 20 digits>.bin``."""
    return f"{prefix}/{hash_key(key)}/{saved_at_ns:020d}.bin"


def encode_entry(saved_at_ns: int, payload: bytes) -> bytes:
    """Frame a payload: 4-byte magic, 8-byte big-endian saved_at, then the payload."""
    return MAGIC + saved_at_ns.to_bytes(8, "big") + payload


def decode_entry(data: bytes) -> tuple[int, bytes]:
    """Split a framed entry into ``(saved_at_ns, payload)``."""
    if len(data) < HEADER_LEN or data[:4] != MAGIC:
        msg = "invalid entry"
        raise ValueError(msg)
    if data[4] >= _SIGN_BIT:
        msg = "saved_at out of range"
        raise ValueError(msg)
    return int.from_bytes(data[4:HEADER_LEN], "big"), data[HEADER_LEN:]


def newest_wins(paths: list[str]) -> dict[str, str]:
    """Map each key hash to its newest path; malformed paths are ignored.

    Newest is the greatest 20-digit timestamp; equal timestamps pick the greater path.
    """
    best: dict[str, tuple[bytes, str]] = {}
    for path in paths:
        m = _TAIL.search(path.encode("utf-8"))
        if m is None:
            continue
        key_hash = m.group(1).decode()
        cand = (m.group(2), path)
        cur = best.get(key_hash)
        if cur is None or cand[0] > cur[0] or (cand[0] == cur[0] and cand[1] > cur[1]):
            best[key_hash] = cand
    return {k: v[1] for k, v in best.items()}


def is_expired(saved_at_ns: int, ttl_ns: int, now_ns: int) -> bool:
    """True when a positive TTL has strictly elapsed; ``ttl_ns <= 0`` never expires."""
    return ttl_ns > 0 and now_ns - saved_at_ns > ttl_ns
