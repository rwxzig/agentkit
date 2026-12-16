"""Tabulating CSV data. Column types as in `table.py` (`--type COLUMN=TYPE`); each prints a plain aligned table.

- `agentkit table changes CSV --by COLUMN [--show COL,COL]`: the rows where a column's value changes. For a mission
  trace, when each item became active (`--by item --show t_s,height_m`); for a mode trace, each mode change.
- `agentkit table describe CSV [--cols COL,COL]`: per numeric column the row count, the finite count, the first and
  last finite values, min, max, and the smallest and largest step between consecutive finite values. On a time column
  the largest step is the longest gap in the record: check it before trusting a run recorded under load. `--filter
  EXPR` keeps the rows where the expression is true (one phase of a flight: `--filter "item == 2 and height_m > 150"`).
  `--derive NAME=EXPR` (repeatable, in order, before the filter) adds a column from an expression, as a plot spec's
  `derive`: a horizontal speed `--derive "speed=hypot(vn_m_s, ve_m_s)"`; last minus first is a phase's displacement.
- `agentkit table rms MEASURED REFERENCE [--from X --to X]`: the RMS, largest and mean difference of one series from
  another interpolated at its samples, each `PATH:X:Y[:X_OFFSET[:X_SCALE]]`: an estimate against the truth, on two
  clocks aligned by the offsets.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from .table import load


def changes(path: Path, by: str, show: list[str], types: dict[str, str] | None = None) -> list[dict[str, Any]]:
    table = load({"path": str(path), "types": types or {}}, path.stem)
    table.column(by)
    columns = [by] + [c for c in show if c != by]
    for column in columns:
        table.column(column)
    picked, previous, first = [], None, True
    for row in table.rows:
        if first or row[by] != previous:
            picked.append({c: row[c] for c in columns})
            previous, first = row[by], False
    widths = {c: max(len(c), *(len(_text(r[c])) for r in picked)) for c in columns}
    print("  ".join(c.rjust(widths[c]) for c in columns))
    for row in picked:
        print("  ".join(_text(row[c]).rjust(widths[c]) for c in columns))
    return picked


def describe(path: Path, columns: list[str] | None = None, types: dict[str, str] | None = None,
             where: str | None = None, derive: dict[str, str] | None = None) -> list[dict[str, Any]]:
    """`where`: keep the rows where this expression is true (`table.py`'s filter), e.g. one phase of a flight.
    `derive`: new columns from expressions, computed before the filter (`table.py`'s derive)."""
    source: dict[str, Any] = {"path": str(path), "types": types or {}}
    if derive:
        source["derive"] = derive
    if where:
        source["filter"] = where
    table = load(source, path.stem)
    names = columns or [c for c, kind in table.types.items() if kind in ("float", "int")]
    summary = []
    for name in names:
        values = table.column(name)
        finite = [float(v) for v in values if isinstance(v, (int, float)) and math.isfinite(float(v))]
        steps = [b - a for a, b in zip(finite, finite[1:])]
        summary.append({
            "column": name,
            "rows": len(values),
            "finite": len(finite),
            "first": finite[0] if finite else math.nan,
            "last": finite[-1] if finite else math.nan,
            "min": min(finite) if finite else math.nan,
            "max": max(finite) if finite else math.nan,
            "min_step": min(steps) if steps else math.nan,
            "max_step": max(steps) if steps else math.nan,
        })
    keys = ["column", "rows", "finite", "first", "last", "min", "max", "min_step", "max_step"]
    widths = {k: max(len(k), *(len(_text(r[k])) for r in summary)) for k in keys} if summary else {}
    print("  ".join(k.rjust(widths[k]) for k in keys))
    for row in summary:
        print("  ".join(_text(row[k]).rjust(widths[k]) for k in keys))
    return summary


def _text(value: Any) -> str:
    return f"{value:.2f}" if isinstance(value, float) else str(value)


def _series(spec: str) -> tuple[list[float], list[float]]:
    """`PATH:X:Y[:X_OFFSET[:X_SCALE]]` (a drive letter's colon kept): the finite (x, y) pairs, x scaled then offset."""
    head, rest = (spec[:2], spec[2:]) if len(spec) > 1 and spec[1] == ":" else ("", spec)
    parts = rest.split(":")
    path, x_col, y_col = head + parts[0], parts[1], parts[2]
    offset = float(parts[3]) if len(parts) > 3 else 0.0
    scale = float(parts[4]) if len(parts) > 4 else 1.0
    table = load({"path": path}, Path(path).stem)
    pairs = sorted(
        (float(x) * scale + offset, float(y))
        for x, y in zip(table.column(x_col), table.column(y_col))
        if isinstance(x, (int, float)) and isinstance(y, (int, float)) and math.isfinite(float(x)) and math.isfinite(float(y))
    )
    return [p[0] for p in pairs], [p[1] for p in pairs]


def _interpolate(xs: list[float], ys: list[float], x: float) -> float:
    """Linear interpolation of the sorted series at `x`; NaN outside it."""
    if not xs or x < xs[0] or x > xs[-1]:
        return math.nan
    low, high = 0, len(xs) - 1
    while high - low > 1:
        mid = (low + high) // 2
        if xs[mid] <= x:
            low = mid
        else:
            high = mid
    if xs[high] == xs[low]:
        return ys[low]
    return ys[low] + (ys[high] - ys[low]) * (x - xs[low]) / (xs[high] - xs[low])


def rms(measured: str, reference: str, start: float | None = None, end: float | None = None) -> dict[str, float]:
    """The RMS and the largest absolute difference of one series (`measured`) from another (`reference`), the reference
    interpolated at the measured series' samples inside `[start, end]` of its x. Each series is
    `PATH:X:Y[:X_OFFSET[:X_SCALE]]`, so two clocks align: SITL's milliseconds since boot against a plant's seconds is
    `estimate.csv:t_ms:vx:-86.142:0.001` against `plant.csv:t_s:vn_m_s:-86.142`."""
    mx, my = _series(measured)
    rx, ry = _series(reference)
    differences = []
    for x, y in zip(mx, my):
        if (start is not None and x < start) or (end is not None and x > end):
            continue
        expected = _interpolate(rx, ry, x)
        if math.isfinite(expected):
            differences.append(y - expected)
    result = {
        "samples": float(len(differences)),
        "rms": math.sqrt(sum(d * d for d in differences) / len(differences)) if differences else math.nan,
        "max_abs": max((abs(d) for d in differences), default=math.nan),
        "mean": sum(differences) / len(differences) if differences else math.nan,
    }
    print(f"samples {int(result['samples'])}  rms {result['rms']:.4f}  max_abs {result['max_abs']:.4f}  mean {result['mean']:.4f}")
    return result
