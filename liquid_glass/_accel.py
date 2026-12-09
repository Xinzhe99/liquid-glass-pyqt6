"""Loader for the optional C99 accelerator (Phase 2 M6).

``step_springs_batch`` and ``union_dirty_rects`` have identical pure-Python
fallbacks, so the library works with or without a compiled ``_accel`` shared
library (build one with ``python tools/build_accel.py``). Nothing in the hot
path depends on it being present.
"""
from __future__ import annotations

import ctypes
import math
import os
from pathlib import Path

_LIB_NAMES = ("_accel.dll", "_accel.so", "_accel.dylib")
_lib = None
_lib_tried = False


def _load():
    global _lib, _lib_tried
    if _lib_tried:
        return _lib
    _lib_tried = True
    here = Path(__file__).resolve().parent
    candidates = [here / name for name in _LIB_NAMES]
    env = os.environ.get("LIQUID_GLASS_ACCEL")
    if env:
        candidates.insert(0, Path(env))
    for path in candidates:
        if not path.exists():
            continue
        try:
            lib = ctypes.CDLL(str(path))
            lib.step_springs_batch.argtypes = [
                ctypes.POINTER(ctypes.c_double), ctypes.POINTER(ctypes.c_double),
                ctypes.POINTER(ctypes.c_double), ctypes.POINTER(ctypes.c_double),
                ctypes.POINTER(ctypes.c_double), ctypes.c_double, ctypes.c_int,
            ]
            lib.step_springs_batch.restype = None
            lib.union_dirty_rects.argtypes = [
                ctypes.POINTER(ctypes.c_int32), ctypes.c_int, ctypes.POINTER(ctypes.c_int32)
            ]
            lib.union_dirty_rects.restype = None
            _lib = lib
            return _lib
        except (OSError, AttributeError):
            continue
    return None


def accel_loaded() -> bool:
    return _load() is not None


def step_springs_batch(pos: list[float], vel: list[float], target: list[float],
                       stiffness: list[float], damping: list[float], dt: float) -> None:
    """Advance every spring in place (lists mutated), matching physics.step_spring."""
    n = len(pos)
    if n == 0:
        return
    lib = _load()
    if lib is not None:
        def _arr(vals):
            return (ctypes.c_double * n)(*vals)

        p, v = _arr(pos), _arr(vel)
        lib.step_springs_batch(p, v, _arr(target), _arr(stiffness), _arr(damping), dt, n)
        pos[:] = list(p)
        vel[:] = list(v)
        return
    # Pure-Python fallback: identical formulas to physics.step_spring.
    for i in range(n):
        x, v, tg, omega, zeta = pos[i], vel[i], target[i], stiffness[i], damping[i]
        if v == 0.0 and x == tg:
            continue
        d = x - tg
        if zeta > 0.9995:
            b = v + omega * d
            e = math.exp(-omega * dt)
            x = tg + (d + b * dt) * e
            v = (v - omega * b * dt) * e
        else:
            wd = omega * math.sqrt(1 - zeta * zeta)
            b = (v + zeta * omega * d) / wd
            e = math.exp(-zeta * omega * dt)
            c, sn = math.cos(wd * dt), math.sin(wd * dt)
            xo = (d * c + b * sn) * e
            x = tg + xo
            v = e * wd * (b * c - d * sn) - zeta * omega * xo
        if abs(x - tg) < 5e-4 * max(1.0, abs(tg)) and abs(v) < 0.005:
            x, v = tg, 0.0
        pos[i], vel[i] = x, v


def union_dirty_rects(rects: list[tuple[int, int, int, int]]) -> tuple[int, int, int, int]:
    """Union of (x0, y0, x1, y1) rects; (0,0,0,0) for an empty list."""
    if not rects:
        return (0, 0, 0, 0)
    lib = _load()
    if lib is not None:
        flat = [v for r in rects for v in r]
        arr = (ctypes.c_int32 * len(flat))(*flat)
        out = (ctypes.c_int32 * 4)()
        lib.union_dirty_rects(arr, len(rects), out)
        return (out[0], out[1], out[2], out[3])
    x0 = min(r[0] for r in rects)
    y0 = min(r[1] for r in rects)
    x1 = max(r[2] for r in rects)
    y1 = max(r[3] for r in rects)
    return (x0, y0, x1, y1)


__all__ = ["accel_loaded", "step_springs_batch", "union_dirty_rects"]
