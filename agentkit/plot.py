"""`agentkit plot spec SPEC.toml` and `agentkit plot quick CSV ...`: any CSV, any columns, every label a parameter.

Look at a result before reporting it, with the expectation drawn on it (AGENTS.md section 3). Nothing here knows a
column, a unit or a title: the spec (or the command line) names them all.

A spec (TOML):

    title = "PX4 mission loiters"          # optional figure title
    out = "target/scratch/run/plot.png"     # optional; default: beside the spec, SPEC.png
    size = [20, 7]                          # optional figure size (inches); default from the panel count
    columns = 3                             # optional panels per row; default: all in one row
    dpi = 80                                # optional

    [source.kria]                           # one or more named sources: see `table.py` for path, types, scale,
    path = "target/scratch/run/trace.csv"   # offset, derive and filter
    types = { item = "int", mode = "str" }

    [[panel]]
    title = "height"                        # every text optional
    x_label = "t (s)"
    y_label = "m"
    x_lim = [0, 300]                        # optional limits
    y_lim = [90, 170]
    aspect = "equal"                        # optional ("equal" for a map)
    legend = true                           # default true when anything is labelled
    grid = true                             # default true

      [[panel.series]]
      source = "kria"                       # default: the only source
      x = "t_s"
      y = "height_m"
      style = "line"                        # line | scatter | step
      label = "height"                      # or with `group`, a template: "item {value}"
      group = "item"                        # optional: one series per value of this column, each its own colour
      color = "C0"                          # optional (a group colours itself)
      width = 1.0                           # line width or marker size

      [[panel.hline]]                       # the expectation: horizontal and vertical lines
      y = 160.0
      label = "target"
      [[panel.vline]]
      x = 30.0
      [[panel.circle]]                      # a circle at fixed values ...
      centre = [0.0, 0.0]                   # (x, y) in the panel's axes
      radius = 40.0
      [[panel.circle]]                      # ... or one per group, from columns of its first row
      source = "kria"
      group = "item"
      centre = ["centre_e_m", "centre_n_m"]
      radius = "radius_expected_m"
      [[panel.band]]                        # shade the spans where a column holds one value (a mode)
      source = "kria"
      x = "t_s"
      column = "mode"

`quick` builds a one-panel spec from the command line: `--x`, `--y` (comma-separated), `--group`, `--style`,
`--title`, `--x-label`, `--y-label`, `--hline VALUE[:LABEL]`, `--type COLUMN=TYPE`, `--out`.
"""
from __future__ import annotations

import math
import tomllib
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from .table import Table, load  # noqa: E402

STYLES = ("line", "scatter", "step")
BAND_COLOURS = ["#dfe9f5", "#f5e6d8", "#e3f1de", "#f1dede", "#e8e0f2", "#f3f0d4"]


def _finite(values: list[Any]) -> list[float]:
    return [float(v) if isinstance(v, (int, float)) and v is not None else math.nan for v in values]


def _source(tables: dict[str, Table], entry: dict[str, Any], where: str) -> Table:
    name = entry.get("source")
    if name is None:
        if len(tables) != 1:
            raise SystemExit(f"{where}: name its `source` (there are {len(tables)})")
        return next(iter(tables.values()))
    if name not in tables:
        raise SystemExit(f"{where}: no source {name!r}; sources: {', '.join(tables)}")
    return tables[name]


def _draw(ax, xs: list[float], ys: list[float], style: str, colour: str | None, label: str | None, width: float | None):
    if style not in STYLES:
        raise SystemExit(f"style {style!r}: one of {', '.join(STYLES)}")
    if style == "scatter":
        ax.scatter(xs, ys, s=width if width is not None else 2.0, color=colour, label=label)
    elif style == "step":
        ax.step(xs, ys, where="post", lw=width if width is not None else 1.0, color=colour, label=label)
    else:
        ax.plot(xs, ys, lw=width if width is not None else 1.0, color=colour, label=label)


def _series(ax, tables: dict[str, Table], panel: dict[str, Any], series: dict[str, Any], where: str) -> None:
    table = _source(tables, series, where)
    x, y = series.get("x", panel.get("x")), series["y"]
    style = series.get("style", panel.get("style", "line"))
    width = series.get("width")
    label = series.get("label")
    if "group" in series:
        for index, (value, part) in enumerate(table.groups(series["group"])):
            text = label.format(value=value) if label else f"{series['group']} {value}"
            colour = f"C{index % 10}"
            _draw(ax, _finite(part.column(x)), _finite(part.column(y)), style, colour, text, width)
    else:
        _draw(ax, _finite(table.column(x)), _finite(table.column(y)), style, series.get("color"), label, width)


def _circle_shapes(tables: dict[str, Table], circle: dict[str, Any], where: str) -> list[tuple[float, float, float]]:
    centre, radius = circle["centre"], circle["radius"]
    if not isinstance(radius, str):
        return [(float(centre[0]), float(centre[1]), float(radius))]
    table = _source(tables, circle, where)
    parts = table.groups(circle["group"]) if "group" in circle else [(None, table)]
    shapes = []
    for _, part in parts:
        first = part.rows[0]
        cx, cy, r = (_finite([first.get(centre[0])])[0], _finite([first.get(centre[1])])[0], _finite([first.get(radius)])[0])
        if all(math.isfinite(v) for v in (cx, cy, r)):
            shapes.append((cx, cy, r))
    return shapes


