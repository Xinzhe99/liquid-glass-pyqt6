"""Minimal ctypes OpenGL 3.3 core wrapper.

PyQt6 does not expose the GL function table to Python, so points, lines and triangles are
drawn through opengl32.dll (Windows) / libGL.so.1 + libGLX.so.0 + libEGL.so.1 (Linux) /
the OpenGL framework (macOS). The context itself is created by Qt (QOpenGLWidget).
"""
from __future__ import annotations

import ctypes
import sys
from typing import Any, ClassVar

_SYSTEM = {"win32": True}.get(sys.platform) is True


def _load(pointers: tuple):
    libs: list[Any] = []
    if _SYSTEM:
        libs = [ctypes.WinDLL("opengl32.dll")]
    elif sys.platform == "darwin":
        libs = [ctypes.CDLL("/System/Library/Frameworks/OpenGL.framework/OpenGL")]
    else:
        libs = [ctypes.CDLL(name) for name in ("libGL.so.1", "libGLX.so.0", "libEGL.so.1")]
    for name, restype in pointers:
        fn = None
        for lib in libs:
            try:
                f = getattr(lib, name)
                f.restype = restype
                fn = f
                break
            except AttributeError:
                continue
        if _SYSTEM:
            # opengl32.dll exports the 1.1 functions; everything later comes from wglGetProcAddress.
            wgl = libs[0].wglGetProcAddress
            wgl.restype = ctypes.c_void_p
            wgl.argtypes = (ctypes.c_char_p,)
            addr = wgl(name.encode())
            if addr and addr not in (1, 2, 3):
                fn = _PROTO(restype)(addr)
        if fn is None:
            raise AttributeError(f"OpenGL function {name} not found")
        yield name, fn


# Windows GL entry points are __stdcall; cdecl here corrupts the stack on the first 3.3 call.
_PROTO = ctypes.WINFUNCTYPE if _SYSTEM else ctypes.CFUNCTYPE


class _GLFunctions:
    """Named functions, typed after 2.1 (the ones opengl32 exports itself) and the 3.3 additions."""

    _fn: ClassVar[Any]

    def __getattr__(self, name: str) -> Any:
        # Every entry point in _ARGS/_TYPES is installed as a property below;
        # this fallback only satisfies attribute access for dynamically
        # resolved names (and keeps mypy from flagging each GL call site).
        if name in self.__dict__:
            return self.__dict__[name]
        raise AttributeError(name)


def _install(names_types) -> None:
    for name, typ in names_types:

        def _getter(self: _GLFunctions, _name: str = name, _typ: Any = typ) -> Any:
            return self._fn(_name, _typ)

        setattr(_GLFunctions, name, property(_getter))


# Functions some drivers/software renderers lack: access returns None (cached)
# instead of raising, so callers can feature-check with `is not None`.
_OPTIONAL_FUNCS = {
    "glDrawArraysInstanced",
    "glGenQueries",
    "glDeleteQueries",
    "glBeginQuery",
    "glEndQuery",
    "glGetQueryObjectuiv",
    "glGetQueryObjectui64v",
    "glGetProgramBinary",
    "glProgramBinary",
}


_FN_CACHE: dict[str, Any] = {}


def _fn(self, name, typ):
    # Resolved driver function pointers are valid across contexts of the same
    # driver, so cache process-wide: re-resolving via wglGetProcAddress for
    # every new context is both slow and occasionally flaky when a previous
    # context was just destroyed.
    if name in _FN_CACHE:
        cached = _FN_CACHE[name]
        self.__dict__[name] = cached
        return cached
    if name in self.__dict__:
        return self.__dict__[name]
    fn: Any = None
    try:
        for n, f in _load(((name, typ),)):
            fn = f
    except AttributeError:
        if name not in _OPTIONAL_FUNCS:
            raise
        self.__dict__[name] = None
        _FN_CACHE[name] = None
        return None
    fn.argtypes = _ARGS.get(name)
    self.__dict__[name] = fn
    _FN_CACHE[name] = fn
    return fn


_GLFunctions._fn = _fn

