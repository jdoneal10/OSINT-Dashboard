"""UN Comtrade monthly trade for the watchlist's HS codes (ADR 0019 part 2; IR 4).

Two pulls per year of data:
- Mexico's reported imports from every partner (``M``), the main series;
- reported exports to Mexico (``X``) from China, India and the United States, and since
  2026-12-08 from Germany, Hong Kong and the Netherlands (re-routing through Europe and
  re-export hubs; ADR 0019 part 2 amendment): the mirror that cross-checks Mexico's
  declarations.

One call covers one reporter, one flow and the twelve months of one year, for every watchlist
HS code at once. The owner's free key (Keychain ``COMTRADE_KEY``) goes in the
``Ocp-Apim-Subscription-Key`` header, never the URL, so it cannot reach a log line or a raw
file name. Free tier: 500 calls a day, 1 a second; a full backfill from 2018 is about 63 calls.

Rows upsert on reporter, partner, HS code, month and flow, so re-runs never duplicate.
Comtrade revises as countries resubmit; every pull is kept in ``data/raw/comtrade/``, so the
history of revisions survives in the raw snapshots.

Caveats shown wherever these figures appear: country level only (no ports, no importers);
basket HS codes are mostly legitimate trade; chemicals are often misdeclared.

Run: ``make ingest SOURCE=comtrade`` (the last two years) or ``SINCE=2018-01-01``.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from app.core.secrets import get_secret
from app.db.models import TradeFlow, WatchlistItem
from app.db.session import session_factory
from app.ingest.http import PoliteClient
from app.ingest.raw import write_raw
from app.ingest.runs import DeferredRun, RunContext, ingest_run, source_id

log = logging.getLogger(__name__)

SOURCE = "comtrade"
KEY_NAME = "COMTRADE_KEY"
URL = "https://comtradeapi.un.org/data/v1/get/C/M/HS"
MEXICO = "484"


@dataclass(frozen=True)
class Query:
    """One reporter and flow; ``partner`` None means every partner."""

    reporter: str
    reporter_iso3: str
    flow: str  # Comtrade flowCode: M import, X export
    partner: str | None


QUERIES = (
    Query(MEXICO, "MEX", "M", None),
    Query("156", "CHN", "X", MEXICO),
    Query("699", "IND", "X", MEXICO),
    Query("842", "USA", "X", MEXICO),
    Query("276", "DEU", "X", MEXICO),
    Query("344", "HKG", "X", MEXICO),
    Query("528", "NLD", "X", MEXICO),
)
FLOWS = {"M": "import", "X": "export"}


class ComtradeError(RuntimeError):
    """The API refused the request or returned an error payload."""


def cmd_code(hs: str) -> str:
    """Watchlist form ``2933.37`` to Comtrade's ``293337``."""
    return hs.replace(".", "")


def hs_form(code: str) -> str:
    """Comtrade's ``293337`` back to the watchlist form ``2933.37``."""
    return code if len(code) == 4 else f"{code[:4]}.{code[4:6]}"


def months(year: int, today: dt.date) -> list[str]:
    """``YYYYMM`` periods of ``year`` up to the month before ``today``."""
    last = 12 if year < today.year else today.month - 1
    return [f"{year}{m:02d}" for m in range(1, last + 1)]


def request_params(query: Query, codes: list[str], periods: list[str]) -> dict[str, str]:
    params = {
        "reporterCode": query.reporter,
        "flowCode": query.flow,
        "period": ",".join(periods),
        "cmdCode": ",".join(codes),
        "partner2Code": "0",
        "customsCode": "C00",
        "motCode": "0",
        "breakdownMode": "classic",
        "includeDesc": "true",  # without it the ISO codes come back empty
    }
    if query.partner is not None:
        params["partnerCode"] = query.partner
    return params


def _decimal(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value))
    except InvalidOperation:
        return None


def parse(payload: dict[str, Any], query: Query) -> list[dict[str, Any]]:
    """Comtrade's ``data`` records as ``trade_flows`` values (without provenance)."""
    if payload.get("error"):
        raise ComtradeError(str(payload["error"])[:300])
    rows: list[dict[str, Any]] = []
    for rec in payload.get("data") or []:
        period = str(rec.get("period") or "")
        partner = rec.get("partnerISO")
        code = str(rec.get("cmdCode") or "")
        flow = FLOWS.get(str(rec.get("flowCode") or ""))
        if len(period) != 6 or not partner or not code.isdigit() or flow is None:
            continue
        if str(rec.get("partner2Code", 0)) not in {"0", "None"}:
            continue  # only partner totals, never second-partner breakdowns
        rows.append(
            {
                "reporter_iso3": rec.get("reporterISO") or query.reporter_iso3,
                "partner_iso3": str(partner)[:3],
                "hs_code": hs_form(code),
                "period": dt.date(int(period[:4]), int(period[4:]), 1),
                "flow": flow,
                "net_weight_kg": _decimal(rec.get("netWgt")),
                "trade_value_usd": _decimal(rec.get("primaryValue")),
            }
        )
    return rows


