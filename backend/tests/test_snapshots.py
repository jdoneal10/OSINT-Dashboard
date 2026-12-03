"""Annotated map snapshots: specs resolve to record locations at the source's precision, and
the dashboard's PNG export is saved next to the spec. All records are synthetic."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api import snapshots
from app.core.config import get_settings
from app.db.models import Event, EventCluster, Seizure, Source

NOW = dt.datetime(2026, 12, 2, tzinfo=dt.UTC)
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


@pytest.fixture
def snap_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "snapshots"
    path.mkdir()
    monkeypatch.setattr(get_settings(), "data_snapshots_dir", path)
    return path


def _sid(session: Session, slug: str) -> int:
    return session.scalars(select(Source.id).where(Source.slug == slug)).one()


def _point(lon: float, lat: float) -> Any:
    return func.ST_GeogFromText(f"SRID=4326;POINT({lon} {lat})")


@pytest.fixture
def records(seeded: Session) -> dict[str, int]:
    news, acled = _sid(seeded, "dataminr"), _sid(seeded, "acled")
    town = Event(source_id=news, source_key="snap-1", retrieved_at=NOW,
                 event_date=dt.date(2026, 11, 29), event_type="Battles",
                 geom=_point(-102.29, 18.356), geo_precision=2)  # fmt: skip
    state = Event(source_id=news, source_key="snap-2", retrieved_at=NOW,
                  event_date=dt.date(2026, 11, 18), event_type="Strategic developments",
                  geom=_point(-101.651, 19.165), geo_precision=3)  # fmt: skip
    cluster = EventCluster(first_date=dt.date(2026, 11, 20), last_date=dt.date(2026, 11, 20),
                           event_type="Battles", centroid=_point(-108.47, 25.56))  # fmt: skip
    seeded.add_all([town, state, cluster])
    seeded.flush()
    member = Event(source_id=acled, source_key="snap-acled", retrieved_at=NOW,
                   event_date=dt.date(2025, 10, 1), event_type="Battles",
                   geom=_point(-108.4, 25.5), geo_precision=1, cluster_id=cluster.id)  # fmt: skip
    seizure = Seizure(source_id=news, source_key="snap-s", retrieved_at=NOW,
                      seizure_date=dt.date(2026, 12, 2), substance="cocaine",
                      geom=_point(-102.198, 17.962))  # fmt: skip
    seeded.add_all([member, seizure])
    seeded.commit()
    return {"town": town.id, "state": state.id, "cluster": cluster.id, "seizure": seizure.id}


def _spec(records: dict[str, int], **changes: Any) -> dict[str, Any]:
    # fmt: off
    spec: dict[str, Any] = {
        "title": "Synthetic snapshot",
        "categories": [{"key": "drones", "label": "Drone activity", "color": "violet"},
                       {"key": "watch", "label": "Watch next", "color": "blue"}],
        "items": [
            {"n": 1, "category": "drones", "text": "Town-level event",
             "record": {"kind": "event", "id": records["town"]}},
            {"n": 2, "category": "drones", "text": "State-level event",
             "record": {"kind": "event", "id": records["state"]}},
            {"n": 3, "category": "watch", "text": "Cluster",
             "record": {"kind": "cluster", "id": records["cluster"]}},
            {"n": 4, "category": "watch", "text": "Seizure, location only to the state",
             "record": {"kind": "seizure", "id": records["seizure"]}, "state_level": True},
            {"n": 5, "category": "watch", "text": "Named port in the record",
             "record": {"kind": "event", "id": records["town"]}, "at": [-114.728, 32.716]},
        ],
        "areas": [{"category": "watch", "center": [-108.7, 25.7], "radius": [0.9, 0.6]}],
        "arrows": [{"category": "watch", "start": [-106.5, 15.4], "end": [-102.3, 17.85],
                    "dashed": True}],
        "judgments": ["Synthetic judgment."],
    }
    # fmt: on
    spec.update(changes)
    return spec


def _write(snap_dir: Path, name: str, spec: dict[str, Any]) -> None:
    (snap_dir / f"{name}.json").write_text(json.dumps(spec), encoding="utf-8")


def test_items_resolve_to_record_locations_at_source_precision(
    snap_dir: Path, records: dict[str, int], client: TestClient
) -> None:
    _write(snap_dir, "synthetic", _spec(records))
    body = client.get("/snapshots/synthetic").json()
    items = {i["n"]: i for i in body["items"]}
    assert (round(items[1]["lon"], 3), round(items[1]["lat"], 3)) == (-102.29, 18.356)
    assert items[1]["state_level"] is False
    assert items[2]["state_level"] is True  # geocoded to the state only
    assert items[3]["state_level"] is False  # best precision among the cluster's events
    assert items[4]["state_level"] is True  # the spec's override for a seizure
    assert (items[5]["lon"], items[5]["lat"]) == (-114.728, 32.716)  # the named place
    assert items[5]["state_level"] is False
    # The cluster holds an ACLED event, so the page must carry ACLED's attribution.
    assert body["acled"] is True
    assert any("ACLED" in s for s in body["sources"])
    assert body["png_saved_at"] is None


def test_missing_record_and_unknown_category_are_rejected(
    snap_dir: Path, records: dict[str, int], client: TestClient
) -> None:
    gone = _spec(records)
    gone["items"][0]["record"]["id"] = 999_999
    _write(snap_dir, "gone", gone)
    assert client.get("/snapshots/gone").status_code == 422

    bad = _spec(records)
    bad["items"][0]["category"] = "elsewhere"
    _write(snap_dir, "bad", bad)
    res = client.get("/snapshots/bad")
    assert res.status_code == 422
    assert "unknown categories" in res.json()["detail"]

    unplaced = _spec(records, items=[{"n": 1, "category": "drones", "text": "Nowhere"}])
    _write(snap_dir, "unplaced", unplaced)
    assert client.get("/snapshots/unplaced").status_code == 422
    assert client.get("/snapshots/none-here").status_code == 404
    assert client.get("/snapshots/Bad_Name").status_code == 422


def test_export_is_saved_next_to_its_spec(
    snap_dir: Path, records: dict[str, int], client: TestClient
) -> None:
    _write(snap_dir, "synthetic", _spec(records))
    res = client.put("/snapshots/synthetic/png", content=PNG,
                     headers={"Content-Type": "image/png"})  # fmt: skip
    assert res.status_code == 200
    assert res.json()["bytes"] == len(PNG)
    assert (snap_dir / "synthetic.png").read_bytes() == PNG
    assert client.get("/snapshots/synthetic").json()["png_saved_at"] is not None

    assert client.put("/snapshots/synthetic/png", content=b"GIF89a").status_code == 415
    assert client.put("/snapshots/unknown/png", content=PNG).status_code == 404
    listing = client.get("/snapshots").json()
    assert [(s["name"], s["title"]) for s in listing] == [("synthetic", "Synthetic snapshot")]
    assert listing[0]["png_saved_at"] is not None


def test_spec_cannot_set_the_classification_banner() -> None:
    assert "classification" not in snapshots.SnapshotSpec.model_fields
    assert "banner" not in snapshots.SnapshotSpec.model_fields
