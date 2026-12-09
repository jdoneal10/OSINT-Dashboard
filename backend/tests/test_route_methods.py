"""Smuggling methods by corridor (decision 21; extract-v16 rule S7): the share of each stated
conveyance or concealment among drug and precursor seizures. Seizures are synthetic."""

from __future__ import annotations

import datetime as dt
import json

import yaml
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analytics import routes
from app.core.config import get_settings
from app.db.models import Seizure, Source

NOW = dt.datetime(2026, 12, 8, tzinfo=dt.UTC)
NOV, DEC = dt.date(2026, 11, 20), dt.date(2026, 12, 3)


def _seizure(
    session: Session,
    key: str,
    substance: str,
    day: dt.date,
    state: str,
    conveyance: str | None = None,
    concealment: str | None = None,
    *,
    duplicate_of: int | None = None,
) -> int:
    sid = session.scalars(select(Source.id).where(Source.slug == "dataminr")).one()
    sz = Seizure(source_id=sid, source_key=key, retrieved_at=NOW, seizure_date=day,
                 substance=substance, country_iso3="MEX", admin1_code=state,
                 conveyance=conveyance, concealment=concealment,
                 duplicate_of_id=duplicate_of)  # fmt: skip
    session.add(sz)
    session.flush()
    return sz.id


def test_corridor_states_match_the_cited_graph() -> None:
    ref = get_settings().reference_dir
    nodes = json.loads((ref / "nodes.geojson").read_text())["features"]
    edges = yaml.safe_load((ref / "edges.yaml").read_text())["edges"]
    linked = {e["from"] for e in edges} | {e["to"] for e in edges}
    states = {
        f["properties"]["admin1_code"]
        for f in nodes
        if f["properties"]["slug"] in linked
        and (f["properties"].get("admin1_code") or "").startswith("MX-")
    }
    assert set(routes.CORRIDOR_STATES) == states


def test_method_shares_count_loads_once_and_report_coverage(seeded: Session) -> None:
    first = _seizure(seeded, "a", "methamphetamine", NOV, "MX-SON", "parcel_or_courier")
    _seizure(seeded, "a2", "metanfetamina", NOV, "MX-SON", "parcel_or_courier",
             duplicate_of=first)  # fmt: skip  # the same seizure, reported twice
    _seizure(seeded, "b", "fentanyl", NOV, "MX-SON", "passenger_vehicle", "hidden_compartment")
    _seizure(seeded, "c", "cocaine", DEC, "MX-SON")  # no method stated
    _seizure(seeded, "d", "firearms", DEC, "MX-SON", "passenger_vehicle")  # not a load
    _seizure(seeded, "e", "cocaine", DEC, "MX-BCN", "cargo_truck")
    _seizure(seeded, "f", "cocaine", dt.date(2026, 10, 1), "MX-SON", "bus")  # before collection
    seeded.commit()

    counts, total, stated = routes.method_counts(seeded, "conveyance", "MX-SON")
    assert counts == {
        "parcel_or_courier": {dt.date(2026, 11, 1): 1.0},
        "passenger_vehicle": {dt.date(2026, 11, 1): 1.0},
    }
    assert (total, stated) == (3, 2)

    ind = routes.indicator(seeded, "news-seizure-methods", "all")
    assert set(ind.shares) == {"parcel_or_courier", "passenger_vehicle", "cargo_truck"}
    assert ind.names["parcel_or_courier"] == "Parcel or courier"
    assert ind.changes == []  # too short for change points
    assert any("3 of 4 drug and precursor seizures in Mexico" in n for n in ind.notices)

    hidden = routes.indicator(seeded, "news-seizure-concealment", "MX-SON")
    assert hidden.shares == {"hidden_compartment": [1.0]}  # one month with a stated method


def test_methods_endpoint_serves_a_corridor_state(seeded: Session, client: TestClient) -> None:
    _seizure(seeded, "a", "cocaine", NOV, "MX-MIC", "other_vessel")
    seeded.commit()
    out = client.get(
        "/routes/indicators", params={"family": "news-seizure-methods", "group": "MX-MIC"}
    ).json()
    assert [n["name"] for n in out["nodes"]] == ["Other vessel"]
    assert any("Michoacán" in n for n in out["notices"])
    bad = client.get(
        "/routes/indicators", params={"family": "news-seizure-methods", "group": "MX-OAX"}
    )
    assert bad.status_code == 422  # not a corridor state


def test_families_name_their_groups(seeded: Session, client: TestClient) -> None:
    fams = {f["slug"]: f for f in client.get("/routes/families").json()}
    methods = fams["news-seizure-methods"]["group_names"]
    assert methods["all"] == "All of Mexico"
    assert methods["MX-SON"] == "Sonora"
    assert fams["cbp-seizures-ports"]["group_names"]["Fentanyl"] == "Fentanyl"
    assert fams["news-seizures"]["group_names"]["precursor"] == "Precursor"