def _bands(ax, tables: dict[str, Table], band: dict[str, Any], where: str) -> None:
    table = _source(tables, band, where)
    xs, values = _finite(table.column(band["x"])), table.column(band["column"])
    colours: dict[Any, str] = {}
    start = 0
    for i in range(1, len(values) + 1):
        if i == len(values) or values[i] != values[start]:
            colour = colours.setdefault(values[start], BAND_COLOURS[len(colours) % len(BAND_COLOURS)])
            first = values[start] not in [v for v in values[:start]]
            ax.axvspan(xs[start], xs[i - 1], color=colour, alpha=0.6, lw=0,
                       label=f"{band['column']} {values[start]}" if first else None)
            start = i


def render(spec: dict[str, Any], out: Path) -> Path:
    sources = spec.get("source", {})
    if not sources:
        raise SystemExit("the spec names no [source.<name>]")
    tables = {name: load(source, name) for name, source in sources.items()}
    panels = spec.get("panel", [])
    if not panels:
        raise SystemExit("the spec has no [[panel]]")
    columns = int(spec.get("columns", len(panels)))
    rows = math.ceil(len(panels) / columns)
    size = spec.get("size", [6.5 * columns, 5.0 * rows])
    fig, axes = plt.subplots(rows, columns, figsize=tuple(size), squeeze=False)
    for index, panel in enumerate(panels):
        ax = axes[index // columns][index % columns]
        where = f"panel {index + 1}"
        for series in panel.get("series", []):
            _series(ax, tables, panel, series, where)
        for line in panel.get("hline", []):
            ax.axhline(line["y"], color=line.get("color", "r"), ls=line.get("style", "--"), lw=1.0, label=line.get("label"))
        for line in panel.get("vline", []):
            ax.axvline(line["x"], color=line.get("color", "gray"), ls=line.get("style", ":"), lw=1.0, label=line.get("label"))
        for circle in panel.get("circle", []):
            for n, (cx, cy, r) in enumerate(_circle_shapes(tables, circle, where)):
                angles = [math.radians(a) for a in range(361)]
                ax.plot([cx + r * math.cos(a) for a in angles], [cy + r * math.sin(a) for a in angles],
                        color=circle.get("color", "r"), ls=circle.get("style", "--"), lw=0.8,
                        label=circle.get("label") if n == 0 else None)
        for band in panel.get("band", []):
            _bands(ax, tables, band, where)
        for key, setter in (("title", ax.set_title), ("x_label", ax.set_xlabel), ("y_label", ax.set_ylabel)):
            if key in panel:
                setter(panel[key])
        if "x_lim" in panel:
            ax.set_xlim(*panel["x_lim"])
        if "y_lim" in panel:
            ax.set_ylim(*panel["y_lim"])
        if "aspect" in panel:
            ax.set_aspect(panel["aspect"])
        if panel.get("grid", True):
            ax.grid(True, alpha=0.3)
        if panel.get("legend", True) and ax.get_legend_handles_labels()[1]:
            ax.legend(markerscale=4, fontsize=8)
    for index in range(len(panels), rows * columns):
        axes[index // columns][index % columns].set_visible(False)
    if "title" in spec:
        fig.suptitle(spec["title"])
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(out, dpi=spec.get("dpi", 80))
    plt.close(fig)
    print(out.as_posix())
    return out


def from_spec(path: Path, out: Path | None = None, source_paths: dict[str, str] | None = None) -> Path:
    """Render the spec at `path`; `source_paths` points named sources at other files (`--source NAME=PATH`)."""
    spec = tomllib.loads(path.read_text(encoding="utf-8"))
    for name, source_path in (source_paths or {}).items():
        if name not in spec.get("source", {}):
            raise SystemExit(f"--source {name}: the spec has no source {name!r}")
        spec["source"][name]["path"] = source_path
    target = out or (Path(spec["out"]) if "out" in spec else path.with_suffix(".png"))
    return render(spec, target)


def quick(csv_path: Path, x: str, ys: list[str], *, group: str | None = None, style: str = "line",
          title: str | None = None, x_label: str | None = None, y_label: str | None = None,
          hlines: list[tuple[float, str | None]] | None = None, types: dict[str, str] | None = None,
          out: Path | None = None) -> Path:
    """One panel of `ys` against `x` from one CSV: the command-line form of a spec."""
    panel: dict[str, Any] = {"series": [], "hline": [{"y": v, "label": l} for v, l in (hlines or [])]}
    for y in ys:
        series: dict[str, Any] = {"x": x, "y": y, "style": style, "label": y}
        if group:
            series.update(group=group, label=f"{y} {group} {{value}}")
        panel["series"].append(series)
    for key, value in (("title", title), ("x_label", x_label or x), ("y_label", y_label)):
        if value:
            panel[key] = value
    spec = {"source": {"data": {"path": str(csv_path), "types": types or {}}}, "panel": [panel]}
    return render(spec, out or csv_path.with_suffix(".png"))
