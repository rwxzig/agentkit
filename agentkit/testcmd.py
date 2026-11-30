"""`agentkit test TARGET [FILTER] [--lib] [--features F] [--run NAME]`: one test run, reported in a few lines.

The runner is the project's (`[test] runner` in `agentkit.toml`):

- **cargo** (default): `cargo test -p TARGET [--lib] [--features F] --no-fail-fast [-- FILTER]`, never `-j` (a
  machine's own cap applies). `--no-fail-fast` because cargo otherwise stops at the first failing binary and leaves
  the rest unrun and unreported. Printed: each test binary with its result line, every failed test with the first
  lines of its panic, and compile errors with their location.
- **pytest**: `python -m pytest TARGET -q [-k FILTER]`, TARGET a path. Printed: every failed or erroring test with
  its reason, and the totals line. `--lib` and `--features` are cargo's and refused here.

The whole log is kept in `<scratch>/<run>/test.log` (default run `test-<TARGET>`); the exit status is the runner's.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

from .textfile import config, repo_root, scratch_dir

RUNNING = re.compile(r"^\s*Running (?:unittests )?(\S+)")
RESULT = re.compile(r"^test result: ")
PANIC = re.compile(r"^thread '([^']+)' .*panicked at (.+)$")
ERROR = re.compile(r"^error(\[E\d+\])?: ")
# Lines of a panic message kept after its "panicked at" line.
PANIC_LINES = 3
# Lines kept after a compile error's first line: its location and the code it points at.
ERROR_LINES = 3


def summarize(log: str) -> list[str]:
    """The lines worth reading in a cargo test log, in order."""
    lines = log.splitlines()
    out: list[str] = []
    binary = None
    i = 0
    while i < len(lines):
        line = lines[i]
        if m := RUNNING.match(line):
            binary = m.group(1)
        elif RESULT.match(line):
            out.append(f"{binary or '?'}: {line[len('test result: '):]}")
        elif m := PANIC.match(line):
            out.append(f"  FAILED {m.group(1)} at {m.group(2)}")
            out.extend(f"    {extra}" for extra in lines[i + 1:i + 1 + PANIC_LINES]
                       if extra.strip() and not extra.startswith("note: run with"))
        elif ERROR.match(line) and not line.startswith("error: test failed"):
            out.append(line)
            out.extend(f"  {extra.strip()}" for extra in lines[i + 1:i + 1 + ERROR_LINES] if extra.strip())
        i += 1
    return out


# pytest's lines worth reading: a failure or error with its reason, and the totals.
PYTEST_FAILURE = re.compile(r"^(FAILED|ERROR) ")
PYTEST_TOTALS = re.compile(r"\b\d+ (passed|failed|error|errors|skipped|deselected)\b.* in [\d.]+s")


def summarize_pytest(log: str) -> list[str]:
    """The lines worth reading in a `pytest -q` log, in order."""
    return [line.strip("= ") for line in log.splitlines() if PYTEST_FAILURE.match(line) or PYTEST_TOTALS.search(line)]


def command_for(runner: str, target: str, filter_: str | None, lib: bool, features: str | None) -> list[str]:
    """The runner's command line for one run."""
    if runner == "cargo":
        command = ["cargo", "test", "-p", target, *(["--lib"] if lib else []), "--no-fail-fast"]
        if features:
            command += ["--features", features]
        if filter_:
            command += ["--", filter_]
        return command
    if lib or features:
        raise SystemExit(f"--lib and --features are cargo's; this project's runner is {runner}")
    return [sys.executable, "-m", "pytest", target, "-q", *(["-k", filter_] if filter_ else [])]


def run(package: str, filter_: str | None, lib: bool, run_name: str | None, root: Path | None = None,
        features: str | None = None) -> int:
    root = root or repo_root()
    runner = config(root).runner
    command = command_for(runner, package, filter_, lib, features)
    out_dir = scratch_dir(run_name or f"test-{re.sub(r'[^A-Za-z0-9_.-]+', '-', package).strip('-')}", root)
    log = out_dir / "test.log"
    with log.open("w", encoding="utf-8") as sink:
        result = subprocess.run(command, cwd=root, stdout=sink, stderr=subprocess.STDOUT)
    text = log.read_text(encoding="utf-8", errors="replace")
    for line in summarize(text) if runner == "cargo" else summarize_pytest(text):
        print(line)
    print(f"exit {result.returncode}; log {log.relative_to(root).as_posix()}")
    return result.returncode
