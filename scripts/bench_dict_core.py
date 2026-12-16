# ruff: noqa: INP001, T201  # standalone script
"""Benchmark dict_core: pure Python vs the Mojo extension. Prints a markdown table."""

import importlib
import os
import random
import sys
import time
from collections.abc import Callable
from pathlib import Path

sys.path.insert(
    0,
    str(Path(__file__).resolve().parent.parent / "packages" / "vercel-dict" / "src"),
)
mojo = importlib.import_module(
    "vercel_dict._core._dict_core_mojo",
)  # needs sys.path above
py = importlib.import_module("vercel_dict._core._pure")


MIN_BATCH_S = 0.001


def per_call(fn: Callable[..., object], *args: object, budget: float = 0.3) -> float:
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
        if dt * reps < MIN_BATCH_S:
            reps *= 2
    samples.sort()
    return samples[len(samples) // 2] * 1e6


def listing(n_keys: int, versions: int) -> list[str]:
    """Shuffled blob paths: ``versions`` timestamps for each of ``n_keys`` keys."""
    rnd = random.Random(1)  # noqa: S311  # nosec B311  # benchmark data, not crypto
    keys = [f"{rnd.getrandbits(64):016x}" for _ in range(n_keys)]
    paths = [
        f"ns/{k}/{rnd.randrange(10**18, 2 * 10**18):020d}.bin"
        for k in keys
        for _ in range(versions)
    ]
    rnd.shuffle(paths)
    return paths


def main() -> None:
    """Print the benchmark table."""
    cases: list[tuple[str, str, tuple[object, ...]]] = [
        (f"hash_key {n} B", "hash_key", ("k" * n,)) for n in (16, 256, 4096)
    ]
    cases.append(
        (
            "blob_path",
            "blob_path",
            ("vercel-dict", "some-key", 1_700_000_000_000_000_000),
        ),
    )
    for n in (16, 4096, 1 << 20):
        p = os.urandom(n)
        cases.append(
            (f"encode_entry {n} B", "encode_entry", (1_700_000_000_000_000_000, p)),
        )
        framed = py.encode_entry(1_700_000_000_000_000_000, p)
        cases.append((f"decode_entry {n} B", "decode_entry", (framed,)))
    for keys, versions in ((10, 3), (1000, 3), (30000, 3)):
        cases.append(
            (
                f"newest_wins {keys * versions} paths",
                "newest_wins",
                (listing(keys, versions),),
            ),
        )
    cases.append(("is_expired", "is_expired", (1, 5, 10)))
    print("| case | python us | mojo us | speedup |\n| --- | ---: | ---: | ---: |")
    for label, name, args in cases:
        a = per_call(getattr(py, name), *args)
        b = per_call(getattr(mojo, name), *args)
        print(f"| {label} | {a:.2f} | {b:.2f} | {a / b:.2f}x |")


if __name__ == "__main__":
    main()
