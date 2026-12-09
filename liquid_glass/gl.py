"""Minimal ctypes OpenGL 3.3 core wrapper.

PyQt6 does not expose the GL function table to Python, so points, lines and triangles are
drawn through opengl32.dll (Windows) / libGL.so.1 + libGLX.so.0 + libEGL.so.1 (Linux) /
the OpenGL framework (macOS). The context itself is created by Qt (QOpenGLWidget).
"""
from __future__ import annotations

import ctypes
import sys
from typing import Any, ClassVar

_SYSTEM = sys.platform == "win32"
# Windows GL entry points are __stdcall; cdecl here corrupts the stack on the first 3.3 call.
# The literal platform checks let type checkers use the platform-conditional ctypes stubs
# (WINFUNCTYPE/WinDLL only exist on Windows) without non-portable type: ignore comments.
if sys.platform == "win32":
    _PROTO = ctypes.WINFUNCTYPE
else:
    _PROTO = ctypes.CFUNCTYPE

_U, _I, _F, _V = ctypes.c_uint, ctypes.c_int, ctypes.c_float, ctypes.c_void_p
_PU, _PI, _PCP = ctypes.POINTER(_U), ctypes.POINTER(_I), ctypes.POINTER(ctypes.c_char_p)
_CP = ctypes.c_char_p


def _libraries() -> list[Any]:
    if sys.platform == "win32":
        return [ctypes.WinDLL("opengl32.dll")]
    if sys.platform == "darwin":
        return [ctypes.CDLL("/System/Library/Frameworks/OpenGL.framework/OpenGL")]
    return [ctypes.CDLL(name) for name in ("libGL.so.1", "libGLX.so.0", "libEGL.so.1")]


def _load_one(name: str, restype: Any) -> Any:
    libs = _libraries()
    for lib in libs:
        try:
            fn = getattr(lib, name)
        except AttributeError:
            continue
        fn.restype = restype
        return fn
    if _SYSTEM:
        # opengl32.dll exports the 1.1 functions; everything later comes from wglGetProcAddress.
        wgl = libs[0].wglGetProcAddress
        wgl.restype, wgl.argtypes = ctypes.c_void_p, (_CP,)
        addr = wgl(name.encode())
        if addr and addr not in (1, 2, 3):  # bogus sentinel addresses on some drivers
            return _PROTO(restype)(addr)
    raise AttributeError(f"OpenGL function {name} not found")


