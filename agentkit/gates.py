"""`agentkit gates SET [--config TOML]`: a named set of gates, one at a time, and a summary table.

The sets are the project's: in `agentkit.toml` as `[gates.set.<name>]`, in the file its `[gates] file` names, or in
`--config`. Each set is a list of commands:

    [gates.set.done]
    gates = [
        { name = "format", run = ["cargo", "fmt", "--all", "--", "--check"] },
        { name = "tests", run = ["cargo", "test"] },
    ]

Each gate runs from the repository root, in order and alone (two builds at once contend for the same build folder);
its whole output goes to `<scratch>/gates-<set>/<n>-<name>.log`. The table gives each gate's verdict and seconds; a
failed gate prints its last lines. Every gate runs even after a failure, so the table is complete; the exit status is
1 if any failed.
"""
from __future__ import annotations

import re
import subprocess
import time
import tomllib
from dataclasses import dataclass
from pathlib import Path

from .textfile import config as project_config
from .textfile import repo_root, scratch_dir

# Lines of a failed gate's log printed under the table.
FAILURE_TAIL_LINES = 12


@dataclass
class Gate:
    name: str
    run: list[str]


def from_sets(sets: dict, name: str, where: str) -> list[Gate]:
    if name not in sets:
        raise SystemExit(f"{where}: no set {name!r} (sets: {', '.join(sorted(sets)) or 'none'})")
    gates = [Gate(**g) for g in sets[name].get("gates", [])]
    if not gates:
        raise SystemExit(f"{where}: set {name!r} has no gates")
    return gates


def load(config: Path, name: str) -> list[Gate]:
    data = tomllib.loads(config.read_text(encoding="utf-8"))
    return from_sets(data.get("set", {}), name, str(config))


def project_gates(root: Path, name: str) -> list[Gate]:
    """The set from the project's config: its `[gates] file`, else its inline `[gates.set.<name>]`."""
    settings = project_config(root)
    if settings.gates_file:
        return load(root / settings.gates_file, name)
    return from_sets(settings.gate_sets, name, "agentkit.toml")


def run(name: str, config: Path | None = None, root: Path | None = None) -> int:
    root = root or repo_root()
    gates = load(config, name) if config else project_gates(root, name)
    logs = scratch_dir(f"gates-{name}", root)
    rows = []
    failures = []
    for number, gate in enumerate(gates, 1):
        log = logs / f"{number}-{re.sub(r'[^A-Za-z0-9]+', '-', gate.name).strip('-')}.log"
        start = time.monotonic()
        with log.open("w", encoding="utf-8") as sink:
            result = subprocess.run(gate.run, cwd=root, stdout=sink, stderr=subprocess.STDOUT)
        seconds = time.monotonic() - start
        verdict = "PASS" if result.returncode == 0 else "FAIL"
        rows.append((verdict, gate.name, seconds))
        if result.returncode != 0:
            failures.append((gate.name, log))
    width = max(len(name) for _, name, _ in rows)
    for verdict, gate_name, seconds in rows:
        print(f"  {verdict}  {gate_name:<{width}}  {seconds:7.1f}s")
    for gate_name, log in failures:
        tail = log.read_text(encoding="utf-8", errors="replace").splitlines()[-FAILURE_TAIL_LINES:]
        print(f"--- {gate_name} ({log.relative_to(root).as_posix()}):")
        print("\n".join(tail))
    print(f"GATES {name}: {'FAIL' if failures else 'PASS'} - {len(failures)} of {len(rows)} failed")
    return 1 if failures else 0
