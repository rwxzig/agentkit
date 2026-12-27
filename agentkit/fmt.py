"""Formatting only your own lines.

`agentkit fmt FILE... [--base REV]` applies the formatter's suggested hunks that touch the lines changed in each
file since `--base` (default `HEAD`; every line of an untracked file), and no others. A repository that is not
formatter-clean at rest cannot run the formatter over whole files or crates without rewriting other people's lines
(KRIA's `cargo fmt` trap rewrote over a hundred files once), and a module root formats every module it declares.
Here the formatter only checks (`rustfmt --check` by default, so nothing is written by it) and only hunks for the
named file are taken: a child module's hunks are left alone.

The formatter's check output is read as rustfmt prints it: `Diff in PATH:LINE:` and then the hunk's lines, each
prefixed `-` (the file's line), `+` (the formatted line) or a space (context), LINE being the first of the hunk in
the file. A hunk is taken when one of the file lines it replaces, or the line it inserts at, was changed, and only
when it changes layout alone (whitespace and commas): a reorder is refused and reported. A hunk that rewrites more
lines you did not change than you did, past `FOREIGN_LINES_ALLOWED`, is refused and reported too: rustfmt reflows a
whole expression around one changed line. The file keeps its line
endings (`textfile.TextFile`).
"""
from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from .textfile import TextFile, repo_root

RUSTFMT_CHECK = ["rustfmt", "--edition", "2024", "--check", "--color", "never"]
# Lines a taken hunk may rewrite beyond the ones you changed, when it rewrites no more of them than of yours: the
# brackets and neighbours of your own rewrap. A hunk past both reflows someone else's expression around your line (one
# entry added to a table once rewrote the whole 260-line table) and is refused.
FOREIGN_LINES_ALLOWED = 3
DIFF_HEADER = re.compile(r"^Diff in (?P<path>.*):(?P<line>\d+):\s*$")
HUNK_RANGE = re.compile(r"^@@ -\d+(?:,\d+)? \+(?P<start>\d+)(?:,(?P<count>\d+))? @@")


@dataclass
class Hunk:
    """One suggested change: from file line `start` (1-based), its lines as the check printed them."""

    start: int
    lines: list[str] = field(default_factory=list)

    def layout_only(self) -> bool:
        """The hunk changes only layout: its removed and added text agree once whitespace and commas are dropped. A
        reorder (rustfmt sorts `mod` and `use` items) prints its removal and its insertion as separate hunks, and
        taking one half loses or duplicates the lines (it dropped five `pub mod` lines once): such a hunk is refused."""
        def bare(kind: str) -> str:
            return re.sub(r"[\s,]", "","".join(t[1:] for t in self.lines if t[:1] == kind))

        return bare("-") == bare("+")

    def replaced(self) -> tuple[int, int, list[str], set[int]]:
        """The file lines the hunk spans, `[start, end)` 1-based (its context and removed lines), what replaces them
        (its context and added lines), and the lines it changes: those removed, or for an insertion the line it
        goes before. One hunk may hold several changes between context lines."""
        line = self.start
        replacement: list[str] = []
        touched: set[int] = set()
        removing = False
        for text in self.lines:
            kind, body = text[:1], text[1:]
            if kind == "-":
                touched.add(line)
                line += 1
                removing = True
            elif kind == "+":
                if not removing:
                    touched.add(line)
                replacement.append(body)
            else:
                replacement.append(body)
                line += 1
                removing = False
        return (self.start, line, replacement, touched)


def parse_check(output: str, path: Path) -> list[Hunk]:
    """The hunks the check printed for `path` (resolved), in file order."""
    want = path.resolve()
    hunks: list[Hunk] = []
    current: Hunk | None = None
    for raw in output.splitlines():
        header = DIFF_HEADER.match(raw)
        if header:
            reported = Path(header["path"].removeprefix("\\\\?\\"))
            current = Hunk(int(header["line"])) if _same(reported, want) else None
            if current is not None:
                hunks.append(current)
            continue
        if current is not None and raw[:1] in ("-", "+", " "):
            current.lines.append(raw)
    return hunks


def _same(a: Path, b: Path) -> bool:
    try:
        return a.resolve() == b
    except OSError:
        return False


def changed_lines(path: Path, base: str) -> set[int] | None:
    """The file's lines changed since `base` (1-based, in the working tree), or None for an untracked file (all).
    Asked of the repository the file is in: to its parent, every file of a submodule is untracked."""
    path = path.resolve()
    root = Path(subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=path.parent, check=True,
                               capture_output=True, text=True, encoding="utf-8").stdout.strip()).resolve()
    relative = path.relative_to(root).as_posix()
    tracked = subprocess.run(["git", "ls-files", "--error-unmatch", relative], cwd=root, capture_output=True)
    if tracked.returncode != 0:
        return None
    diff = subprocess.run(
        ["git", "diff", "-U0", "--ignore-cr-at-eol", base, "--", relative],
        cwd=root, check=True, capture_output=True, text=True, encoding="utf-8",
    ).stdout
    lines: set[int] = set()
    for raw in diff.splitlines():
        found = HUNK_RANGE.match(raw)
        if found:
            start = int(found["start"])
            count = int(found["count"]) if found["count"] is not None else 1
            # A pure deletion (count 0) marks the line it was deleted before.
            lines.update(range(start, start + max(count, 1)))
    return lines


def apply(path: Path, hunks: list[Hunk], changed: set[int] | None) -> int:
    """Apply the hunks touching `changed` (all when None), bottom up so earlier line numbers hold. Returns how many."""
    file = TextFile.read(path)
    lines = file.text.split("\n")
    taken = 0
    for hunk in sorted(hunks, key=lambda h: h.start, reverse=True):
        first, end, replacement, touched = hunk.replaced()
        if changed is not None and not (touched & changed):
            continue
        foreign = len(touched - changed) if changed is not None else 0
        if foreign > max(FOREIGN_LINES_ALLOWED, len(touched & (changed or set()))):
            print(f"{path}:{hunk.start}: skipped, it rewrites {foreign} lines you did not change: format yours by hand")
            continue
        if not hunk.layout_only():
            print(f"{path}:{hunk.start}: skipped, not layout only (a reorder): format it by hand")
            continue
        lines[first - 1:end - 1] = replacement
        taken += 1
    if taken:
        file.text = "\n".join(lines)
        file.write()
    return taken


def run(files: list[Path], base: str = "HEAD", check: list[str] | None = None) -> int:
    root = repo_root()
    total = 0
    for path in files:
        # Resolved here: the formatter runs from the root, where a path given from a subfolder names no file.
        result = subprocess.run([*(check or RUSTFMT_CHECK), str(path.resolve())], cwd=root, capture_output=True,
                                text=True, encoding="utf-8")
        hunks = parse_check(result.stdout, path)
        if result.returncode != 0 and "Diff in " not in result.stdout:
            # It failed instead of suggesting anything: "0 of 0 hunks" would read as a formatted file.
            print(f"{path}: the formatter failed: {result.stderr.strip()}")
            return 1
        taken = apply(path, hunks, changed_lines(path, base))
        print(f"{path}: {taken} of {len(hunks)} hunks (yours)")
        total += taken
    return 0