# Single table: (name, argtypes, restype, optional). ``optional`` functions some
# drivers/software renderers lack: access returns None (cached) instead of raising,
# so callers can feature-check with ``is not None`` (see _GLFunctions fallback).
_U1, _I1, _UI, _II, _UU = (_U,), (_I,), (_U, _I), (_I, _I), (_U, _U)
_GL_SPECS: list[tuple[str, tuple, object, bool]] = [
    ("glGetString", _U1, _CP, False), ("glGetIntegerv", (_U, _PI), None, False),
    ("glEnable", _U1, None, False), ("glDisable", _U1, None, False),
    ("glBlendFunc", _UU, None, False), ("glViewport", (_I, _I, _I, _I), None, False),
    ("glScissor", (_I, _I, _I, _I), None, False), ("glClearColor", (_F,) * 4, None, False),
    ("glClear", _U1, None, False), ("glGenTextures", (_I, _PU), None, False),
    ("glBindTexture", _UU, None, False), ("glTexImage2D", (_U, _I, _I, _I, _I, _I, _U, _U, _V), None, False),
    ("glTexSubImage2D", (_U, _I, _I, _I, _I, _I, _U, _U, _V), None, False), ("glTexParameteri", (_U, _U, _I), None, False),
    ("glGenerateMipmap", _U1, None, False), ("glPixelStorei", _UI, None, False),
    ("glActiveTexture", _U1, None, False), ("glDeleteTextures", (_I, _PU), None, False),
    ("glCreateShader", _U1, _U, False), ("glShaderSource", (_U, _I, _PCP, _PI), None, False),
    ("glCompileShader", _U1, None, False), ("glGetShaderiv", (_U, _U, _PI), None, False),
    ("glGetShaderInfoLog", (_U, _I, _PI, _V), None, False), ("glCreateProgram", (), _U, False),
    ("glAttachShader", _UU, None, False), ("glLinkProgram", _U1, None, False),
    ("glGetProgramiv", (_U, _U, _PI), None, False), ("glGetProgramInfoLog", (_U, _I, _PI, _V), None, False),
    ("glDeleteShader", _U1, None, False), ("glDeleteProgram", _U1, None, False),
    ("glUseProgram", _U1, None, False), ("glGetUniformLocation", (_U, _CP), _I, False),
    ("glUniform1i", _II, None, False), ("glUniform1f", (_I, _F), None, False),
    ("glUniform2f", (_I, _F, _F), None, False), ("glUniform3f", (_I, _F, _F, _F), None, False),
    ("glUniform4f", (_I, _F, _F, _F, _F), None, False), ("glGenBuffers", (_I, _PU), None, False),
    ("glBindBuffer", _UU, None, False), ("glBufferData", (_U, ctypes.c_ssize_t, _V, _U), None, False),
    ("glBufferSubData", (_U, ctypes.c_ssize_t, ctypes.c_ssize_t, _V), None, False),
    ("glDeleteBuffers", (_I, _PU), None, False), ("glBindBufferBase", (_U, _U, _U), None, False),
    ("glGetUniformBlockIndex", (_U, _CP), _U, False), ("glUniformBlockBinding", (_U, _U, _U), None, False),
    ("glGetActiveUniformsiv", (_U, _U, _PU, _U, _PI), None, False),
    ("glGetActiveUniformBlockiv", (_U, _U, _U, _PI), None, False),
    ("glGetUniformIndices", (_U, _U, _PCP, _PU), None, False), ("glGenVertexArrays", (_I, _PU), None, False),
    ("glBindVertexArray", _U1, None, False), ("glDeleteVertexArrays", (_I, _PU), None, False),
    ("glEnableVertexAttribArray", _U1, None, False),
    ("glVertexAttribPointer", (_U, _I, _U, ctypes.c_ubyte, _I, _V), None, False),
    ("glBindAttribLocation", (_U, _U, _CP), None, False), ("glDrawArrays", (_U, _I, _I), None, False),
    ("glGenFramebuffers", (_I, _PU), None, False), ("glBindFramebuffer", _UU, None, False),
    ("glDeleteFramebuffers", (_I, _PU), None, False),
    ("glFramebufferTexture2D", (_U, _U, _U, _U, _I), None, False),
    ("glGenRenderbuffers", (_I, _PU), None, False),
    ("glRenderbufferStorageMultisample", (_U, _I, _U, _I, _I), None, False),
    ("glBindRenderbuffer", _UU, None, False), ("glFramebufferRenderbuffer", (_U, _U, _U, _U), None, False),
    ("glDeleteRenderbuffers", (_I, _PU), None, False),
    ("glCheckFramebufferStatus", _U1, _U, False),
    ("glBlitFramebuffer", (_I,) * 8 + (_U, _U), None, False),
    ("glReadPixels", (_I, _I, _I, _I, _U, _U, _V), None, False),
    ("glReadBuffer", _U1, None, False), ("glFinish", (), None, False), ("glGetError", (), _U, False),
    ("glDrawArraysInstanced", (_U, _I, _I, _I), None, True),
    ("glGenQueries", (_I, _PU), None, True), ("glDeleteQueries", (_I, _PU), None, True),
    ("glBeginQuery", _UU, None, True), ("glEndQuery", _U1, None, True),
    ("glGetQueryObjectuiv", (_U, _U, _PU), None, True),
    ("glGetQueryObjectui64v", (_U, _U, ctypes.POINTER(ctypes.c_uint64)), None, True),
    ("glGetProgramBinary", (_U, _I, _PI, _PU, _V), None, True), ("glProgramBinary", (_U, _U, _V, _I), None, True),
]
_SPECS_BY_NAME = {name: (args, restype, optional) for name, args, restype, optional in _GL_SPECS}
_FN_CACHE: dict[str, Any] = {}


