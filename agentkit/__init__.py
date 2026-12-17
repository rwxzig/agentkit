"""agentkit: the commands an AI coding agent (and its human) uses in place of one-off scripts and hand edits.

Each command does one recurring step and keeps a guarantee a hand edit breaks: line endings kept, edits all or
nothing, only your own lines committed, a mutated file always restored, long output kept in a log and summarised.

Commands (each documented in its module):

  edit, rename, new    exact replacements, whole-word renames and templated files from TOML specs  (edit, rename, new)
  commit               commit only your own lines: whole files, specs applied to HEAD, gitlinks     (commit)
  fmt                  the formatter's hunks on your own changed lines only, never whole files     (fmt)
  test                 one test run (cargo or pytest), its results and failures in a few lines      (testcmd)
  mutant, probe        hand mutants and temporary probes: apply, run, report, always restore         (mutant, probe)
  gates                a named set of gates, one at a time, a table                                  (gates)
  record               a finished slice's record and backlog cut, gated (projects that keep one)     (record)
  log                  a log's end, its matches, its test totals                                     (logcmd)
  plot, table          CSV data plotted from a spec or the command line, or tabulated               (plot, table)
  logo                 a logo's SVG, mask, PNG sizes and ICO from one geometry spec                  (logocmd)
  memory               the agents' memory mirrored into the repository and back                      (memory)

A project's facts live in its `agentkit.toml` (config.py); its own commands are a layer (layers.py). A step done by
hand twice becomes a command, with a test.
"""

__version__ = "0.2.0"
