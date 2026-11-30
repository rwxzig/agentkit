"""`agentkit edit SPEC.toml`: exact text replacements across files, all or nothing.

A spec lists edits; TOML's literal multi-line strings ('''...''') hold code as it is, backslashes and quotes
included, which a shell heredoc or `python -c` mangles (AGENTS.md section 2):

    [[edit]]
    path = "src/lib/foo.rs"
    old = '''
    let a = 1;
    '''
    new = '''
    let a = 2;
    '''
    count = 1        # how many times `old` must occur (default 1); any other count refuses the whole spec

Strings are compared with LF line endings; each file is written back with its own. A leading newline right after
the opening quotes is dropped by TOML itself. Every edit is checked before any file is written, and edits to one file
apply in order, each on the result of the one before. `--dry-run` prints the diff and writes nothing. `--root DIR`
applies the spec to another git repository (an upstream clone for a pull request), its paths relative to that root.
"""
from __future__ import annotations

import difflib
import tomllib
from dataclasses import dataclass
from pathlib import Path

from .textfile import TextFile, refuse_read_only, repo_root


@dataclass
class Edit:
    path: str
    old: str
    new: str
    count: int = 1


def load(spec: Path) -> list[Edit]:
    try:
        data = tomllib.loads(spec.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as error:
        raise SystemExit(f"{spec}: not valid TOML: {error}") from error
    edits = [Edit(**entry) for entry in data.get("edit", [])]
    if not edits:
        raise SystemExit(f"{spec}: no [[edit]] entries")
    return edits


def plan(edits: list[Edit], root: Path) -> dict[Path, tuple[TextFile, str]]:
    """Each touched file and its new text; raises SystemExit naming every edit whose count is wrong."""
    files: dict[Path, tuple[TextFile, str]] = {}
    errors = []
    for number, edit in enumerate(edits, 1):
        path = (root / edit.path).resolve()
        refuse_read_only(path, root)
        if path not in files:
            if not path.exists():
                errors.append(f"edit {number}: {edit.path} does not exist")
                continue
            original = TextFile.read(path)
            files[path] = (original, original.text)
        original, text = files[path]
        found = text.count(edit.old)
        if found != edit.count:
            errors.append(f"edit {number} ({edit.path}): `old` occurs {found} times, expected {edit.count}")
            continue
        files[path] = (original, text.replace(edit.old, edit.new))
    if errors:
        raise SystemExit("refused, nothing written:\n  " + "\n  ".join(errors))
    return files


def run(spec: Path, dry_run: bool = False, root: Path | None = None) -> list[Path]:
    root = root or repo_root(spec.parent)
    files = plan(load(spec), root)
    changed = []
    for path, (original, text) in files.items():
        if text == original.text:
            continue
        changed.append(path)
        if dry_run:
            rel = path.relative_to(root).as_posix()
            diff = difflib.unified_diff(
                original.text.splitlines(keepends=True), text.splitlines(keepends=True), f"a/{rel}", f"b/{rel}"
            )
            print("".join(diff), end="")
        else:
            TextFile(path=path, text=text, crlf=original.crlf).write()
    verb = "would change" if dry_run else "changed"
    for path in changed:
        print(f"{verb}: {path.relative_to(root).as_posix()}")
    return changed
