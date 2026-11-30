"""`agentkit rename SPEC [--dry-run]`: rename whole words across the tracked files, all at once.

A parameter, constant or type renamed everywhere it is spelled (UNITS-1: thirteen parameters to ArduPilot's current
names across code, tests, tools, docs and the simulator submodule). A spec (TOML):

    paths = ["src", "tools", "platforms/sim"]      # git pathspecs; submodules are entered
    exclude = ["src/lib/param-metadata"]           # pathspecs left untouched (history that must keep the old name)
    [names]
    WPNAV_SPEED = "WP_SPD"
    WPNAV_SPEED_UP = "WP_SPD_UP"

A name matches only as a whole word (letters, digits and `_` on neither side, an escape such as `\n` before it
counting as a boundary), so `WPNAV_SPEED` leaves
`WPNAV_SPEED_UP` and `WPNAV_SPEED_DEFAULT_M_S` alone; every name is replaced in one pass, so a rename never feeds
another. Files keep their line endings (`textfile`); `inspiration/` is refused. It prints each changed file with its
count, and `--dry-run` writes nothing. Mentions that must keep the old name (a citation of upstream's history) are
put back afterwards with `agentkit edit`, or excluded; a second run renames them again, so put them back after the
last run (`--dry-run` then lists exactly them).
"""
from __future__ import annotations

import re
import subprocess
import tomllib
from pathlib import Path

from .textfile import TextFile, refuse_read_only, repo_root


def load(spec: Path) -> tuple[list[str], list[str], dict[str, str]]:
    try:
        data = tomllib.loads(spec.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as error:
        raise SystemExit(f"{spec}: not valid TOML: {error}") from error
    names = data.get("names", {})
    paths = data.get("paths", [])
    if not names or not paths:
        raise SystemExit(f"{spec}: needs `paths` and a [names] table")
    clash = sorted(set(names) & set(names.values()))
    if clash:
        raise SystemExit(f"{spec}: a name is both renamed and a new name: {clash}")
    return paths, data.get("exclude", []), names


def pattern(names: dict[str, str]) -> re.Pattern[str]:
    """One alternation of the whole-word names, longest first."""
    alternatives = "|".join(re.escape(name) for name in sorted(names, key=len, reverse=True))
    # A name right after an escape in a string literal (`"5\nRTL_ALT"`) starts a word too: the escape's letter is not
    # part of it (UNITS-1 left a parameter file's fixture half renamed until this).
    return re.compile(rf"(?:(?<=\\[nrt0])|(?<![A-Za-z0-9_]))({alternatives})(?![A-Za-z0-9_])")


def tracked(root: Path, paths: list[str], exclude: list[str]) -> list[Path]:
    specs = [*paths, *(f":(exclude){path}" for path in exclude)]
    out = subprocess.run(["git", "ls-files", "--recurse-submodules", "-z", "--", *specs], cwd=root, check=True,
                         capture_output=True).stdout.decode("utf-8")
    return [root / name for name in out.split("\0") if name]


def run(spec: Path, dry_run: bool = False, root: Path | None = None) -> dict[Path, int]:
    root = root or repo_root(spec.parent)
    paths, exclude, names = load(spec)
    regex = pattern(names)
    counts: dict[Path, int] = {}
    for path in tracked(root, paths, exclude):
        refuse_read_only(path, root)
        if not path.is_file():
            continue
        try:
            original = TextFile.read(path)
        except UnicodeDecodeError:
            continue  # a binary file holds no name to rename
        text, count = regex.subn(lambda match: names[match.group(1)], original.text)
        if count:
            counts[path] = count
            if not dry_run:
                TextFile(path=path, text=text, crlf=original.crlf).write()
    verb = "would change" if dry_run else "changed"
    for path, count in counts.items():
        print(f"{verb}: {path.relative_to(root).as_posix()} ({count})")
    print(f"{sum(counts.values())} replacements in {len(counts)} files")
    return counts