class _GLFunctions:
    """Named functions, typed after 2.1 (the ones opengl32 exports itself) and the 3.3 additions."""

    _fn: ClassVar[Any]

    def __getattr__(self, name: str) -> Any:
        # Every entry point in _GL_SPECS is installed as a property below; this fallback
        # only satisfies attribute access for dynamically resolved names (and keeps mypy
        # from flagging each GL call site).
        if name in self.__dict__:
            return self.__dict__[name]
        raise AttributeError(name)


def _resolve(self: _GLFunctions, name: str) -> Any:
    # Resolved driver function pointers are valid across contexts of the same driver, so
    # cache process-wide: re-resolving via wglGetProcAddress for every new context is both
    # slow and occasionally flaky when a previous context was just destroyed.
    if name in _FN_CACHE:
        self.__dict__[name] = _FN_CACHE[name]
        return _FN_CACHE[name]
    if name in self.__dict__:
        return self.__dict__[name]
    args, restype, optional = _SPECS_BY_NAME[name]
    try:
        fn = _load_one(name, restype)
    except AttributeError:
        if not optional:
            raise
        self.__dict__[name] = _FN_CACHE[name] = None
        return None
    fn.argtypes = args
    self.__dict__[name] = _FN_CACHE[name] = fn
    return fn


_GLFunctions._fn = _resolve
for _name in _SPECS_BY_NAME:
    def _getter(self: _GLFunctions, _name: str = _name) -> Any:
        return self._fn(_name)

    setattr(_GLFunctions, _name, property(_getter))

# GL constants (values from the GL 3.3 registry).
(GL_TEXTURE_2D, GL_TEXTURE0, GL_TEXTURE1, GL_RGBA, GL_BGRA) = (0x0DE1, 0x84C0, 0x84C1, 0x1908, 0x80E1)
(GL_RGBA8, GL_UNSIGNED_BYTE, GL_UNSIGNED_INT, GL_LINEAR, GL_LINEAR_MIPMAP_LINEAR) = (0x8058, 0x1401, 0x1405, 0x2601, 0x2703)
(GL_CLAMP_TO_EDGE, GL_TEXTURE_WRAP_S, GL_TEXTURE_WRAP_T, GL_TEXTURE_MAG_FILTER, GL_TEXTURE_MIN_FILTER) = (0x812F, 0x2802, 0x2803, 0x2800, 0x2801)
(GL_VERTEX_SHADER, GL_FRAGMENT_SHADER, GL_COMPILE_STATUS, GL_LINK_STATUS, GL_ARRAY_BUFFER) = (0x8B31, 0x8B30, 0x8B81, 0x8B82, 0x8892)
(GL_UNIFORM_BUFFER, GL_STATIC_DRAW, GL_DYNAMIC_DRAW, GL_UNPACK_ROW_LENGTH, GL_UNPACK_SKIP_ROWS) = (0x8A11, 0x88E4, 0x88E8, 0x0CF2, 0x0CF3)
(GL_UNPACK_SKIP_PIXELS, GL_UNPACK_ALIGNMENT, GL_UNIFORM_OFFSET, GL_UNIFORM_BLOCK_DATA_SIZE, GL_FLOAT) = (0x0CF4, 0x0CF5, 0x8A3B, 0x8A40, 0x1406)
(GL_TRIANGLES, GL_FRAMEBUFFER, GL_READ_FRAMEBUFFER, GL_DRAW_FRAMEBUFFER, GL_DRAW_BINDING) = (0x0004, 0x8D40, 0x8CA8, 0x8CA9, 0x8CA6)
(GL_READ_BINDING, GL_COLOR_ATTACHMENT0, GL_RENDERBUFFER, GL_RGBA16F, GL_HALF_FLOAT) = (0x8CAA, 0x8CE0, 0x8D41, 0x881A, 0x140B)
(GL_FRAMEBUFFER_COMPLETE, GL_COLOR_BUFFER_BIT, GL_SCISSOR_TEST, GL_MULTISAMPLE, GL_DEPTH_TEST) = (0x8CD5, 0x4000, 0x0C11, 0x809D, 0x0B71)
(GL_BLEND, GL_NEAREST, GL_EXTENSIONS, GL_STREAM_DRAW, GL_PIXEL_UNPACK_BUFFER) = (0x0BE2, 0x2600, 0x1F03, 0x88E0, 0x88EC)
(GL_PIXEL_PACK_BUFFER, GL_RED, GL_R8, GL_RGB, GL_RGB8) = (0x88ED, 0x1903, 0x8229, 0x1907, 0x8051)
(GL_RG, GL_RG16F) = (0x8227, 0x822F)
(GL_RGB565, GL_UNSIGNED_SHORT_5_6_5, GL_R11F_G11F_B10F, GL_UNSIGNED_INT_10F_11F_11F_REV, GL_TEXTURE_MAX_LEVEL) = (0x8D62, 0x8363, 0x8C3A, 0x8C3B, 0x813D)
(GL_TEXTURE_BASE_LEVEL, GL_TIME_ELAPSED, GL_QUERY_RESULT, GL_QUERY_RESULT_AVAILABLE, GL_QUERY_COUNTER_BITS) = (0x813C, 0x88BF, 0x8866, 0x8867, 0x8864)
(GL_PROGRAM_BINARY_LENGTH, GL_NUM_PROGRAM_BINARY_FORMATS, GL_VENDOR, GL_RENDERER, GL_VERSION) = (0x8741, 0x87FE, 0x1F00, 0x1F01, 0x1F02)
(GL_MAX_TEXTURE_SIZE, GL_MAX_UNIFORM_BLOCK_SIZE, GL_CURRENT_PROGRAM) = (0x0D33, 0x8DFE, 0x8B8D)

