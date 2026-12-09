"""Analysis pages: a snapshot sheet with no map (watch-item scorecard, CBP charts, notes).

A map snapshot (``app.api.snapshots``) shows where things happened; an analysis page carries
the judgments behind them. Both are initial analytic aids for the owner, not finished
intelligence, and both share one look: the dark 1600 x 900 sheet, exported at 3200 x 1800,
with the classification banner top and bottom (hard rule 7).

The spec is ``data/snapshots/<name>.page.json`` (gitignored, like map specs): the title,
the scorecard rows (each watch item's baseline, verdict and this week's evidence with record
IDs), what to watch next, gaps, and which charts to draw. Charts are computed from stored
data when the page is rendered, never typed into the spec:

- ``fentanyl-weight-share``: each field office's share of Southwest Border land-port fentanyl
  seizure weight, 6-month rolling (CBP).
- ``cocaine-events-yoy``: land-port cocaine seizure events per month against the same month a
  year earlier, last 24 months (CBP).

No ACLED-derived data goes on these pages (ADR 0006 allows it with attribution, but a page
meant to be shared stays clear of it). The footer names every source behind the charts.

Run: ``cd backend && uv run python -m app.reports.analysis_page NAME`` writes ``NAME.png``.
"""

from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import textwrap
from collections.abc import Callable
from pathlib import Path
from typing import Literal

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.patches import FancyBboxPatch, Rectangle
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.analytics import routes
from app.core.config import get_settings
from app.db.session import session_factory

SUFFIX = ".page.json"
CLASSIFICATION = "UNCLASSIFIED — OPEN-SOURCE INFORMATION ONLY"

# The map snapshots' palette (frontend/src/lib/snapshot.ts), so both kinds of page match.
BG, INK100, INK300, INK500, INK700 = "#0b0f14", "#e6ebf1", "#a7b3c2", "#5b6b80", "#243041"
CARD, BANNER = "#111821", "#007a33"
Color = Literal["blue", "orange", "aqua", "yellow", "magenta", "green", "violet", "red"]
FILL: dict[str, str] = {
    "blue": "#2a78d6", "orange": "#eb6834", "aqua": "#1baf7a", "yellow": "#eda100",
    "magenta": "#e87ba4", "green": "#008300", "violet": "#6250d6", "red": "#e34948",
}  # fmt: skip
INK: dict[str, str] = {
    "blue": "#5b9cf0", "orange": "#f28a5c", "aqua": "#3fd09b", "yellow": "#f5bd3a",
    "magenta": "#f09cbd", "green": "#3fb84f", "violet": "#9384f0", "red": "#f07170",
}  # fmt: skip
FONTS = ["Helvetica Neue", "Helvetica", "Arial", "DejaVu Sans"]
W, H = 1600, 900  # sheet units (CSS pixels), as in the map snapshots
DASH = "\u2013"
CBP_SOURCE = (
    "U.S. Customs and Border Protection drug seizure statistics by field office, monthly "
    "snapshots (not endorsed by CBP; shares and counts reflect enforcement as well as flow)"
)

ChartKey = Literal["fentanyl-weight-share", "cocaine-events-yoy"]


class Row(BaseModel):
    """One watch item: the 2 December style baseline, a verdict, and this period's evidence."""

    title: str = Field(min_length=1, max_length=60)
    verdict: str = Field(min_length=1, max_length=24)
    color: Color = "blue"
    baseline: str = Field(default="", max_length=110)
    evidence: str = Field(min_length=1, max_length=430)


class AnalysisSpec(BaseModel):
    title: str = Field(min_length=1, max_length=90)
    subtitle: str = Field(default="", max_length=160)
    rows: list[Row] = Field(min_length=1, max_length=6)
    charts: list[ChartKey] = Field(default_factory=list, max_length=2)
    watch: list[str] = Field(default_factory=list, max_length=5)
    gaps: list[str] = Field(default_factory=list, max_length=4)
    sources: str = Field(default="", max_length=320)  # the news side; chart sources are added


def spec_path(name: str) -> Path:
    return get_settings().data_snapshots_dir / f"{name}{SUFFIX}"


def load(name: str) -> AnalysisSpec:
    return AnalysisSpec.model_validate(json.loads(spec_path(name).read_text(encoding="utf-8")))


# --------------------------------------------------------------------------- charts


def _num(day: dt.date) -> float:
    """A date as matplotlib's date number (days since its default 1970-01-01 epoch)."""
    return float((day - dt.date(1970, 1, 1)).days)


def _style(ax: Axes) -> None:
    ax.set_facecolor(BG)
    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.tick_params(colors=INK300, labelsize=7.6, length=0)
    ax.grid(axis="y", color=INK700, lw=0.6)
    ax.set_axisbelow(True)


def _empty(ax: Axes) -> None:
    ax.text(0.5, 0.5, "No CBP data stored yet", color=INK500, ha="center", va="center",
            transform=ax.transAxes, fontsize=9)  # fmt: skip


