"""UN Comtrade ingester (ADR 0019 part 2) against a recorded-shape fixture; no network."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import TradeFlow
from app.ingest import comtrade
from app.ingest.http import PoliteClient
from app.ingest.runs import DeferredRun, RunContext, ingest_run

FIXTURE = Path(__file__).parent / "fixtures" / "comtrade" / "mex-m.json"
KEY = "test-key-not-real"
TODAY = dt.date(2025, 3, 15)


def _client(handler: Any) -> PoliteClient:
    return PoliteClient(
        transport=httpx.MockTransport(handler), sleep=lambda _s: None, min_interval=0
    )


def test_codes_and_periods() -> None:
    assert comtrade.cmd_code("2933.37") == "293337"
    assert comtrade.hs_form("293337") == "2933.37"
    assert comtrade.hs_form("8806") == "8806"
    assert comtrade.months(2025, TODAY) == ["202501", "202502"]
    assert len(comtrade.months(2024, TODAY)) == 12


def test_parse_keeps_monthly_partner_totals_only() -> None:
    rows = comtrade.parse(json.loads(FIXTURE.read_text()), comtrade.QUERIES[0])
    assert len(rows) == 3  # second-partner breakdown and the annual row dropped
    china = rows[0]
    assert (china["partner_iso3"], china["hs_code"], china["flow"]) == ("CHN", "2933.37", "import")
    assert china["period"] == dt.date(2025, 1, 1)
    assert rows[2]["net_weight_kg"] is None


def test_error_payload_raises() -> None:
    with pytest.raises(comtrade.ComtradeError):
        comtrade.parse({"error": "Invalid parameter"}, comtrade.QUERIES[0])


def test_pull_sends_key_in_header_and_is_idempotent(seeded: Session) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, content=FIXTURE.read_bytes())

    query = (comtrade.QUERIES[0],)
    with ingest_run("comtrade", source_slug="comtrade") as run, _client(handler) as client:
        comtrade.pull(run, client, KEY, [2025], today=TODAY, queries=query)
    assert run.inserted == 3
    request = seen[0]
    assert request.headers["Ocp-Apim-Subscription-Key"] == KEY
    assert KEY not in str(request.url)
    params = request.url.params
    assert params["reporterCode"] == "484"
    assert "partnerCode" not in params  # every partner for Mexico's imports
    assert "293337" in params["cmdCode"].split(",")
    assert params["period"] == "202501,202502"
    assert params["includeDesc"] == "true"  # the ISO codes are empty without it

    with ingest_run("comtrade", source_slug="comtrade") as again, _client(handler) as client:
        comtrade.pull(again, client, KEY, [2025], today=TODAY, queries=query)
    assert (again.inserted, again.updated) == (0, 3)
    rows = seeded.scalars(select(TradeFlow).where(TradeFlow.partner_iso3 == "CHN")).all()
    assert [r.source_key for r in rows] == ["MEX|CHN|2933.37|2025-01|import"]
    assert KEY not in (rows[0].source_url or "")


@pytest.mark.parametrize(("status", "error"), [(403, comtrade.ComtradeError), (429, DeferredRun)])
def test_refusals(seeded: Session, status: int, error: type[Exception]) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(status)

    run = RunContext(id=0, job="comtrade")
    with _client(handler) as client, pytest.raises(error):
        comtrade.pull(run, client, KEY, [2025], today=TODAY, queries=(comtrade.QUERIES[1],))