_current: _GLFunctions | None = None


def make_current() -> _GLFunctions:
    """Returns the GL function set bound to the current context (call with the QOpenGLWidget's context current)."""
    global _current
    _current = _GLFunctions()
    return _current


def current() -> _GLFunctions:
    """The last function set made by make_current(). Function pointers are shared between contexts."""
    if _current is None:
        return make_current()
    return _current


def gl_string(gl: _GLFunctions, which: int) -> str:
    return (gl.glGetString(which) or b"").decode("latin1")


def _shader_cache_dir() -> str | None:
    import os

    path = os.environ.get("LIQUID_GLASS_SHADER_CACHE_DIR")
    if not path:
        try:
            from ._qt import QStandardPaths

            base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.CacheLocation)
            path = base + "/liquid_glass/shaders" if base else None
        except (ImportError, RuntimeError, AttributeError):
            path = None
    if not path:
        return None
    try:
        os.makedirs(path, exist_ok=True)
    except OSError:
        return None
    return path


def _program_cache_key(gl: _GLFunctions, vertex_src: str, fragment_src: str, attribs) -> str | None:
    import hashlib

    try:
        vendor = gl_string(gl, GL_VENDOR)
        renderer = gl_string(gl, GL_RENDERER)
        version = gl_string(gl, GL_VERSION)
    except (AttributeError, TypeError, ValueError):
        return None
    payload = f"{vendor}|{renderer}|{version}|{attribs}|{vertex_src}|{fragment_src}"
    return hashlib.sha256(payload.encode()).hexdigest()[:24]


