#!/bin/bash
# Route A: install Mojo and compile during the Vercel build. Never fails the build; logs to build_a.log.
exec > build_a.log 2>&1
set -x
date; uname -a; cat /etc/os-release | head -3; python3 --version; df -h . | tail -1; free -m | sed -n 2p; nproc
S=$(date +%s)
python3 -m venv /tmp/mv && /tmp/mv/bin/pip install mojo && /tmp/mv/bin/mojo --version \
 && mkdir -p mojo_a && /tmp/mv/bin/mojo build mojo_probe.mojo --emit shared-lib -o mojo_a/mojo_probe.so \
 && cp /tmp/mv/lib/python3*/site-packages/modular/lib/lib{KGENCompilerRTShared,MSupportGlobals,AsyncRTRuntimeGlobals}.so mojo_a/ \
 && /tmp/mv/bin/pip install patchelf && for f in mojo_a/*.so; do /tmp/mv/bin/patchelf --set-rpath "\$ORIGIN" $f; done && ldd mojo_a/mojo_probe.so
echo "route_a_exit=$? seconds=$(( $(date +%s) - S ))"
exit 0
