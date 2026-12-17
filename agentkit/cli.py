"""The command line: the core's commands, then each project layer's (`layers.py`), on one parser.

`main(argv, prog)`: `prog` is the name the project calls it by (KRIA's `kriadev`), shown in help and errors.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from . import __version__, layers
from .config import check_version
from .textfile import config, repo_root


def main(argv: list[str] | None = None, prog: str = "agentkit") -> int:
    try:
        root = repo_root()
    except subprocess.CalledProcessError:  # outside a git work tree: the core's defaults, no layers
        root = None
    settings = config(root) if root else None
    if settings:
        check_version(settings, __version__)
    parser = argparse.ArgumentParser(prog=prog, description=__import__("agentkit").__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--version", action="version", version=f"agentkit {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    edit = commands.add_parser("edit", help="exact replacements from a TOML spec, all or nothing")
    edit.add_argument("spec", type=Path)
    edit.add_argument("--dry-run", action="store_true", help="print the diff, write nothing")
    edit.add_argument("--root", type=Path, help="the git repository the spec's paths are in (default: the spec's own)")

    rename = commands.add_parser("rename", help="rename whole words across the tracked files from a TOML spec")
    rename.add_argument("spec", type=Path)
    rename.add_argument("--dry-run", action="store_true", help="print the counts, write nothing")

    new = commands.add_parser("new", help="new files and their registration lines from a TOML template")
    new.add_argument("spec", type=Path)
    new.add_argument("--set", action="append", default=[], metavar="KEY=VALUE", help="a value for @@KEY@@")
    new.add_argument("--dry-run", action="store_true", help="list what would be written, write nothing")
    new.add_argument("--root", type=Path, help="the git repository the template's paths are in (default: its own)")

    mutant = commands.add_parser("mutant", help="hand mutants from a TOML spec: apply, test, restore, report")
    mutant.add_argument("spec", type=Path)

    plot = commands.add_parser("plot", help="plot CSV data: a TOML spec, or one panel from the command line")
    plot_kinds = plot.add_subparsers(dest="kind", required=True)
    spec = plot_kinds.add_parser("spec", help="sources, panels, series and expectations from a TOML spec (plot.py)")
    spec.add_argument("spec", type=Path)
    spec.add_argument("--out", type=Path)
    spec.add_argument("--source", action="append", default=[], metavar="NAME=PATH",
                      help="read a source from another file (a spec reused across runs)")
    quick = plot_kinds.add_parser("quick", help="one panel: --y columns against --x from one CSV")
    quick.add_argument("csv", type=Path)
    quick.add_argument("--x", required=True)
    quick.add_argument("--y", required=True, help="comma-separated columns")
    quick.add_argument("--group", help="one series per value of this column")
    quick.add_argument("--style", default="line", choices=("line", "scatter", "step"))
    quick.add_argument("--title")
    quick.add_argument("--x-label")
    quick.add_argument("--y-label")
    quick.add_argument("--hline", action="append", default=[], metavar="VALUE[:LABEL]",
                       help="a horizontal line (the expectation)")
    quick.add_argument("--type", action="append", default=[], metavar="COLUMN=TYPE", help="float, int, bool or str")
    quick.add_argument("--out", type=Path)

    test = commands.add_parser("test", help="one test run (the project's runner), reported as its results and failures")
    test.add_argument("package", help="cargo: the package; pytest: the path")
    test.add_argument("filter", nargs="?", help="the runner's test filter")
    test.add_argument("--features", help="Cargo features to enable, comma-separated")
    test.add_argument("--lib", action="store_true", help="the library's tests only")
    test.add_argument("--run", help="the scratch folder's name (default test-PACKAGE)")

    record = commands.add_parser("record", help="a finished slice's record entry and backlog cut, gated, from a spec")
    record.add_argument("spec", type=Path)

    gates = commands.add_parser("gates", help="a named gate set (the project's config), one at a time, a table")
    gates.add_argument("set", help="the set's name in the project's gate config")
    gates.add_argument("--config", type=Path, help="a gate file to read instead of the project's")

    memory = commands.add_parser("memory", help="the agents' memory into the repository (export) or back (import)")
    memory.add_argument("direction", choices=("export", "import"))
    memory.add_argument("--memory-dir", type=Path, help="default: Claude Code's memory folder for this repository")

    probe = commands.add_parser("probe", help="temporary probe lines, one run, their output as CSV, code restored")
    probe.add_argument("spec", type=Path)

    commit = commands.add_parser("commit", help="commit only your own lines: whole files, specs on HEAD, gitlinks")
    commit.add_argument("-m", "--message", required=True)
    commit.add_argument("--file", action="append", default=[], help="a file committed as it is in the working tree")
    commit.add_argument("--spec", action="append", default=[], type=Path,
                        help="an edit spec applied to HEAD's version of each file it names")
    commit.add_argument("--gitlink", action="append", default=[], help="a submodule whose current HEAD is recorded")

    fmt = commands.add_parser("fmt", help="the formatter's hunks on your own changed lines only, file by file")
    fmt.add_argument("files", nargs="+", type=Path)
    fmt.add_argument("--base", default="HEAD", help="lines changed since this revision are yours (default HEAD)")

    log = commands.add_parser("log", help="a log's end, its lines matching a pattern, or its test totals")
    log.add_argument("file", type=Path)
    log.add_argument("--tail", type=int, help="the last N lines (default 20 when nothing else is asked)")
    log.add_argument("--grep", help="a regular expression: each matching line with its number")
    log.add_argument("--context", type=int, default=0, help="lines either side of a match")
    log.add_argument("--max", type=int, default=50, help="at most this many matches")
    log.add_argument("--test-totals", action="store_true", help="sum cargo's `test result:` lines")

    logo = commands.add_parser("logo", help="a logo's SVG, mask SVG, PNG sizes and ICO from one geometry spec")
    logo.add_argument("spec", type=Path)

    table = commands.add_parser("table", help="tabulate CSV data")
    table_kinds = table.add_subparsers(dest="kind", required=True)
    changes = table_kinds.add_parser("changes", help="the rows where a column's value changes")
    changes.add_argument("csv", type=Path)
    changes.add_argument("--by", required=True)
    changes.add_argument("--show", default="", help="comma-separated columns to print beside it")
    changes.add_argument("--type", action="append", default=[], metavar="COLUMN=TYPE")
    describe = table_kinds.add_parser("describe", help="per column: counts, range and the largest step (a gap)")
    describe.add_argument("csv", type=Path)
    describe.add_argument("--cols", default="", help="comma-separated columns (default: every numeric one)")
    describe.add_argument("--type", action="append", default=[], metavar="COLUMN=TYPE")
    describe.add_argument("--filter", help="keep the rows where this expression is true")
    describe.add_argument("--derive", action="append", default=[], metavar="NAME=EXPR",
                          help="a new column from an expression, before the filter (repeatable)")
    rms = table_kinds.add_parser("rms", help="RMS of one series' difference from another, interpolated")
    rms.add_argument("measured", help="PATH:X:Y[:X_OFFSET[:X_SCALE]]")
    rms.add_argument("reference", help="PATH:X:Y[:X_OFFSET[:X_SCALE]], interpolated at the measured x")
    rms.add_argument("--from", dest="start", type=float, help="the window's start on the measured x")
    rms.add_argument("--to", dest="end", type=float, help="the window's end on the measured x")

    handlers = layers.register(settings, commands) if settings else {}

    args = parser.parse_args(argv)
    if args.command in handlers:
        return handlers[args.command](args)
    if args.command == "edit":
        from . import edit as module

        root = None
        if args.root:
            root = repo_root(args.root)
        module.run(args.spec, dry_run=args.dry_run, root=root)
        return 0
    if args.command == "rename":
        from . import rename as module

        module.run(args.spec, dry_run=args.dry_run)
        return 0
    if args.command == "new":
        from . import new as module

        values = {}
        for pair in args.set:
            key, _, value = pair.partition("=")
            if not key or not _:
                raise SystemExit(f"--set {pair!r}: KEY=VALUE")
            values[key] = value
        module.run(args.spec, values, dry_run=args.dry_run, root=repo_root(args.root) if args.root else None)
        return 0
    if args.command == "mutant":
        from . import mutant as module

        outcomes = module.run(args.spec)
        return 0 if all(o.verdict == "KILLED" for o in outcomes) else 1  # SURVIVED, BROKEN, INVALID or BASELINE fail the run
    if args.command == "plot":
        from . import plot as module

        if args.kind == "spec":
            paths = {}
            for pair in args.source:
                name, _, path = pair.partition("=")
                if not path:
                    raise SystemExit(f"--source {pair!r}: NAME=PATH")
                paths[name] = path
            module.from_spec(args.spec, args.out, paths)
        else:
            hlines = []
            for entry in args.hline:
                value, _, label = entry.partition(":")
                hlines.append((float(value), label or None))
            module.quick(args.csv, args.x, [y for y in args.y.split(",") if y], group=args.group, style=args.style,
                         title=args.title, x_label=args.x_label, y_label=args.y_label, hlines=hlines,
                         types=_types(args.type), out=args.out)
        return 0
    if args.command == "test":
        from . import testcmd as module

        return module.run(args.package, args.filter, args.lib, args.run, features=args.features)
    if args.command == "record":
        from . import record as module

        module.run(args.spec)
        return 0
    if args.command == "gates":
        from . import gates as module

        return module.run(args.set, args.config)
    if args.command == "memory":
        from . import memory as module

        if args.direction == "export":
            module.export(args.memory_dir)
        else:
            module.import_(args.memory_dir)
        return 0
    if args.command == "probe":
        from . import probe as module

        return module.run(args.spec)
    if args.command == "commit":
        from . import commit as module

        module.run(args.message, args.file, args.spec, args.gitlink)
        return 0
    if args.command == "fmt":
        from . import fmt as module

        return module.run(args.files, args.base)
    if args.command == "log":
        from . import logcmd as module

        return module.run(args.file, args.tail, args.grep, args.context, args.max, args.test_totals)
    if args.command == "logo":
        from . import logocmd as module

        return module.run(args.spec)
    if args.command == "table":
        from . import tablecmd as module

        if args.kind == "describe":
            module.describe(args.csv, [c for c in args.cols.split(",") if c], _types(args.type), args.filter,
                            _derive(args.derive))
        elif args.kind == "rms":
            module.rms(args.measured, args.reference, args.start, args.end)
        else:
            module.changes(args.csv, args.by, [c for c in args.show.split(",") if c], _types(args.type))
        return 0
    parser.error(f"unknown command {args.command}")
    return 2


def _derive(pairs: list[str]) -> dict[str, str]:
    derived = {}
    for pair in pairs:
        name, _, expression = pair.partition("=")
        if not (name.strip() and expression.strip()):
            raise SystemExit(f"--derive {pair!r}: NAME=EXPR")
        derived[name.strip()] = expression
    return derived


def _types(pairs: list[str]) -> dict[str, str]:
    types = {}
    for pair in pairs:
        column, _, kind = pair.partition("=")
        if not kind:
            raise SystemExit(f"--type {pair!r}: COLUMN=TYPE")
        types[column] = kind
    return types


if __name__ == "__main__":
    sys.exit(main())
