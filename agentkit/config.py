"""A project's facts, read from `agentkit.toml` at its repository root: the one place a command learns about the repo.

No command hard-codes a path or a tool; each reads this. A repository without the file gets the defaults, which are
the conventions agentkit grew up with (a `target/scratch/` folder, a cargo test runner, nothing read-only, no records).

    [agentkit]
    version = "0.1.0"                  # the core this project is pinned to: a mismatch refuses to run (a stale pin)
    scratch = "target/scratch"         # where every command keeps its logs and specs; never the system temp
    read_only = ["inspiration"]        # folders no command may write (a tracked file inside them stays editable)
    layers = ["tools/kria-dev"]        # folders holding this project's own commands (see `layers.py`)

    [test]
    runner = "cargo"                   # how `agentkit test` runs and reads tests: "cargo" or "pytest"

    [records]                          # optional: `agentkit record` refuses without it
    done = "DONE.md"                   # the file a finished slice's entry goes in, under `## N. <month>`
    gate = ["python", "scripts/check-backlog.py"]   # run after the record; a failure restores every file

    [memory]
    mirror = "agents/memory"           # where `agentkit memory export` mirrors the agents' memory

    [gates]
    file = "tools/kria-dev/gates.toml" # the gate sets; or write them here as [gates.set.<name>]

    [probe]
    trace_env = "KRIA_TRACE_DIR"       # the variable `agentkit probe` sets to its run folder for the code to write to

Paths are relative to the repository root and written with `/`.
"""
from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

FILE = "agentkit.toml"
RUNNERS = ("cargo", "pytest")


@dataclass(frozen=True)
class Records:
    done: str
    gate: list[str] | None


@dataclass(frozen=True)
class Config:
    root: Path
    version: str | None = None
    scratch: str = "target/scratch"
    read_only: tuple[str, ...] = ()
    layers: tuple[str, ...] = ()
    runner: str = "cargo"
    records: Records | None = None
    memory_mirror: str = "agents/memory"
    gates_file: str | None = None
    gate_sets: dict = field(default_factory=dict)
    trace_env: str = "AGENTKIT_TRACE_DIR"


def _strings(value, key: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise SystemExit(f"{FILE}: {key} must be a list of strings")
    return tuple(value)


def parse(text: str, root: Path) -> Config:
    """A config from the file's text; every key is checked, so a typo is refused rather than ignored."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise SystemExit(f"{FILE}: not valid TOML: {error}") from error
    unknown = set(data) - {"agentkit", "test", "records", "memory", "gates", "probe"}
    if unknown:
        raise SystemExit(f"{FILE}: unknown section(s) {', '.join(sorted(unknown))}")
    core = data.get("agentkit", {})
    unknown = set(core) - {"version", "scratch", "read_only", "layers"}
    if unknown:
        raise SystemExit(f"{FILE}: unknown [agentkit] key(s) {', '.join(sorted(unknown))}")
    runner = data.get("test", {}).get("runner", "cargo")
    if runner not in RUNNERS:
        raise SystemExit(f"{FILE}: [test] runner {runner!r} is not one of {', '.join(RUNNERS)}")
    records = None
    if "records" in data:
        section = data["records"]
        if not isinstance(section.get("done"), str):
            raise SystemExit(f"{FILE}: [records] needs done = \"<file>\"")
        gate = section.get("gate")
        records = Records(done=section["done"], gate=list(_strings(gate, "[records] gate")) if gate else None)
    gates = data.get("gates", {})
    unknown = set(gates) - {"file", "set"}
    if unknown:
        raise SystemExit(f"{FILE}: unknown [gates] key(s) {', '.join(sorted(unknown))}")
    if "file" in gates and "set" in gates:
        raise SystemExit(f"{FILE}: [gates] takes a file or sets, not both")
    return Config(
        root=root,
        version=core.get("version"),
        scratch=core.get("scratch", "target/scratch"),
        read_only=_strings(core.get("read_only", []), "[agentkit] read_only"),
        layers=_strings(core.get("layers", []), "[agentkit] layers"),
        runner=runner,
        records=records,
        memory_mirror=data.get("memory", {}).get("mirror", "agents/memory"),
        gates_file=gates.get("file"),
        gate_sets=gates.get("set", {}),
        trace_env=data.get("probe", {}).get("trace_env", "AGENTKIT_TRACE_DIR"),
    )


def load(root: Path) -> Config:
    """The repository's config, or the defaults when it has none."""
    path = root / FILE
    if not path.exists():
        return Config(root=root)
    return parse(path.read_text(encoding="utf-8"), root)


def check_version(config: Config, installed: str) -> None:
    """Refuse a core other than the pinned one: a submodule left behind by a pull runs old code silently otherwise."""
    if config.version is not None and config.version != installed:
        raise SystemExit(
            f"{FILE} pins agentkit {config.version}, this is {installed}: update the pin as a reviewed step, or the "
            f"checkout (git submodule update)"
        )
