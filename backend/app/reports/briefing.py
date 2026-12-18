"""Executive briefings: one spec, two products (PLAN.md decision 24, automated executive visuals).

A briefing answers the IRs in the owner's words: bottom line up front, key judgments with
ICD 203 likelihood and confidence, the evidence behind each with record IDs, recommendations,
indicators and gaps. The spec is ``data/snapshots/<name>.brief.json`` (gitignored); its chart
data are frozen when the brief is written, so the product records what was known that day.

- ``<name>.html``: self-contained and offline (ECharts and the map snapshot are embedded), dark
  like the dashboard, interactive (hover tooltips, a data table under every chart), with the
  classification banner fixed top and bottom. Record IDs link to the local dashboard.
- ``<name>.pdf``: Letter portrait, light theme for print, vector charts, the banner on every
  page. For handing on without the dashboard.

Both are initial analytic aids for the owner, not finished intelligence (CLAUDE.md). By default
no ACLED-derived data goes into a briefing: it is meant to travel (ADR 0006 allows display with
attribution, but a shareable product stays clear of it). A spec with ``acled: true`` is the
owner's own copy: it may carry ACLED-derived data, and the header and every PDF page say it is
not for distribution and give ACLED's attribution. Charts follow the dataviz method: one
axis, fixed categorical order, thin marks, direct labels, a table view.

Sections usually answer one IR. A section may instead carry a ``label`` and span IRs (a
center of gravity analysis, an assumptions register), name the judgments it shows, and hold
tables and map snapshots as well as charts. A map snapshot is the PNG the dashboard saved for
``data/snapshots/<name>.json``; in the PDF it gets a landscape page.

Run: ``cd backend && uv run python -m app.reports.briefing NAME``.
"""

from __future__ import annotations

import argparse
import base64
import html
import io
import json
import re
import textwrap
from pathlib import Path
from typing import Literal

import matplotlib

matplotlib.use("Agg")
import matplotlib.image as mpimg
import matplotlib.pyplot as plt
from matplotlib.axes import Axes
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.patches import Rectangle
from pydantic import BaseModel, Field

from app.core.config import get_settings

SUFFIX = ".brief.json"
ASSETS = Path(__file__).parent / "briefing_assets"
CLASSIFICATION = "UNCLASSIFIED — OPEN-SOURCE INFORMATION ONLY"
BANNER = "#007a33"
DASHBOARD = "http://localhost:5173"
ACLED_NOTE = (
    "Owner use only, not for distribution. Contains ACLED-derived data: © ACLED "
    "(acleddata.com), shown under ADR 0006. No raw ACLED data is reproduced."
)
REC_NOTE = (
    "Inputs to the owner's own judgment: collection, analysis and data quality. Nothing here "
    "targets a person or a security force."
)

# Validated categorical steps (dataviz reference palette; checked against each surface).
DARK: dict[str, str] = {"surface": "#0b0f14", "card": "#111821", "ink": "#e6ebf1",
                        "ink2": "#a7b3c2", "ink3": "#5b6b80", "rule": "#243041"}  # fmt: skip
LIGHT: dict[str, str] = {"surface": "#ffffff", "card": "#f5f7fa", "ink": "#191919",
                         "ink2": "#555f6d", "ink3": "#8a94a3", "rule": "#d8dee6"}  # fmt: skip
DARK_SERIES = ["#338ced", "#e76624", "#00a888", "#d28e05"]
LIGHT_SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600"]
FONTS = ["Helvetica Neue", "Helvetica", "Arial", "DejaVu Sans"]

Likelihood = Literal[
    "almost certainly", "very likely", "likely", "roughly even chance", "unlikely",
    "very unlikely", "almost no chance",
]  # fmt: skip
Confidence = Literal["high", "moderate", "low"]
Format = Literal["number", "percent", "percent_change"]


class Judgment(BaseModel):
    id: str = Field(pattern=r"^KJ\d{1,2}$")
    ir: int = Field(ge=1, le=9)
    likelihood: Likelihood
    confidence: Confidence
    text: str = Field(min_length=1, max_length=240)
    basis: str = Field(min_length=1, max_length=600)
    changes_if: str = Field(default="", max_length=300)


