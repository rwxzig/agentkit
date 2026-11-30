"""Reading and writing repository text files without collateral.

Every command that touches a file goes through here, so the traps AGENTS.md section 2 names are handled once:
each file keeps its own line endings (several are CRLF in the working tree under `core.autocrlf=true`) and its
encoding (UTF-8, never the platform's cp1252), and a restored file gets its bytes and its modification time back,
touched to now, so the next build compiles it again (the mutant-restore trap: a restored older time leaves the
mutant's build looking current, and cargo goes on running the mutated code).
"""
from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

CRLF = "\r\n"
LF = "\n"


def repo_root(start: Path | None = None) -> Path:
    """The git work tree containing `start` (the current directory by default)."""
    out = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        cwd=start or Path.cwd(),
        check=True,
        capture_output=True,
        text=True,
    )
    return Path(out.stdout.strip())


def config(root: Path | None = None):
    """The repository's `agentkit.toml` (or its defaults): `config.py`."""
    from . import config as module

    return module.load(root or repo_root())


def scratch_dir(name: str, root: Path | None = None) -> Path:
    """`<scratch>/<name>/` under the repository (`[agentkit] scratch`, default `target/scratch`), created: scratch
    never goes to the system temp, where an agent's logs are lost and another user can read them."""
    root = root or repo_root()
    path = root / config(root).scratch / name
    path.mkdir(parents=True, exist_ok=True)
    return path


@dataclass
class TextFile:
    """A text file's content with LF line endings, and how to write it back as it was."""

    path: Path
    text: str
    crlf: bool

    @classmethod
    def read(cls, path: Path) -> "TextFile":
        raw = path.read_bytes().decode("utf-8")
        return cls(path=path, text=raw.replace(CRLF, LF), crlf=CRLF in raw)

    def encoded(self) -> bytes:
        text = self.text.replace(LF, CRLF) if self.crlf else self.text
        return text.encode("utf-8")

    def write(self) -> None:
        self.path.write_bytes(self.encoded())


@dataclass
class Snapshot:
    """A file's exact bytes, to put back after a temporary change (a mutant, a probe)."""

    path: Path
    data: bytes

    @classmethod
    def take(cls, path: Path) -> "Snapshot":
        return cls(path=path, data=path.read_bytes())

    def restore(self) -> None:
        """The original bytes, with the modification time now: newer than any build of the temporary change, so
        cargo compiles the restored source rather than reusing the changed one's artifacts."""
        self.path.write_bytes(self.data)
        os.utime(self.path, None)

    def intact(self) -> bool:
        return self.path.read_bytes() == self.data


def refuse_read_only(path: Path, root: Path) -> None:
    """No command writes outside the repository, or under a read-only folder (`[agentkit] read_only`).

    A read-only folder holds what the project only reads, such as gitignored upstream clones (KRIA's `inspiration/`).
    A file the repository itself tracks there (KRIA's `inspiration/UPDATE-LOG.md`) stays editable.
    """
    try:
        relative = path.resolve().relative_to(root.resolve())
    except ValueError as error:
        raise SystemExit(f"{path} is outside the repository {root}") from error
    for folder in config(root).read_only:
        parts = Path(folder).parts
        if relative.parts[: len(parts)] == parts and not _tracked(relative, root):
            raise SystemExit(f"{path} is under {folder}/, which is read-only")


def _tracked(relative: Path, root: Path) -> bool:
    """Whether the repository at `root` tracks `relative` (a clone's file never is: the clones are gitignored)."""
    result = subprocess.run(
        ["git", "ls-files", "--error-unmatch", "--", relative.as_posix()],
        cwd=root, capture_output=True, text=True,
    )
    return result.returncode == 0
