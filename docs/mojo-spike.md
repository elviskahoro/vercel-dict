# Mojo extension spike (issue #3): interim results

Status: **done for the probe**, with the gaps listed at the end. Decision: **Go** (owner's call: maximize Mojo). The data supports Optional, see below.

## Verified in RWX (`.rwx/mojo-spike.yml`, Ubuntu 24.04, x86_64)

- Install: `pip install mojo` gives Mojo 1.2.0 (2016d0cd) with CPython 3.12.3.
  The wheel is tagged `manylinux_2_34_x86_64`, so the build host needs glibc >= 2.34.
- Build: `mojo build mojo_probe.mojo --emit shared-lib -o mojo_probe.so` takes
  about 3 s. The `.so` is 170 KB.
- Import and call from CPython: `add(2, 3)` returned `5` and `fnv1a('hello')`
  returned `0xa430d84680aabd0b`.
- Fallback: with the `.so` removed, `spikes/mojo/fallback.py` reports
  `python` and returns the same hash.

### Shared-library dependencies of the `.so`

- NEEDED: `libKGENCompilerRTShared.so`, `libc.so.6`. Via `ldd` it also pulls in
  `libm`, `libstdc++`, `libMSupportGlobals.so`, `libAsyncRTRuntimeGlobals.so`
  and `libgcc_s`.
- The RUNPATH points at the build venv's `site-packages/modular/lib`. The
  three `lib*Globals/CompilerRT*.so` files come from the `mojo-compiler` wheel
  and must be bundled next to the `.so` with the RUNPATH rewritten
  (`patchelf --set-rpath '$ORIGIN'`) or `LD_LIBRARY_PATH` set.
- Highest glibc symbol needed is `GLIBC_2.34`. Vercel's runtime has to be at
  least that, which is unconfirmed.

### Mojo 1.2.0 syntax gotchas (the older docs do not apply)

- `fn` is removed; use `def`.
- Stdlib imports are `from std.python import ...`, not `from python import ...`.
- Export is `@export("PyInit_<mod>")` plus an `abi("C")` effect after the
  parameter list: `def PyInit_x() abi("C") -> PythonObject`.
- Web search was unavailable (Exa out of credits), so these came from compiler
  errors, not docs.

## Vercel probe (project `vercel-dict`, preview deployments)

Probe source was under `spikes/mojo/` and has been removed; see commit history
on PR #4 / branch `mojo-spike`.

- Function runtime: Amazon Linux 2023, glibc 2.34, CPython 3.12.16, x86_64.
  Exactly meets the `GLIBC_2.34` floor, so there is no headroom.
- Project must have framework preset `fastapi`. With no preset, Vercel treated
  the app as static and skipped `[tool.vercel.scripts] build`.
- **Route B (prebuilt):** works. The `.so` plus three Mojo runtime libs, rebuilt
  in RWX with `patchelf --set-rpath '$ORIGIN'`, total 2.2 MB. Imports in a fresh
  interpreter in about 33-42 ms.
- **Route A (build-time):** works after a fix. The 2-core, 8 GB build machine ran
  `pip install mojo` plus `mojo build` plus the patchelf step in about 19 s of a
  ~24 s build. Without the patchelf step, import failed at runtime with
  `libKGENCompilerRTShared.so: cannot open shared object file`, because the
  RUNPATH points at the build venv. Import time is about 34 ms.
- `Failed to initialize Crashpad` appears in the build log and is harmless.
- Bundler: `includeFiles` is needed to ship the non-Python `.so` files. Size is
  tiny against the Function limit.

## Benchmark (on the Function, `fnv1a` only, mojo vs pure Python per call)

| key size | mojo | python | speedup |
| --- | --- | --- | --- |
| 16 B | 0.2 us | 1.8 us | 6-9x |
| 256 B | 0.6-0.9 us | 24 us | 29-41x |
| 4 KB | 5.5 us | 400 us | 71-73x |
| 64 KB | 84-150 us | 6.2-7.8 ms | 52-74x |

Cold start: importing the extension adds about 33-42 ms.

## Decision: Go (Mojo core, Python fallback)

The owner wants as much Mojo as practical, so Mojo is the default and pure
Python is the fallback when the extension is missing or fails to import. The
spike data alone would have supported Optional: per-call gains are microseconds
against tens of ms of Blob I/O. Accepted costs: ~35-40 ms cold-start import,
2.2 MB bundle, ~20 s build step, no glibc headroom (2.34), and a Mojo API that
is still moving (pin the version).

Mojo can't call the Vercel SDK, so Blob and Runtime Cache I/O stay in Python.

## Gaps

- Only `fnv1a` was benchmarked. The other three candidates (entry encode/decode,
  newest-wins resolution, TTL checks) were not implemented in Mojo.
- Cold start was measured as import time in a warm Function, not as full
  cold-start latency.
- Mojo version and syntax were found from compiler errors and installed
  package contents, not the docs (web search was unavailable).

## Implementation (issues #5-#11): `packages/vercel-dict/src/vercel_dict/_core/`

Six pure functions with a Python reference (`_pure.py`) and a Mojo extension
(`_core/mojo/dict_core_mojo.mojo`): `hash_key`, `blob_path`, `encode_entry`,
`decode_entry`, `newest_wins`, `is_expired`. `VERCEL_DICT_BACKEND=auto|mojo|python`
picks the backend; `auto` uses Mojo only for functions where it measured faster.
Parity is tested with hypothesis (`tests/test_dict_core.py`, run with the
extension built via `.rwx/mojo-core.yml`; `REQUIRE_MOJO=1` makes a missing
extension a failure). Without the `.so` the same tests run Python-only.

Build: `scripts/build_mojo.sh` pins `mojo==1.2.0`, builds the `.so`, copies the
three runtime libs and rewrites RUNPATH with `patchelf`. It runs from
`scripts/vercel_build.py` when `VERCEL_DICT_BUILD_MOJO=1`; a failed build warns
and the app runs on Python.

### Benchmark (RWX, Ubuntu 24.04, CPython 3.12, `scripts/bench_dict_core.py`)

| case | python us | mojo us | speedup |
| --- | ---: | ---: | ---: |
| hash_key 16 B | 1.11 | 0.19 | 5.67x |
| hash_key 256 B | 13.62 | 0.49 | 27.96x |
| hash_key 4096 B | 216.32 | 4.09 | 52.87x |
| blob_path | 0.89 | 0.60 | 1.48x |
| encode_entry 16 B | 0.08 | 1.87 | 0.04x |
| decode_entry 16 B | 0.17 | 0.97 | 0.18x |
| encode_entry 4096 B | 0.14 | 1.98 | 0.07x |
| decode_entry 4096 B | 0.24 | 1.09 | 0.22x |
| encode_entry 1 MiB | 17.45 | 19.83 | 0.88x |
| decode_entry 1 MiB | 17.63 | 18.69 | 0.94x |
| newest_wins 30 paths | 10.92 | 8.12 | 1.35x |
| newest_wins 3000 paths | 1167.66 | 842.92 | 1.39x |
| newest_wins 90000 paths | 58556.56 | 50534.86 | 1.16x |
| is_expired | 0.04 | 0.05 | 0.66x |

Mojo 1.2.0's `CPython` wrapper has no bytes API (`PyBytes_*` is absent), so
framing goes through Python objects and loses to `bytes` concatenation. `is_expired`
is one integer compare; call overhead dominates. `newest_wins` gains little
because converting each path string dominates.

### Cold start and size on Vercel (fresh deployments, first request)

Five fresh deployments per variant (FastAPI probe, Python 3.12, Amazon Linux 2023).

| | extension on | extension off |
| --- | ---: | ---: |
| cold first-request TTFB (mean of 5) | 1.35 s | 1.32 s |
| in-process import of `dict_core` | 46-86 ms | 1-2 ms |
| `dict_core` size | 2.31 MB | 0.02 MB |
| build step added | ~20 s | none |

The TTFB difference is inside the run-to-run noise (1.0-1.7 s); the extension
import is the only measurable cost.

## Decision update

Keep Go with a per-function policy. Mojo is used for hashing, path building and
listing resolution; framing and TTL stay Python because Mojo is slower there.
The absolute gain per request is still microseconds to a few ms against Blob I/O,
so revisit if real listings stay small.

## Mojo nightly

The build now uses the nightly channel (`https://whl.modular.com/nightly/simple/`),
pinned to `mojo==1.4.0.dev2026121505` in `scripts/build_mojo.sh` (override with
`MOJO_VERSION` / `MOJO_INDEX`). The source compiled unchanged from 1.2.0. Verified:
21 tests pass in RWX, benchmark results match the stable numbers above (`newest_wins`
at 90k paths improved to 1.86x), and a Vercel build with `VERCEL_DICT_BUILD_MOJO=1`
imports and runs (import ~59 ms).

Differences from stable: the extension needs one more runtime library
(`libLLVMSupport.so`), so the script now bundles every library the `.so` resolves
from the Mojo install, transitively. `dict_core` grows from 2.3 MB to 6.5 MB.
Nightlies can be removed from the index; if the pinned build disappears the Vercel
build warns and the app runs on Python. Bump the pin deliberately.

## Bytes access via libpython (nightly)

Neither 1.2.0 nor the nightly `CPython` wrapper has a bytes API (`PyBytes_*`
missing), and `unsafe_as_py_object_ptr` became the field `PythonObject._obj_ptr`.
The extension runs inside the interpreter, so `encode_entry` / `decode_entry` now
call `PyBytes_Size`, `PyBytes_AsString`, `PyBytes_FromStringAndSize` and `memcpy`
through `external_call` with pointers passed as `Int` addresses (the nightly stdlib
no longer exports `UnsafePointer` under `std.memory`). This relies on the host
interpreter exporting the C API symbols, which holds for CPython on Vercel and RWX.
Mojo frees a `List` after its last use, so header buffers are kept alive past
their `memcpy`; the first attempt read freed memory and produced garbage headers.

Framing went from 0.04-0.23x to about parity (full nightly benchmark):

| case | python us | mojo us | speedup |
| --- | ---: | ---: | ---: |
| hash_key 16 B | 1.12 | 0.20 | 5.71x |
| hash_key 256 B | 14.14 | 0.48 | 29.64x |
| hash_key 4096 B | 223.09 | 4.10 | 54.47x |
| blob_path | 0.90 | 0.60 | 1.49x |
| encode_entry 16 B | 0.08 | 0.12 | 0.66x |
| decode_entry 16 B | 0.17 | 0.16 | 1.04x |
| encode_entry 4096 B | 0.13 | 0.17 | 0.78x |
| decode_entry 4096 B | 0.23 | 0.21 | 1.13x |
| encode_entry 1048576 B | 17.34 | 17.41 | 1.00x |
| decode_entry 1048576 B | 17.46 | 17.49 | 1.00x |
| newest_wins 30 paths | 11.12 | 8.08 | 1.38x |
| newest_wins 3000 paths | 1210.58 | 862.00 | 1.40x |
| newest_wins 90000 paths | 55067.62 | 44967.42 | 1.22x |
| is_expired | 0.04 | 0.06 | 0.61x |

`decode_entry` is at or above parity (1.0-1.13x) and joins the Mojo set in `auto`;
`encode_entry` (0.66-1.0x) and `is_expired` (0.6x) stay Python. Both are
memcpy-bound or one integer compare, so there is nothing for Mojo to win.

## The Dict (issue #12): `packages/vercel-dict/src/vercel_dict/dict.py`

`Dict(name)` is a `modal.Dict`-like store of JSON values under string keys:
`put/get/pop/contains/keys/values/items/clear` plus the dunder forms. Each write is a
new immutable blob (`vercel-dict/<name>/<key hash>/<saved_at_ns>.bin`, a framed entry
with a JSON payload); reads take the newest version from a listing and delete older
ones lazily. Runtime Cache holds the newest entry per key for `cache_ttl` seconds
(default 30) and is best effort: any cache error is a miss. Per-entry TTL is stored in
the payload and enforced on read. Values are JSON only (no pickle).
`VERCEL_DICT_LOCAL_DIR` selects a directory store for tests and offline use;
`VERCEL_DICT_CACHE=vercel|memory|off` selects the cache.

Verified on a Vercel Function against a real private Blob store with Runtime Cache
(Mojo backend active, `scripts` build flag on):

| operation | time |
| --- | ---: |
| put (Blob write) | 50-110 ms |
| get, cache hit | ~3.5 ms |
| get after eviction (list + get) | tens of ms |
| pop (list + delete) | ~120 ms |

TTL expiry, overwrite (newest wins), pop, contains and clear all behaved. This
confirms the earlier estimate: one Blob call costs 30-130 ms, thousands of times the
microsecond differences between the Mojo and Python cores. The Mojo core only matters
for large listings (`newest_wins`) and hashing large keys.

Tests: `tests/test_vercel_dict.py` (10 tests) run on the directory store with the
`python`, `mojo` and `auto` backends in `.rwx/mojo-core.yml`.

## Defaults and operations

- Mojo stays opt-in at build time: `VERCEL_DICT_BUILD_MOJO=1` runs
  `scripts/build_mojo.sh`; without the `.so`, `dict_core` runs Python. The
  `vercel-dict` Vercel project has the flag set for production and preview,
  consistent with maximizing Mojo; unset it to go back to pure Python.
- `.rwx/mojo-nightly-check.yml` runs daily (06:15 UTC, once on `main`): the pinned
  nightly must still be installable, and the newest nightly must build and pass the
  parity tests. A failure means "bump the pin in `scripts/build_mojo.sh`".
- The probe deployments were deleted and the Protection Bypass secret revoked. A
  private Blob store `vercel-dict-test` (id `store_3WP7tGtzvyMEyNqe`) was created for
  the smoke test and connected to the project (`BLOB_READ_WRITE_TOKEN`).

## Package: `packages/vercel-dict` (issue #13)

Everything above now lives in one installable package, `vercel-dict`
(`pip install vercel-dict`, `pip install "vercel-dict[reflex]"` for the state manager):
`vercel_dict.Dict`, the Blob stores and caches (`stores.py`, `cache.py`), the pure core
with its optional Mojo backend (`_core/`), and `vercel_dict.reflex_state`
(`StateManagerVercelBlob`, moved verbatim from `deploy/vercel/blob_state.py` onto the
shared stores). `reflex_state` is never imported by the base package, so a plain install
does not pull in Reflex.

`.rwx/package.yml` builds the wheel, installs it into clean venvs and runs the Dict
tests against the installed package (base), then checks the `reflex` extra imports. The
repo's own tests and `app.py` reach the package through `pythonpath` / `sys.path`
(`packages/vercel-dict/src`), so the root lockfile is untouched. The state manager keeps
its own Blob layout (`reflex-state/<client>/<state>/<time_ns>.pkl`, one Runtime Cache
snapshot per client); it shares the stores and cache plumbing with `Dict`, not the
`Dict` key layout, because per-client snapshots save Blob calls on a cold load.

### Smoke test of the installed wheel (real Blob + Runtime Cache)

The built wheel (`vercel_dict-0.1.0-py3-none-any.whl`, `.rwx/package.yml` artifact) was
installed into a Vercel Function (`vercel_dict` imported from `_vendor`, Python backend)
and run against the private `vercel-dict-test` store: put 45-85 ms, cache-hit get ~4 ms,
overwrite (newest wins), 1 s TTL expiry, keys, pop, contains and clear all correct. The
Mojo path was verified earlier from the source tree; the pure wheel does not ship the
`.so`.
