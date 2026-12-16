"""Blob stores for vercel-dict: Vercel Blob, a local directory, and the protocol."""

import dataclasses
import os
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, Protocol, cast


@dataclasses.dataclass(frozen=True)
class BlobInfo:
    """One stored blob, as listed."""

    pathname: str
    uploaded_at: datetime


class BlobStore(Protocol):
    """The four blocking blob operations the Dict needs."""

    def put(self, pathname: str, data: bytes) -> None:
        """Store ``data`` at a new ``pathname``."""
        ...

    def get(self, pathname: str) -> bytes | None:
        """Return the bytes at ``pathname``, or None if it does not exist."""
        ...

    def list(self, prefix: str) -> list[BlobInfo]:
        """List blobs whose pathname starts with ``prefix``."""
        ...

    def delete(self, pathnames: Iterable[str]) -> None:
        """Delete blobs; deleting a missing blob is not an error."""
        ...


class VercelBlobStore:
    """``BlobStore`` on the Vercel Blob Python SDK (synchronous API)."""

    def __init__(self, access: Literal["private", "public"] = "private") -> None:
        """Create the store handle."""
        from vercel.blob import sync as blob  # noqa: PLC0415  # optional dep

        self._blob = blob
        self._access = access

    def put(self, pathname: str, data: bytes) -> None:
        """Upload a new immutable blob."""
        self._blob.put_blob(
            pathname,
            data,
            access=self._access,
            content_type="application/octet-stream",
        )

    def get(self, pathname: str) -> bytes | None:
        """Download a blob, or None if missing."""
        try:
            return self._blob.get_blob(pathname, access=self._access).body
        except self._blob.BlobNotFoundError:
            return None

    def list(self, prefix: str) -> list[BlobInfo]:
        """List blobs under ``prefix``."""
        return [
            BlobInfo(item.pathname, item.uploaded_at)
            for item in self._blob.query_blobs(prefix=prefix)
        ]

    def delete(self, pathnames: Iterable[str]) -> None:
        """Delete blobs in batches of up to 1,000 (the SDK limit)."""
        names = list(pathnames)
        for start in range(0, len(names), 1000):
            self._blob.delete_blob(names[start : start + 1000])


class DirectoryBlobStore:
    """``BlobStore`` on a local directory, for tests and offline development."""

    def __init__(self, root: str | Path) -> None:
        """Use ``root`` as the store."""
        self._root = Path(root)
        self.calls: list[str] = []

    def put(self, pathname: str, data: bytes) -> None:
        """Write a new file."""
        self.calls.append("put")
        path = self._root / pathname
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def get(self, pathname: str) -> bytes | None:
        """Read a file, or None if missing."""
        self.calls.append("get")
        path = self._root / pathname
        return path.read_bytes() if path.is_file() else None

    def list(self, prefix: str) -> list[BlobInfo]:
        """List files under ``prefix``."""
        self.calls.append("list")
        return [
            BlobInfo(
                path.relative_to(self._root).as_posix(),
                datetime.fromtimestamp(path.stat().st_mtime, tz=UTC),
            )
            for path in sorted(self._root.rglob("*"))
            if path.is_file()
            and path.relative_to(self._root).as_posix().startswith(prefix)
        ]

    def delete(self, pathnames: Iterable[str]) -> None:
        """Delete files, ignoring missing ones."""
        self.calls.append("delete")
        for pathname in pathnames:
            (self._root / pathname).unlink(missing_ok=True)


def store_from_env() -> BlobStore:
    """Pick a store from the environment.

    ``VERCEL_DICT_LOCAL_DIR`` (or the legacy ``REFLEX_BLOB_LOCAL_DIR``) selects the
    directory store (tests, offline). Otherwise
    Vercel Blob is used when ``BLOB_STORE_ID`` or ``BLOB_READ_WRITE_TOKEN`` is set;
    ``BLOB_ACCESS`` ("private" by default) must match the store's access mode.
    """
    local_dir = os.environ.get("VERCEL_DICT_LOCAL_DIR") or os.environ.get(
        "REFLEX_BLOB_LOCAL_DIR",
    )
    if local_dir:
        return DirectoryBlobStore(local_dir)
    if os.environ.get("BLOB_STORE_ID") or os.environ.get("BLOB_READ_WRITE_TOKEN"):
        access = os.environ.get("BLOB_ACCESS", "private")
        if access not in ("private", "public"):
            msg = f"BLOB_ACCESS must be 'private' or 'public', got {access!r}"
            raise ValueError(msg)
        return VercelBlobStore(cast("Literal['private', 'public']", access))
    msg = (
        "No Blob store: set VERCEL_DICT_LOCAL_DIR, BLOB_STORE_ID "
        "or BLOB_READ_WRITE_TOKEN"
    )
    raise RuntimeError(msg)
