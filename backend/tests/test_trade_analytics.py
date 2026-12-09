"""Comtrade analytics (ADR 0019 amendment 1): origin shifts, mirror gaps, unit values, role
totals and cited policy events. Trade rows are synthetic; the watchlist and events are the
committed reference data."""

from __future__ import annotations

import datetime as dt
import shutil
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analytics import trade
from app.core.config import get_settings
from app.db.models import Source
from app.ingest import comtrade
from app.reference.load import ReferenceDataError, parse_reference_dir

NOW = dt.datetime(2026, 12, 8, tzinfo=dt.UTC)


def _row(
    reporter: str, partner: str, hs: str, month: dt.date, usd: float, kg: float | None = None
) -> dict[str, Any]:
    return {
        "reporter_iso3": reporter,
        "partner_iso3": partner,
        "hs_code": hs,
        "period": month,
        "flow": "import" if reporter == "MEX" else "export",
        "net_weight_kg": usd / 10 if kg is None else kg,
        "trade_value_usd": usd,
    }


def _store(session: Session, rows: list[dict[str, Any]]) -> None:
    sid = session.scalars(select(Source.id).where(Source.slug == "comtrade")).one()
    comtrade.store(rows, sid, "https://comtradeapi.un.org/test", NOW)


def _months(year: int) -> list[dt.date]:
    return [dt.date(year, m, 1) for m in range(1, 13)]


