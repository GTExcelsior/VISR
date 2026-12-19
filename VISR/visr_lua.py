"""A small LuaJIT binding over ctypes: just enough to run Path of Building inside VISR.

No compiled Python package is needed. On Windows VISR loads the LuaJIT that Path of Building 2
itself ships (lua51.dll in the PoB folder), a file Windows already lets run on the player's PC
(this matters with Smart App Control). On Linux it loads the system LuaJIT (libluajit-5.1).
Both are LuaJIT 2.1 with the Lua 5.1 C API.

One Lua state must only be used from one thread at a time (visr_pob_engine keeps it on its own
worker thread).
"""
from __future__ import annotations

import ctypes
import ctypes.util
import os
import sys
from pathlib import Path
from typing import Callable

LUA_GLOBALSINDEX = -10002
LUA_TSTRING = 4
_cfunc = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p)


class LuaError(RuntimeError):
    pass


def _bind(lib) -> None:
    sig = {
        "luaL_newstate": (ctypes.c_void_p, []),
        "luaL_openlibs": (None, [ctypes.c_void_p]),
        "luaL_loadbuffer": (ctypes.c_int, [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p]),
        "lua_pcall": (ctypes.c_int, [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int]),
        "lua_tolstring": (ctypes.c_void_p, [ctypes.c_void_p, ctypes.c_int, ctypes.POINTER(ctypes.c_size_t)]),
        "lua_settop": (None, [ctypes.c_void_p, ctypes.c_int]),
        "lua_gettop": (ctypes.c_int, [ctypes.c_void_p]),
        "lua_type": (ctypes.c_int, [ctypes.c_void_p, ctypes.c_int]),
        "lua_getfield": (None, [ctypes.c_void_p, ctypes.c_int, ctypes.c_char_p]),
        "lua_setfield": (None, [ctypes.c_void_p, ctypes.c_int, ctypes.c_char_p]),
        "lua_pushlstring": (None, [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t]),
        "lua_pushcclosure": (None, [ctypes.c_void_p, _cfunc, ctypes.c_int]),
        "lua_close": (None, [ctypes.c_void_p]),
    }
    for name, (res, args) in sig.items():
        fn = getattr(lib, name)
        fn.restype, fn.argtypes = res, args


def library_candidates(pob_install: Path | None, configured: str | None = None) -> list[Path | str]:
    """Where to look for LuaJIT, best first."""
    out: list[Path | str] = []
    if configured:
        out.append(Path(os.path.expandvars(os.path.expanduser(configured))))
    if sys.platform == "win32":
        if pob_install:
            out += [pob_install / "lua51.dll", pob_install.parent / "runtime" / "lua51.dll"]
    else:
        found = ctypes.util.find_library("luajit-5.1")
        if found:
            out.append(found)
        out += ["libluajit-5.1.so.2", "libluajit-5.1.so", "libluajit-5.1.2.dylib", "libluajit-5.1.dylib"]
    return out


def load_library(candidates: list[Path | str]):
    errors = []
    for c in candidates:
        if isinstance(c, Path) and not c.is_file():
            continue
        try:
            if sys.platform == "win32" and isinstance(c, Path):
                # lua51.dll needs the Visual C++ runtime PoB keeps next to it
                os.add_dll_directory(str(c.parent))
            lib = ctypes.CDLL(str(c))
            _bind(lib)
            return lib, str(c)
        except (OSError, AttributeError) as exc:
            errors.append(f"{c}: {exc}")
    raise LuaError("LuaJIT not found" + (f" ({'; '.join(errors)})" if errors else
                   " (Linux: install libluajit-5.1-2 / luajit; or set luajit_path)"))


class Lua:
    def __init__(self, lib) -> None:
        self.lib = lib
        self.L = lib.luaL_newstate()
        if not self.L:
            raise LuaError("couldn't create a Lua state")
        lib.luaL_openlibs(self.L)
        self._callbacks: list = []  # keep ctypes callbacks alive as long as the state

    # ------------------------------------------------------------------ helpers
    def _string(self, idx: int) -> str | None:
        n = ctypes.c_size_t()
        p = self.lib.lua_tolstring(self.L, idx, ctypes.byref(n))
        if not p:
            return None
        return ctypes.string_at(p, n.value).decode("utf-8", "replace")

    def _check(self, status: int) -> None:
        if status != 0:
            msg = self._string(-1) or f"Lua error {status}"
            self.lib.lua_settop(self.L, -2)
            raise LuaError(msg)

    def _push(self, s: str) -> None:
        b = s.encode("utf-8")
        self.lib.lua_pushlstring(self.L, b, len(b))

    # ------------------------------------------------------------------ API
    def execute(self, code: str, name: str = "=visr") -> str | None:
        """Run a chunk; returns its first result as a string (or None)."""
        b = code.encode("utf-8")
        top = self.lib.lua_gettop(self.L)
        self._check(self.lib.luaL_loadbuffer(self.L, b, len(b), name.encode("utf-8")))
        self._check(self.lib.lua_pcall(self.L, 0, 1, 0))
        out = self._string(-1) if self.lib.lua_type(self.L, -1) in (LUA_TSTRING, 3) else None
        self.lib.lua_settop(self.L, top)
        return out

    def call(self, fname: str, *args: str) -> str | None:
        """Call a global Lua function with string arguments; returns its result as a string."""
        top = self.lib.lua_gettop(self.L)
        self.lib.lua_getfield(self.L, LUA_GLOBALSINDEX, fname.encode("utf-8"))
        for a in args:
            self._push(a)
        self._check(self.lib.lua_pcall(self.L, len(args), 1, 0))
        out = self._string(-1) if self.lib.lua_type(self.L, -1) in (LUA_TSTRING, 3) else None
        self.lib.lua_settop(self.L, top)
        return out

    def set_global(self, name: str, value: str) -> None:
        self._push(value)
        self.lib.lua_setfield(self.L, LUA_GLOBALSINDEX, name.encode("utf-8"))

    def register(self, name: str, fn: Callable[[str], str]) -> None:
        """Expose fn(str) -> str to Lua as a global function. Errors come back as nil."""
        lib = self.lib

        def tramp(L):
            try:
                n = ctypes.c_size_t()
                p = lib.lua_tolstring(L, 1, ctypes.byref(n))
                arg = ctypes.string_at(p, n.value).decode("utf-8", "replace") if p else ""
                b = fn(arg).encode("utf-8")
                lib.lua_pushlstring(L, b, len(b))
                return 1
            except Exception:  # noqa: BLE001 - a Python error must never unwind through Lua
                return 0

        cb = _cfunc(tramp)
        self._callbacks.append(cb)
        lib.lua_pushcclosure(self.L, cb, 0)
        lib.lua_setfield(self.L, LUA_GLOBALSINDEX, name.encode("utf-8"))

    def close(self) -> None:
        if self.L:
            self.lib.lua_close(self.L)
            self.L = None
