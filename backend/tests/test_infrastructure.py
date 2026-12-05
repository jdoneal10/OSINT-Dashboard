"""Infrastructure layer (ADR 0018): import with rule-4 drops, the view API and the correlation
baseline. All rows are synthetic."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.analytics import infrastructure as corr
from app.db.models import Event, InfrastructureSite, Source
from app.ingest import infrastructure as infra

HEADER = (
    "PIX_ID,NAME,ALT_NAME,FEATURE,SUBTYPE,CATEGORY,ICON_NAME,LAT,LON,MGRS,COUNTRY,SOURCE,"
    "SOURCE_LINK,MARKING,DATE_UPDATED,DATE_UPDATED_TEXT,DATE_RETRIEVED,DATE_RETRIEVED_TEXT,NOTES"
)


def _row(pid: str, name: str, feature: str, subtype: str, category: str, lat: float,
         lon: float, marking: str = "") -> str:  # fmt: skip
    return (f"{pid},{name},,{feature},{subtype},{category},x,{lat},{lon},m,Mexico,OpenStreetMap,"
            f"https://overpass-turbo.eu/,{marking},2024-02-08 00:00:00,x,2025-03-04,x,")  # fmt: skip  # noqa: E501


SAMPLE = "\n".join([
    HEADER,
    _row("MX-OSM/1", "Subestación Sintética", "Substation", "Power Station", "Electrical Power", 24.80, -107.39),  # noqa: E501
    _row("MX-OSM/1", "Subestación Sintética", "Substation", "Power Station", "Electrical Power", 24.80, -107.39),  # noqa: E501 (a copy)
    _row("MX-OSM/2", "Name Unknown", "Tower", "Power Transmission", "Electrical Power", 24.81, -107.40),  # noqa: E501
    _row("MX-OSM/3", "Cuartel Sintético", "Barracks", "Military Base", "Military and Security", 24.82, -107.41),  # noqa: E501
    _row("MX-OSM/4", "Retén", "Military Checkpoint", "Checkpoint", "Military and Security", 24.83, -107.42),  # noqa: E501
    _row("MX-OSM/5", "Penal Sintético", "Prison", "Public Safety", "Military and Security", 24.84, -107.43),  # noqa: E501
    _row("MX-OSM/6", "Aduana", "Customs Checkpoint", "Border Post", "Border", 32.5, -117.0),
    _row("MX-OSM/7", "Marked", "Tower", "Power Transmission", "Electrical Power", 24.9, -107.5, marking="CUI"),  # noqa: E501
    _row("MX-OSM/8", "Feedlot A", "Agricultural Facility", "Agricultural Processing", "Agriculture", 24.7, -107.3),  # noqa: E501
    _row("MX-OSM/8", "Feedlot A", "Feedlot", "Farm", "Agriculture", 24.7, -107.3),  # 2nd class
]) + "\n"  # fmt: skip


@pytest.fixture
def imported(seeded: Session, tmp_path: Path) -> Session:
    path = tmp_path / "MEX_Infrastructure.csv"
    path.write_text(SAMPLE, encoding="utf-8")
    assert infra.run_file(path) == 0
    return seeded


def test_import_drops_security_force_positions_and_marked_rows(imported: Session) -> None:
    sites = {s.source_key.split("|")[0]: s for s in imported.scalars(select(InfrastructureSite))}
    assert set(sites) == {"MX-OSM/1", "MX-OSM/2", "MX-OSM/5", "MX-OSM/8"}  # no bases, checkpoints
    assert sites["MX-OSM/5"].feature == "Prison"  # prisons kept
    assert sites["MX-OSM/2"].name is None  # "Name Unknown"
    assert sites["MX-OSM/1"].major
    assert not sites["MX-OSM/2"].major
    keys = imported.scalars(
        select(InfrastructureSite.source_key).where(
            InfrastructureSite.source_key.like("MX-OSM/8|%")
        )
    ).all()
    assert len(keys) == 2  # both classifications of one object
    total = imported.scalar(select(func.count()).select_from(InfrastructureSite))
    assert total == 5  # the exact copy collapsed


@pytest.mark.parametrize(
    ("category", "feature", "drop"),
    [("Military and Security", "Police Station", True), ("Military and Security", "Prison", False),
     ("Border", "Border Post", True), ("Political", "Consulate", False),
     ("Electrical Power", "Substation", False)],
)  # fmt: skip
def test_rule4_drops(category: str, feature: str, drop: bool) -> None:
    assert infra.dropped(category, feature) is drop


def test_api_sends_major_sites_when_zoomed_out_and_all_when_zoomed_in(
    imported: Session, client: TestClient
) -> None:
    out = client.get("/reference/infrastructure", params={"zoom": 5}).json()
    assert {f["properties"]["feature"] for f in out["features"]} == {"Substation", "Prison"}
    near = client.get(
        "/reference/infrastructure",
        params={"zoom": 12, "bbox": "-107.5,24.75,-107.35,24.85", "category": "Electrical Power"},
    ).json()
    assert {f["properties"]["feature"] for f in near["features"]} == {"Substation", "Tower"}
    assert "OpenStreetMap" in near["attribution"]
    cats = {c["category"]: c for c in client.get("/reference/infrastructure/categories").json()}
    assert cats["Electrical Power"]["sites"] == 2
    assert cats["Electrical Power"]["major"] == 1


def test_correlation_compares_a_topic_with_the_baseline(imported: Session) -> None:
    acled = imported.scalars(select(Source.id).where(Source.slug == "acled")).one()
    now = dt.datetime(2026, 12, 4, tzinfo=dt.UTC)

    def ev(key: str, lon: float, lat: float, fuel: bool) -> None:
        imported.add(Event(source_id=acled, source_key=key, retrieved_at=now,
                           event_date=dt.date(2026, 11, 1), event_type="Riots", geo_precision=1,
                           geom=func.ST_GeogFromText(f"SRID=4326;POINT({lon} {lat})"),
                           energy_indicators=["fuel_theft"] if fuel else []))  # fmt: skip

    ev("near", -107.39, 24.80, fuel=True)  # at the substation
    ev("far1", -100.0, 20.0, fuel=False)
    ev("far2", -100.1, 20.1, fuel=False)
    imported.commit()
    rows = corr.correlate(imported, dt.date(2026, 1, 1), baseline_n=10)
    sub = next(r for r in rows if r.topic == "fuel theft" and r.target == "electrical substation"
               and r.km == 5)  # fmt: skip
    assert (sub.events, sub.near) == (1, 1)
    assert sub.baseline_share == pytest.approx(1 / 3)
    assert sub.lift == pytest.approx(3.0)
    nearest = corr.nearby(imported, -107.39, 24.80, km=5)
    assert nearest[0]["feature"] == "Substation"
    assert nearest[0]["km"] < 0.1
