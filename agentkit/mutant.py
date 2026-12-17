"""`agentkit mutant SPEC.toml`: hand mutants, each applied, tested and always restored (AGENTS.md rules 7 and 8).

    [defaults]
    test = ["cargo", "test", "-p", "engine-runtime", "--lib", "px4_loiter"]   # the command each mutant runs

    [[mutant]]
    name = "the sweep ignores the circle's direction"
    path = "src/modules/engine-runtime/src/tick/guidance_hold/px4_loiter.rs"
    old = '''let direction = if self.ccw { -1.0 } else { 1.0 };'''
    new = '''let direction = 1.0_f32; let _ = self.ccw;'''
    # test = [...]   optional, per mutant

A mutant is KILLED when its test command fails with a failing test, and the report names the tests that failed (read
WHICH test caught it); BROKEN when the command failed without running a test (a build or link error: a locked test
binary from a second cargo, 2026-11-25, or a mutant that does not compile) or ran none (a filter that selects nothing):
it proves nothing about the tests; SURVIVED when it passes; INVALID when `old` does not occur exactly once (a mutant that injects nothing, the CRLF
non-injection trap); BASELINE when its test command fails, or runs no test, on the unmutated tree. Each distinct
command runs once unmutated before its first mutant: a test that already fails "kills" every mutant and proves nothing
(2026-12-15: a rewritten selector test failed on the real code and was read as killing three mutants). The file's bytes are restored after every mutant and its modification time set to now, so the
next build compiles the real source again (restoring the old time left the mutant's build current, and later tests
ran the mutated code, 2026-11-25); the run stops if a restore cannot be confirmed. Logs go to
`target/scratch/mutants-<spec name>/`. Exit status: 1 when any mutant survived or was invalid.
"""
from __future__ import annotations

import re
import subprocess
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from .textfile import Snapshot, TextFile, refuse_read_only, repo_root, scratch_dir

# The failed tests' names in cargo's output (`test path ... FAILED`, or `path --- FAILED` under `cargo test -q`) and
# pytest's (`FAILED path::test - why`), and unittest's (`FAIL: name (path)`, or `ERROR:` when the test raised; its
# loader's own error is a module that does not import, so no test of it ran).
FAILED_TEST = re.compile(r"^(?:test (\S+) \.\.\. FAILED|FAILED ([^\s(]\S*)|(\S+) --- FAILED"
                         r"|(?:FAIL|ERROR): (\S+) \((?!unittest\.loader))", re.MULTILINE)
# Tests that ran at all: cargo's per-test lines, and pytest's and unittest's summary counts.
RAN_TEST = re.compile(r"^test \S+ \.\.\. (?:ok|FAILED)|\b[1-9]\d* (?:passed|failed)\b|^Ran [1-9]\d* tests? in ", re.MULTILINE)


@dataclass
class Mutant:
    name: str
    path: str
    old: str
    new: str
    test: list[str] = field(default_factory=list)


@dataclass
class Outcome:
    mutant: Mutant
    verdict: str  # KILLED, SURVIVED, BROKEN, INVALID, BASELINE
    failed_tests: list[str]
    log: Path | None


def load(spec: Path) -> list[Mutant]:
    try:
        data = tomllib.loads(spec.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as error:
        raise SystemExit(f"{spec}: not valid TOML: {error}") from error
    default_test = data.get("defaults", {}).get("test", [])
    mutants = []
    for entry in data.get("mutant", []):
        mutant = Mutant(**entry)
        if not mutant.test:
            mutant.test = list(default_test)
        if not mutant.test:
            raise SystemExit(f"mutant {mutant.name!r}: no test command (set [defaults] test or the mutant's test)")
        mutants.append(mutant)
    if not mutants:
        raise SystemExit(f"{spec}: no [[mutant]] entries")
    return mutants


def run_one(mutant: Mutant, root: Path, logs: Path, index: int) -> Outcome:
    path = (root / mutant.path).resolve()
    refuse_read_only(path, root)
    original = TextFile.read(path)
    if original.text.count(mutant.old) != 1:
        return Outcome(mutant, "INVALID", [], None)
    snapshot = Snapshot.take(path)
    log = logs / f"{index:02d}.log"
    try:
        TextFile(path=path, text=original.text.replace(mutant.old, mutant.new), crlf=original.crlf).write()
        result = subprocess.run(mutant.test, cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace")
        output = result.stdout + result.stderr
        log.write_text(f"$ {' '.join(mutant.test)}\nexit {result.returncode}\n\n{output}", encoding="utf-8")
    finally:
        snapshot.restore()
        if not snapshot.intact():
            raise SystemExit(f"could not restore {path}: stop and check it by hand")
    failed = ["".join(names) for names in FAILED_TEST.findall(output)]
    if not RAN_TEST.search(output) or (result.returncode != 0 and not failed):
        verdict = "BROKEN"
    else:
        verdict = "KILLED" if result.returncode != 0 else "SURVIVED"
    return Outcome(mutant, verdict, failed, log)


def baseline_passes(test: list[str], root: Path, log: Path) -> bool:
    """Whether `test` passes, having run a test, on the unmutated tree."""
    result = subprocess.run(test, cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace")
    output = result.stdout + result.stderr
    log.write_text(f"$ {' '.join(test)}\nexit {result.returncode}\n\n{output}", encoding="utf-8")
    return result.returncode == 0 and RAN_TEST.search(output) is not None


def run(spec: Path, root: Path | None = None) -> list[Outcome]:
    root = root or repo_root(spec.parent)
    logs = scratch_dir(f"mutants-{spec.stem}", root)
    outcomes = []
    baselines: dict[tuple[str, ...], tuple[bool, Path]] = {}
    for index, mutant in enumerate(load(spec), 1):
        key = tuple(mutant.test)
        if key not in baselines:
            log = logs / f"baseline-{len(baselines) + 1:02d}.log"
            baselines[key] = (baseline_passes(mutant.test, root, log), log)
        passes, baseline_log = baselines[key]
        outcome = run_one(mutant, root, logs, index) if passes else Outcome(mutant, "BASELINE", [], baseline_log)
        outcomes.append(outcome)
        caught = f": {', '.join(outcome.failed_tests)}" if outcome.failed_tests else ""
        print(f"{outcome.verdict:8} {mutant.name}{caught}")
    return outcomes
