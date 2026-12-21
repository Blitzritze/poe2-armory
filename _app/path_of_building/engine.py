"""Loads LuaJIT as a library and runs Lua code in this process. Only standard library of Python.

The library is a copy of lua51.dll from the folder of Path of Building 2, see pob_calc.libraries().
A crash inside of the library ends this process, so it must never be the process of the app: see worker.py and pob_calc.py.
"""
from __future__ import annotations

import ctypes
import os
import time
import zlib
from pathlib import Path

GLOBALS = -10002  # LUA_GLOBALSINDEX of Lua 5.1
MAX_UNPACKED = 64_000_000
Function = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p)
SIGNATURES = {  # result, arguments
    "luaL_newstate": (ctypes.c_void_p, []),
    "luaL_openlibs": (None, [ctypes.c_void_p]),
    "luaL_loadbuffer": (ctypes.c_int, [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p]),
    "lua_pcall": (ctypes.c_int, [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int]),
    "lua_gettop": (ctypes.c_int, [ctypes.c_void_p]),
    "lua_settop": (None, [ctypes.c_void_p, ctypes.c_int]),
    "lua_tolstring": (ctypes.c_void_p, [ctypes.c_void_p, ctypes.c_int, ctypes.POINTER(ctypes.c_size_t)]),
    "lua_pushlstring": (None, [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t]),
    "lua_pushnumber": (None, [ctypes.c_void_p, ctypes.c_double]),
    "lua_pushnil": (None, [ctypes.c_void_p]),
    "lua_pushcclosure": (None, [ctypes.c_void_p, Function, ctypes.c_int]),
    "lua_createtable": (None, [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]),
    "lua_getfield": (None, [ctypes.c_void_p, ctypes.c_int, ctypes.c_char_p]),
    "lua_setfield": (None, [ctypes.c_void_p, ctypes.c_int, ctypes.c_char_p]),
    "lua_remove": (None, [ctypes.c_void_p, ctypes.c_int]),
}


class LuaError(RuntimeError):
    pass


class Lua:
    def __init__(self, library: str):
        self.lib = ctypes.CDLL(library, mode=getattr(ctypes, "RTLD_GLOBAL", 0))
        for name, (result, arguments) in SIGNATURES.items():
            f = getattr(self.lib, name)
            f.restype, f.argtypes = result, arguments
        self.state = self.lib.luaL_newstate()
        if not self.state:
            raise LuaError("LuaJIT could not be started")
        self.lib.luaL_openlibs(self.state)
        self._keep: list = []  # ctypes does not keep callbacks alive by itself

    def _text(self, index: int) -> bytes | None:
        size = ctypes.c_size_t()
        p = self.lib.lua_tolstring(self.state, index, ctypes.byref(size))
        return ctypes.string_at(p, size.value) if p else None

    def _push(self, value) -> None:
        if value is None:
            self.lib.lua_pushnil(self.state)
        elif isinstance(value, (int, float)):
            self.lib.lua_pushnumber(self.state, float(value))
        else:
            b = value.encode("utf-8") if isinstance(value, str) else value
            self.lib.lua_pushlstring(self.state, b, len(b))

    def _call(self, arguments: int) -> bytes | None:
        """Calls the function below its arguments and returns the first result as text. An error becomes a LuaError with the call stack."""
        lib, L = self.lib, self.state
        at = lib.lua_gettop(L) - arguments
        failed = lib.lua_pcall(L, arguments, 1, 1)  # 1: debug.traceback, see call() and run()
        result = self._text(at)
        lib.lua_settop(L, 0)
        if failed:
            raise LuaError((result or b"unknown error").decode("utf-8", "replace"))
        return result

    def _handler(self) -> None:
        self.lib.lua_settop(self.state, 0)
        self.lib.lua_getfield(self.state, GLOBALS, b"debug")
        self.lib.lua_getfield(self.state, 1, b"traceback")
        self.lib.lua_remove(self.state, 1)

    def run(self, code: str, name: str) -> bytes | None:
        b = code.encode("utf-8")
        self._handler()
        if self.lib.luaL_loadbuffer(self.state, b, len(b), b"@" + name.encode()):
            problem = self._text(-1)
            raise LuaError((problem or b"").decode("utf-8", "replace"))
        return self._call(0)

    def call(self, name: str, *arguments) -> bytes | None:
        self._handler()
        self.lib.lua_getfield(self.state, GLOBALS, name.encode())
        for a in arguments:
            self._push(a)
        return self._call(len(arguments))

    def table(self, name: str, content: dict) -> None:
        """A global table with texts, numbers and functions of Python. Functions get texts and return a text, a number or None."""
        L = self.state
        self.lib.lua_settop(L, 0)
        self.lib.lua_createtable(L, 0, len(content))
        for key, value in content.items():
            if callable(value):
                wrapped = Function(self._wrap(value))
                self._keep.append(wrapped)
                self.lib.lua_pushcclosure(L, wrapped, 0)
            else:
                self._push(value)
            self.lib.lua_setfield(L, 1, key.encode())
        self.lib.lua_setfield(L, GLOBALS, name.encode())
        self.lib.lua_settop(L, 0)

    def _wrap(self, f):
        def wrapped(state) -> int:
            # The state can be one of a coroutine. No exception may get out of here, LuaJIT could not handle it
            main, self.state = self.state, state
            try:
                try:
                    result = f(*(self._text(i + 1) for i in range(self.lib.lua_gettop(state))))
                except Exception as e:  # noqa: BLE001
                    self._push(None)
                    self._push(f"{type(e).__name__}: {e}")
                    return 2
                self._push(result)
                return 1
            finally:
                self.state = main
        return wrapped


def inflate(data: bytes) -> bytes:
    """zlib, gzip or without a header, as the window program does it. With a limit, a small text can unpack to gigabytes."""
    last = None
    for bits in (47, -15):
        try:
            d = zlib.decompressobj(bits)
            out = d.decompress(data, MAX_UNPACKED)
            if d.unconsumed_tail:
                raise ValueError("unpacked data is too large")
            return out
        except zlib.error as e:
            last = e
    raise last


def deflate(data: bytes, kind: bytes) -> bytes:
    c = zlib.compressobj(9, zlib.DEFLATED, 31 if kind == b"gzip" else 15)
    return c.compress(data) + c.flush()


def start(folder: Path, library: str, modules: str, log) -> Lua:
    """Starts Path of Building 2 without a window: the stand-in for the window, then Launch.lua and the first frame."""
    folder = folder.resolve()
    lua = Lua(library)
    os.chdir(folder)  # the sources load their modules with relative paths
    began = time.perf_counter()
    lua.table("HOST", {"folder": str(folder), "modules": modules, "log": lambda text=b"": log(text.decode("utf-8", "replace")),
                       "inflate": inflate, "deflate": deflate, "clock": lambda: (time.perf_counter() - began) * 1000})
    here = Path(__file__).resolve().parent
    lua.run((here / "window.lua").read_text(encoding="utf-8"), "window.lua")
    lua.run((here / "bridge.lua").read_text(encoding="utf-8"), "bridge.lua")
    return lua
