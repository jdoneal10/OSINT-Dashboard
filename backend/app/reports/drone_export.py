"""Drone records as a dated CSV with their citations (Phase 3b; PLAN.md exit criteria).

One row per news-derived event that involves drones or other unmanned systems, as the
dashboard's Unmanned systems view counts them, with the source, its Admiralty grade, the
reporting documents and their links. Every row is as reported, not established fact.

ACLED events are left out: ACLED's terms bar redistributing its raw data (ADR 0006), and a
CSV is an export. The dashboard's own views still show them.

    uv run python -m app.reports.drone_export [--start YYYY-MM-DD] [--end YYYY-MM-DD]

writes ``data/exports/drone-records-<date>.csv`` (gitignored); the API serves the same file
at ``GET /priority/uxs/export.csv``.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import logging
from collections import defaultdict
from pathlib import Path
from typing import Any

from geoalchemy2 import Geometry
from sqlalchemy import cast, func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.models import (
    Actor,
    Document,
    Event,
    EventCluster,
    Source,
    UxsLabel,
    actor_events,
    event_documents,
)
from app.db.session import session_factory

log = logging.getLogger(__name__)

EXCLUDED_SOURCES = ("acled",)  # ADR 0006: no raw ACLED redistribution
PRECISION = {1: "locality", 2: "municipality or port of entry", 3: "state"}
NOTICE = (
    "News-derived drone records from the Cartel OSINT Dashboard, as reported, not established "
    "fact. ACLED events are excluded (ACLED terms). UNCLASSIFIED - OPEN-SOURCE INFORMATION ONLY."
)
COLUMNS = (
    "exported_at", "event_id", "event_date", "event_type", "sub_event_type",
    "state", "municipality", "place", "latitude", "longitude", "location_precision",
    "uxs_activity", "uxs_platform", "uxs_missions", "uxs_payloads", "uxs_capabilities",
    "uxs_carriers", "fatalities", "description", "organizations",
    "source", "source_reliability", "credibility", "confidence", "source_url",
    "document_ids", "document_titles", "document_urls", "published_at", "retrieved_at",
    "cluster_id", "cluster_independent_sources", "owner_label", "extracted_by",
    "notice",
)  # fmt: skip


def drone_rows(
    session: Session,
    start: dt.date | None = None,
    end: dt.date | None = None,
    include_out_of_aoi: bool = False,
    exported_at: dt.datetime | None = None,
) -> list[dict[str, Any]]:
    """The export's rows, oldest event first."""
    stamp = (exported_at or dt.datetime.now(dt.UTC)).isoformat(timespec="seconds")
    point = cast(Event.geom, Geometry)
    stmt = (
        select(Event, Source, func.ST_Y(point), func.ST_X(point))
        .join(Source, Source.id == Event.source_id)
        .where(Event.uxs_activity.is_not(None), Source.slug.not_in(EXCLUDED_SOURCES))
        .order_by(Event.event_date, Event.id)
    )
    if not include_out_of_aoi:
        stmt = stmt.where(Event.in_aoi.is_(True))
    if start:
        stmt = stmt.where(Event.event_date >= start)
    if end:
        stmt = stmt.where(Event.event_date <= end)
    rows = session.execute(stmt).all()
    ids = [ev.id for ev, *_ in rows]

    docs: dict[int, list[Document]] = defaultdict(list)
    for event_id, doc in session.execute(
        select(event_documents.c.event_id, Document)
        .join(Document, Document.id == event_documents.c.document_id)
        .where(event_documents.c.event_id.in_(ids))
        .order_by(Document.id)
    ):
        docs[event_id].append(doc)
    orgs: dict[int, list[str]] = defaultdict(list)
    for event_id, name in session.execute(
        select(actor_events.c.event_id, Actor.canonical_name)
        .join(Actor, Actor.id == actor_events.c.actor_id)
        .where(actor_events.c.event_id.in_(ids))
        .order_by(Actor.canonical_name)
    ):
        if name not in orgs[event_id]:
            orgs[event_id].append(name)
    clusters = {
        c.id: c
        for c in session.scalars(
            select(EventCluster).where(
                EventCluster.id.in_({ev.cluster_id for ev, *_ in rows if ev.cluster_id})
            )
        )
    }
    labels = {
        lab.event_id: lab
        for lab in session.scalars(select(UxsLabel).where(UxsLabel.event_id.in_(ids)))
    }

    out: list[dict[str, Any]] = []
    for ev, src, lat, lon in rows:
        ev_docs = docs.get(ev.id, [])
        cluster = clusters.get(ev.cluster_id) if ev.cluster_id else None
        label = labels.get(ev.id)
        published = [d.published_at.isoformat() for d in ev_docs if d.published_at]
        out.append({
            "exported_at": stamp,
            "event_id": ev.id,
            "event_date": ev.event_date.isoformat(),
            "event_type": ev.event_type,
            "sub_event_type": ev.sub_event_type or "",
            "state": ev.admin1_name or "",
            "municipality": ev.admin2_name or "",
            "place": ev.location_name or "",
            "latitude": f"{lat:.4f}" if lat is not None else "",
            "longitude": f"{lon:.4f}" if lon is not None else "",
            "location_precision": PRECISION.get(ev.geo_precision or 0, ""),
            "uxs_activity": ev.uxs_activity or "",
            "uxs_platform": ev.uxs_platform or "",
            "uxs_missions": "; ".join(ev.uxs_missions or []),
            "uxs_payloads": "; ".join(ev.uxs_payloads or []),
            "uxs_capabilities": "; ".join(ev.uxs_capabilities or []),
            "uxs_carriers": "; ".join(ev.uxs_carriers or []),
            "fatalities": "" if ev.fatalities is None else ev.fatalities,
            "description": ev.description or "",
            "organizations": "; ".join(orgs.get(ev.id, [])),
            "source": src.name,
            "source_reliability": src.reliability,
            "credibility": ev.credibility or "",
            "confidence": f"{ev.confidence:.2f}" if ev.confidence is not None else "",
            "source_url": ev.source_url or "",
            "document_ids": "; ".join(str(d.id) for d in ev_docs),
            "document_titles": " | ".join((d.title or "").replace("\n", " ") for d in ev_docs),
            "document_urls": " | ".join(d.source_url or "" for d in ev_docs),
            "published_at": min(published) if published else "",
            "retrieved_at": ev.retrieved_at.isoformat(timespec="seconds"),
            "cluster_id": ev.cluster_id or "",
            "cluster_independent_sources": cluster.n_independent_sources if cluster else "",
            "owner_label": label.verdict if label else "",
            "extracted_by": f"{ev.llm_model or ''} {ev.prompt_version or ''}".strip(),
            "notice": NOTICE,
        })  # fmt: skip
    return out


def to_csv(rows: list[dict[str, Any]]) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=COLUMNS, extrasaction="raise")
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue()


def export_name(day: dt.date) -> str:
    return f"drone-records-{day.isoformat()}.csv"


def exports_dir() -> Path:
    return get_settings().repo_root / "data" / "exports"


def main(argv: list[str] | None = None) -> None:
    configure_logging(get_settings().log_level)
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--start", type=dt.date.fromisoformat)
    parser.add_argument("--end", type=dt.date.fromisoformat)
    parser.add_argument("--include-out-of-aoi", action="store_true")
    parser.add_argument("--out", type=Path, help="default: data/exports/drone-records-<date>.csv")
    args = parser.parse_args(argv)
    now = dt.datetime.now(dt.UTC)
    with session_factory()() as session:
        rows = drone_rows(session, args.start, args.end, args.include_out_of_aoi, now)
    out = args.out or exports_dir() / export_name(now.date())
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(to_csv(rows), encoding="utf-8")
    log.info("wrote %d drone records to %s", len(rows), out)


if __name__ == "__main__":
    main()