def test_origin_shift_found_with_displacement(seeded: Session) -> None:
    rows = []
    for k in range(12):  # twelve quarters, one shipment each from each origin
        month = dt.date(2023 + k // 4, 3 * (k % 4) + 1, 1)
        chn, ind = (80.0, 20.0) if k < 6 else (30.0, 70.0)
        rows += [
            _row("MEX", "CHN", "2933.39", month, chn),
            _row("MEX", "IND", "2933.39", month, ind),
        ]
    rows.append(_row("MEX", "W00", "2933.39", dt.date(2023, 1, 1), 100.0))  # world: not a partner
    _store(seeded, rows)
    out = trade.origin_shifts(seeded, "2933.39")
    assert len(out.quarters) == 12
    assert "W00" not in out.shares
    chn = next(c for c in out.changes if c.node == "CHN")
    assert chn.month == dt.date(2024, 7, 1)
    assert round(chn.delta, 2) == -0.5
    [d] = out.displacements
    assert [n for n, _ in d.gains] == ["IND"]


def test_origin_shifts_skip_empty_quarters_and_short_series(seeded: Session) -> None:
    _store(
        seeded,
        [
            _row("MEX", "CHN", "2933.39", dt.date(2020, 1, 1), 10.0),
            _row("MEX", "CHN", "2933.39", dt.date(2024, 1, 1), 10.0),
        ],
    )
    out = trade.origin_shifts(seeded, "2933.39")
    assert out.quarters == [dt.date(2020, 1, 1), dt.date(2024, 1, 1)]
    assert out.changes == []  # too few quarters to test


def test_mirror_gaps_flag_only_complete_years(seeded: Session) -> None:
    rows = []
    for m in _months(2024):  # both sides filed every month of 2024
        rows += [
            _row("MEX", "CHN", "2914.11", m, 1_000.0),
            _row("CHN", "MEX", "2914.11", m, 50_000.0),
            _row("MEX", "USA", "2914.11", m, 10_500.0),
            _row("USA", "MEX", "2914.11", m, 10_000.0),
        ]
    rows += [  # 2025: China filed one month only
        _row("MEX", "CHN", "2914.11", dt.date(2025, 1, 1), 1.0),
        _row("CHN", "MEX", "2914.11", dt.date(2025, 1, 1), 900_000.0),
    ]
    _store(seeded, rows)
    gaps = {(g.year, g.partner): g for g in trade.mirror_gaps(seeded, ["2914.11"])}
    assert set(gaps) == {(2024, "CHN"), (2024, "USA")}
    assert gaps[(2024, "CHN")].flag
    assert gaps[(2024, "CHN")].ratio == pytest.approx(0.02)
    assert not gaps[(2024, "USA")].flag  # CIF above FOB is normal


def test_unit_value_outliers_ignore_small_lots(seeded: Session) -> None:
    prices = [1.8, 1.9, 2.0, 2.1, 2.2]  # USD/kg: ordinary lots vary a little
    rows = [
        _row(
            "MEX", "CHN", "2914.11", dt.date(2020 + k // 12, k % 12 + 1, 1),
            2_000.0 * prices[k % 5], 2_000.0,
        )
        for k in range(20)
    ]  # fmt: skip
    rows.append(_row("MEX", "IND", "2914.11", dt.date(2024, 1, 1), 400_000.0, 2_000.0))
    rows.append(_row("MEX", "DEU", "2914.11", dt.date(2024, 2, 1), 40_000.0, 200.0))  # small
    _store(seeded, rows)
    uv = trade.unit_values(seeded, "2914.11")
    assert uv.rows == 21
    assert uv.median_usd_per_kg == pytest.approx(2.0)
    assert [(v.partner, round(v.usd_per_kg)) for v in uv.outliers] == [("IND", 200)]
    assert set(uv.yearly) == {"CHN", "IND"}


def test_role_imports_rank_codes_and_mark_partial_years(seeded: Session) -> None:
    rows = [_row("MEX", "CHN", "8507.60", m, 900.0) for m in _months(2024)]
    rows += [_row("MEX", "USA", "8806", m, 100.0) for m in _months(2024)]
    rows.append(_row("MEX", "CHN", "8806", dt.date(2025, 1, 1), 50.0))
    _store(seeded, rows)
    r = trade.role_imports(seeded, "drone_component")
    assert "8806" in r.codes
    assert r.years == [2024, 2025]
    assert r.partial_years == [2025]
    assert list(r.by_code) == ["8507.60", "8806"]
    assert r.series["CHN"] == [10_800.0, 50.0]


def test_events_attach_through_items_and_roles(seeded: Session) -> None:
    events = trade.events_for(seeded, ["2933.39"])
    slugs = [e.slug for e in events]
    assert "cn-north-america-export-licences" in slugs
    assert "mx-lfcpq-reform" in slugs  # through the precursor role
    assert [e.date for e in events] == sorted(e.date for e in events)
    assert trade.events_for(seeded, ["8806"]) == []


def test_committed_events_are_cited_and_name_known_items() -> None:
    parsed, _ = parse_reference_dir(get_settings().reference_dir)
    assert parsed.trade_events is not None
    assert all(e.sources for e in parsed.trade_events.events)


def test_event_naming_an_unknown_item_fails(ref_fixture_dir: Path, tmp_path: Path) -> None:
    ref = tmp_path / "ref"
    shutil.copytree(ref_fixture_dir, ref)
    (ref / "trade_events.yaml").write_text(
        "events:\n"
        "  - slug: x\n    date: 2024-01-01\n    country: MEX\n    title: Test event\n"
        "    summary: Test.\n    applies_to: {items: [no-such-item]}\n"
        "    sources:\n      - title: Synthetic\n        publisher: Test\n"
        "        url: https://example.org/\n        accessed: 2026-12-08\n"
    )
    with pytest.raises(ReferenceDataError, match="unknown watchlist items"):
        parse_reference_dir(ref)


def test_analysis_and_role_endpoints(seeded: Session, client: TestClient) -> None:
    _store(seeded, [_row("MEX", "CHN", "2933.39", m, 100.0) for m in _months(2024)])
    out = client.get("/precursors/analysis", params={"hs": "2933.39"}).json()
    assert out["origin"]["quarters"][:2] == ["2024-Q1", "2024-Q2"]
    assert any(e["slug"] == "cn-north-america-export-licences" for e in out["events"])
    assert any("UN Comtrade" in n for n in out["notices"])
    role = client.get("/precursors/roles/drone_component").json()
    assert role["ir"] == 8
    assert client.get("/precursors/roles/no_such_role").status_code == 404
    assert client.get("/precursors/analysis", params={"hs": "0101.21"}).status_code == 404
