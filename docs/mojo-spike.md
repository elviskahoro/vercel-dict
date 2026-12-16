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

Probe source: `spikes/mojo/probe/` (the prebuilt `bundle/` directory is the RWX
`mojo-bundle` artifact and is not committed).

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
