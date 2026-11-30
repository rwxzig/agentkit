# Changelog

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
