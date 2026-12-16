# ruff: noqa: INP001, T201  # standalone script
"""Benchmark dict_core: pure Python vs the Mojo extension. Prints a markdown table."""

import os
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "deploy" / "vercel"))
from dict_core import _dict_core_mojo as mojo  # noqa: E402  # needs sys.path above
from dict_core import _pure as py  # noqa: E402


def per_call(fn, *args, budget=0.3):
    """Median microseconds per call over a time budget."""
    fn(*args)
    reps, samples = 1, []
    t0 = time.perf_counter()
    while time.perf_counter() - t0 < budget:
        t = time.perf_counter()
        for _ in range(reps):
            fn(*args)
        dt = (time.perf_counter() - t) / reps
        samples.append(dt)
        if dt * reps < 0.001:
            reps *= 2
    samples.sort()
    return samples[len(samples) // 2] * 1e6


def listing(n_keys, versions):
    rnd = random.Random(1)
    keys = [f"{rnd.getrandbits(64):016x}" for _ in range(n_keys)]
    paths = [f"ns/{k}/{rnd.randrange(10**18, 2 * 10**18):020d}.bin" for k in keys for _ in range(versions)]
    rnd.shuffle(paths)
    return paths


def main() -> None:
    cases = []
    for n in (16, 256, 4096):
        cases.append((f"hash_key {n} B", "hash_key", ("k" * n,)))
    cases.append(("blob_path", "blob_path", ("vercel-dict", "some-key", 1_700_000_000_000_000_000)))
    for n in (16, 4096, 1 << 20):
        p = os.urandom(n)
        cases.append((f"encode_entry {n} B", "encode_entry", (1_700_000_000_000_000_000, p)))
        framed = py.encode_entry(1_700_000_000_000_000_000, p)
        cases.append((f"decode_entry {n} B", "decode_entry", (framed,)))
    for keys, versions in ((10, 3), (1000, 3), (30000, 3)):
        cases.append((f"newest_wins {keys * versions} paths", "newest_wins", (listing(keys, versions),)))
    cases.append(("is_expired", "is_expired", (1, 5, 10)))
    print("| case | python us | mojo us | speedup |\n| --- | ---: | ---: | ---: |")
    for label, name, args in cases:
        a = per_call(getattr(py, name), *args)
        b = per_call(getattr(mojo, name), *args)
        print(f"| {label} | {a:.2f} | {b:.2f} | {a / b:.2f}x |")


if __name__ == "__main__":
    main()
