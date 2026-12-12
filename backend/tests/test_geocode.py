from __future__ import annotations

import datetime as dt
import shutil
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Event, Seizure, Source
from app.enrich.geocode import (
    area_names,
    facility_slug,
    geocode,
    in_aoi,
    repair,
    resolve_state,
)
from app.reference.inegi_load import load

FIX = Path(__file__).parent / "fixtures" / "inegi"


@pytest.fixture
def gazetteer(seeded: Session, raw_dir: Path) -> Session:
    shutil.copytree(FIX, raw_dir / "reference" / "inegi")
    load()
    return seeded


@pytest.mark.parametrize(
    ("name", "code"),
    [
        ("Baja California", "MX-BCN"),
        ("baja california", "MX-BCN"),
        ("Coahuila de Zaragoza", "MX-COA"),
        ("Coahuila", "MX-COA"),
        ("CDMX", "MX-CMX"),
        ("Mexico City", "MX-CMX"),
        ("Estado de México", "MX-MEX"),
        ("State of Mexico", "MX-MEX"),
        ("Edo. Méx.", "MX-MEX"),
        ("Atlantis", None),
    ],
)
def test_resolve_state(seeded: Session, name: str, code: str | None) -> None:
    hit = resolve_state(seeded, name)
    assert (hit[0] if hit else None) == code


def test_locality_precision(gazetteer: Session) -> None:
    r = geocode(
        gazetteer, place="Valentina", municipality="Municipio Sintético", state="Baja California"
    )
    assert r is not None
    assert (r.precision, r.admin2_code, r.admin1_code) == (1, "02999", "MX-BCN")
    assert (round(r.lon, 2), round(r.lat, 2)) == (-116.5, 31.7)


def test_municipality_uses_seat_not_polygon_centre(gazetteer: Session) -> None:
    r = geocode(gazetteer, place=None, municipality="municipio sintetico", state="BC")
    assert r is not None
    assert (r.precision, r.admin2_code) == (2, "02999")
    assert (round(r.lon, 2), round(r.lat, 2)) == (-116.6, 31.86)  # seat locality 0001


def test_place_named_like_its_municipality_resolves_to_seat(gazetteer: Session) -> None:
    r = geocode(gazetteer, place="Municipio Sintético", municipality=None, state="Baja California")
    assert r is not None
    assert (r.precision, r.admin2_code, round(r.lon, 2)) == (1, "02999", -116.6)


def test_state_precision_and_unresolved(gazetteer: Session) -> None:
    r = geocode(gazetteer, place="Nowhere", municipality=None, state="Sonora")
    assert r is not None
    assert (r.precision, r.admin1_code) == (3, "MX-SON")
    assert geocode(gazetteer, place="Valentina", municipality=None, state=None) is None
    assert (
        geocode(gazetteer, place="Bogotá", municipality=None, state=None, country="Colombia")
        is None
    )


@pytest.mark.parametrize(
    ("place", "municipality", "state", "expected"),
    [
        ("DeConcini Crossing, Port of Nogales", "Nogales", "Arizona", ("Nogales", 2, "US-AZ")),
        ("Juarez Lincoln Bridge", "Laredo", "Texas", ("Laredo", 2, "US-TX")),
        ("Calexico East port of entry", None, "California", ("Calexico East", 2, "US-CA")),
        ("San Clemente checkpoint", None, "California", ("California", 3, "US-CA")),
        (None, None, "TX", ("Texas", 3, "US-TX")),
        (None, None, "South Carolina", None),  # not a border state
    ],
)
def test_us_border_states_and_ports(
    seeded: Session,
    place: str | None,
    municipality: str | None,
    state: str,
    expected: tuple[str, int, str] | None,
) -> None:
    r = geocode(seeded, place=place, municipality=municipality, state=state, country="USA")
    assert ((r.matched, r.precision, r.admin1_code) if r else None) == expected
    if r is not None:
        assert r.country_iso3 == "USA"
        assert (r.node_id is not None) == (r.precision == 2)


@pytest.mark.parametrize(
    ("country", "state", "expected"),
    [
        ("Mexico", "Jalisco", True),
        ("México", None, True),
        ("United States", "Texas", True),
        ("United States", None, True),  # national action, state unknown
        ("United States", "South Carolina", False),
        ("United States", "Puerto Rico", False),
        ("Bolivia", "Santa Cruz", False),
        ("Colombia", None, False),
        (None, None, True),
    ],
)
def test_in_aoi(country: str | None, state: str | None, expected: bool) -> None:
    assert in_aoi(country, state) is expected


def test_area_names_come_from_the_gazetteer(gazetteer: Session) -> None:
    r = geocode(gazetteer, place=None, municipality="municipio sintetico", state="BC")
    assert r is not None
    assert area_names(gazetteer, r.admin1_code, r.admin2_code) == (
        "Baja California",
        "Municipio Sintético",
    )
    assert area_names(gazetteer, "MX-MEX", None) == ("Estado de México", None)
    assert area_names(gazetteer, None, "99999") == (None, None)


def test_state_given_as_the_municipality(gazetteer: Session) -> None:
    r = geocode(gazetteer, place="Aduana de carga", municipality="CDMX", state=None)
    assert r is not None
    assert (r.admin1_code, r.precision) == ("MX-CMX", 3)
    # Naming the airport takes its corridor node.
    r = geocode(gazetteer, place="Aduana de carga del AICM", municipality="CDMX", state=None)
    assert r is not None
    assert (r.admin1_code, r.precision) == ("MX-CMX", 2)
    assert r.node_id is not None