class Section(BaseModel):
    ir: int | None = Field(default=None, ge=1, le=9)
    label: str = Field(default="", max_length=40)  # shown instead of "IR n" when set
    title: str = Field(min_length=1, max_length=80)
    question: str = Field(min_length=1, max_length=200)
    answer: str = Field(min_length=1, max_length=600)
    judgments: list[str] = Field(default_factory=list, max_length=6)  # ids; default: by IR
    points: list[str] = Field(default_factory=list, max_length=10)
    tables: list[str] = Field(default_factory=list, max_length=4)
    charts: list[str] = Field(default_factory=list, max_length=4)
    maps: list[str] = Field(default_factory=list, max_length=2)
    caveats: str = Field(default="", max_length=600)

    def kicker(self) -> str:
        return self.label or (f"IR {self.ir}" if self.ir else "")


class Table(BaseModel):
    """Rows of text; ``widths`` are relative column widths for the PDF."""

    title: str = Field(min_length=1, max_length=100)
    subtitle: str = Field(default="", max_length=240)
    columns: list[str] = Field(min_length=2, max_length=7)
    rows: list[list[str]] = Field(min_length=1, max_length=24)
    widths: list[float] | None = None


class MapRef(BaseModel):
    snapshot: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")
    title: str = Field(min_length=1, max_length=100)
    caption: str = Field(default="", max_length=400)


class Recommendation(BaseModel):
    area: str = Field(min_length=1, max_length=24)
    text: str = Field(min_length=1, max_length=400)


