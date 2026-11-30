# agentkit

The commands an AI coding agent (and the human beside it) uses in place of one-off scripts and hand edits. Each does
one recurring step of the development loop and keeps a guarantee that a hand edit or a throwaway script breaks.

It grew in the KRIA flight-controller project (as `kriadev`, from 2026-11-25), one command each time a step recurred, and was
split out so every project, and a team, works the same way (2026-11-30).

## 1. Why

- **A command binds where a rule does not.** An agent half-follows prose ("format one file", "stage only your lines",
  "keep scratch in the repo"); a command it calls cannot be half-followed. Every guarantee here started as a rule an
  agent broke.
- **It spends few tokens.** `test` and `log` print a line per result where a raw run prints thousands; `edit` and
  `commit` replace a read-modify-write of a whole file.
- **It is small and trusted.** Each command was added when a step recurred, with a test proved to bind by breaking the
  guarantee once (section 5). It is not a framework guessed in advance.

## 2. Commands

```
agentkit edit SPEC.toml [--dry-run] [--root REPO]    exact replacements, all or nothing, line endings kept
agentkit rename SPEC.toml [--dry-run]                whole-word renames across tracked files and submodules
agentkit new SPEC.toml --set key=value [--dry-run]   new files and their registration lines from a template
agentkit commit -m MSG [--file P] [--spec S] [--gitlink P]   commit only your own lines
agentkit test TARGET [FILTER] [--lib] [--features F] [--run NAME]   one test run: results and failures in a few lines
agentkit mutant SPEC.toml                            hand mutants: KILLED / SURVIVED / BROKEN / INVALID, by which test
agentkit probe SPEC.toml                             temporary probe lines, one run, their output as CSV, restored
agentkit gates SET [--config TOML]                   a named gate set, one at a time, a summary table
agentkit record SPEC.toml                            a finished slice's record and backlog cut, gated
agentkit log FILE [--tail N] [--grep RE] [--test-totals]   a log's end, matches, totals
agentkit plot spec SPEC.toml | plot quick CSV --x C --y C,C   any CSV plotted, the expectation drawn on it
agentkit table changes|describe CSV ...              tabulate CSV data
agentkit logo SPEC.toml                              a logo's SVG, mask, PNG sizes and ICO from one geometry spec
agentkit memory export|import                        the agents' memory mirrored into the repository and back
```

Each module documents its spec format (`agentkit/edit.py`, `mutant.py`, `plot.py`, ...). Specs are TOML: literal
multi-line strings (three single quotes) hold code as it is, backslashes and quotes included. Write spec files with an
editor or the agent's file tool, not a shell heredoc, which mangles backslashes on some shells.

## 3. Bringing it into a project

1. **Pin it.** Add it as a submodule at a tag, and install nothing else (the standard library; matplotlib for `plot`
   and `logo`, pytest for the toolkit's own tests):

   ```
   git submodule add <agentkit repository URL> tools/agentkit
   git -C tools/agentkit checkout v0.1.0
   ```

   Upgrading is a reviewed step: move the submodule to the new tag, read the change log, change `version` below.
2. **State the project's facts** in `agentkit.toml` at the repository root (`agentkit/config.py` documents every key).
   Anything absent takes its default:

   ```toml
   [agentkit]
   version = "0.1.0"               # must match the pinned core, or every command refuses (a stale checkout)
   scratch = "target/scratch"      # logs and specs; never the system temp
   read_only = []                  # folders no command may write (vendored or upstream code)
   layers = []                     # the project's own commands, "FOLDER:MODULE" (section 4)

   [test]
   runner = "cargo"                # or "pytest"

   [gates.set.done]                # the project's definition of done, run in order
   gates = [
       { name = "tests", run = ["cargo", "test"] },
   ]
   ```

   `[records]` (a record file and its gate) is for projects that keep one; without it `record` refuses.
3. **Give it one entry point**, `scripts/agentkit.py` (or the project's own name for it):

   ```python
   import sys
   from pathlib import Path
   sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools" / "agentkit"))
   from agentkit.cli import main
   sys.exit(main())
   ```
4. **Point the agents at it** with one line in the project's `AGENTS.md` (or `CLAUDE.md`): use agentkit for these
   steps, never a one-off script; a step repeated twice by hand becomes a command, with its test.

## 4. A project's own commands

What only one project does (KRIA flies simulated flights and runs upstream autopilots in Docker) is a **layer**: a
module in the project's repository, named in `[agentkit] layers` as `FOLDER:MODULE`. It defines
`register(commands)`, adds its subcommands to the argparse subparsers it is given, and returns
`{name: handler(args) -> exit status}`. It builds on the core (`from agentkit.textfile import scratch_dir`), so its
commands keep the core's guarantees; it may not reuse a core command's name. `agentkit/layers.py` has the details.

## 5. What it guarantees

- Every file keeps its own line endings (CRLF or LF) and is read and written as UTF-8.
- An edit spec is checked whole before any file is written; an `old` that does not occur exactly `count` times refuses
  the spec. `new` is checked whole likewise.
- A mutant or a probe is restored to its bytes after its run and touched (modification time now), so the next build
  compiles the real source; the run stops if the restore cannot be confirmed. A mutant whose `old` is not found once
  is INVALID; one whose test command ran no test is BROKEN; neither is counted as KILLED.
- Nothing is written outside the repository or under a configured read-only folder (a file the repository tracks
  there stays editable).
- Scratch output goes to the configured scratch folder, never the system temp.
- `test` and `gates` keep the whole log in the scratch folder and print only results and failures; `gates` runs every
  gate even after a failure, so the table is complete.
- `commit` commits HEAD's text with your edit specs applied, never the working copy, so another session's uncommitted
  hunks in a shared file stay out; it refuses a spec whose change is not in the working tree.
- `record` applies its edits all or nothing, and restores every file if its gate refuses.
- A pinned version other than the core's refuses to run; an unknown config key is refused, not ignored.

## 6. Growing it

A step done by hand twice becomes a command, in the core if any project could use it, else in the project's layer.
It comes with a test that fails once the guarantee is removed (prove it: `agentkit mutant` on the toolkit itself). No
command is added for a step that has not recurred, and none is kept that nothing uses.

```
python -m pytest tests -q
```

Changes are listed in `CHANGELOG.md`, one section per tagged version.
