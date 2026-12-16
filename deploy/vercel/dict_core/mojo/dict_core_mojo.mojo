from std.python import Python, PythonObject
from std.python.bindings import PythonModuleBuilder
from std.os import abort
from std.ffi import external_call
from std.python._cpython import PyObjectPtr

comptime FNV_OFFSET: UInt64 = 14695981039346656037
comptime FNV_PRIME: UInt64 = 1099511628211
comptime INT63_MAX: Int = 9223372036854775807


@export("PyInit__dict_core_mojo")
def PyInit__dict_core_mojo() abi("C") -> PythonObject:
    try:
        var m = PythonModuleBuilder("_dict_core_mojo")
        m.def_function[hash_key]("hash_key")
        m.def_function[blob_path]("blob_path")
        m.def_function[encode_entry]("encode_entry")
        m.def_function[decode_entry]("decode_entry")
        m.def_function[newest_wins]("newest_wins")
        m.def_function[is_expired]("is_expired")
        return m.finalize()
    except e:
        abort(String("failed to create module: ", e))


def _hash(text: String) -> UInt64:
    var h = FNV_OFFSET
    for b in text.as_bytes():
        h = (h ^ UInt64(b)) * FNV_PRIME
    return h


def _hex16(h: UInt64) -> String:
    var out = String()
    var shift = 60
    while shift >= 0:
        var nib = Int((h >> UInt64(shift)) & 15)
        out += chr(nib + 48 if nib < 10 else nib + 87)
        shift -= 4
    return out


def _pad20(v: Int) -> String:
    var digits = List[Int]()
    var x = v
    for _ in range(20):
        digits.append(x % 10)
        x //= 10
    var out = String()
    for i in range(19, -1, -1):
        out += chr(digits[i] + 48)
    return out


def hash_key(key: PythonObject) raises -> PythonObject:
    return PythonObject(_hex16(_hash(String(key))))


def blob_path(
    prefix: PythonObject, key: PythonObject, saved_at_ns: PythonObject
) raises -> PythonObject:
    var s = String(prefix) + "/" + _hex16(_hash(String(key))) + "/"
    return PythonObject(s + _pad20(Int(py=saved_at_ns)) + ".bin")


# Mojo's CPython wrapper has no bytes API, so call libpython directly (the extension is
# loaded inside the interpreter, so these symbols resolve). Pointers travel as Int
# addresses; List buffers are kept alive past their last memcpy on purpose.
def encode_entry(saved_at_ns: PythonObject, payload: PythonObject) raises -> PythonObject:
    var v = Int(py=saved_at_ns)
    var p = payload._obj_ptr
    var n = external_call["PyBytes_Size", Int](p)
    var src = external_call["PyBytes_AsString", Int](p)
    var out = external_call["PyBytes_FromStringAndSize", PyObjectPtr](0, n + 12)
    var dst = external_call["PyBytes_AsString", Int](out)
    var hdr = List[UInt8]()
    hdr.append(86)  # V
    hdr.append(68)  # D
    hdr.append(49)  # 1
    hdr.append(0)
    var shift = 56
    while shift >= 0:
        hdr.append(UInt8((v >> shift) & 255))
        shift -= 8
    _ = external_call["memcpy", Int](dst, Int(hdr.unsafe_ptr()), 12)
    _ = external_call["memcpy", Int](dst + 12, src, n)
    _ = len(hdr)
    return PythonObject(from_owned=out)


def decode_entry(data: PythonObject) raises -> PythonObject:
    var p = data._obj_ptr
    var n = external_call["PyBytes_Size", Int](p)
    if n < 12:
        raise Error("invalid entry")
    var src = external_call["PyBytes_AsString", Int](p)
    var hdr = List[UInt8]()
    for _ in range(12):
        hdr.append(0)
    _ = external_call["memcpy", Int](Int(hdr.unsafe_ptr()), src, 12)
    if hdr[0] != 86 or hdr[1] != 68 or hdr[2] != 49 or hdr[3] != 0:
        _ = len(hdr)
        raise Error("invalid entry")
    if hdr[4] >= 128:
        _ = len(hdr)
        raise Error("saved_at out of range")
    var v = 0
    for i in range(4, 12):
        v = (v << 8) | Int(hdr[i])
    _ = len(hdr)
    var payload = external_call["PyBytes_FromStringAndSize", PyObjectPtr](src + 12, n - 12)
    return Python.tuple(PythonObject(v), PythonObject(from_owned=payload))


def _is_hex(b: Byte) -> Bool:
    return (b >= 48 and b <= 57) or (b >= 97 and b <= 102)


def newest_wins(paths: PythonObject) raises -> PythonObject:
    var best_ts = Dict[String, String]()
    var best_path = Dict[String, String]()
    var n = Int(py=len(paths))
    for idx in range(n):
        var path = String(paths[idx])
        var b = path.as_bytes()
        var len_ = len(b)
        if len_ < 42:
            continue
        var t = len_ - 42
        var ok = b[t] == 47 and b[t + 17] == 47
        if ok:
            for i in range(t + 1, t + 17):
                if not _is_hex(b[i]):
                    ok = False
                    break
        if ok:
            for i in range(t + 18, t + 38):
                if b[i] < 48 or b[i] > 57:
                    ok = False
                    break
        if ok:
            ok = b[t + 38] == 46 and b[t + 39] == 98 and b[t + 40] == 105 and b[t + 41] == 110
        if not ok:
            continue
        var key = String(path[byte = t + 1 : t + 17])
        var ts = String(path[byte = t + 18 : t + 38])
        if key not in best_ts:
            best_ts[key] = ts
            best_path[key] = path
        else:
            var cur_ts = best_ts[key]
            if ts > cur_ts or (ts == cur_ts and path > best_path[key]):
                best_ts[key] = ts
                best_path[key] = path
    var out = Python.dict()
    for e in best_path.items():
        out[PythonObject(e.key)] = PythonObject(e.value)
    return out


def is_expired(
    saved_at_ns: PythonObject, ttl_ns: PythonObject, now_ns: PythonObject
) raises -> PythonObject:
    var ttl = Int(py=ttl_ns)
    return PythonObject(ttl > 0 and Int(py=now_ns) - Int(py=saved_at_ns) > ttl)
