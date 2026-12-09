"""Build the optional C99 accelerator (liquid_glass/_accel.c).

    python tools/build_accel.py

Uses cc/gcc/clang with -O3 -shared -fPIC (MSVC cl.exe also accepted on
Windows). The library is optional: _accel.py falls back to pure Python with
identical results when it is absent.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "liquid_glass" / "_accel.c"


def main(argv: list[str]) -> int:
    out_name = "_accel.dll" if sys.platform == "win32" else ("_accel.dylib" if sys.platform == "darwin" else "_accel.so")
    out = ROOT / "liquid_glass" / out_name
    cc = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang") or shutil.which("cl")
    if cc is None:
        print("no C compiler found (cc/gcc/clang/cl); the pure-Python fallback will be used", file=sys.stderr)
        return 1
    if Path(cc).name.lower().startswith("cl"):
        cmd = [cc, "/O2", "/LD", str(SRC), f"/Fe{out}"]
    else:
        cmd = [cc, "-O3", "-shared", "-fPIC", str(SRC), "-o", str(out), "-lm"]
    print("+", " ".join(cmd))
    rc = subprocess.call(cmd)
    if rc == 0:
        print(f"built {out}")
    return rc


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
