"""Blind pilot export (ADR 0016 §5): the draw is stratified and registered, later draws exclude
it, and no model code or model-written text reaches the coding packet. All records are
synthetic."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

import pytest
from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.coding import pilot, scheme
from app.coding.pilot import SampleError
from app.db.models import CodingSample, Document, Event, Source, event_documents

NOW = dt.datetime(2026, 11, 28, tzinfo=dt.UTC)
MODEL_SUMMARY = "MODEL-WRITTEN SUMMARY"


def _event(session: Session, sid: int, key: str, i: int, **kw: Any) -> Event:
    ev = Event(source_id=sid, source_key=key, retrieved_at=NOW,
               event_date=dt.date(2025, 1, 1) + dt.timedelta(days=i),
               event_type="Explosions/Remote violence", in_aoi=True,
               uxs_platform="fpv", uxs_missions=["attack"],
               uxs_payloads=["explosive_or_grenade"], **kw)  # fmt: skip
    session.add(ev)
    session.flush()
    return ev


@pytest.fixture
def records(seeded: Session) -> dict[str, Any]:
    acled = seeded.scalars(select(Source.id).where(Source.slug == "acled")).one()
    press = Source(slug="synthetic-press", name="Synthetic Press", source_type="rss",
                   reliability="B")  # fmt: skip
    seeded.add(press)
    seeded.flush()
    states = ["MX-MIC", "MX-SIN", "MX-GRO", "MX-JAL"]
    for i in range(16):
        _event(seeded, acled, f"MEX{i}", i, uxs_activity="employment",
               admin1_code=states[i % 4], admin1_name="Synthetic State",
               description=f"ACLED note {i}: armed men dropped explosives from a drone.",
               attributes={"source": "Outlet A; Outlet B"})  # fmt: skip
    news_ids = []
    for i in range(8):
        doc = Document(source_id=press.id, source_key=f"d{i}", retrieved_at=NOW,
                       source_url=f"https://press.example/{i}", title=f"Título {i}",
                       summary=f"Entradilla {i}", language="es",
                       original_text=f"Texto del medio {i}: aseguraron un dron.",
                       translated_text=MODEL_SUMMARY, pipeline_status="extracted")  # fmt: skip
        seeded.add(doc)
        seeded.flush()
        ev = _event(seeded, press.id, f"doc{i}:e0", 30 + i, uxs_activity="recovery_or_seizure",
                    admin1_code=states[i % 4], location_name=f"Town {i}",
                    description=MODEL_SUMMARY)  # fmt: skip
        seeded.execute(event_documents.insert().values(event_id=ev.id, document_id=doc.id))
        news_ids.append(ev.id)
        if i == 0:  # a document that produced two records
            twin = _event(seeded, press.id, f"doc{i}:e1", 50, uxs_activity="employment",
                          admin1_code="MX-MIC", description=MODEL_SUMMARY)  # fmt: skip
            seeded.execute(event_documents.insert().values(event_id=twin.id, document_id=doc.id))
    seeded.commit()
    return {"news_ids": news_ids}


def _rows(path: Path) -> tuple[list[str], list[tuple[Any, ...]]]:
    ws = load_workbook(path)["Coding"]
    rows = list(ws.iter_rows(values_only=True))
    return [str(h) for h in rows[0]], rows[1:]


def test_the_pilot_is_blind_stratified_and_registered(
    seeded: Session, records: dict[str, Any], raw_dir: Path
) -> None:
    out = pilot.export_pilot(seeded, n=10, seed=42, name="pilot-test")
    seeded.commit()
    assert out == raw_dir / "coding" / "pilot-test"
    header, rows = _rows(out / "pilot_coding.xlsx")
    assert [r[0] for r in rows] == [f"P{i:02d}" for i in range(1, 11)]

    # Blind: no model code or model-written text anywhere in the packet.
    packet = "\n".join(str(c) for r in rows for c in r if c is not None)
    packet += (out / "pilot_texts.md").read_text()
    for leaked in (MODEL_SUMMARY, "fpv", "explosive_or_grenade", "recovery_or_seizure", "MEX"):
        assert leaked not in packet
    assert not any(h.startswith(("uxs", "Platform", "Mission", "Payload")) for h in header)

    # The source's own words: ACLED's note; the outlet's title, teaser and article.
    assert "ACLED note" in packet
    assert "Texto del medio" in packet
    assert "Entradilla" in packet
    assert "ACLED (citing: Outlet A; Outlet B)" in packet

    # Coding columns for every scheme field, with dropdowns from the Values sheet.
    for f in scheme.FIELDS:
        assert f.label in header
    wb = load_workbook(out / "pilot_coding.xlsx")
    assert len(wb["Coding"].data_validations.dataValidation) >= 10
    assert wb["Values"]["A1"].value == "activity"
    assert wb["Rules log"]["A1"].value == "Rule ID"

    # News is oversampled (40% of the draw), and the key un-blinds the sample.
    key = json.loads((out / "key.json").read_text())
    corpora = [r["corpus"] for r in key["records"]]
    assert corpora.count("news") == 4
    assert key["seed"] == 42
    assert key["scheme_version"] == scheme.VERSION
    sample = seeded.scalars(select(CodingSample)).one()
    assert (sample.purpose, sample.seed) == ("pilot", 42)
    assert sorted(sample.event_ids) == sorted(r["event_id"] for r in key["records"])
    assert "Don't look records up in the dashboard" in (out / "codebook.md").read_text()


def test_a_document_with_two_records_says_which_to_code(
    seeded: Session, records: dict[str, Any], raw_dir: Path
) -> None:
    picked = [pilot.Candidate(records["news_ids"][0], "news", "Michoacán", "use")]
    (rec,) = pilot.build_records(seeded, picked)
    assert rec.which.startswith("The document reports 2 records: code the one dated")
    assert "Town 0" in rec.which
    single = pilot.Candidate(records["news_ids"][1], "news", "Sinaloa", "seizure")
    (one,) = pilot.build_records(seeded, [single])
    assert one.which.startswith("The document reports one record, dated ")


def test_later_draws_exclude_earlier_ones_and_seeds_never_repeat(
    seeded: Session, records: dict[str, Any], raw_dir: Path
) -> None:
    pilot.export_pilot(seeded, n=10, seed=7, name="pilot-a")
    seeded.commit()
    first = set(seeded.scalars(select(CodingSample.event_ids)).one())
    pilot.export_pilot(seeded, n=10, seed=8, name="pilot-b")
    seeded.commit()
    second = set(
        seeded.scalars(select(CodingSample.event_ids).where(CodingSample.name == "pilot-b")).one()
    )
    assert not first & second
    with pytest.raises(SampleError, match="already used"):
        pilot.export_pilot(seeded, n=2, seed=7, name="pilot-c")
    with pytest.raises(SampleError, match="already exists"):
        pilot.export_pilot(seeded, n=2, seed=9, name="pilot-a")
    with pytest.raises(SampleError, match="unused drone records"):
        pilot.export_pilot(seeded, n=50, seed=10, name="pilot-d")


def test_the_same_seed_draws_the_same_records() -> None:
    pool = [pilot.Candidate(i, "news" if i % 5 == 0 else "acled", "other", "use")
            for i in range(40)]  # fmt: skip
    assert pilot.draw(pool, 10, 3) == pilot.draw(pool, 10, 3)
    assert pilot.draw(pool, 10, 3) != pilot.draw(pool, 10, 4)
