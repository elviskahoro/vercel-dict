#!/usr/bin/env bash
# Build the optional Mojo backend for dict_core into deploy/vercel/dict_core/.
# Needs network (pip). Output: _dict_core_mojo.so plus the three Mojo runtime
# libraries, with RUNPATH rewritten to $ORIGIN so they resolve at runtime.
set -euo pipefail
MOJO_VERSION="${MOJO_VERSION:-1.2.0}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$ROOT/deploy/vercel/dict_core"
VENV="$(mktemp -d)/mojo-venv"
python3 -m venv "$VENV"
"$VENV/bin/pip" install -q "mojo==$MOJO_VERSION" patchelf
"$VENV/bin/mojo" build "$OUT/mojo/dict_core_mojo.mojo" --emit shared-lib -o "$OUT/_dict_core_mojo.so"
LIBS="$("$VENV/bin/python" -c 'import sysconfig,os;print(os.path.join(sysconfig.get_paths()["purelib"],"modular","lib"))')"
for l in libKGENCompilerRTShared libMSupportGlobals libAsyncRTRuntimeGlobals; do cp "$LIBS/$l.so" "$OUT/"; done
for f in "$OUT"/*.so; do "$VENV/bin/patchelf" --set-rpath '$ORIGIN' "$f"; done
ls -l "$OUT"/*.so
