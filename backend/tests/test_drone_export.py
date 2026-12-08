"""Drone-records CSV export: news-derived records with citations, ACLED left out (ADR 0006).
All records are synthetic."""

from __future__ import annotations

import csv
import datetime as dt
import io
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import Document, Event, Source, event_documents
from app.reports import drone_export

NOW = dt.datetime(2026, 12, 3, tzinfo=dt.UTC)


def _event(session: Session, slug: str, key: str, *, uxs: bool = True, day: int = 1) -> int:
    sid = session.scalars(select(Source.id).where(Source.slug == slug)).one()
    doc = Document(source_id=sid, source_key=f"https://example.org/{key}", retrieved_at=NOW,
                   title=f"Synthetic {key}", source_url=f"https://example.org/{key}",
                   published_at=NOW, pipeline_status="extracted")  # fmt: skip
    session.add(doc)
    session.flush()
    ev = Event(source_id=sid, source_key=key, retrieved_at=NOW, source_url=doc.source_url,
               event_date=dt.date(2026, 11, day), event_type="Explosions/Remote violence",
               description=f"SYNTHETIC drone attack {key}.", admin1_name="Michoacán",
               geom=func.ST_GeogFromText("SRID=4326;POINT(-102.29 18.356)"), geo_precision=2,
               uxs_activity="employment" if uxs else None, uxs_platform="fpv" if uxs else None,
               uxs_missions=["attack"] if uxs else [], credibility=3, in_aoi=True)  # fmt: skip
    session.add(ev)
    session.flush()
    session.execute(event_documents.insert().values(event_id=ev.id, document_id=doc.id))
    session.commit()
    return ev.id


def test_rows_are_news_drone_records_with_citations(seeded: Session) -> None:
    news = _event(seeded, "dataminr", "a", day=2)
    _event(seeded, "acled", "b")  # ACLED: never exported
    _event(seeded, "dataminr", "c", uxs=False)  # not about unmanned systems
    rows = drone_export.drone_rows(seeded, exported_at=NOW)
    assert [r["event_id"] for r in rows] == [news]
    row = rows[0]
    assert row["exported_at"] == "2026-12-03T00:00:00+00:00"
    assert (row["uxs_platform"], row["uxs_missions"]) == ("fpv", "attack")
    assert row["source"].startswith("Dataminr")
    assert row["source_reliability"] in "ABCDEF"
    assert row["credibility"] == 3
    assert row["source_url"] == row["document_urls"] == "https://example.org/a"
    assert row["location_precision"] == "municipality or port of entry"
    assert (row["latitude"], row["longitude"]) == ("18.3560", "-102.2900")
    assert "ACLED events are excluded" in row["notice"]
    assert drone_export.drone_rows(seeded, start=dt.date(2026, 11, 3)) == []


def test_api_serves_a_dated_csv(seeded: Session, client: TestClient) -> None:
    _event(seeded, "dataminr", "a")
    res = client.get("/priority/uxs/export.csv")
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/csv")
    today = dt.datetime.now(dt.UTC).date().isoformat()
    assert f'filename="drone-records-{today}.csv"' in res.headers["content-disposition"]
    rows = list(csv.DictReader(io.StringIO(res.text)))
    assert len(rows) == 1
    assert tuple(rows[0]) == drone_export.COLUMNS


def test_cli_writes_the_file(seeded: Session, tmp_path: Path) -> None:
    _event(seeded, "dataminr", "a")
    out = tmp_path / "drones.csv"
    drone_export.main(["--out", str(out)])
    assert len(list(csv.DictReader(out.open(encoding="utf-8")))) == 1