def source_key(row: dict[str, Any]) -> str:
    return (
        f"{row['reporter_iso3']}|{row['partner_iso3']}|{row['hs_code']}|"
        f"{row['period']:%Y-%m}|{row['flow']}"
    )


def store(rows: list[dict[str, Any]], sid: int, url: str, now: dt.datetime) -> tuple[int, int]:
    """Upsert; returns (inserted, updated)."""
    if not rows:
        return 0, 0
    by_key = {source_key(r): r for r in rows}  # one row per key within a call
    values = [
        r | {"source_id": sid, "source_key": k, "source_url": url, "retrieved_at": now}
        for k, r in by_key.items()
    ]
    with session_factory()() as session, session.begin():
        existing = set(
            session.scalars(
                select(TradeFlow.source_key).where(
                    TradeFlow.source_id == sid, TradeFlow.source_key.in_(list(by_key))
                )
            )
        )
        stmt = insert(TradeFlow).values(values)
        session.execute(
            stmt.on_conflict_do_update(
                index_elements=[TradeFlow.source_id, TradeFlow.source_key],
                set_={
                    "net_weight_kg": stmt.excluded.net_weight_kg,
                    "trade_value_usd": stmt.excluded.trade_value_usd,
                    "source_url": stmt.excluded.source_url,
                    "retrieved_at": stmt.excluded.retrieved_at,
                    "updated_at": func.now(),
                },
            )
        )
    return len(by_key) - len(existing), len(existing)


def watchlist_codes() -> list[str]:
    with session_factory()() as session:
        codes = session.scalars(
            select(WatchlistItem.hs_code).where(WatchlistItem.hs_code.is_not(None)).distinct()
        ).all()
    return sorted(cmd_code(c) for c in codes if c)


def fetch(client: PoliteClient, key: str, params: dict[str, str]) -> bytes:
    resp = client.get(URL, params=params, headers={"Ocp-Apim-Subscription-Key": key}, crawl=False)
    if resp.status_code == 429:
        raise DeferredRun("Comtrade HTTP 429 after retries (daily or per-second limit)")
    if resp.status_code in (401, 403):
        raise ComtradeError(
            f"Comtrade HTTP {resp.status_code}: the key was refused; check {KEY_NAME}"
        )
    resp.raise_for_status()
    return resp.content


def pull(
    run: RunContext,
    client: PoliteClient,
    key: str,
    years: list[int],
    *,
    today: dt.date,
    queries: tuple[Query, ...] = QUERIES,
) -> None:
    codes = watchlist_codes()
    if not codes:
        raise ComtradeError("the watchlist has no HS codes; run `make seed` first")
    with session_factory()() as session:
        sid = source_id(session, SOURCE)
    calls: list[dict[str, Any]] = []
    for query in queries:
        for year in years:
            periods = months(year, today)
            if not periods:
                continue
            params = request_params(query, codes, periods)
            content = fetch(client, key, params)
            name = f"{query.reporter_iso3}-{query.flow}-{year}.json"
            run.raw_paths.append(str(write_raw(SOURCE, run.id, name, content).path))
            payload: dict[str, Any] = json.loads(content)
            rows = parse(payload, query)
            url = f"{URL}?reporterCode={query.reporter}&flowCode={query.flow}&period={year}"
            inserted, updated = store(rows, sid, url, dt.datetime.now(dt.UTC))
            run.inserted += inserted
            run.updated += updated
            calls.append(
                {"reporter": query.reporter_iso3, "flow": query.flow, "year": year,
                 "records": len(payload.get("data") or []), "stored": len(rows)}
            )  # fmt: skip
            log.info("comtrade %s %s %d: %d rows", query.reporter_iso3, query.flow, year,
                     len(rows))  # fmt: skip
    run.params["calls"] = calls


def run_comtrade(since: dt.date | None = None, *, today: dt.date | None = None) -> int:
    """Pull from ``since``'s year (default: last year) through the latest month."""
    key = get_secret(KEY_NAME)
    if key is None:
        log.error(
            "%s is not set; the owner stores it with `uv run python -m app.core.secrets set %s`",
            KEY_NAME,
            KEY_NAME,
        )
        return 1
    today = today or dt.datetime.now(dt.UTC).date()
    first = since.year if since else today.year - 1
    years = list(range(first, today.year + 1))
    with (
        ingest_run("comtrade", source_slug=SOURCE, params={"years": years}) as run,
        PoliteClient(min_interval=1.2, backoff_initial=5.0) as client,
    ):
        pull(run, client, key.get_secret_value(), years, today=today)
    return 0 if run.status == "ok" else 1