_U = ctypes.c_uint
_I = ctypes.c_int
_F = ctypes.c_float
_V = ctypes.c_void_p
_PU = ctypes.POINTER(_U)
_PI = ctypes.POINTER(_I)
_ARGS = {
    "glGetString": (_U,),
    "glGetIntegerv": (_U, _PI),
    "glEnable": (_U,),
    "glDisable": (_U,),
    "glBlendFunc": (_U, _U),
    "glViewport": (_I, _I, _I, _I),
    "glScissor": (_I, _I, _I, _I),
    "glClearColor": (_F, _F, _F, _F),
    "glClear": (_U,),
    "glGenTextures": (_I, _PU),
    "glBindTexture": (_U, _U),
    "glTexImage2D": (_U, _I, _I, _I, _I, _I, _U, _U, _V),
    "glTexSubImage2D": (_U, _I, _I, _I, _I, _I, _U, _U, _V),
    "glTexParameteri": (_U, _U, _I),
    "glGenerateMipmap": (_U,),
    "glPixelStorei": (_U, _I),
    "glActiveTexture": (_U,),
    "glDeleteTextures": (_I, _PU),
    "glCreateShader": (_U,),
    "glShaderSource": (_U, _I, ctypes.POINTER(ctypes.c_char_p), _PI),
    "glCompileShader": (_U,),
    "glGetShaderiv": (_U, _U, _PI),
    "glGetShaderInfoLog": (_U, _I, _PI, _V),
    "glCreateProgram": (),
    "glAttachShader": (_U, _U),
    "glLinkProgram": (_U,),
    "glGetProgramiv": (_U, _U, _PI),
    "glGetProgramInfoLog": (_U, _I, _PI, _V),
    "glDeleteShader": (_U,),
    "glDeleteProgram": (_U,),
    "glUseProgram": (_U,),
    "glGetUniformLocation": (_U, ctypes.c_char_p),
    "glUniform1i": (_I, _I),
    "glUniform1f": (_I, _F),
    "glUniform2f": (_I, _F, _F),
    "glUniform3f": (_I, _F, _F, _F),
    "glUniform4f": (_I, _F, _F, _F, _F),
    "glGenBuffers": (_I, _PU),
    "glBindBuffer": (_U, _U),
    "glBufferData": (_U, ctypes.c_ssize_t, _V, _U),
    "glBufferSubData": (_U, ctypes.c_ssize_t, ctypes.c_ssize_t, _V),
    "glDeleteBuffers": (_I, _PU),
    "glBindBufferBase": (_U, _U, _U),
    "glGetUniformBlockIndex": (_U, ctypes.c_char_p),
    "glUniformBlockBinding": (_U, _U, _U),
    "glGetActiveUniformsiv": (_U, _U, _PU, _U, _PI),
    "glGetActiveUniformBlockiv": (_U, _U, _U, _PI),
    "glGetUniformIndices": (_U, _U, ctypes.POINTER(ctypes.c_char_p), _PU),
    "glGenVertexArrays": (_I, _PU),
    "glBindVertexArray": (_U,),
    "glDeleteVertexArrays": (_I, _PU),
    "glEnableVertexAttribArray": (_U,),
    "glVertexAttribPointer": (_U, _I, _U, ctypes.c_ubyte, _I, _V),
    "glBindAttribLocation": (_U, _U, ctypes.c_char_p),
    "glDrawArrays": (_U, _I, _I),
    "glGenFramebuffers": (_I, _PU),
    "glBindFramebuffer": (_U, _U),
    "glDeleteFramebuffers": (_I, _PU),
    "glFramebufferTexture2D": (_U, _U, _U, _U, _I),
    "glGenRenderbuffers": (_I, _PU),
    "glBindRenderbuffer": (_U, _U),
    "glRenderbufferStorageMultisample": (_U, _I, _U, _I, _I),
    "glFramebufferRenderbuffer": (_U, _U, _U, _U),
    "glDeleteRenderbuffers": (_I, _PU),
    "glCheckFramebufferStatus": (_U,),
    "glBlitFramebuffer": (_I, _I, _I, _I, _I, _I, _I, _I, _U, _U),
    "glReadPixels": (_I, _I, _I, _I, _U, _U, _V),
    "glReadBuffer": (_U,),
    "glFinish": (),
    "glGetError": (),
    # Optional (Phase 2): instancing, timer queries, program binaries.
    "glDrawArraysInstanced": (_U, _I, _I, _I),
    "glGenQueries": (_I, ctypes.POINTER(ctypes.c_uint)),
    "glDeleteQueries": (_I, ctypes.POINTER(ctypes.c_uint)),
    "glBeginQuery": (_U, _U),
    "glEndQuery": (_U,),
    "glGetQueryObjectuiv": (_U, _U, ctypes.POINTER(ctypes.c_uint)),
    "glGetQueryObjectui64v": (_U, _U, ctypes.POINTER(ctypes.c_uint64)),
    "glGetProgramBinary": (_U, _I, ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_uint), _V),
    "glProgramBinary": (_U, _U, _V, _I),
}


