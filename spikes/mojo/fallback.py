"""Import the Mojo extension if present, else pure Python. Reports which ran."""
try:
    import mojo_probe as _m  # type: ignore

    BACKEND = "mojo"
    add, fnv1a = _m.add, _m.fnv1a
except ImportError:
    BACKEND = "python"

    def add(a, b):
        return a + b

    def fnv1a(s: str) -> str:
        h = 14695981039346656037
        for b in s.encode():
            h = ((h ^ b) * 1099511628211) & 0xFFFFFFFFFFFFFFFF
        return hex(h)
