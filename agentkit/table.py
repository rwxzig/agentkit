"""Typed tables from CSV files: the data layer under `plot` and `table`.

A source is described by keys that a plot spec or the command line give (nothing here knows a column name):

    path    = "target/scratch/run/trace.csv"     # the CSV (relative to the current directory or absolute)
    types   = { item = "int", mode = "str" }     # optional: a column's type; others are inferred per column
    scale   = { timestamp = 1e-6 }               # optional: multiply a numeric column (units: us -> s)
    offset  = { timestamp = -80.0 }              # optional: then add to it (align time bases)
    derive  = { dist_m = "hypot(north_m - 600.0, east_m)" }   # optional: new columns from expressions, in order
    filter  = "item >= 0 and t_s < 300"          # optional: keep the rows where the expression is true

Types: `float`, `int`, `bool` (true/false/1/0), `str`. A column with no declared type is `float` when every non-empty
value parses as a number, else `str`. Empty, `nan` and unparsable numeric cells are NaN (`float`) or None.
Expressions see each row's columns by name and the functions of `math` (`hypot`, `sqrt`, `degrees`, `atan2`, ...)
plus `abs`, `min`, `max`, `round`; nothing else (no builtins, no attribute access to modules beyond `math`).
"""
from __future__ import annotations

import csv
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

TYPES = ("float", "int", "bool", "str")
SAFE_FUNCTIONS: dict[str, Any] = {name: getattr(math, name) for name in dir(math) if not name.startswith("_")}
SAFE_FUNCTIONS.update({"abs": abs, "min": min, "max": max, "round": round})


def _as_float(value: str | None) -> float:
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return math.nan


def convert(value: str | None, kind: str) -> Any:
    if kind == "float":
        return _as_float(value)
    if kind == "int":
        number = _as_float(value)
        return None if math.isnan(number) else int(number)
    if kind == "bool":
        return None if value in (None, "") else value.strip().lower() in ("1", "true", "yes", "on")
    if kind == "str":
        return value
    raise SystemExit(f"unknown column type {kind!r}: one of {', '.join(TYPES)}")


def infer(values: list[str]) -> str:
    present = [v for v in values if v not in (None, "")]
    if present and all(not math.isnan(_as_float(v)) or v.strip().lower() == "nan" for v in present):
        return "float"
    return "str"


def evaluate(expression: str, row: dict[str, Any]) -> Any:
    scope = dict(SAFE_FUNCTIONS)
    scope.update(row)
    return eval(expression, {"__builtins__": {}}, scope)  # noqa: S307 - specs are the repository's own


@dataclass
class Table:
    """Rows of typed values, and each column's type."""

    name: str
    rows: list[dict[str, Any]]
    types: dict[str, str] = field(default_factory=dict)

    def column(self, name: str) -> list[Any]:
        if self.rows and name not in self.rows[0]:
            raise SystemExit(f"{self.name}: no column {name!r}; columns: {', '.join(self.rows[0])}")
        return [row.get(name) for row in self.rows]

    def groups(self, by: str) -> list[tuple[Any, "Table"]]:
        """The rows split by `by`'s value, in order of first appearance."""
        order: list[Any] = []
        split: dict[Any, list[dict[str, Any]]] = {}
        for row in self.rows:
            key = row.get(by)
            if key not in split:
                order.append(key)
                split[key] = []
            split[key].append(row)
        return [(key, Table(f"{self.name}[{by}={key}]", split[key], self.types)) for key in order]


def load(spec: dict[str, Any], name: str = "data") -> Table:
    path = Path(spec["path"])
    if not path.is_file():
        raise SystemExit(f"{name}: no file {path}")
    with path.open(encoding="utf-8", newline="") as handle:
        raw = list(csv.DictReader(handle))
    if not raw:
        raise SystemExit(f"{path}: no rows")
    declared = spec.get("types", {})
    for column, kind in declared.items():
        if kind not in TYPES:
            raise SystemExit(f"{name}: column {column!r} type {kind!r}: one of {', '.join(TYPES)}")
    types = {column: declared.get(column) or infer([r[column] for r in raw]) for column in raw[0]}
    rows = [{column: convert(r.get(column), kind) for column, kind in types.items()} for r in raw]
    for column, factor in spec.get("scale", {}).items():
        for row in rows:
            row[column] = row[column] * factor
    for column, shift in spec.get("offset", {}).items():
        for row in rows:
            row[column] = row[column] + shift
    for column, expression in spec.get("derive", {}).items():
        for row in rows:
            try:
                row[column] = evaluate(expression, row)
            except (ValueError, ZeroDivisionError, TypeError):
                row[column] = math.nan
        types[column] = "float" if all(isinstance(r[column], (int, float)) for r in rows) else "str"
    if "filter" in spec:
        rows = [row for row in rows if evaluate(spec["filter"], row)]
    return Table(name, rows, types)
