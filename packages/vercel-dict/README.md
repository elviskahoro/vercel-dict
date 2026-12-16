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

## How `Dict` and the Reflex state manager relate

Two features, one toolbox. They share code but **not** data.

```text
        Dict                         StateManagerVercelBlob (Reflex)
   (your app's data)                    (Reflex client state)
          \                                     /
           \        both are built on          /
            v                                  v
   +-------------------------------------------------------+
   |  stores.py  BlobStore: Vercel Blob / local directory   |
   |  cache.py   Runtime Cache wrapper (best effort)        |
   +-------------------------------------------------------+
```

**Shared (one copy of the code):** the Blob store classes (`VercelBlobStore`,
`DirectoryBlobStore`) and the Runtime Cache wrapper. A fix there helps both.

**Not shared (each decides its own layout):**

| | `Dict` | `StateManagerVercelBlob` |
| --- | --- | --- |
| Stores | your key/value data | Reflex client state |
| Blob names | `vercel-dict/<dict>/<key hash>/<time>.bin` | `reflex-state/<client>/<state>/<time_ns>.pkl` |
| Value format | JSON (no pickle) | pickle (Reflex's own format) |
| Cache entry | one per key | one per client: a snapshot of all its states |
| Env switches | `VERCEL_DICT_CACHE`, `VERCEL_DICT_LOCAL_DIR` | `REFLEX_RUNTIME_CACHE`, `REFLEX_BLOB_LOCAL_DIR` |

Why the state manager is not built on `Dict` keys: a Reflex client has many substates.
One `Dict` key per substate would mean one lookup each on a cold load; the per-client
snapshot loads them all with one cache read. Reflex state is also pickle, while `Dict`
values are JSON on purpose (unpickling untrusted bytes runs code).

Practical consequences:

- They never touch each other's blobs, so you can use both in one app and one store.
- Keep the store private: `reflex-state/` holds pickles.
- Changing the `Dict` layout never affects stored Reflex state, and vice versa.

## Optional Mojo backend

The pure-compute core (key hashing, entry framing, newest-wins, TTL) has a Python
reference and an optional Mojo extension. `VERCEL_DICT_BACKEND=auto|mojo|python`;
`vercel_dict.BACKEND` reports what loaded. Build the extension with
`scripts/build_mojo.sh` in the repo (pinned Mojo nightly); without it everything runs
in Python.
