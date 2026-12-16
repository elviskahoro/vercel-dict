import json, os, platform, subprocess, sys, time

ROOT = os.path.dirname(os.path.abspath(__file__))


def sh(cmd):
    try:
        return subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=20).stdout.strip()
    except Exception as e:
        return f"ERR {e}"


def try_import(d):
    p = os.path.join(ROOT, d)
    r = {"dir": d, "exists": os.path.isdir(p)}
    if not r["exists"]:
        return r
    r["files"] = {f: os.path.getsize(os.path.join(p, f)) for f in os.listdir(p)}
    r["ldd"] = sh(f"ldd {p}/mojo_probe.so")
    sys.path.insert(0, p)
    t = time.perf_counter()
    try:
        import importlib
        sys.modules.pop("mojo_probe", None)
        m = importlib.import_module("mojo_probe")
        r["import_ms"] = (time.perf_counter() - t) * 1000
        r["add"] = m.add(2, 3)
        r["fnv1a"] = m.fnv1a("hello")
        r["ok"] = True
    except BaseException as e:
        r["ok"] = False
        r["error"] = repr(e)
    finally:
        sys.path.remove(p)
    return r


def report():
    return json.dumps({
        "platform": platform.platform(),
        "python": sys.version,
        "ldd_version": sh("ldd --version | head -1"),
        "os_release": sh("head -3 /etc/os-release"),
        "routes": [json.loads(sh(f"{sys.executable} {ROOT}/iso.py {ROOT}/{d} 2>&1") or "null") if os.path.isdir(f"{ROOT}/{d}") else {"dir": d, "exists": False} for d in ("bundle", "mojo_a")],
        "build_a_log": open(os.path.join(ROOT, "build_a.log")).read()[-6000:] if os.path.exists(os.path.join(ROOT, "build_a.log")) else None,
    }, indent=1).encode()


from fastapi import FastAPI
from fastapi.responses import Response

app = FastAPI()


@app.get("/")
def root():
    return Response(report(), media_type="application/json")
