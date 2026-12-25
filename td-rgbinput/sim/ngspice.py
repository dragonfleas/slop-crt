"""Run ngspice decks through the ngspice shared library that ships with KiCad.

Each deck runs in its own Python process, so a failed simulation cannot leave
state behind for the next one.
"""
import ctypes
import json
import os
import shutil
import subprocess
import sys

_SEND = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_void_p)
_STAT = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_void_p)
_EXIT = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_int, ctypes.c_bool, ctypes.c_bool, ctypes.c_int, ctypes.c_void_p)
_DATA = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_void_p)
_INIT = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p)
_BG = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_bool, ctypes.c_int, ctypes.c_void_p)


class _Complex(ctypes.Structure):
    _fields_ = [("re", ctypes.c_double), ("im", ctypes.c_double)]


class _VectorInfo(ctypes.Structure):
    _fields_ = [("name", ctypes.c_char_p), ("type", ctypes.c_int), ("flags", ctypes.c_short),
                ("real", ctypes.POINTER(ctypes.c_double)), ("comp", ctypes.POINTER(_Complex)),
                ("length", ctypes.c_int)]


def find_kicad_bin():
    """Directory that holds kicad-cli and the ngspice library."""
    on_path = shutil.which("kicad-cli")
    candidates = [os.environ.get("KICAD_BIN"), os.path.dirname(on_path) if on_path else None,
                  r"C:\Program Files\KiCad\10.0\bin", "/usr/bin", "/usr/local/bin",
                  "/Applications/KiCad/KiCad.app/Contents/MacOS"]
    for c in candidates:
        if c and any(os.path.exists(os.path.join(c, n)) for n in ("kicad-cli", "kicad-cli.exe")):
            return c
    raise FileNotFoundError("KiCad not found. Set KICAD_BIN to the folder that holds kicad-cli.")


def find_library():
    names = ("ngspice.dll", "libngspice.so.0", "libngspice.so", "libngspice.0.dylib", "libngspice.dylib")
    folders = [os.environ.get("NGSPICE_LIB_DIR")]
    try:
        kicad = find_kicad_bin()
        folders += [kicad, os.path.join(kicad, "..", "PlugIns", "sim")]
    except FileNotFoundError:
        pass
    folders += ["/usr/lib/x86_64-linux-gnu", "/usr/lib", "/usr/local/lib", "/opt/homebrew/lib"]
    for folder in folders:
        for name in names:
            if folder and os.path.exists(os.path.join(folder, name)):
                return os.path.join(folder, name)
    raise FileNotFoundError("ngspice shared library not found. Set NGSPICE_LIB_DIR.")


def _worker(job):
    path = find_library()
    if os.name == "nt":
        os.add_dll_directory(os.path.dirname(path))
    lib = ctypes.CDLL(path)
    log = []
    callbacks = (_SEND(lambda text, ident, user: log.append(text.decode("utf-8", "replace")) or 0),
                 _STAT(lambda *a: 0), _EXIT(lambda *a: 0), _DATA(lambda *a: 0), _INIT(lambda *a: 0),
                 _BG(lambda *a: 0))
    lib.ngSpice_Init(*callbacks, None)
    lib.ngGet_Vec_Info.restype = ctypes.POINTER(_VectorInfo)
    lib.ngGet_Vec_Info.argtypes = [ctypes.c_char_p]
    lib.ngSpice_Command.argtypes = [ctypes.c_char_p]
    lines = job["deck"]
    array = (ctypes.c_char_p * (len(lines) + 1))(*[l.encode() for l in lines], None)
    lib.ngSpice_Circ.argtypes = [ctypes.POINTER(ctypes.c_char_p)]
    lib.ngSpice_Circ(array)
    for command in job["commands"]:
        lib.ngSpice_Command(command.encode())
    out = {}
    for name in job["vectors"]:
        info = lib.ngGet_Vec_Info(name.encode())
        if not info:
            out[name] = None
            continue
        v = info.contents
        if v.real:
            out[name] = [v.real[i] for i in range(v.length)]
        else:
            out[name] = [[v.comp[i].re, v.comp[i].im] for i in range(v.length)]
    return {"vectors": out, "log": log}


class SimulationError(RuntimeError):
    pass


def run(deck, commands, vectors, timeout=600):
    """Load a deck, run ngspice commands, and return the named vectors.

    deck: list of netlist lines, first line is the title, last line is ".end".
    Returns {vector name: list of floats, or list of (re, im) pairs for AC results}.
    """
    job = json.dumps({"deck": deck, "commands": commands, "vectors": vectors})
    proc = subprocess.run([sys.executable, os.path.abspath(__file__)], input=job, capture_output=True,
                          text=True, timeout=timeout)
    if proc.returncode != 0 or not proc.stdout.strip():
        raise SimulationError("ngspice worker failed:\n" + proc.stderr[-4000:])
    result = json.loads(proc.stdout)
    log = result["log"]
    bad = [l for l in log if any(k in l.lower() for k in ("error", "fatal", "singular matrix", "timestep too small",
                                                          "aborted", "no such vector"))]
    missing = [n for n, v in result["vectors"].items() if v is None]
    if bad or missing:
        raise SimulationError("ngspice reported a problem (missing vectors: %s):\n%s" % (missing, "\n".join(log[-60:])))
    out = {}
    for name, values in result["vectors"].items():
        out[name] = [complex(*v) for v in values] if values and isinstance(values[0], list) else values
    return out


if __name__ == "__main__":
    print(json.dumps(_worker(json.loads(sys.stdin.read()))))
