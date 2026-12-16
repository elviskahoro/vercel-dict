from std.python import PythonObject
from std.python.bindings import PythonModuleBuilder
from std.os import abort


@export("PyInit_mojo_probe")
def PyInit_mojo_probe() abi("C") -> PythonObject:
    try:
        var m = PythonModuleBuilder("mojo_probe")
        m.def_function[add]("add", docstring="add two ints")
        m.def_function[fnv1a]("fnv1a", docstring="FNV-1a 64-bit hash of a str, hex")
        return m.finalize()
    except e:
        abort(String("failed to create module: ", e))


def add(a: PythonObject, b: PythonObject) raises -> PythonObject:
    return a + b


def fnv1a(s: PythonObject) raises -> PythonObject:
    var text = String(s)
    var h: UInt64 = 14695981039346656037
    for b in text.as_bytes():
        h = (h ^ UInt64(b)) * 1099511628211
    return PythonObject(hex(h))
