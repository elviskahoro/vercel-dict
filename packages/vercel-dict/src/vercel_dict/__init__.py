"""vercel-dict: a modal.Dict-like store on Vercel Blob + Runtime Cache.

``vercel_dict.reflex_state`` (the Reflex state manager) needs the ``reflex`` extra and
is imported explicitly, never from here.

``Dict`` and the Reflex state manager share the stores and cache classes below but not
data: different blob names, value formats and cache entries (see the README).
"""

from ._core import BACKEND, IMPLEMENTATION
from .cache import Cache, MemoryCache, VercelRuntimeCache, cache_from_env
from .dict import Dict
from .stores import (
    BlobInfo,
    BlobStore,
    DirectoryBlobStore,
    VercelBlobStore,
    store_from_env,
)

__all__ = [
    "BACKEND",
    "IMPLEMENTATION",
    "BlobInfo",
    "BlobStore",
    "Cache",
    "Dict",
    "DirectoryBlobStore",
    "MemoryCache",
    "VercelBlobStore",
    "VercelRuntimeCache",
    "cache_from_env",
    "store_from_env",
]
