"""`agentkit new SPEC.toml --set key=value ...`: new files from a template, and the lines that register them.

The repeated start of a task (a new component: its module, its tests, its entry in the crate root and the gallery)
is data, not a script. A template spec holds the files and the registration lines; `@@key@@` is replaced by the value
of `--set key=value` (or a `[defaults]` entry), and a key the template uses but nobody set refuses the run:

    [defaults]
    layer = "components"

    [[file]]
    path = "src/@@name@@/mod.rs"
    content = '''//! @@Title@@.'''

    [[insert]]
    path = "src/lib.rs"
    after = "mod toolbar;"      # or `before`; the line containing this text, which must occur exactly once
    text = "mod @@name@@;"

Everything is checked before anything is written: a file that already exists, an anchor that is not found exactly
once, or an unset key refuses the whole spec. New files are written with LF; an inserted line takes the line endings
of the file it goes into. `--dry-run` lists what would be written.
"""
from __future__ import annotations

import re
import tomllib
from pathlib import Path

from .textfile import TextFile, refuse_read_only, repo_root

PLACEHOLDER = re.compile(r"@@(\w+)@@")


def _fill(text: str, values: dict[str, str], missing: set[str]) -> str:
    def replace(match: re.Match) -> str:
        key = match.group(1)
        if key not in values:
            missing.add(key)
            return match.group(0)
        return values[key]

    return PLACEHOLDER.sub(replace, text)


def plan(spec: Path, values: dict[str, str], root: Path) -> tuple[dict[Path, str], dict[Path, TextFile]]:
    """New files (path to text) and edited existing files; raises SystemExit naming everything wrong."""
    try:
        data = tomllib.loads(spec.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as error:
        raise SystemExit(f"{spec}: not valid TOML: {error}") from error
    files, inserts = data.get("file", []), data.get("insert", [])
    if not files and not inserts:
        raise SystemExit(f"{spec}: no [[file]] or [[insert]] entries")
    values = {**data.get("defaults", {}), **values}
    missing: set[str] = set()
    errors: list[str] = []
    created: dict[Path, str] = {}
    edited: dict[Path, TextFile] = {}
    for entry in files:
        path = (root / _fill(entry["path"], values, missing)).resolve()
        refuse_read_only(path, root)
        if path.exists() or path in created:
            errors.append(f"{path.relative_to(root).as_posix()} already exists")
            continue
        created[path] = _fill(entry["content"], values, missing)
    for number, entry in enumerate(inserts, 1):
        path = (root / _fill(entry["path"], values, missing)).resolve()
        refuse_read_only(path, root)
        where = "after" if "after" in entry else "before"
        if where not in entry:
            errors.append(f"insert {number}: needs `after` or `before`")
            continue
        anchor = _fill(entry[where], values, missing)
        text = _fill(entry["text"], values, missing)
        if path not in edited:
            if not path.exists():
                errors.append(f"insert {number}: {path.relative_to(root).as_posix()} does not exist")
                continue
            edited[path] = TextFile.read(path)
        lines = edited[path].text.split("\n")
        hits = [i for i, line in enumerate(lines) if anchor in line]
        if len(hits) != 1:
            errors.append(f"insert {number} ({path.name}): `{anchor}` occurs on {len(hits)} lines, expected 1")
            continue
        lines.insert(hits[0] + (1 if where == "after" else 0), text)
        edited[path].text = "\n".join(lines)
    if missing:
        errors.append("unset keys (pass --set key=value): " + ", ".join(sorted(missing)))
    if errors:
        raise SystemExit("refused, nothing written:\n  " + "\n  ".join(errors))
    return created, edited


def run(spec: Path, values: dict[str, str], dry_run: bool = False, root: Path | None = None) -> list[Path]:
    root = root or repo_root(spec.parent)
    created, edited = plan(spec, values, root)
    written = []
    for path, text in created.items():
        written.append(path)
        if not dry_run:
            path.parent.mkdir(parents=True, exist_ok=True)
            TextFile(path=path, text=text, crlf=False).write()
    for path, file in edited.items():
        written.append(path)
        if not dry_run:
            file.write()
    verb = "would write" if dry_run else "wrote"
    for path in written:
        print(f"{verb}: {path.relative_to(root).as_posix()}")
    return written