# Functions as (name, restype); arguments are untyped (ctypes passes ints and pointers fine).
_FUNCS = [
    ("glGetString", ctypes.c_char_p),
    ("glGetIntegerv", None),
    ("glEnable", None),
    ("glDisable", None),
    ("glBlendFunc", None),
    ("glViewport", None),
    ("glScissor", None),
    ("glClearColor", None),
    ("glClear", None),
    ("glGenTextures", None),
    ("glBindTexture", None),
    ("glTexImage2D", None),
    ("glTexSubImage2D", None),
    ("glTexParameteri", None),
    ("glGenerateMipmap", None),
    ("glPixelStorei", None),
    ("glActiveTexture", None),
    ("glDeleteTextures", None),
    ("glCreateShader", ctypes.c_uint),
    ("glShaderSource", None),
    ("glCompileShader", None),
    ("glGetShaderiv", None),
    ("glGetShaderInfoLog", None),
    ("glCreateProgram", ctypes.c_uint),
    ("glAttachShader", None),
    ("glLinkProgram", None),
    ("glGetProgramiv", None),
    ("glGetProgramInfoLog", None),
    ("glDeleteShader", None),
    ("glDeleteProgram", None),
    ("glUseProgram", None),
    ("glGetUniformLocation", ctypes.c_int),
    ("glUniform1i", None),
    ("glUniform1f", None),
    ("glUniform2f", None),
    ("glUniform3f", None),
    ("glUniform4f", None),
    ("glGenBuffers", None),
    ("glBindBuffer", None),
    ("glBufferData", None),
    ("glBufferSubData", None),
    ("glDeleteBuffers", None),
    ("glBindBufferBase", None),
    ("glGetUniformBlockIndex", ctypes.c_uint),
    ("glUniformBlockBinding", None),
    ("glGetActiveUniformsiv", None),
    ("glGetActiveUniformBlockiv", None),
    ("glGetUniformIndices", None),
    ("glGenVertexArrays", None),
    ("glBindVertexArray", None),
    ("glDeleteVertexArrays", None),
    ("glEnableVertexAttribArray", None),
    ("glVertexAttribPointer", None),
    ("glBindAttribLocation", None),
    ("glDrawArrays", None),
    ("glGenFramebuffers", None),
    ("glBindFramebuffer", None),
    ("glDeleteFramebuffers", None),
    ("glFramebufferTexture2D", None),
    ("glGenRenderbuffers", None),
    ("glBindRenderbuffer", None),
    ("glRenderbufferStorageMultisample", None),
    ("glFramebufferRenderbuffer", None),
    ("glDeleteRenderbuffers", None),
    ("glCheckFramebufferStatus", ctypes.c_uint),
    ("glBlitFramebuffer", None),
    ("glReadPixels", None),
    ("glReadBuffer", None),
    ("glFinish", None),
    ("glGetError", ctypes.c_uint),
    ("glDrawArraysInstanced", None),
    ("glGenQueries", None),
    ("glDeleteQueries", None),
    ("glBeginQuery", None),
    ("glEndQuery", None),
    ("glGetQueryObjectuiv", None),
    ("glGetQueryObjectui64v", None),
    ("glGetProgramBinary", None),
    ("glProgramBinary", None),
]

_install(_FUNCS)