def _try_load_program_binary(gl: _GLFunctions, key: str, cache_dir: str) -> int | None:
    """Load a cached program binary; returns the linked program or None."""
    import struct

    try:
        if gl.glGetProgramBinary is None or gl.glProgramBinary is None:
            return None
        nformats = ctypes.c_int(0)
        gl.glGetIntegerv(GL_NUM_PROGRAM_BINARY_FORMATS, ctypes.byref(nformats))
        if nformats.value <= 0:
            return None
        path = cache_dir + "/" + key + ".bin"
        with open(path, "rb") as f:
            data = f.read()
        if len(data) < 5:
            return None
        (fmt,) = struct.unpack("<I", data[:4])
        prog = gl.glCreateProgram()
        buf = ctypes.create_string_buffer(data[4:], len(data) - 4)
        gl.glProgramBinary(prog, fmt, ctypes.c_void_p(ctypes.addressof(buf)), len(data) - 4)
        ok = ctypes.c_int(0)
        gl.glGetProgramiv(prog, GL_LINK_STATUS, ctypes.byref(ok))
        if not ok.value:
            gl.glDeleteProgram(prog)
            try:
                import os as _os

                _os.remove(path)
            except OSError:
                pass
            return None
        return prog
    except (AttributeError, OSError, TypeError, ValueError, struct.error):
        return None


def _store_program_binary(gl: _GLFunctions, prog: int, key: str, cache_dir: str) -> None:
    import struct

    try:
        if gl.glGetProgramBinary is None:
            return
        length = ctypes.c_int(0)
        gl.glGetProgramiv(prog, GL_PROGRAM_BINARY_LENGTH, ctypes.byref(length))
        if length.value <= 0:
            return
        buf = ctypes.create_string_buffer(length.value)
        bin_len = ctypes.c_int(0)
        fmt = ctypes.c_uint(0)
        gl.glGetProgramBinary(prog, length.value, ctypes.byref(bin_len), ctypes.byref(fmt),
                              ctypes.c_void_p(ctypes.addressof(buf)))
        if bin_len.value <= 0:
            return
        with open(cache_dir + "/" + key + ".bin", "wb") as f:
            f.write(struct.pack("<I", fmt.value))
            f.write(buf.raw[: bin_len.value])
    except (AttributeError, OSError, TypeError, ValueError, struct.error):
        pass


def compile_program(gl: _GLFunctions, vertex_src: str, fragment_src: str, attribs: list[tuple[int, str]]) -> int:
    cache_dir = _shader_cache_dir()
    cache_key = _program_cache_key(gl, vertex_src, fragment_src, attribs) if cache_dir else None
    if cache_dir and cache_key:
        cached = _try_load_program_binary(gl, cache_key, cache_dir)
        if cached:
            return cached

    def compile_shader(kind: int, src: str) -> int:
        sh = gl.glCreateShader(kind)
        buf = src.encode()
        arr = (ctypes.c_char_p * 1)(buf)
        gl.glShaderSource(sh, 1, arr, None)
        gl.glCompileShader(sh)
        ok = ctypes.c_int(0)
        gl.glGetShaderiv(sh, GL_COMPILE_STATUS, ctypes.byref(ok))
        if not ok.value:
            log = ctypes.create_string_buffer(8192)
            gl.glGetShaderInfoLog(sh, 8192, None, log)
            raise RuntimeError("shader failed to compile: " + log.value.decode(errors="replace"))
        return sh

    vs = compile_shader(GL_VERTEX_SHADER, vertex_src)
    fs = compile_shader(GL_FRAGMENT_SHADER, fragment_src)
    prog = gl.glCreateProgram()
    gl.glAttachShader(prog, vs)
    gl.glAttachShader(prog, fs)
    for index, name in attribs:
        gl.glBindAttribLocation(prog, index, name.encode())
    gl.glLinkProgram(prog)
    ok = ctypes.c_int(0)
    gl.glGetProgramiv(prog, GL_LINK_STATUS, ctypes.byref(ok))
    if not ok.value:
        log = ctypes.create_string_buffer(8192)
        gl.glGetProgramInfoLog(prog, 8192, None, log)
        raise RuntimeError("program failed to link: " + log.value.decode(errors="replace"))
    gl.glDeleteShader(vs)
    gl.glDeleteShader(fs)
    if cache_dir and cache_key:
        _store_program_binary(gl, prog, cache_key, cache_dir)
    return prog