class Series(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    values: list[float]


class Chart(BaseModel):
    """``categories``: horizontal bars (grouped if two series). ``x``: lines over time."""

    title: str = Field(min_length=1, max_length=80)
    subtitle: str = Field(default="", max_length=200)
    categories: list[str] | None = None
    x: list[str] | None = None
    series: list[Series] = Field(min_length=1, max_length=4)
    format: Format = "number"

    def labels(self) -> list[str]:
        return self.categories or self.x or []


class BriefSpec(BaseModel):
    title: str = Field(min_length=1, max_length=110)
    subtitle: str = Field(default="", max_length=200)
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    disclaimer: str = Field(min_length=1, max_length=500)
    bluf: list[str] = Field(min_length=1, max_length=5)
    judgments: list[Judgment] = Field(min_length=1, max_length=10)
    sections: list[Section] = Field(min_length=1, max_length=12)
    recommendations: list[Recommendation] = Field(default_factory=list, max_length=8)
    indicators: list[str] = Field(default_factory=list, max_length=10)
    gaps: list[str] = Field(default_factory=list, max_length=8)
    sources: list[str] = Field(default_factory=list, max_length=12)
    charts: dict[str, Chart] = Field(default_factory=dict)
    tables: dict[str, Table] = Field(default_factory=dict)
    maps: dict[str, MapRef] = Field(default_factory=dict)  # placed by sections
    map: str | None = None  # a map snapshot in data/snapshots whose PNG is embedded
    map_title: str = Field(default="The supply chain on one map", max_length=100)
    acled: bool = False  # the owner's copy with ACLED-derived data (not for distribution)


def spec_path(name: str) -> Path:
    return get_settings().data_snapshots_dir / f"{name}{SUFFIX}"


def load(name: str) -> BriefSpec:
    spec = BriefSpec.model_validate(json.loads(spec_path(name).read_text(encoding="utf-8")))
    for kind, named, defined in (
        ("charts", {c for s in spec.sections for c in s.charts}, set(spec.charts)),
        ("tables", {t for s in spec.sections for t in s.tables}, set(spec.tables)),
        ("maps", {m for s in spec.sections for m in s.maps}, set(spec.maps)),
        ("judgments", {j for s in spec.sections for j in s.judgments},
         {j.id for j in spec.judgments}),
    ):  # fmt: skip
        if missing := named - defined:
            raise ValueError(f"sections name {kind} the spec does not define: {sorted(missing)}")
    for key, table in spec.tables.items():
        if any(len(row) != len(table.columns) for row in table.rows):
            raise ValueError(f"table {key}: every row needs one cell per column")
        if table.widths is not None and len(table.widths) != len(table.columns):
            raise ValueError(f"table {key}: give one width per column")
    for key, chart in spec.charts.items():
        if (chart.categories is None) == (chart.x is None):
            raise ValueError(f"chart {key}: give exactly one of categories or x")
        if any(len(s.values) != len(chart.labels()) for s in chart.series):
            raise ValueError(f"chart {key}: every series needs one value per label")
    return spec


def _fmt(value: float, fmt: Format) -> str:
    if fmt == "percent":
        return f"{value * 100:.0f}%"
    if fmt == "percent_change":
        return f"{value * 100:+.0f}%"
    return f"{value:,.0f}"


def _snapshot_png(name: str | None) -> bytes | None:
    if not name:
        return None
    path = get_settings().data_snapshots_dir / f"{name}.png"
    return path.read_bytes() if path.is_file() else None


def _map_png(spec: BriefSpec) -> bytes | None:
    return _snapshot_png(spec.map)


def _section_judgments(spec: BriefSpec, s: Section) -> list[Judgment]:
    if s.judgments:
        by_id = {j.id: j for j in spec.judgments}
        return [by_id[i] for i in s.judgments]
    return [j for j in spec.judgments if s.ir is not None and j.ir == s.ir]


# --------------------------------------------------------------------------- HTML

_REF = re.compile(r"\[(?:docs? )(\d+(?:, \d+)*)\]")


def _rich(text: str) -> str:
    """Escape, then link document IDs to the local dashboard."""
    out = html.escape(text)

    def link(m: re.Match[str]) -> str:
        ids = [i.strip() for i in m.group(1).split(",")]
        links = ", ".join(f'<a href="{DASHBOARD}/news/{i}">{i}</a>' for i in ids)
        return f"[doc{'s' if len(ids) > 1 else ''} {links}]"

    return _REF.sub(link, out)


def _echarts_js() -> str | None:
    path = get_settings().repo_root / "frontend" / "node_modules" / "echarts" / "dist"
    js = path / "echarts.min.js"
    return js.read_text(encoding="utf-8") if js.is_file() else None


def _table(chart: Chart) -> str:
    head = "".join(f"<th>{html.escape(s.name)}</th>" for s in chart.series)
    rows = "".join(
        f"<tr><td>{html.escape(label)}</td>"
        + "".join(f"<td>{_fmt(s.values[i], chart.format)}</td>" for s in chart.series)
        + "</tr>"
        for i, label in enumerate(chart.labels())
    )
    return f'<table class="data"><tr><th></th>{head}</tr>{rows}</table>'


CSS = (ASSETS / "briefing.css").read_text(encoding="utf-8")  # %-format template

SCRIPT = (ASSETS / "briefing.js").read_text(encoding="utf-8")  # %-format template


def render_html(spec: BriefSpec) -> str:
    esc = html.escape

    def judgment(j: Judgment) -> str:
        return (
            f'<div class="kj"><div class="head"><b>{j.id}</b> · IR {j.ir}'
            f' <span class="chip">{esc(j.likelihood)}</span>'
            f' <span class="chip {j.confidence}">{j.confidence} confidence</span></div>'
            f'<p><b>{esc(j.text)}</b></p><p class="basis">{_rich(j.basis)}</p>'
            + (f'<p class="if">Would change if: {_rich(j.changes_if)}</p>' if j.changes_if else "")
            + "</div>"
        )

    def figure(key: str) -> str:
        c = spec.charts[key]
        return (
            f"<figure><figcaption><b>{esc(c.title)}</b><span>{esc(c.subtitle)}</span>"
            f'</figcaption><div class="plot" data-chart="{esc(key)}" role="img" '
            f'aria-label="{esc(c.title)}"></div>'
            f"<details><summary>Data table</summary>{_table(c)}</details></figure>"
        )

    def brief_table(key: str) -> str:
        t = spec.tables[key]
        head = "".join(f"<th>{esc(c)}</th>" for c in t.columns)
        body = "".join(
            "<tr>" + "".join(f"<td>{_rich(cell)}</td>" for cell in row) + "</tr>" for row in t.rows
        )
        return (
            f'<figure class="tbl"><figcaption><b>{esc(t.title)}</b><span>{esc(t.subtitle)}'
            f'</span></figcaption><div class="scroll"><table class="brief"><tr>{head}</tr>'
            f"{body}</table></div></figure>"
        )

    def map_figure(key: str) -> str:
        m = spec.maps[key]
        png = _snapshot_png(m.snapshot)
        if png is None:
            return f'<p class="caveat">Map snapshot {esc(m.snapshot)} has no saved PNG.</p>'
        return (
            f'<figure class="map"><figcaption><b>{esc(m.title)}</b><span>{esc(m.caption)}'
            f'</span></figcaption><img alt="Map snapshot: {esc(m.title)}" '
            f'src="data:image/png;base64,{base64.b64encode(png).decode()}"></figure>'
        )

    sections = []
    for n, s in enumerate(spec.sections, 1):
        points = "".join(f"<li>{_rich(p)}</li>" for p in s.points)
        kjs = "".join(judgment(j) for j in _section_judgments(spec, s))
        charts = "".join(figure(k) for k in s.charts)
        kicker = f'<p class="kicker">{esc(s.kicker())}</p>' if s.kicker() else ""
        sections.append(
            f'<section id="s{n}">{kicker}<h2>{esc(s.title)}</h2>'
            f'<p class="q">{esc(s.question)}</p><p class="answer">{_rich(s.answer)}</p>'
            + (f'<div class="grid">{kjs}</div>' if kjs else "")
            + "".join(map_figure(k) for k in s.maps)
            + (f'<h3>Evidence</h3><ul class="points">{points}</ul>' if points else "")
            + "".join(brief_table(k) for k in s.tables)
            + (f'<div class="charts">{charts}</div>' if charts else "")
            + (f'<p class="caveat">{_rich(s.caveats)}</p>' if s.caveats else "")
            + "</section>"
        )
    png = _map_png(spec)
    map_html = (
        f'<section class="map" id="map"><h2>{esc(spec.map_title)}</h2>'
        f'<img alt="Map snapshot: {esc(spec.map or "")}" '
        f'src="data:image/png;base64,{base64.b64encode(png).decode()}"></section>'
        if png
        else ""
    )
    recs = "".join(
        f'<div class="rec"><b>{esc(r.area)}</b><span>{_rich(r.text)}</span></div>'
        for r in spec.recommendations
    )

    def lis(items: list[str]) -> str:
        return "".join(f"<li>{_rich(i)}</li>" for i in items)

    nav = "".join(
        f'<a href="#s{n}">{esc(s.title.split("·")[0].strip())}</a>'
        for n, s in enumerate(spec.sections, 1)
    )
    map_nav = '<a href="#map">Map</a>' if png else ""
    js = _echarts_js()
    palette = DARK
    script = SCRIPT % {
        "charts": json.dumps({k: c.model_dump() for k, c in spec.charts.items()}),
        "series": json.dumps(DARK_SERIES), "ink2": palette["ink2"], "rule": palette["rule"],
    }  # fmt: skip
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{esc(spec.title)}</title>
<style>{CSS % (palette | {"banner": BANNER})}</style></head><body>
<div class="banner top">{CLASSIFICATION}</div><main>
<button class="print" onclick="window.print()">Print or save as PDF</button>
<p class="fine">Cartel OSINT Dashboard · executive briefing · {esc(spec.date)}</p>
<h1>{esc(spec.title)}</h1><p class="sub">{esc(spec.subtitle)}</p>
<p class="fine">{esc(spec.disclaimer)}</p>
{f'<p class="restricted">{esc(ACLED_NOTE)}</p>' if spec.acled else ""}
<nav><a href="#bluf">Bottom line</a>{map_nav}{nav}<a href="#recs">Recommendations</a>
<a href="#watch">Indicators and gaps</a></nav>
<div class="bluf" id="bluf"><h3>Bottom line up front</h3><ul>{lis(spec.bluf)}</ul></div>
<h3>Key judgments</h3><div class="grid">{"".join(judgment(j) for j in spec.judgments)}</div>
{map_html}{"".join(sections)}
<section id="recs"><h2>Recommendations</h2><p class="fine">{REC_NOTE}</p>{recs}</section>
<section id="watch"><h2>Indicators to watch</h2><ul>{lis(spec.indicators)}</ul>
<h3>Gaps and limits</h3><ul>{lis(spec.gaps)}</ul>
<h3>Sources</h3><ul class="fine">{lis(spec.sources)}</ul></section>
</main><div class="banner bottom">{CLASSIFICATION}</div>
{f"<script>{js}</script>" if js else ""}<script>{script}</script></body></html>"""


# --------------------------------------------------------------------------- PDF

PAGE_W, PAGE_H = 612.0, 792.0  # Letter portrait, points
MARGIN, TOP, BOTTOM = 46.0, 52.0, 50.0


class _Pdf:
    """A small flowing layout on Letter pages: text wraps, charts and images take a block,
    and a block that does not fit starts a new page. Banner top and bottom on every page."""

    def __init__(self, pages: PdfPages, spec: BriefSpec, preview: Path | None = None) -> None:
        self.pages, self.spec, self.n, self.preview = pages, spec, 0, preview
        self.fig: Figure | None = None
        self.y = TOP
        self.w, self.h = PAGE_W, PAGE_H

    def _banners(self, fig: Figure) -> None:
        for y0 in (self.h - 22, 0):
            band = Rectangle((0, y0 / self.h), 1, 22 / self.h, transform=fig.transFigure,
                             color=BANNER, zorder=0)  # fmt: skip
            fig.patches.append(band)
            fig.text(0.5, (y0 + 7) / self.h, CLASSIFICATION, ha="center", fontsize=7.5,
                     color="#ffffff", fontweight="bold")  # fmt: skip
        if self.spec.acled:
            fig.text(0.5, 40 / self.h, ACLED_NOTE, ha="center", fontsize=6.4,
                     color=LIGHT["ink2"], fontweight="bold")  # fmt: skip
        fig.text(MARGIN / self.w, 30 / self.h, f"{self.spec.title}  ·  {self.spec.date}",
                 fontsize=6.8, color=LIGHT["ink3"])  # fmt: skip
        fig.text(1 - MARGIN / self.w, 30 / self.h, f"page {self.n}", fontsize=6.8,
                 color=LIGHT["ink3"], ha="right")  # fmt: skip

    def page(self, *, landscape: bool = False) -> None:
        self.finish()
        self.n += 1
        self.w, self.h = (PAGE_H, PAGE_W) if landscape else (PAGE_W, PAGE_H)
        self.fig = plt.figure(figsize=(self.w / 72, self.h / 72), facecolor=LIGHT["surface"])
        self._banners(self.fig)
        self.y = TOP

    def finish(self) -> None:
        if self.fig is not None:
            self.pages.savefig(self.fig, facecolor=LIGHT["surface"])  # type: ignore[no-untyped-call]
            if self.preview is not None:  # page images for checking the layout
                self.fig.savefig(self.preview / f"page-{self.n}.png", dpi=110,
                                 facecolor=LIGHT["surface"])  # fmt: skip
            plt.close(self.fig)
            self.fig = None

    def need(self, h: float) -> Figure:
        if self.fig is None or self.y + h > self.h - BOTTOM:
            self.page()
        if self.fig is None:  # page() always sets it
            raise RuntimeError("no page")
        return self.fig

    def text(
        self, s: str, size: float = 9.5, color: str = LIGHT["ink"], *, bold: bool = False,
        italic: bool = False, indent: float = 0, gap: float = 3, bullet: str = "",
    ) -> None:  # fmt: skip
        width = self.w - 2 * MARGIN - indent - (10 if bullet else 0)
        chars = max(20, int(width / (size * 0.5)))
        lines = textwrap.wrap(s, chars) or [""]
        line_h = size * 1.32
        for k, line in enumerate(lines):
            fig = self.need(line_h)
            x = MARGIN + indent
            if bullet and k == 0:
                fig.text(
                    x / self.w, 1 - (self.y + size) / self.h, bullet, fontsize=size, color=color
                )
            fig.text((x + (10 if bullet else 0)) / self.w, 1 - (self.y + size) / self.h, line,
                     fontsize=size, color=color, fontweight="bold" if bold else "normal",
                     fontstyle="italic" if italic else "normal")  # fmt: skip
            self.y += line_h
        self.y += gap

    def section_break(self, room: float = 300) -> None:
        """A new page unless at least ``room`` points remain on this one."""
        if self.fig is None or self.y + room > self.h - BOTTOM or self.w > self.h:
            self.page()
        else:
            self.rule(10)

    def rule(self, gap: float = 6) -> None:
        fig = self.need(gap * 2)
        y = 1 - (self.y + gap) / self.h
        fig.add_artist(Line2D([MARGIN / self.w, 1 - MARGIN / self.w], [y, y],
                                  color=LIGHT["rule"], lw=0.6))  # fmt: skip
        self.y += gap * 2

    def judgment(self, j: Judgment) -> None:
        self.need(60)
        self.text(f"{j.id} · IR {j.ir} · {j.likelihood} · {j.confidence} confidence", 7.6,
                  LIGHT["ink2"], bold=True, gap=1)  # fmt: skip
        self.text(j.text, 10, bold=True, gap=2)
        self.text(j.basis, 8.4, LIGHT["ink2"], gap=2)
        if j.changes_if:
            self.text("Would change if: " + j.changes_if, 7.8, LIGHT["ink3"], italic=True, gap=2)
        self.y += 6

    def chart(self, c: Chart, height: float = 170) -> None:
        fig = self.need(height + 36)
        self.text(c.title, 9.6, bold=True, gap=0)
        self.text(c.subtitle, 7.6, LIGHT["ink2"], gap=4)
        fig = self.need(height)
        left, width = (MARGIN + 150) / self.w, (self.w - 2 * MARGIN - 190) / self.w
        if c.x:
            left, width = (MARGIN + 30) / self.w, (self.w - 2 * MARGIN - 150) / self.w
        ax = fig.add_axes(
            (left, 1 - (self.y + height - 20) / self.h, width, (height - 28) / self.h)
        )
        _draw_chart(ax, c)
        self.y += height + 14

    def table(self, t: Table, size: float = 7.3) -> None:
        """Wrapped cells in rows; a row that does not fit starts a new page, header repeated."""
        self.need(60)
        self.text(t.title, 9.6, bold=True, gap=0)
        if t.subtitle:
            self.text(t.subtitle, 7.6, LIGHT["ink2"], gap=3)
        total = self.w - 2 * MARGIN
        weights = t.widths or [
            max(6, min(40, max(len(r[i]) for r in [t.columns, *t.rows])))
            for i in range(len(t.columns))
        ]
        widths = [total * w / sum(weights) for w in weights]
        pad, line_h = 3.0, size * 1.28

        def wrap(cell: str, width: float) -> list[str]:
            chars = max(6, int((width - 2 * pad) / (size * 0.5)))
            return textwrap.wrap(cell, chars) or [""]

        def row(cells: list[str], *, header: bool) -> None:
            lines = [wrap(c, w) for c, w in zip(cells, widths, strict=True)]
            height = max(len(ls) for ls in lines) * line_h + 2 * pad
            if self.fig is None or self.y + height > self.h - BOTTOM:
                self.page()
                if not header:
                    row(t.columns, header=True)
            fig = self.need(height)
            top = 1 - self.y / self.h
            if header:
                fig.patches.append(Rectangle((MARGIN / self.w, top - height / self.h),
                                             total / self.w, height / self.h,
                                             transform=fig.transFigure, color=LIGHT["card"],
                                             zorder=0))  # fmt: skip
            x = MARGIN
            color = LIGHT["ink2"] if header else LIGHT["ink"]
            weight = "bold" if header else "normal"
            for ls, w in zip(lines, widths, strict=True):
                for k, line in enumerate(ls):
                    ty = 1 - (self.y + pad + (k + 0.8) * line_h) / self.h
                    fig.text((x + pad) / self.w, ty, line, fontsize=size, color=color,
                             fontweight=weight)  # fmt: skip
                x += w
            self.y += height
            y = 1 - self.y / self.h
            fig.add_artist(Line2D([MARGIN / self.w, 1 - MARGIN / self.w], [y, y],
                                  color=LIGHT["rule"], lw=0.5))  # fmt: skip

        row(t.columns, header=True)
        for r in t.rows:
            row(r, header=False)
        self.y += 12

    def image(self, png: bytes) -> None:
        img = mpimg.imread(io.BytesIO(png), format="png")
        h_px, w_px = img.shape[0], img.shape[1]
        width = self.w - 2 * MARGIN
        height = width * h_px / w_px
        fig = self.need(height)
        ax = fig.add_axes((MARGIN / self.w, 1 - (self.y + height) / self.h, width / self.w,
                           height / self.h))  # fmt: skip
        ax.imshow(img, interpolation="lanczos")
        ax.axis("off")
        self.y += height + 8


def _draw_chart(ax: Axes, c: Chart) -> None:
    colors = LIGHT_SERIES
    ax.set_facecolor(LIGHT["surface"])
    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.tick_params(colors=LIGHT["ink2"], labelsize=7, length=0)
    fmt = c.format
    if c.categories:
        cats = list(reversed(c.categories))
        n = len(c.series)
        h = 0.7 / n
        for k, s in enumerate(c.series):
            vals = list(reversed(s.values))
            ys = [i - (k - (n - 1) / 2) * h for i in range(len(cats))]  # first series on top
            ax.barh(ys, vals, height=h * 0.86, color=colors[k], label=s.name, zorder=2)
            span = max((abs(v) for ser in c.series for v in ser.values), default=1) or 1
            for yv, v in zip(ys, vals, strict=True):
                ax.text(v + (span * 0.01 if v >= 0 else -span * 0.01), yv, _fmt(v, fmt),
                        va="center", ha="left" if v >= 0 else "right", fontsize=6.6,
                        color=LIGHT["ink2"])  # fmt: skip
        ax.set_yticks(range(len(cats)), cats)
        ax.grid(axis="x", color=LIGHT["rule"], lw=0.5, zorder=0)
        ax.axvline(0, color=LIGHT["ink3"], lw=0.6)
        ax.xaxis.set_major_formatter(lambda v, _p: _fmt(v, fmt))
        if n > 1:
            ax.legend(
                frameon=False,
                fontsize=7,
                loc="lower left",
                bbox_to_anchor=(0, 1.0),
                ncol=n,
                labelcolor=LIGHT["ink2"],
                borderaxespad=0.2,
            )  # above the plot
    else:
        xs = list(range(len(c.x or [])))
        for k, s in enumerate(c.series):
            ax.plot(xs, s.values, color=colors[k], lw=2, marker="o", ms=4, zorder=3)
            ax.text(xs[-1] + 0.12, s.values[-1], f"{s.name} {_fmt(s.values[-1], fmt)}",
                    va="center", fontsize=7, color=LIGHT["ink2"])  # fmt: skip
        ax.set_xticks(xs, c.x or [])
        ax.set_xlim(-0.2, len(xs) - 1 + 0.2)
        if fmt == "percent":
            ax.set_ylim(bottom=0)
        ax.grid(axis="y", color=LIGHT["rule"], lw=0.5, zorder=0)
        ax.yaxis.set_major_formatter(lambda v, _p: _fmt(v, fmt))


def _closing(pdf: _Pdf, spec: BriefSpec) -> None:
    pdf.section_break()
    pdf.text("RECOMMENDATIONS", 8, LIGHT["ink2"], bold=True, gap=2)
    pdf.text(REC_NOTE, 7.6, LIGHT["ink3"], gap=6)
    for r in spec.recommendations:
        pdf.text(r.area.upper(), 7.4, LIGHT["ink2"], bold=True, gap=1)
        pdf.text(r.text, 9, gap=6)
    pdf.rule()
    pdf.text("INDICATORS TO WATCH", 8, LIGHT["ink2"], bold=True, gap=3)
    for i in spec.indicators:
        pdf.text(i, 9, bullet="•", gap=2)
    pdf.y += 6
    pdf.text("GAPS AND LIMITS", 8, LIGHT["ink2"], bold=True, gap=3)
    for g in spec.gaps:
        pdf.text(g, 8.6, LIGHT["ink2"], bullet="•", gap=2)
    pdf.y += 6
    pdf.text("SOURCES", 8, LIGHT["ink2"], bold=True, gap=3)
    for src in spec.sources:
        pdf.text(src, 7.8, LIGHT["ink3"], bullet="•", gap=1)


def render_pdf(spec: BriefSpec, path: Path, preview: Path | None = None) -> None:
    plt.rcParams["font.family"] = FONTS
    with PdfPages(path, metadata={"Title": spec.title, "Subject": CLASSIFICATION}) as pages:
        pdf = _Pdf(pages, spec, preview)
        pdf.page()
        pdf.text(f"Cartel OSINT Dashboard · executive briefing · {spec.date}", 7.6,
                 LIGHT["ink3"], gap=4)  # fmt: skip
        pdf.text(spec.title, 17, bold=True, gap=2)
        pdf.text(spec.subtitle, 10, LIGHT["ink2"], gap=4)
        pdf.text(spec.disclaimer, 7.6, LIGHT["ink3"], gap=8)
        pdf.text("BOTTOM LINE UP FRONT", 8, LIGHT["ink2"], bold=True, gap=3)
        for b in spec.bluf:
            pdf.text(b, 9.8, bullet="•", gap=3)
        pdf.rule()
        pdf.text("KEY JUDGMENTS", 8, LIGHT["ink2"], bold=True, gap=4)
        for j in spec.judgments:
            pdf.text(f"{j.id}  {j.text}", 9.2, bold=True, gap=1)
            pdf.text(f"IR {j.ir} · {j.likelihood} · {j.confidence} confidence", 7.6,
                     LIGHT["ink2"], indent=26, gap=5)  # fmt: skip
        png = _map_png(spec)
        if png:
            pdf.page(landscape=True)
            pdf.text(spec.map_title.upper(), 8, LIGHT["ink2"], bold=True, gap=4)
            pdf.image(png)
        for s in spec.sections:
            _pdf_section(pdf, spec, s)
        _closing(pdf, spec)
        pdf.finish()


def _pdf_section(pdf: _Pdf, spec: BriefSpec, s: Section) -> None:
    pdf.section_break()
    if s.kicker():
        pdf.text(s.kicker().upper(), 7.6, LIGHT["ink3"], bold=True, gap=1)
    pdf.text(s.title, 14, bold=True, gap=2)
    pdf.text(s.question, 9, LIGHT["ink2"], italic=True, gap=4)
    pdf.text(s.answer, 10.4, bold=True, gap=8)
    for j in _section_judgments(spec, s):
        pdf.judgment(j)
    if s.points:
        pdf.text("EVIDENCE", 8, LIGHT["ink2"], bold=True, gap=3)
        for p in s.points:
            pdf.text(p, 8.8, bullet="•", gap=2)
        pdf.y += 6
    for key in s.tables:
        pdf.table(spec.tables[key])
    for key in s.charts:
        pdf.chart(spec.charts[key])
    if s.caveats:
        pdf.text(s.caveats, 7.6, LIGHT["ink3"], italic=True, gap=4)
    for key in s.maps:
        m = spec.maps[key]
        map_png = _snapshot_png(m.snapshot)
        if map_png is None:
            continue
        pdf.page(landscape=True)
        pdf.text(m.title.upper(), 8, LIGHT["ink2"], bold=True, gap=2)
        if m.caption:
            pdf.text(m.caption, 7.6, LIGHT["ink3"], gap=4)
        pdf.image(map_png)


def render_to_files(name: str, preview: Path | None = None) -> tuple[Path, Path]:
    spec = load(name)
    out = get_settings().data_snapshots_dir
    html_path, pdf_path = out / f"{name}.html", out / f"{name}.pdf"
    html_path.write_text(render_html(spec), encoding="utf-8")
    render_pdf(spec, pdf_path, preview)
    return html_path, pdf_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.reports.briefing")
    parser.add_argument("name", help="the spec data/snapshots/NAME.brief.json")
    parser.add_argument("--preview", type=Path, help="also write each PDF page as a PNG here")
    args = parser.parse_args(argv)
    if args.preview:
        args.preview.mkdir(parents=True, exist_ok=True)
    for path in render_to_files(args.name, args.preview):
        print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
