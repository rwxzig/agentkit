"""A project's own commands: its layer, plugged into the same command line as the core's.

`[agentkit] layers` lists each layer as `FOLDER:MODULE`, the folder relative to the repository root and put on the
import path, the module imported from it:

    layers = ["tools/kria-dev:kriadev.layer"]

The module defines `register(commands)`: it adds its subcommands to `commands` (an argparse subparsers object) and
returns `{command name: handler}`, each handler taking the parsed arguments and returning the exit status. A layer
builds on the core by importing it (`from agentkit.textfile import scratch_dir`), so its commands keep the core's
guarantees. A layer may not take a core command's name: the core's meaning of a command is the same in every project.
"""
from __future__ import annotations

import importlib
import sys
from collections.abc import Callable

from .config import Config

Handler = Callable[[object], int]


def register(config: Config, commands) -> dict[str, Handler]:
    handlers: dict[str, Handler] = {}
    taken = set(commands.choices)
    for entry in config.layers:
        folder, sep, module_name = entry.partition(":")
        if not sep or not folder or not module_name:
            raise SystemExit(f"agentkit.toml: layer {entry!r} must be FOLDER:MODULE")
        path = str((config.root / folder).resolve())
        if path not in sys.path:
            sys.path.insert(0, path)
        module = importlib.import_module(module_name)
        if not hasattr(module, "register"):
            raise SystemExit(f"layer {module_name}: defines no register(commands)")
        added = module.register(commands)
        clash = (set(added) & taken) | (set(added) & set(handlers))
        if clash:
            raise SystemExit(f"layer {module_name}: command(s) {', '.join(sorted(clash))} already taken")
        handlers.update(added)
    return handlers