def test_repair_geocodes_stored_locations_again(gazetteer: Session) -> None:
    src = gazetteer.scalars(select(Source).where(Source.slug == "acled")).one()
    now = dt.datetime.now(dt.UTC)
    location = {"state": "Estado de México", "country": "Mexico"}
    ev = Event(source_id=src.id, source_key="REPAIR1", retrieved_at=now,
               event_date=dt.date(2026, 12, 1), event_type="Battles",
               attributes={"location": location})  # fmt: skip
    day = dt.date(2026, 12, 1)
    sz = Seizure(source_id=src.id, source_key="REPAIR1:s0", retrieved_at=now, seizure_date=day,
                 substance="cash", location=location)  # fmt: skip
    old = Seizure(source_id=src.id, source_key="REPAIR1:s1", retrieved_at=now, seizure_date=day,
                  substance="cash")  # fmt: skip
    gazetteer.add_all([ev, sz, old])
    gazetteer.flush()
    assert repair(gazetteer) == {"events_unlocated": 1, "events_resolvable": 1,
                                 "seizures_unlocated": 1, "seizures_resolvable": 1,
                                 "seizures_to_facility": 0,
                                 "originals_to_facility": 0}  # fmt: skip
    assert ev.admin1_code is None  # nothing changes without apply
    repair(gazetteer, apply=True)
    for row in (ev, sz, old):
        gazetteer.refresh(row)
    assert (ev.admin1_code, ev.geo_precision, ev.country_iso3) == ("MX-MEX", 3, "MEX")
    assert ev.geom is not None
    assert (sz.admin1_code, sz.country_iso3) == ("MX-MEX", "MEX")
    assert sz.geom is not None
    assert old.geom is None
    assert repair(gazetteer)["events_unlocated"] == 0


@pytest.mark.parametrize(
    ("mention", "slug"),
    [
        ("Aeropuerto Internacional de Toluca, recinto fiscal aduanal", "mx-air-toluca"),
        ("Aeropuerto Internacional Mariano Escobedo", "mx-air-monterrey"),
        ("Sección Aduanera del Centro Postal Mecanizado, AICM", "mx-air-aicm"),
        ("Aduana del Aeropuerto Internacional Felipe Ángeles (AIFA)", "mx-air-aifa"),
        ("Recinto portuario de Manzanillo", "mx-port-manzanillo"),
        ("Port of Lázaro Cárdenas", "mx-port-lazaro-cardenas"),
        ("Aduana de Veracruz", "mx-port-veracruz"),
        ("puerto de Mazatlán", None),  # the city: the press calls port cities "el puerto"
        ("terminal de autobuses de Manzanillo", None),
        ("Aduana de Nuevo Progreso", None),  # the Tamaulipas crossing, not Yucatán's port
        ("Aeropuerto Internacional de Cancún", None),  # not on the corridor graph
        ("empresa de mensajería en el recinto fiscal Aduana Toluca", None),  # no airport word
        ("Toluca", None),
        (None, None),
    ],
)
def test_facility_slug(mention: str | None, slug: str | None) -> None:
    assert facility_slug(mention) == slug


def test_mexican_airport_takes_the_node(gazetteer: Session) -> None:
    r = geocode(gazetteer, place="Aeropuerto Internacional de Toluca", municipality="Toluca",
                state="Estado de México")  # fmt: skip
    assert r is not None
    assert (r.matched, r.precision, r.admin1_code) == ("Toluca International Airport", 2, "MX-MEX")
    assert r.node_id is not None
    # A facility in another state than the one reported keeps the report's location.
    other = geocode(gazetteer, place="Aeropuerto Internacional de Toluca", municipality=None,
                    state="Jalisco")  # fmt: skip
    assert other is not None
    assert other.node_id is None
    assert other.admin1_code == "MX-JAL"


def test_repair_links_located_seizures_to_facilities(gazetteer: Session) -> None:
    src = gazetteer.scalars(select(Source).where(Source.slug == "acled")).one()
    location = {"place": "Aduana de carga del AICM", "state": "Ciudad de México",
                "country": "Mexico"}  # fmt: skip
    sz = Seizure(source_id=src.id, source_key="FAC1:s0", retrieved_at=dt.datetime.now(dt.UTC),
                 seizure_date=dt.date(2026, 12, 1), substance="cocaine", location=location,
                 geom="SRID=4326;POINT(-99.13 19.43)", admin1_code="MX-CMX")  # fmt: skip
    gazetteer.add(sz)
    gazetteer.flush()
    # An older counted-once report of the same seizure, extracted before locations were kept.
    original = Seizure(source_id=src.id, source_key="FAC0:s0", retrieved_at=sz.retrieved_at,
                       seizure_date=sz.seizure_date, substance="cocaine")  # fmt: skip
    gazetteer.add(original)
    gazetteer.flush()
    sz.duplicate_of_id = original.id
    assert repair(gazetteer)["seizures_to_facility"] == 1
    assert sz.node_id is None  # nothing changes without apply
    repair(gazetteer, apply=True)
    gazetteer.refresh(sz)
    assert sz.node_id is not None
    assert sz.admin1_code == "MX-CMX"
    gazetteer.refresh(original)
    assert original.node_id == sz.node_id
    assert repair(gazetteer)["seizures_to_facility"] == 0
