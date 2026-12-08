"""Precursor panel API (IR 4; ADR 0019): coverage flags, partner series, mirror gaps."""

from __future__ import annotations

import datetime as dt
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Source
from app.ingest import comtrade

NOW = dt.datetime(2026, 12, 8, tzinfo=dt.UTC)


def _row(reporter: str, partner: str, hs: str, month: dt.date, usd: float) -> dict[str, Any]:
    return {
        "reporter_iso3": reporter,
        "partner_iso3": partner,
        "hs_code": hs,
        "period": month,
        "flow": "import" if reporter == "MEX" else "export",
        "net_weight_kg": usd / 10,
        "trade_value_usd": usd,
    }


def _store(session: Session, rows: list[dict[str, Any]]) -> None:
    sid = session.scalars(select(Source.id).where(Source.slug == "comtrade")).one()
    comtrade.store(rows, sid, "https://comtradeapi.un.org/test", NOW)


def test_codes_flag_coverage_and_mirror_gaps(seeded: Session, client: TestClient) -> None:
    jan, feb = dt.date(2025, 1, 1), dt.date(2025, 2, 1)
    _store(
        seeded,
        [
            _row("MEX", "W00", "2933.37", jan, 100.0),
            _row("MEX", "CHN", "2933.37", jan, 80.0),
            _row("MEX", "W00", "2933.37", feb, 50.0),
            _row("USA", "MEX", "2933.36", jan, 40.0),  # mirror only
        ],
    )
    codes = {c["hs_code"]: c for c in client.get("/precursors/codes").json()}
    npp = codes["2933.37"]
    assert npp["mexico_reports"]
    assert npp["hs_specific"]
    assert npp["last_period"] == "2025-02-01"
    assert npp["mexico_last_12m_usd"] == 150.0
    assert not npp["mirror_gap"]
    anpp = codes["2933.36"]
    assert anpp["mirror_reports"] == ["USA"]
    assert anpp["mirror_gap"]
    assert not anpp["mexico_reports"]


def test_trade_series_and_gap_years(seeded: Session, client: TestClient) -> None:
    jan = dt.date(2024, 1, 1)
    _store(
        seeded,
        [
            _row("MEX", "W00", "2933.37", jan, 100.0),
            _row("MEX", "CHN", "2933.37", jan, 70.0),
            _row("MEX", "IND", "2933.37", jan, 30.0),
            _row("CHN", "MEX", "2933.37", jan, 90.0),
        ],
    )
    out = client.get("/precursors/trade", params={"hs": "2933.37"}).json()
    assert out["periods"] == ["2024"]
    assert [s["name"] for s in out["imports_by_partner"]] == ["CHN", "IND"]
    assert out["mexico_total"]["values"] == [100.0]
    assert out["mirror"][0]["name"].startswith("CHN")
    chn = next(g for g in out["gaps"] if g["partner"] == "CHN")
    assert (chn["mexico_reported"], chn["partner_reported"]) == (70.0, 90.0)
    assert any("UN Comtrade" in n for n in out["notices"])
    kg = client.get("/precursors/trade", params={"hs": "2933.37", "measure": "kg"}).json()
    assert kg["unit"] == "kg"
    assert kg["mexico_total"]["values"] == [10.0]


def test_trade_rejects_codes_off_the_watchlist(seeded: Session, client: TestClient) -> None:
    assert client.get("/precursors/trade", params={"hs": "0101.21"}).status_code == 404
    assert client.get("/precursors/trade", params={"hs": "drop table"}).status_code == 422
