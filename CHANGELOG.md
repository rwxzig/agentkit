# Changelog

## Unreleased

- `fmt` refuses a hunk that rewrites more lines you did not change than you did, past three: rustfmt reflows a whole
  expression around one changed line. Found in KRIA (2026-12-18): one entry added to a parameter table rewrote all
  260 lines of it.
- `mutant` runs each distinct test command once on the unmutated tree first; a command that fails there, or runs no
  test, marks its mutants BASELINE (they prove nothing) instead of reading the failure as a kill. Found in KRIA
  (2026-12-15): a rewritten test failed on the real code and was read as killing three mutants.

## 0.2.0 (2026-12-05)

`plot` reads at a glance (asked by KRIA's owner: texts overlapped, long lines were cut off, and groups were labelled
`item 1`, `item 2`).

- Every text is wrapped to the space it has: the figure title to the figure, a panel's title and axis labels to the
  panel, a legend entry to a third of it. The layout is matplotlib's constrained one, so titles, labels and legends
  no longer overlap.
- A grouped series takes `names` (a group value's name, beating the `label` template) and `omit` (values not drawn).
- A group value keeps one colour in every panel and source; groups are drawn in their natural order.
- A group with nothing to draw in a panel (its column empty in that phase) is neither drawn nor listed in the legend.

## 0.1.0 (2026-11-30)

The first version, split from KRIA's `kriadev` (KRIA commit `cac5beae9`).

- The core commands: `edit`, `rename`, `new`, `commit`, `test`, `mutant`, `probe`, `gates`, `record`, `log`, `plot`,
  `table`, `logo`, `memory`.
- A project's facts in `agentkit.toml` (`config.py`): the scratch folder, the read-only folders, the test runner,
  the records and their gate, the memory mirror, the gate sets (in a file or inline), the probe's trace variable.
  Unknown keys are refused; the pinned version must match the core's.
- Project layers (`layers.py`): a project's own commands on the same command line.
- `test` runs pytest as well as cargo (`[test] runner`).
- `record` is refused in a project that keeps no records.
