"""`agentkit probe SPEC`: temporary probe lines in the code, one run, their output as CSV, the code restored.

A spec (TOML):

    run = "fs25i_l1_climb"            # target/scratch/<run>/ gets probe.log and the CSVs
    test = ["cargo", "test", "-p", "sim", "--lib", "--", "a_missions_loiters", "--nocapture"]

    [[probe]]                         # temporary edits, as `agentkit edit`'s: the eprintln! lines
    path = "src/vehicles/src/guidance/fixed_wing_guidance.rs"
    old = '''..."'''
    new = '''... std::eprintln!("L1P,{},{}", a, b); ...'''

    [[collect]]                       # each prefix's lines, the prefix dropped, under a header
    prefix = "L1P,"
    columns = "dist_m,radius_m"
    out = "l1.csv"

The edits are checked whole before any file changes; the test runs once with the trace variable (`[probe] trace_env`
in `agentkit.toml`, default `AGENTKIT_TRACE_DIR`) set to the run folder;
every probed file is then restored to its bytes with its modification time now (so the next build compiles the real
source), whatever the run did, and the restore is confirmed. The exit status is the test's.
"""
from __future__ import annotations

import os
import subprocess
import tomllib
from pathlib import Path

from . import edit
from .textfile import Snapshot, TextFile, config, repo_root, scratch_dir


def collect(log: str, prefix: str, columns: str) -> tuple[str, int]:
    """The CSV of every line starting with `prefix` (the prefix dropped), under `columns`, and its row count."""
    rows = [line[len(prefix):] for line in log.splitlines() if line.startswith(prefix)]
    return columns + "\n" + "".join(row + "\n" for row in rows), len(rows)


def run(spec: Path, root: Path | None = None) -> int:
    root = root or repo_root(spec.parent)
    data = tomllib.loads(spec.read_text(encoding="utf-8"))
    for key in ("run", "test", "probe", "collect"):
        if key not in data:
            raise SystemExit(f"{spec}: needs `{key}`")
    edits = [edit.Edit(**entry) for entry in data["probe"]]
    planned = edit.plan(edits, root)
    out_dir = scratch_dir(data["run"], root)
    snapshots = [Snapshot.take(path) for path in planned]
    try:
        for path, (original, text) in planned.items():
            TextFile(path=path, text=text, crlf=original.crlf).write()
        env = dict(os.environ, **{config(root).trace_env: str(out_dir.resolve())})
        log_path = out_dir / "probe.log"
        with log_path.open("w", encoding="utf-8") as sink:
            result = subprocess.run(data["test"], cwd=root, env=env, stdout=sink, stderr=subprocess.STDOUT)
    finally:
        for snapshot in snapshots:
            snapshot.restore()
        if not all(snapshot.intact() for snapshot in snapshots):
            raise SystemExit("a probed file could not be restored: check `git diff` before anything else")
    log = log_path.read_text(encoding="utf-8", errors="replace")
    for item in data["collect"]:
        text, count = collect(log, item["prefix"], item["columns"])
        (out_dir / item["out"]).write_text(text, encoding="utf-8")
        print(f"{item['out']}: {count} rows")
    print(f"exit {result.returncode}; restored {len(snapshots)} file(s); log {log_path.relative_to(root).as_posix()}")
    return result.returncode
