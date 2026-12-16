import sys, time, json
d = sys.argv[1]
sys.path.insert(0, d)
t = time.perf_counter()
try:
    import mojo_probe as m
except BaseException as e:
    print(json.dumps({"dir": d, "ok": False, "error": repr(e)})); sys.exit()
imp = (time.perf_counter() - t) * 1000

def py(s):
    h = 14695981039346656037
    for b in s.encode():
        h = ((h ^ b) * 1099511628211) & 0xFFFFFFFFFFFFFFFF
    return hex(h)
res = {"dir": d, "ok": True, "import_ms": imp, "bench": {}}
for n in (16, 256, 4096, 65536):
    s = "k" * n
    assert m.fnv1a(s) == py(s)
    reps = max(3, 200000 // n)
    t = time.perf_counter(); [m.fnv1a(s) for _ in range(reps)]; a = (time.perf_counter() - t) / reps
    t = time.perf_counter(); [py(s) for _ in range(reps)]; b = (time.perf_counter() - t) / reps
    res["bench"][n] = {"mojo_us": a * 1e6, "py_us": b * 1e6, "speedup": b / a}
print(json.dumps(res))