def fentanyl_weight_share(session: Session, ax: Axes) -> tuple[str, str]:
    lbs = routes.cbp_counts(session, "seizure_lbs", "ports", "Fentanyl")
    months = sorted({m for v in lbs.values() for m in v})
    title = "Fentanyl at Southwest Border land ports: share of seized weight by field office"
    if not months:
        _empty(ax)
        return title, "CBP drug seizure statistics"
    names = routes.names(session, list(lbs))
    palette = [FILL["aqua"], FILL["orange"], FILL["blue"], FILL["violet"], INK500]

    def rolling(node: str, k: int = 6) -> list[float | None]:
        out: list[float | None] = []
        for i in range(len(months)):
            win = months[max(0, i - k + 1) : i + 1]
            total = sum(sum(v.get(m, 0.0) for v in lbs.values()) for m in win)
            node_sum = sum(lbs[node].get(m, 0.0) for m in win)
            out.append(100 * node_sum / total if total else None)
        return out

    ranked = sorted(lbs, key=lambda k: -sum(lbs[k].values()))
    for i, node in enumerate(ranked):
        label = names[node].replace(" Field Office", "")
        share = rolling(node)
        color = palette[min(i, len(palette) - 1)]
        ax.plot(months, share, lw=1.6 if i < 2 else 1.0, color=color, label=label)  # type: ignore[arg-type]
        if i < 2 and share[-1] is not None:
            end = _num(months[-1] + dt.timedelta(days=20))
            ax.text(end, share[-1], f"{label} {share[-1]:.0f}%", color=color, fontsize=7.6,
                    va="center", fontweight="bold")  # fmt: skip
    ax.set_ylim(0, 100)
    ax.yaxis.set_major_formatter(lambda v, _: f"{v:.0f}%")
    ax.set_xlim(_num(months[0]), _num(months[-1] + dt.timedelta(days=330)))
    ax.legend(loc="upper left", fontsize=7.4, frameon=False, labelcolor=INK300, ncol=4)
    return title, f"6-month rolling share, {months[0]:%b %Y} {DASH} {months[-1]:%b %Y} · CBP"


def cocaine_events_yoy(session: Session, ax: Axes) -> tuple[str, str]:
    counts = routes.cbp_counts(session, "seizure_events", "ports", "Cocaine")
    months = sorted({m for v in counts.values() for m in v})
    title = "Cocaine at land ports: seizure events per month against a year earlier"
    if not months:
        _empty(ax)
        return title, "CBP drug seizure statistics"
    total = {m: sum(v.get(m, 0.0) for v in counts.values()) for m in months}
    last = months[-1]
    recent = [m for m in months if (last.year - m.year) * 12 + last.month - m.month < 24]
    xs = list(range(len(recent)))
    ax.bar([x - 0.2 for x in xs], [total.get(m.replace(year=m.year - 1), 0) for m in recent],
           width=0.4, color=INK500, label="Same month a year earlier")  # fmt: skip
    ax.bar([x + 0.2 for x in xs], [total[m] for m in recent], width=0.4, color=FILL["aqua"],
           label="This month")  # fmt: skip
    ax.set_xticks(xs[::3], [f"{m:%b %y}" for m in recent][::3])
    ax.legend(loc="upper left", bbox_to_anchor=(0, 1.12), fontsize=7.4, frameon=False,
              labelcolor=INK300, ncol=2)  # fmt: skip
    return title, f"All Southwest Border field offices, {recent[0]:%b %Y} {DASH} {last:%b %Y} · CBP"


CHARTS: dict[str, Callable[[Session, Axes], tuple[str, str]]] = {
    "fentanyl-weight-share": fentanyl_weight_share,
    "cocaine-events-yoy": cocaine_events_yoy,
}


# --------------------------------------------------------------------------- sheet


def render(session: Session, spec: AnalysisSpec, *, generated: dt.datetime | None = None) -> bytes:
    """The page as PNG bytes, 3200 x 1800."""
    plt.rcParams["font.family"] = FONTS
    fig = plt.figure(figsize=(16, 9), dpi=200, facecolor=BG)
    try:
        _draw(fig, session, spec, generated or dt.datetime.now(dt.UTC))
        buf = io.BytesIO()
        fig.savefig(buf, format="png", dpi=200, facecolor=BG)
        return buf.getvalue()
    finally:
        plt.close(fig)


