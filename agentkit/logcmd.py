"""`agentkit log FILE`: read a run's log by its end, by a pattern, or by its test totals, in place of `tail`, `grep | head`
and an `awk` sum (owner 2026-11-30: use the toolkit even for these; plain single-purpose commands do not trip the
owner's firewall the way shell pipelines did).

- `agentkit log FILE` or `--tail N`: the last N lines (20 by default).
- `--grep REGEX [--context N] [--max M]`: each matching line with its number, N lines either side, at most M matches
  (50 by default); the exit status is 1 when nothing matches, so a "no hits" is visible.
- `--test-totals`: the sum of cargo's `test result:` lines (binaries, passed, failed, ignored); exit status 1 when any
  failed or no result line is found.
"""
from __future__ import annotations

import re
from pathlib import Path

DEFAULT_TAIL = 20
DEFAULT_MAX_MATCHES = 50
TEST_RESULT = re.compile(
    r"test result: \w+\. (?P<passed>\d+) passed; (?P<failed>\d+) failed; (?P<ignored>\d+) ignored"
)


def _lines(path: Path) -> list[str]:
    if not path.is_file():
        raise SystemExit(f"agentkit log: no file {path}")
    return path.read_text(encoding="utf-8", errors="replace").splitlines()


def tail(path: Path, count: int = DEFAULT_TAIL) -> list[str]:
    lines = _lines(path)
    shown = lines[-count:] if count > 0 else []
    for line in shown:
        print(line)
    return shown


def grep(path: Path, pattern: str, context: int = 0, max_matches: int = DEFAULT_MAX_MATCHES) -> list[int]:
    """The 1-based numbers of the matching lines printed (at most `max_matches`), each with `context` lines around."""
    lines = _lines(path)
    regex = re.compile(pattern)
    matches = [i for i, line in enumerate(lines) if regex.search(line)][:max_matches]
    printed: set[int] = set()
    last = None
    for index in matches:
        first, end = max(0, index - context), min(len(lines), index + context + 1)
        if last is not None and first > last + 1:
            print("--")
        for i in range(first, end):
            if i not in printed:
                marker = ":" if i == index or regex.search(lines[i]) else "-"
                print(f"{i + 1}{marker}{lines[i]}")
                printed.add(i)
        last = end - 1
    return [i + 1 for i in matches]


def test_totals(path: Path) -> dict[str, int]:
    totals = {"binaries": 0, "passed": 0, "failed": 0, "ignored": 0}
    for line in _lines(path):
        found = TEST_RESULT.search(line)
        if found:
            totals["binaries"] += 1
            for key in ("passed", "failed", "ignored"):
                totals[key] += int(found[key])
    print(f"{totals['binaries']} binaries, {totals['passed']} passed, {totals['failed']} failed, "
          f"{totals['ignored']} ignored")
    return totals


def run(path: Path, count: int | None, pattern: str | None, context: int, max_matches: int, totals: bool) -> int:
    if totals:
        found = test_totals(path)
        return 0 if found["binaries"] and not found["failed"] else 1
    if pattern is not None:
        return 0 if grep(path, pattern, context, max_matches) else 1
    tail(path, DEFAULT_TAIL if count is None else count)
    return 0
