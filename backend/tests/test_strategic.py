"""Strategic-competition context layer (ADR 0011): import rules and the route and UxS joins.

The workbook is built here with the PiX export's columns and synthetic rows; the owner's file
is not committed (no redistribution).
"""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import StrategicSite
from app.ingest import strategic

COLUMNS = [
    "Data_Type", "Object_ID", "Site_Name", "Alt_Name", "Actor_Name", "Actor_Nation", "Actor_Type",
    "Category", "Subcategory_1", "Subcategory_2", "Date_Announced", "Date_Contract_Signed",
    "Date_Begun", "Date_Completed", "Status", "Last_Date_Updated", "Region", "Country_Territory",
    "Admin_1", "City_Village", "Location_Precision", "Lat", "Lon", "Description", "Source_1",
    "Source_1_URL", "Source_2", "Source_2_URL",
]  # fmt: skip

TERMINAL = {
    "Object_ID": "901", "Site_Name": "Synthetic Container Terminal",
    "Actor_Name": "Synthetic Ports",
    "Actor_Nation": "China", "Actor_Type": "Private or Publicly-Traded Company",
    "Category": "Transportation", "Subcategory_1": "Port", "Status": "Completed",
    "Last_Date_Updated": "15 September 2023", "Country_Territory": "Mexico",
    "Admin_1": "Colima", "City_Village": "Manzanillo", "Location_Precision": "Building/Point",
    "Lat": 19.075, "Lon": -104.29, "Date_Completed": "2017",
    "Description": "A synthetic terminal concession.",
    "Source_1": "1 May 2024. Example Wire. Terminal opens.",
    "Source_1_URL": "https://example.org/terminal",
    "Source_2": "Accessed 2 May 2024. Operator page.", "Source_2_URL": "https://example.org/op",
}  # fmt: skip
CHAMBER = TERMINAL | {
    "Object_ID": "902", "Site_Name": "Synthetic Chamber of Commerce", "Category": "Commerce",
    "Subcategory_1": "Trade Promotion Office", "Lat": 19.08, "Lon": -104.30,
}  # fmt: skip
DRONES = TERMINAL | {
    "Object_ID": "903", "Site_Name": "Synthetic Drone Store", "Actor_Name": "Synthetic Drones",
    "Category": "Commerce", "Subcategory_1": "Retail Store", "Subcategory_2": "UAV/UAS",
    "Admin_1": "Jalisco", "City_Village": "Guadalajara", "Lat": 20.6767, "Lon": -103.3475,
}  # fmt: skip
ACADEMY = TERMINAL | {
    "Object_ID": "904", "Site_Name": "National Police Academy, Costa Rica",
    "Category": "Military and Security", "Subcategory_1": "Training Facility",
    "Country_Territory": "Costa Rica", "Admin_1": None, "Lat": 9.9, "Lon": -84.1,
}  # fmt: skip
SAFE_CITY = ACADEMY | {"Object_ID": "905", "Site_Name": "Synthetic Safe City - Colon",
                       "Country_Territory": "Panama", "Lat": 9.35, "Lon": -79.9}  # fmt: skip
POLICE_DRONES = DRONES | {
    "Object_ID": "906",
    "Site_Name": "Eagle Unit, Mexico City Secretariat of Civilian Security",
}  # fmt: skip
RUSSIAN_BASE = TERMINAL | {
    "Object_ID": "907", "Site_Name": "Synthetic Russian Antenna Site", "Actor_Nation": "Russia",
    "Actor_Name": "Ministry of Defense of the Russian Federation", "Actor_Type": "Government",
    "Category": "Military and Security", "Subcategory_1": "Military Base",
    "Country_Territory": "Nicaragua", "Admin_1": None, "Lat": 12.1, "Lon": -86.3,
}  # fmt: skip
EVERY_ROW = [TERMINAL, CHAMBER, DRONES, ACADEMY, SAFE_CITY, POLICE_DRONES, RUSSIAN_BASE]


