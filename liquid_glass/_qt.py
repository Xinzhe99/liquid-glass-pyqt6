"""Thin Qt-binding compatibility shim supporting both PyQt6 and PySide6.

Backend selection, in order:

1. ``LIQUID_GLASS_QT_API=pyqt6|pyside6`` env override.
2. Whichever binding the host process already loaded (never mix bindings).
3. PyQt6 if importable, else PySide6.

Every public Qt name from the five submodules is re-exported at module level
(``from liquid_glass._qt import QWidget`` works for both bindings), plus the
submodules themselves and the unified ``Signal``/``Slot``/``Property`` names.
"""

from __future__ import annotations

import ctypes
import os
import sys
from typing import Any


def _detect_backend() -> str:
    forced = os.environ.get("LIQUID_GLASS_QT_API", "auto").strip().lower()
    if forced in ("pyqt6", "pyside6"):
        return forced
    # Prefer whichever binding the host already loaded (mixing is fatal).
    if "PySide6" in sys.modules:
        return "pyside6"
    if "PyQt6" in sys.modules:
        return "pyqt6"
    for name, mod in (("pyqt6", "PyQt6.QtCore"), ("pyside6", "PySide6.QtCore")):
        try:
            __import__(mod)
            return name
        except ImportError:
            continue
    raise ImportError(
        "Neither PyQt6 nor PySide6 is installed. "
        "Install one via `pip install PyQt6` or `pip install PySide6`."
    )


QT_API: str = _detect_backend()

import importlib

_QtBinding: str = "PySide6" if QT_API == "pyside6" else "PyQt6"
QtCore: Any = importlib.import_module(_QtBinding + ".QtCore")
QtGui: Any = importlib.import_module(_QtBinding + ".QtGui")
QtOpenGL: Any = importlib.import_module(_QtBinding + ".QtOpenGL")
QtOpenGLWidgets: Any = importlib.import_module(_QtBinding + ".QtOpenGLWidgets")
QtWidgets: Any = importlib.import_module(_QtBinding + ".QtWidgets")
if QT_API == "pyside6":
    Property = QtCore.Property
    Signal = QtCore.Signal
    Slot = QtCore.Slot
else:
    Property = QtCore.pyqtProperty
    Signal = QtCore.pyqtSignal
    Slot = QtCore.pyqtSlot

# Re-export every public name so library code can import Qt classes from this
# module regardless of which binding provides them.
for _module in (QtCore, QtGui, QtWidgets, QtOpenGL, QtOpenGLWidgets):
    for _name in dir(_module):
        if not _name.startswith("_"):
            globals()[_name] = getattr(_module, _name)
# Aliases must win over any same-named submodule attributes.
globals()["Signal"] = Signal
globals()["Slot"] = Slot
globals()["Property"] = Property
del _module, _name


def __getattr__(name: str) -> Any:  # PEP 562 fallback for any missed Qt name
    for module in (QtCore, QtGui, QtWidgets, QtOpenGL, QtOpenGLWidgets):
        if hasattr(module, name):
            return getattr(module, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def qimage_ptr(img) -> tuple[ctypes.c_void_p, object]:
    """Return ``(c_void_p, keep_alive)`` for QImage pixel data.

    IMPORTANT: the caller MUST keep the returned second element alive until
    the ``glTexImage2D``/``glTexSubImage2D`` call finishes (PySide6 hands back
    a memoryview over the image buffer; PyQt6 a sip.voidptr into it).
    """
    bits = img.constBits()
    if QT_API == "pyside6":
        mv = memoryview(bits)
        try:
            buf = (ctypes.c_char * mv.nbytes).from_buffer(mv)
        except TypeError:  # read-only view: fall back to an owned copy
            buf = ctypes.create_string_buffer(bytes(mv), mv.nbytes)
        return ctypes.c_void_p(ctypes.addressof(buf)), (mv, buf)
    # sip.voidptr does not reference-count the QImage: keep both it and its
    # buffer view alive, or the pixel data can be freed while the pointer is
    # still handed to GL (PyQt6). (The PySide6 branch above is already owned.)
    return ctypes.c_void_p(int(bits)), (bits, img)


def qt_object_alive(obj: object) -> bool:
    """True while ``obj``'s C++ object still exists (it may be deleted while the
    Python wrapper survives, e.g. a QStyle replaced by ``setStyle``)."""
    if obj is None:
        return False
    if QT_API == "pyside6":
        import shiboken6

        return shiboken6.isValid(obj)
    sip = importlib.import_module(_QtBinding + ".sip")

    return not sip.isdeleted(obj)


__all__ = [
    "QT_API",
    "Property",
    "QtCore",
    "QtGui",
    "QtOpenGL",
    "QtOpenGLWidgets",
    "QtWidgets",
    "Signal",
    "Slot",
    "qimage_ptr",
    "qt_object_alive",
]