def _draw(fig: Figure, session: Session, spec: AnalysisSpec, generated: dt.datetime) -> None:
    def x(px: float) -> float:
        return px / W

    def y(py: float) -> float:
        return 1 - py / H

    def text(px: float, py: float, s: str, size: float = 9.4, color: str = INK100, *,
             weight: str = "normal", ha: str = "left", style: str = "normal") -> None:  # fmt: skip
        fig.text(x(px), y(py), s, fontsize=size, color=color, fontweight=weight, ha=ha,
                 va="baseline", fontstyle=style)  # fmt: skip

    def box(px: float, py: float, w: float, h: float, **kw: object) -> None:
        fig.patches.append(FancyBboxPatch((x(px), y(py + h)), w / W, h / H,
                                          transform=fig.transFigure, **kw))  # type: ignore[arg-type]  # fmt: skip

    for top in (0, H - 22):
        fig.patches.append(Rectangle((0, y(top + 22)), 1, 22 / H, transform=fig.transFigure,
                                     color=BANNER, zorder=0))  # fmt: skip
        text(W / 2, top + 15, CLASSIFICATION, 8.6, "#ffffff", weight="bold", ha="center")
    text(16, 60, spec.title, 18.6, weight="bold")
    text(16, 82, spec.subtitle, 10, INK300)
    text(W - 16, 60, "Cartel OSINT Dashboard · analysis page", 8.6, INK500, ha="right")
    text(W - 16, 78, f"Generated {generated:%Y-%m-%d %H:%M} UTC", 8.6, INK500, ha="right")

    wide = not spec.charts  # without charts the scorecard takes the full width
    card_w = W - 32 if wide else 900
    text(16, 112, "WATCH ITEMS", 8.8, INK300, weight="bold")
    top = 122
    step = min(100, 610 // len(spec.rows))
    for n, row in enumerate(spec.rows, 1):
        box(16, top + 4, card_w, step - 8, boxstyle="round,pad=0,rounding_size=0.004",
            fc=CARD, ec=INK700, lw=0.8)  # fmt: skip
        fig.patches.append(Rectangle((x(16), y(top + step - 4)), 4 / W, (step - 8) / H,
                                     transform=fig.transFigure, color=FILL[row.color]))  # fmt: skip
        text(30, top + 20, str(n), 11, INK[row.color], weight="bold")
        text(48, top + 20, row.title, 10.6, INK100, weight="bold")
        chip = 9 + 6.4 * len(row.verdict)
        box(16 + card_w - 10 - chip, top + 8, chip, 17, boxstyle="round,pad=0,rounding_size=0.003",
            fc=FILL[row.color], ec="none", alpha=0.25)  # fmt: skip
        text(16 + card_w - 10 - chip / 2, top + 20, row.verdict.upper(), 7.6, INK[row.color],
             weight="bold", ha="center")  # fmt: skip
        if row.baseline:
            text(48, top + 37, row.baseline, 8.4, INK300, style="italic")
        width = int(card_w / 6.4) - 10
        for k, line in enumerate(textwrap.wrap(row.evidence, width)[:3]):
            text(48, top + 54 + k * 14, line, 8.6)
        top += step

    sources = [CBP_SOURCE] if spec.charts else []
    for i, key in enumerate(spec.charts):
        title_y, bottom, height = ((134, 400, 230), (452, 700, 180))[i]
        ax = fig.add_axes((x(950), y(bottom), 600 / W, height / H))
        _style(ax)
        title, subtitle = CHARTS[key](session, ax)
        text(950, title_y, title, 9.6, weight="bold")
        text(950, title_y + 16, subtitle, 8.2, INK300)

    y0 = 745
    if spec.watch:
        text(16, y0, "WATCH NEXT", 8.8, INK300, weight="bold")
        for k, item in enumerate(spec.watch):
            text(16, y0 + 20 + k * 16, "•  " + item, 8.8)
    if spec.gaps:
        gx = 16 if not spec.watch else 950
        text(gx, y0, "GAPS AND DATA QUALITY", 8.8, INK300, weight="bold")
        lines = [ln for g in spec.gaps for ln in textwrap.wrap(g, 100)]
        for k, line in enumerate(lines[:5]):
            text(gx, y0 + 20 + k * 16, line, 8.4, INK300)

    fig.lines.append(Line2D([x(16), x(W - 16)], [y(842), y(842)], transform=fig.transFigure,
                            color=INK700, lw=0.8))  # fmt: skip
    foot = (
        "Sources: "
        + "; ".join(s for s in [spec.sources, *sources] if s)
        + (
            ". Items are as reported, not established fact. Estimative terms follow ICD 203. "
            "No ACLED-derived data."
        )
    )
    for k, line in enumerate(textwrap.wrap(foot, 255)[:2]):
        text(16, 858 + k * 14, line, 7.6, INK500)


def render_to_file(name: str) -> Path:
    """Render ``<name>.page.json`` to ``<name>.png`` beside it; returns the PNG path."""
    spec = load(name)
    with session_factory()() as session:
        png = render(session, spec)
    out = get_settings().data_snapshots_dir / f"{name}.png"
    tmp = out.with_suffix(".png.part")
    tmp.write_bytes(png)
    tmp.replace(out)
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.reports.analysis_page")
    parser.add_argument("name", help=f"spec data/snapshots/NAME{SUFFIX}")
    args = parser.parse_args(argv)
    print(f"saved {render_to_file(args.name)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
