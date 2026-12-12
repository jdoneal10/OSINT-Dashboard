"""Analysis pages (no-map snapshot sheets): spec validation, rendering, and the dashboard API.
CBP figures are synthetic."""

from __future__ import annotations

import datetime as dt
import json
import struct
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import BorderMetric, Node, Source
from app.reports import analysis_page

NOW = dt.datetime(2026, 12, 8, tzinfo=dt.UTC)
PNG = b"\x89PNG\r\n\x1a\n"

SPEC: dict[str, Any] = {
    "title": "Synthetic watch items",
    "subtitle": "Page 2 of 3 · synthetic",
    "rows": [
        {"title": "A watch item", "verdict": "Confirmed", "color": "aqua",
         "baseline": "Baseline: likely.", "evidence": "Synthetic evidence [1]."},
        {"title": "Another", "verdict": "Not tested", "evidence": "Nothing this week."},
    ],
    "charts": ["fentanyl-weight-share", "cocaine-events-yoy"],
    "watch": ["Something to watch."],
    "gaps": ["A gap."],
    "sources": "synthetic records",
}  # fmt: skip


@pytest.fixture
def snap_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "snapshots"
    path.mkdir()
    monkeypatch.setattr(get_settings(), "data_snapshots_dir", path)
    return path


def _size(png: bytes) -> tuple[int, int]:
    assert png.startswith(PNG)
    width, height = struct.unpack(">II", png[16:24])
    return width, height


def _cbp(session: Session, slug: str, month: dt.date, value: float, metric: str, drug: str) -> None:
    node = session.scalars(select(Node).where(Node.slug == slug)).one()
    sid = session.scalars(select(Source.id).where(Source.slug == "cbp")).one()
    dims = {"component": "Office of Field Operations", "drug_type": drug,
            "land_filter": "Land Only"}  # fmt: skip
    session.add(BorderMetric(
        source_id=sid, retrieved_at=NOW, snapshot_date=dt.date(2026, 11, 5), metric=metric,
        aor_node_id=node.id, aor_label=node.name, fiscal_year=month.year, month=month,
        dimensions=dims, dimension_key=f"{drug}|Land Only", value=value,
    ))  # fmt: skip


def test_spec_limits_rows_and_charts() -> None:
    with pytest.raises(ValidationError):
        analysis_page.AnalysisSpec.model_validate({**SPEC, "rows": SPEC["rows"] * 4})
    with pytest.raises(ValidationError):
        analysis_page.AnalysisSpec.model_validate({**SPEC, "charts": ["acled-anything"]})


def test_renders_a_full_size_page_with_and_without_cbp_data(seeded: Session) -> None:
    spec = analysis_page.AnalysisSpec.model_validate(SPEC)
    assert _size(analysis_page.render(seeded, spec)) == (3200, 1800)  # empty charts say so
    for k in range(30):
        month = dt.date(2024 + k // 12, k % 12 + 1, 1)
        _cbp(seeded, "ofo-san-diego", month, 60.0, "seizure_lbs", "Fentanyl")
        _cbp(seeded, "ofo-tucson", month, 40.0, "seizure_lbs", "Fentanyl")
        _cbp(seeded, "ofo-laredo", month, 10.0 + k, "seizure_events", "Cocaine")
    seeded.commit()
    assert _size(analysis_page.render(seeded, spec)) == (3200, 1800)
    no_charts = spec.model_copy(update={"charts": []})
    assert _size(analysis_page.render(seeded, no_charts)) == (3200, 1800)


def test_dashboard_lists_renders_and_serves_analysis_pages(
    seeded: Session, client: TestClient, snap_dir: Path
) -> None:
    (snap_dir / f"week-p2{analysis_page.SUFFIX}").write_text(json.dumps(SPEC))
    listed = {s["name"]: s for s in client.get("/snapshots").json()}
    assert listed["week-p2"]["kind"] == "analysis"
    assert listed["week-p2"]["png_saved_at"] is None
    assert client.get("/snapshots/week-p2/png").status_code == 404

    saved = client.post("/snapshots/week-p2/render").json()
    assert saved["bytes"] > 0
    png = client.get("/snapshots/week-p2/png")
    assert png.headers["content-type"] == "image/png"
    assert _size(png.content) == (3200, 1800)
    assert client.get("/snapshots").json()[0]["png_saved_at"] is not None

    assert client.post("/snapshots/missing/render").status_code == 404
    (snap_dir / f"bad{analysis_page.SUFFIX}").write_text(json.dumps({"title": "x"}))
    assert client.post("/snapshots/bad/render").status_code == 422
    assert client.get("/snapshots/BAD/png").status_code == 422


def test_a_map_snapshot_and_an_analysis_page_never_share_a_png(
    seeded: Session, client: TestClient, snap_dir: Path
) -> None:
    (snap_dir / f"weekly{analysis_page.SUFFIX}").write_text(json.dumps(SPEC))
    (snap_dir / "weekly.json").write_text("{}")  # a map spec of the same name
    assert client.post("/snapshots/weekly/render").status_code == 409
    assert not (snap_dir / "weekly.png").exists()