GL_TEXTURE_2D = 0x0DE1
GL_TEXTURE0 = 0x84C0
GL_TEXTURE1 = 0x84C1
GL_RGBA = 0x1908
GL_BGRA = 0x80E1
GL_RGBA8 = 0x8058
GL_UNSIGNED_BYTE = 0x1401
GL_UNSIGNED_INT = 0x1405
GL_LINEAR = 0x2601
GL_LINEAR_MIPMAP_LINEAR = 0x2703
GL_CLAMP_TO_EDGE = 0x812F
GL_TEXTURE_WRAP_S = 0x2802
GL_TEXTURE_WRAP_T = 0x2803
GL_TEXTURE_MAG_FILTER = 0x2800
GL_TEXTURE_MIN_FILTER = 0x2801
GL_VERTEX_SHADER = 0x8B31
GL_FRAGMENT_SHADER = 0x8B30
GL_COMPILE_STATUS = 0x8B81
GL_LINK_STATUS = 0x8B82
GL_ARRAY_BUFFER = 0x8892
GL_UNIFORM_BUFFER = 0x8A11
GL_STATIC_DRAW = 0x88E4
GL_DYNAMIC_DRAW = 0x88E8
GL_UNPACK_ROW_LENGTH = 0x0CF2
GL_UNPACK_SKIP_ROWS = 0x0CF3
GL_UNPACK_SKIP_PIXELS = 0x0CF4
GL_UNPACK_ALIGNMENT = 0x0CF5
GL_UNIFORM_OFFSET = 0x8A3B
GL_UNIFORM_BLOCK_DATA_SIZE = 0x8A40
GL_FLOAT = 0x1406
GL_TRIANGLES = 0x0004
GL_FRAMEBUFFER = 0x8D40
GL_READ_FRAMEBUFFER = 0x8CA8
GL_DRAW_FRAMEBUFFER = 0x8CA9
GL_DRAW_BINDING = 0x8CA6
GL_READ_BINDING = 0x8CAA
GL_COLOR_ATTACHMENT0 = 0x8CE0
GL_RENDERBUFFER = 0x8D41
GL_RGBA16F = 0x881A
GL_HALF_FLOAT = 0x140B
GL_FRAMEBUFFER_COMPLETE = 0x8CD5
GL_COLOR_BUFFER_BIT = 0x4000
GL_SCISSOR_TEST = 0x0C11
GL_MULTISAMPLE = 0x809D
GL_DEPTH_TEST = 0x0B71
GL_BLEND = 0x0BE2
GL_NEAREST = 0x2600
GL_EXTENSIONS = 0x1F03

# Phase 2 additions (instancing, compact textures, timer queries, binaries).
GL_STREAM_DRAW = 0x88E0
GL_PIXEL_UNPACK_BUFFER = 0x88EC
GL_PIXEL_PACK_BUFFER = 0x88ED
GL_RED = 0x1903
GL_R8 = 0x8229
GL_RGB = 0x1907
GL_RGB8 = 0x8051
GL_RGB565 = 0x8D62
GL_UNSIGNED_SHORT_5_6_5 = 0x8363
GL_R11F_G11F_B10F = 0x8C3A
GL_UNSIGNED_INT_10F_11F_11F_REV = 0x8C3B
GL_TEXTURE_MAX_LEVEL = 0x813D
GL_TEXTURE_BASE_LEVEL = 0x813C
GL_TIME_ELAPSED = 0x88BF
GL_QUERY_RESULT = 0x8866
GL_QUERY_RESULT_AVAILABLE = 0x8867
GL_QUERY_COUNTER_BITS = 0x8864
GL_PROGRAM_BINARY_LENGTH = 0x8741
GL_NUM_PROGRAM_BINARY_FORMATS = 0x87FE
GL_VENDOR = 0x1F00
GL_RENDERER = 0x1F01
GL_VERSION = 0x1F02
GL_MAX_TEXTURE_SIZE = 0x0D33
GL_MAX_UNIFORM_BLOCK_SIZE = 0x8DFE
GL_CURRENT_PROGRAM = 0x8B8D

_current: _GLFunctions | None = None


def make_current() -> _GLFunctions:
    """Returns the GL function set bound to the current context (call with the QOpenGLWidget's context current)."""
    global _current
    gl = _GLFunctions()
    _current = gl
    return gl


def current() -> _GLFunctions:
    """The last function set made by make_current(). Function pointers are shared between contexts."""
    if _current is None:
        return make_current()
    return _current


def gl_string(gl: _GLFunctions, which: int) -> str:
    return (gl.glGetString(which) or b"").decode("latin1")


def _shader_cache_dir() -> str | None:
    import os

    override = os.environ.get("LIQUID_GLASS_SHADER_CACHE_DIR")
    if override:
        try:
            os.makedirs(override, exist_ok=True)
            return override
        except OSError:
            return None
    try:
        from PyQt6.QtCore import QStandardPaths

        base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.CacheLocation)
    except (ImportError, RuntimeError, AttributeError):
        return None
    if not base:
        return None
    path = base + "/liquid_glass/shaders"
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