def workbook(rows: list[dict[str, Any]], columns: list[str] = COLUMNS) -> bytes:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "China Russia Iran"
    ws.append(columns)
    for row in rows:
        ws.append([row.get(c) for c in columns])
    for _ in range(5):  # the real export's used range runs far past its last row
        ws.append([None] * len(columns))
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _file(tmp_path: Path, rows: list[dict[str, Any]], name: str = "Strategic.xlsx") -> Path:
    path = tmp_path / name
    path.write_bytes(workbook(rows))
    return path


def _sites(session: Session) -> dict[str, StrategicSite]:
    session.expire_all()
    return {s.source_key: s for s in session.scalars(select(StrategicSite))}


def test_rule4_drops_partner_security_sites_and_keeps_foreign_state_ones() -> None:
    stats = strategic.Parsed()
    rows = strategic.parse(workbook(EVERY_ROW), stats)
    assert sorted(stats.dropped_rule4) == ["904", "905", "906"]
    assert {r["source_key"] for r in rows} == {"901", "902", "903", "907"}  # Nicaragua kept
    terminal = next(r for r in rows if r["source_key"] == "901")
    assert terminal["sources"] == [
        {"title": TERMINAL["Source_1"], "url": TERMINAL["Source_1_URL"]},
        {"title": TERMINAL["Source_2"], "url": TERMINAL["Source_2_URL"]},
    ]
    assert terminal["dates"] == {"completed": "2017"}
    assert next(r for r in rows if r["source_key"] == "903")["drone_supply"] is True


def test_a_control_marking_stops_the_import() -> None:
    marked = TERMINAL | {"Description": "SECRET//NOFORN synthetic"}
    with pytest.raises(strategic.MarkedContentError):
        strategic.parse(workbook([TERMINAL, marked]), strategic.Parsed())


def test_a_changed_layout_is_rejected() -> None:
    with pytest.raises(strategic.StrategicFormatError):
        strategic.parse(workbook([TERMINAL], COLUMNS[:5]), strategic.Parsed())


def test_import_places_mexican_sites_in_states_and_replaces_the_layer(
    seeded: Session, tmp_path: Path
) -> None:
    assert strategic.run_file(_file(tmp_path, EVERY_ROW)) == 0
    sites = _sites(seeded)
    assert set(sites) == {"901", "902", "903", "907"}
    assert (sites["901"].admin1_code, sites["903"].admin1_code) == ("MX-COL", "MX-JAL")
    assert sites["907"].admin1_code is None  # outside Mexico's states
    assert strategic.run_file(_file(tmp_path, EVERY_ROW)) == 0  # same file: skipped
    strategic.run_file(_file(tmp_path, [TERMINAL, DRONES], "Strategic-2.xlsx"))
    assert set(_sites(seeded)) == {"901", "903"}  # a new full file replaces the layer


def test_routes_join_only_logistics_sites_near_corridor_nodes(
    seeded: Session, tmp_path: Path, client: TestClient
) -> None:
    strategic.run_file(_file(tmp_path, EVERY_ROW))
    out = client.get("/strategic/corridor-nodes").json()
    by_node = {n["slug"]: n for n in out["nodes"]}
    names = [s["name"] for s in by_node["mx-port-manzanillo"]["sites"]]
    assert names == ["Synthetic Container Terminal"]  # the chamber of commerce is not logistics
    assert by_node["mx-port-manzanillo"]["sites"][0]["n_sources"] == 2
    assert "not evidence of trafficking" in out["notice"]


def test_drone_supply_by_state_and_the_map_layer(
    seeded: Session, tmp_path: Path, client: TestClient
) -> None:
    strategic.run_file(_file(tmp_path, EVERY_ROW))
    supply = client.get("/strategic/drone-supply").json()
    assert [(s["admin1_code"], [x["name"] for x in s["sites"]]) for s in supply["states"]] == [
        ("MX-JAL", ["Synthetic Drone Store"])
    ]
    assert "not diversion" in supply["events_note"]
    layer = client.get("/strategic/sites").json()
    assert sorted(f["properties"]["name"] for f in layer["features"]) == [
        "Synthetic Chamber of Commerce", "Synthetic Container Terminal", "Synthetic Drone Store",
    ]  # Mexico only; Central America waits for Phase 5  # fmt: skip
    assert "PiX" in layer["attribution"]
