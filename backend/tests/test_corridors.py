"""Corridor graph (Phase 4): cited edges between node slugs, loaded idempotently and served as
lines between display points. Nodes and areas are synthetic."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import Edge
from app.reference.load import ReferenceDataError, load_reference, parse_reference_dir

CITE = {
    "title": "Synthetic citation",
    "publisher": "Test",
    "url": "https://example.org/",
    "accessed": "2026-12-07",
}


def _node(slug: str, node_type: str, admin1: str | None, point: list[float] | None) -> dict:
    return {
        "type": "Feature",
        "geometry": {"type": "Point", "coordinates": point} if point else None,
        "properties": {"slug": slug, "name": slug, "node_type": node_type,
                       "admin1_code": admin1, "sources": [CITE]},
    }  # fmt: skip


def _edges(*pairs: tuple[str, str]) -> str:
    rows = "".join(
        f"  - from: {a}\n    to: {b}\n    mode: land\n    sources:\n"
        f"      - title: Synthetic\n        publisher: Test\n"
        f"        url: https://example.org/\n        accessed: 2026-12-07\n"
        for a, b in pairs
    )
    return f"version: 1\nedges:\n{rows}"


@pytest.fixture
def ref(ref_fixture_dir: Path, tmp_path: Path) -> Path:
    out = tmp_path / "ref"
    shutil.copytree(ref_fixture_dir, out)
    nodes_path = out / "nodes.geojson"
    nodes = json.loads(nodes_path.read_text())
    nodes["features"] += [
        _node("port-a", "seaport", "MX-TA", [-104.0, 19.0]),
        _node("labs-a", "lab_region", "MX-TA", None),  # drawn inside its admin1 area
        _node("poe-b1", "poe", "US-TB", [-110.0, 31.0]),
        _node("poe-b2", "poe", "US-TB", [-112.0, 33.0]),
        _node("ofo-b", "ofo_field_office", "US-TB", None),  # drawn at its POEs' mean
    ]
    nodes_path.write_text(json.dumps(nodes))
    (out / "edges.yaml").write_text(_edges(("port-a", "labs-a"), ("labs-a", "ofo-b")))
    return out


def test_edges_load_idempotently_and_prune(session: Session, ref: Path) -> None:
    load_reference(session, ref)
    load_reference(session, ref)
    session.commit()
    assert session.scalar(select(func.count()).select_from(Edge)) == 2
    (ref / "edges.yaml").write_text(_edges(("port-a", "labs-a")))
    load_reference(session, ref)
    session.commit()
    assert session.scalar(select(func.count()).select_from(Edge)) == 1


@pytest.mark.parametrize(
    ("pair", "message"),
    [(("port-a", "nowhere"), "unknown node"), (("port-a", "port-a"), "links to itself")],
)
def test_bad_edges_are_rejected(ref: Path, pair: tuple[str, str], message: str) -> None:
    (ref / "edges.yaml").write_text(_edges(pair))
    with pytest.raises(ReferenceDataError, match=message):
        parse_reference_dir(ref)


def test_corridors_endpoint_draws_every_edge(
    session: Session, ref: Path, client: TestClient
) -> None:
    load_reference(session, ref)
    session.commit()
    out = client.get("/reference/corridors").json()
    edges = [f for f in out["features"] if f["properties"]["kind"] == "edge"]
    nodes = {f["id"]: f for f in out["features"] if f["properties"]["kind"] == "node"}
    assert {(e["properties"]["from"], e["properties"]["to"]) for e in edges} == {
        ("port-a", "labs-a"),
        ("labs-a", "ofo-b"),
    }
    assert all(e["geometry"] is not None for e in edges)
    assert nodes["ofo-b"]["geometry"]["coordinates"] == [-111.0, 32.0]  # mean of its POEs
    assert nodes["labs-a"]["properties"]["drawn_at"] == "display point"
    assert edges[0]["properties"]["sources"][0]["publisher"] == "Test"
