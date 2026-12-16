# vercel-dict

A `modal.Dict`-like store on Vercel primitives: Blob is the durable store, Runtime
Cache sits in front. Includes a Reflex state manager that keeps client state in Blob.

```bash
pip install vercel-dict            # Dict
pip install "vercel-dict[reflex]"  # + StateManagerVercelBlob
```

## Dict

```python
from vercel_dict import Dict

d = Dict("sessions", ttl=3600)  # name -> Blob folder vercel-dict/sessions/
d["user:1"] = {"plan": "pro"}  # JSON values, str keys
d.get("user:1"), "user:1" in d, d.pop("user:1")
```

Storage needs `BLOB_READ_WRITE_TOKEN` (or `BLOB_STORE_ID` on Vercel). For tests and
offline use set `VERCEL_DICT_LOCAL_DIR=/some/dir`. `VERCEL_DICT_CACHE=vercel|memory|off`
picks the cache (default `vercel` on Vercel, else `off`).

## Reflex state manager

```python
# app.py
from reflex.istate.manager import ...  # install the manager Reflex should use
from vercel_dict.reflex_state import StateManagerVercelBlob, blob_store_from_env
```

See `reflex_state.py` for the layout and cache rules, and the repo's `app.py` for the
wiring used by the Vercel deploy.

## Optional Mojo backend

The pure-compute core (key hashing, entry framing, newest-wins, TTL) has a Python
reference and an optional Mojo extension. `VERCEL_DICT_BACKEND=auto|mojo|python`;
`vercel_dict.BACKEND` reports what loaded. Build the extension with
`scripts/build_mojo.sh` in the repo (pinned Mojo nightly); without it everything runs
in Python.
