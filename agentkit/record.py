"""`agentkit record SPEC`: record a finished slice in one step: the record file's entry, the backlog cut, the gate.

For a project that keeps records (`[records]` in `agentkit.toml`: the record file, `done`, and its gate). A project
that keeps none (it ticks a roadmap instead, say) is refused, and writes nothing.

A spec (TOML) holds the entry and the row edits:

    month = "2026-11"            # the DONE.md section `## N. 2026-11` the entry goes under, newest first
    done = '''
    - **ID — what** (2026-11-26). What was done ... Evidence: ...
    '''
    [[edit]]                     # any number of ordinary edits: the BACKLOG row cut, RESUME, a ledger
    path = "BACKLOG.md"
    old = "..."
    new = ""

It writes the combined edit spec to `<scratch>/record/<spec name>.toml` (the record insertion as one more edit),
applies it all or nothing (`agentkit edit`), and runs the records gate (KRIA's `scripts/check-backlog.py` refuses a row that still
reports finished work. The combined spec is the one to commit with: `agentkit commit --spec <it>`.
"""
from __future__ import annotations

import re
import subprocess
import sys
import tomllib
from pathlib import Path

from . import edit
from .textfile import CRLF, LF, Snapshot, config, repo_root, scratch_dir


def _toml_literal(text: str) -> str:
    """`text` as a TOML string: literal multi-line when it can be, else basic with escapes."""
    if "'''" not in text:
        return "'''\n" + text + "'''"
    escaped = text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
    return f'"{escaped}"'


def records(root: Path):
    """The project's records (`[records]` in `agentkit.toml`); a project that keeps none refuses the command."""
    settings = config(root).records
    if settings is None:
        raise SystemExit("this project keeps no records: `agentkit record` needs a [records] section in agentkit.toml")
    return settings


def combined_spec(spec: Path, root: Path) -> str:
    """The spec's edits plus the record file's insertion, as one edit spec's text."""
    DONE = records(root).done
    data = tomllib.loads(spec.read_text(encoding="utf-8"))
    entry = data.get("done", "").strip("\n")
    month = data.get("month", "")
    if not entry or not month:
        raise SystemExit(f"{spec}: needs `month` and `done`")
    done_text = (root / DONE).read_bytes().decode("utf-8").replace(CRLF, LF)
    headers = re.findall(rf"^## \d+\. {re.escape(month)}$", done_text, flags=re.MULTILINE)
    if len(headers) != 1:
        raise SystemExit(f"{DONE}: expected one `## N. {month}` section, found {len(headers)}")
    header = headers[0] + "\n"
    parts = [
        "# Written by `agentkit record`: the slice's record, one spec for `agentkit edit` and `agentkit commit --spec`.\n",
        f'[[edit]]\npath = "{DONE}"\nold = {_toml_literal(header)}\nnew = {_toml_literal(header + entry + LF)}\n',
    ]
    for item in data.get("edit", []):
        count = f"\ncount = {item['count']}" if "count" in item else ""
        parts.append(f'[[edit]]\npath = "{item["path"]}"\nold = {_toml_literal(item["old"])}\n'
                     f"new = {_toml_literal(item['new'])}{count}\n")
    return "\n".join(parts)


def run(spec: Path, root: Path | None = None) -> Path:
    root = root or repo_root(spec.parent)
    out = scratch_dir("record", root) / spec.name
    out.write_text(combined_spec(spec, root), encoding="utf-8")
    touched = {(root / e.path).resolve() for e in edit.load(out)}
    snapshots = [Snapshot.take(path) for path in touched]
    edit.run(out, root=root)
    gate = records(root).gate
    if gate:
        command = [sys.executable, *gate[1:]] if gate[0] in ("python", "python3") else gate
        result = subprocess.run(command, cwd=root, capture_output=True, text=True)
        lines = (result.stdout + result.stderr).strip().splitlines()
        print(lines[-1] if lines else "records gate: no output")
        if result.returncode != 0:
            for snapshot in snapshots:
                snapshot.restore()
            print("\n".join(lines))
            raise SystemExit("the records gate refused the record; every file is restored: fix the wording, run again")
    print(f"commit with: --spec {out.relative_to(root).as_posix()}")
    return out
