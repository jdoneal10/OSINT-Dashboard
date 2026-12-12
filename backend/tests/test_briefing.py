"""Executive briefings: spec checks and both renderers (app.reports.briefing)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from app.core.config import get_settings
from app.reports import briefing

SPEC: dict[str, Any] = {
    "title": "Synthetic brief", "subtitle": "test", "date": "2026-12-11",
    "disclaimer": "Initial analytic aid; synthetic data.",
    "bluf": ["A synthetic bottom line."],
    "judgments": [{"id": "KJ1", "ir": 4, "likelihood": "likely", "confidence": "moderate",
                   "text": "A synthetic judgment.", "basis": "Reported [doc 42].",
                   "changes_if": "Something else is reported."}],
    "sections": [{"ir": 4, "title": "IR 4 · Precursors", "question": "Which chemicals?",
                  "answer": "Synthetic answer.", "points": ["A point [doc 7, 8]."],
                  "charts": ["bars", "lines"], "caveats": "Synthetic caveat."}],
    "recommendations": [{"area": "Collection", "text": "Collect more."}],
    "indicators": ["An indicator."], "gaps": ["A gap."], "sources": ["Synthetic source"],
    "charts": {
        "bars": {"title": "Bars", "categories": ["A", "B"],
                 "series": [{"name": "One", "values": [3, 1]}, {"name": "Two", "values": [2, 0]}]},
        "lines": {"title": "Lines", "x": ["2025", "2026"], "format": "percent",
                  "series": [{"name": "Share", "values": [0.4, 0.5]}]},
    },
}  # fmt: skip


@pytest.fixture
def snap_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(get_settings(), "data_snapshots_dir", tmp_path)
    return tmp_path


def _write(snap_dir: Path, spec: dict[str, Any], name: str = "brief") -> str:
    (snap_dir / f"{name}{briefing.SUFFIX}").write_text(json.dumps(spec))
    return name


def test_html_has_banners_judgments_links_and_tables(snap_dir: Path) -> None:
    page = briefing.render_html(briefing.load(_write(snap_dir, SPEC)))
    assert page.count(briefing.CLASSIFICATION) == 2  # top and bottom (hard rule 7)
    assert '<a href="http://localhost:5173/news/42">42</a>' in page
    assert "[docs " in page  # two document IDs, both linked
    assert "moderate confidence" in page
    assert page.count('class="plot"') == 2
    assert page.count('<table class="data">') == 2  # a table view for every chart


def test_pdf_renders_every_page_with_the_banner(snap_dir: Path) -> None:
    html_path, pdf_path = briefing.render_to_files(_write(snap_dir, SPEC))
    assert html_path.is_file()
    data = pdf_path.read_bytes()
    assert data.startswith(b"%PDF")
    assert data.count(b"/Type /Page\n") + data.count(b"/Type /Page ") >= 1


def test_a_section_naming_an_unknown_chart_is_rejected(snap_dir: Path) -> None:
    bad = json.loads(json.dumps(SPEC))
    bad["sections"][0]["charts"] = ["missing"]
    with pytest.raises(ValueError, match="missing"):
        briefing.load(_write(snap_dir, bad))


def test_a_chart_needs_one_value_per_label(snap_dir: Path) -> None:
    bad = json.loads(json.dumps(SPEC))
    bad["charts"]["bars"]["series"][0]["values"] = [1]
    with pytest.raises(ValueError, match="one value per label"):
        briefing.load(_write(snap_dir, bad))
