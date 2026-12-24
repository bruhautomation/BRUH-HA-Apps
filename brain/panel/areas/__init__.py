"""The panel's server, one file per area of the house.

Each area holds its own routes (`routes(app)`), its background work and its
state. `server.py` builds the app out of them and starts the loops; nothing
here imports it. An area uses another through its module
(`import areas.chat as chat_area`, then `chat_area.name`), looked up when the
code runs, so two areas may use each other. Three areas are the ground the rest
stand on and import none of the others, so their names are imported directly:
`options`, `common` and `jobs`. Code that runs while a module is being imported
may use only those three.
"""
from __future__ import annotations

import sys
import types


def _loaded() -> list[types.ModuleType]:
    return [mod for name, mod in sorted(sys.modules.items())
            if name.startswith(f"{__name__}.") and mod is not None]


class _Through(types.ModuleType):
    """A module that also reads and replaces the names its areas hold.

    A test that swaps `server._local_now` means the one every area calls, so
    a replacement goes to every module that has the name, and undoing it
    (`mock.patch` deletes, then sets) goes back to the same ones.
    """

    def __getattr__(self, name: str):
        if not name.startswith("__"):
            for mod in _loaded():
                if name in vars(mod):
                    return vars(mod)[name]
        raise AttributeError(f"module {self.__name__!r} has no attribute {name!r}")

    def __setattr__(self, name: str, value) -> None:
        holders = self.__dict__.setdefault("_taken_from", {}).pop(name, None)
        if holders is None:
            holders = [mod for mod in _loaded() if name in vars(mod)]
            if name in vars(self):
                holders.append(self)
        for mod in holders or [self]:
            vars(mod)[name] = value

    def __delattr__(self, name: str) -> None:
        holders = [mod for mod in [*_loaded(), self] if name in vars(mod)]
        if not holders:
            raise AttributeError(name)
        for mod in holders:
            del vars(mod)[name]
        self.__dict__.setdefault("_taken_from", {})[name] = holders


def reach_through(module: types.ModuleType) -> None:
    """Let `module` stand for all the areas (see `_Through`)."""
    module.__class__ = _Through
