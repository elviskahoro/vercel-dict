#!/usr/bin/env bash
# Build the optional Mojo backend for dict_core into packages/vercel-dict/src/vercel_dict/_core/.
# Needs network (pip). Output: _dict_core_mojo.so plus the three Mojo runtime
# libraries, with RUNPATH rewritten to $ORIGIN so they resolve at runtime.
set -euo pipefail
# Nightly channel, pinned to one build for reproducibility. Bump deliberately; old
# nightlies can disappear from the index, in which case the build falls back to Python.
MOJO_VERSION="${MOJO_VERSION:-1.4.0.dev2026121505}"
MOJO_INDEX="${MOJO_INDEX:-https://whl.modular.com/nightly/simple/}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="${ROOT}/packages/vercel-dict/src/vercel_dict/_core"
VENV="$(mktemp -d)/mojo-venv"
python3 -m venv "${VENV}"
"${VENV}/bin/pip" install -q --pre "mojo==${MOJO_VERSION}" patchelf \
	--index-url "${MOJO_INDEX}" --extra-index-url https://pypi.org/simple/
"${VENV}/bin/mojo" build "${OUT}/mojo/dict_core_mojo.mojo" --emit shared-lib -o "${OUT}/_dict_core_mojo.so"
LIBS="$("${VENV}/bin/python" -c 'import sysconfig,os;print(os.path.join(sysconfig.get_paths()["purelib"],"modular","lib"))')"
# Bundle every library the extension resolves from the Mojo install, transitively
# (the set changes between releases).
while :; do
	added=0
	for f in "${OUT}"/*.so; do
		for dep in $(ldd "${f}" | awk -v d="${LIBS}" 'index($3, d) == 1 {print $3}'); do
			if [[ ! -e "${OUT}/$(basename "${dep}")" ]]; then
				cp "${dep}" "${OUT}/"
				added=1
			fi
		done
	done
	[[ ${added} == 0 ]] && break
done
# shellcheck disable=SC2016  # $ORIGIN is a literal RUNPATH token, not a shell variable
for f in "${OUT}"/*.so; do "${VENV}/bin/patchelf" --set-rpath '$ORIGIN' "${f}"; done
ls -l "${OUT}"/*.so
