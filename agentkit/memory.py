"""`agentkit memory export|import`: keep the agents' memory in the repository, so it survives a new PC.

Claude Code keeps its memory outside the repository (`~/.claude/projects/<the repository path, munged>/memory/`):
one note per fact, indexed by `MEMORY.md`. The owner wants all of it tracked (2026-11-26), so another PC and every
other agent (Codex, Copilot) start from what was learned:

    memory export   the memory directory mirrored into `agents/memory/` (a note removed there is removed here)
    memory import   `agents/memory/` copied into the memory directory (nothing there is removed): a new PC's start

`--memory-dir` overrides the directory (another tool's memory, a test). Notes are markdown; anything else is left
alone. Export before a commit that should carry what a session learned; import once after cloning.
"""
from __future__ import annotations

import re
from pathlib import Path

from .textfile import config, repo_root


def mirror(root: Path) -> Path:
    """The repository's copy of the memory (`[memory] mirror`, default `agents/memory`), relative to its root."""
    return Path(config(root).memory_mirror)


def default_memory_dir(root: Path) -> Path:
    """Claude Code's memory folder for this repository: its path with every `:`, `\\` and `/` made `-`."""
    munged = re.sub(r"[:\\/]", "-", str(root.resolve()))
    return Path.home() / ".claude" / "projects" / munged / "memory"


def _notes(folder: Path) -> dict[str, bytes]:
    return {path.name: path.read_bytes() for path in sorted(folder.glob("*.md"))} if folder.is_dir() else {}


def export(memory_dir: Path | None = None, root: Path | None = None) -> tuple[int, int, int]:
    """Mirror the memory into the repository; returns (written, unchanged, removed)."""
    root = root or repo_root()
    source = _notes(memory_dir or default_memory_dir(root))
    if not source:
        raise SystemExit(f"no notes in {memory_dir or default_memory_dir(root)}")
    target = root / mirror(root)
    target.mkdir(parents=True, exist_ok=True)
    current = _notes(target)
    written = unchanged = 0
    for name, data in source.items():
        if current.get(name) == data:
            unchanged += 1
        else:
            (target / name).write_bytes(data)
            written += 1
    removed = [name for name in current if name not in source]
    for name in removed:
        (target / name).unlink()
    print(f"memory export: {written} written, {unchanged} unchanged, {len(removed)} removed -> {mirror(root).as_posix()}")
    return written, unchanged, len(removed)


def import_(memory_dir: Path | None = None, root: Path | None = None) -> int:
    """Copy the repository's notes into the memory directory; returns how many were written."""
    root = root or repo_root()
    source = _notes(root / mirror(root))
    if not source:
        raise SystemExit(f"no notes in {mirror(root).as_posix()}")
    target = memory_dir or default_memory_dir(root)
    target.mkdir(parents=True, exist_ok=True)
    current = _notes(target)
    written = 0
    for name, data in source.items():
        if current.get(name) != data:
            (target / name).write_bytes(data)
            written += 1
    print(f"memory import: {written} written into {target}")
    return written
