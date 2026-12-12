"""Geocoding against the local INEGI gazetteer (``places``) — no external service (ADR 0004).

Resolution order for a place mention (locality / municipality / state, as extracted):

1. State -> ISO 3166-2 code, matching INEGI or Natural Earth names in short or official
   long form ("Coahuila" == "Coahuila de Zaragoza").
2. Municipality within that state (or nationally, if unique).
3. Locality within that municipality, else within the state; ties -> most populous.

Precision: 1 locality, 2 municipality, 3 state (label point). A municipality's point is its
seat (cabecera, INEGI locality 0001, e.g. Culiacán Rosales), not the polygon centre, which
in large municipalities can be tens of kilometres from the city. A place mention equal to
the municipality's name ("Culiacán") resolves to the seat at locality precision.
U.S. mentions resolve only within the four border states in ``reference_areas``: a place or
city naming a cited port of entry (``nodes``, node_type ``poe``) takes that node's point at
precision 2 and its ``node_id``; otherwise the state label point at precision 3. Other
countries and U.S. states are outside the AOI and stay unresolved.
A Mexican mention that names a seaport or airport on the corridor graph (``nodes``,
node_type ``seaport`` or ``airport``) takes that node's point at precision 2 and its
``node_id``: an airport word and the airport's place or name ("Aeropuerto Internacional
Mariano Escobedo"), or its acronym (AICM, AIFA); a port word and the port's name, where
"puerto de Mazatlán" alone is not enough, since the press calls port cities "el puerto".
Unresolved -> ``None`` (the event keeps its text but has no point).
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from typing import Any

from geoalchemy2 import Geometry
from sqlalchemy import Select, cast, func, select
from sqlalchemy.orm import Session

from app.db.models import Event, Node, Place, ReferenceArea, Seizure
from app.db.session import session_factory
from app.reference.inegi_load import place_key
from app.reference.normalize import normalize_alias

MEXICO = {"mexico", "méxico", "mx", "mex"}
# Phase 2 AOI: all of Mexico plus the four U.S. border states. Phase 4 adds Central America.
US_BORDER_STATES = {"arizona", "california", "new mexico", "texas", "az", "ca", "nm", "tx"}
USA = {"united states", "united states of america", "usa", "us", "u s", "u s a",
       "estados unidos", "eeuu", "ee uu"}  # fmt: skip


# Mexican seaports and airports on the corridor graph, by the names the press uses for them.
# A mention must also name the facility: an airport word, or a port word other than a bare
# "puerto" (the press calls port cities "el puerto": "el puerto de Mazatlán" is the city).
FACILITY_NAMES: dict[str, tuple[str, ...]] = {
    "mx-air-aicm": ("ciudad de mexico", "benito juarez"),
    "mx-air-aifa": ("felipe angeles", "santa lucia"),
    "mx-air-toluca": ("toluca",),
    "mx-air-guadalajara": ("guadalajara", "miguel hidalgo"),
    "mx-air-queretaro": ("queretaro",),
    "mx-air-monterrey": ("monterrey", "mariano escobedo"),
    "mx-port-manzanillo": ("manzanillo",),
    "mx-port-lazaro-cardenas": ("lazaro cardenas",),
    "mx-port-veracruz": ("veracruz",),
    "mx-port-altamira": ("altamira",),
    "mx-port-mazatlan": ("mazatlan",),
    "mx-port-ensenada": ("ensenada",),
    "mx-port-guaymas": ("guaymas",),
    "mx-port-topolobampo": ("topolobampo",),
    "mx-port-progreso": ("progreso",),
}  # fmt: skip
FACILITY_ACRONYMS = {"aicm": "mx-air-aicm", "aifa": "mx-air-aifa"}
_AIRPORT_WORDS = frozenset({"aeropuerto", "airport", "aeroportuario", "aeroportuaria"})
# Not "terminal" or "recinto" alone: a bus terminal or a fairground is not the port.
_SEAPORT_WORDS = frozenset({"port", "portuario", "portuaria", "muelle", "aduana", "maritima",
                            "maritimo", "contenedores", "api"})  # fmt: skip
_NOT_FACILITY = (" nuevo progreso ",)  # the Tamaulipas border crossing, not Yucatán's port


def facility_slug(mention: str | None) -> str | None:
    """The corridor-graph slug of the Mexican seaport or airport a place mention names."""
    words = normalize_alias(mention or "").split()
    if not words:
        return None
    for acronym, slug in FACILITY_ACRONYMS.items():
        if acronym in words:
            return slug
    text = f" {' '.join(words)} "
    if any(x in text for x in _NOT_FACILITY):
        return None
    airport, seaport = bool(_AIRPORT_WORDS & set(words)), bool(_SEAPORT_WORDS & set(words))
    for slug, names in FACILITY_NAMES.items():
        if (airport if slug.startswith("mx-air-") else seaport) and any(
            f" {n} " in text for n in names
        ):
            return slug
    return None


@dataclass(frozen=True)
class GeoResult:
    lon: float
    lat: float
    admin1_code: str
    admin2_code: str | None
    precision: int  # 1 locality, 2 municipality / port of entry, 3 state
    matched: str
    country_iso3: str = "MEX"
    node_id: int | None = None

    @property
    def ewkt(self) -> str:
        return f"SRID=4326;POINT({self.lon} {self.lat})"


def _xy(session: Session, place: Place) -> tuple[float, float] | None:
    if place.point is None:
        return None
    x, y = session.execute(
        select(
            func.ST_X(cast(Place.point, Geometry)), func.ST_Y(cast(Place.point, Geometry))
        ).where(Place.id == place.id)
    ).one()
    return float(x), float(y)


def resolve_state(session: Session, name: str | None) -> tuple[str, str] | None:
    """(admin1_code, canonical name) for a Mexican state mention."""
    if not name:
        return None
    key = place_key(name)
    if not key:
        return None
    candidates: list[tuple[str, str]] = [
        (p.name_normalized, p.admin1_code)
        for p in session.scalars(select(Place).where(Place.place_type == "state"))
    ]
    candidates += [
        (place_key(n), c)
        for n, c in session.execute(
            select(ReferenceArea.name, ReferenceArea.admin1_code).where(
                ReferenceArea.country_iso3 == "MEX", ReferenceArea.area_type == "admin1"
            )
        )
        if c
    ]
    for cand_key, code in candidates:
        if (
            key == cand_key
            or cand_key.startswith(key + " de ")
            or key.startswith(cand_key + " de ")
        ):
            return code, name
    return (alias, name) if (alias := _STATE_ALIASES.get(key)) else None


# Names the gazetteer's "México" and "Ciudad de México" do not match: "Estado de México"
# fails the "<state> de" rule above because the state's own name is the suffix.
_STATE_ALIASES = {
    "estado de mexico": "MX-MEX", "edo de mexico": "MX-MEX", "edo mex": "MX-MEX",
    "edomex": "MX-MEX", "state of mexico": "MX-MEX", "mexico state": "MX-MEX",
    "cdmx": "MX-CMX", "df": "MX-CMX", "distrito federal": "MX-CMX", "mexico city": "MX-CMX",
}  # fmt: skip


def _state_point(session: Session, code: str) -> tuple[float, float] | None:
    row = session.execute(
        select(
            func.ST_X(func.ST_PointOnSurface(cast(ReferenceArea.geom, Geometry))),
            func.ST_Y(func.ST_PointOnSurface(cast(ReferenceArea.geom, Geometry))),
        )
        .where(ReferenceArea.admin1_code == code, ReferenceArea.area_type == "admin1")
        .limit(1)
    ).first()
    return (float(row[0]), float(row[1])) if row else None


def _seat(session: Session, mun: Place) -> tuple[float, float] | None:
    """Coordinates of the municipal seat (INEGI locality code <cvegeo>0001)."""
    seat = session.scalars(
        select(Place).where(Place.source == mun.source, Place.code == f"{mun.code}0001")
    ).first()
    return _xy(session, seat) if seat is not None else None


def _best(session: Session, query: Select[Place]) -> Place | None:
    rows: list[Place] = list(session.scalars(query))
    if not rows:
        return None
    return max(rows, key=lambda p: (p.point is not None, p.population or 0))


def _find_municipality(session: Session, name: str | None, admin1: str | None) -> Place | None:
    """A municipality by name, inside the state if known, else only if nationally unique."""
    if not name:
        return None
    q = select(Place).where(
        Place.place_type == "municipality", Place.name_normalized == place_key(name)
    )
    if admin1:
        q = q.where(Place.admin1_code == admin1)
    matches = list(session.scalars(q))
    if len(matches) == 1 or (matches and admin1):
        return max(matches, key=lambda p: p.population or 0)
    return None


def _find_locality(
    session: Session, name: str | None, mun: Place | None, admin1: str | None
) -> GeoResult | None:
    if not name or (mun is None and not admin1):
        return None  # a bare locality name with no state is too ambiguous
    q = select(Place).where(
        Place.place_type == "locality", Place.name_normalized == place_key(name)
    )
    q = q.where(Place.admin2_code == mun.code) if mun else q.where(Place.admin1_code == admin1)
    loc = _best(session, q)
    xy = _xy(session, loc) if loc is not None else None
    if loc is None or xy is None:
        return None
    return GeoResult(xy[0], xy[1], loc.admin1_code, loc.admin2_code, 1, loc.name)


def _municipality_result(mun: Place, xy: tuple[float, float], place: str | None) -> GeoResult:
    # A place equal to the municipality's name ("Culiacán") is its seat -> locality precision.
    same = place is not None and place_key(place) == mun.name_normalized
    return GeoResult(xy[0], xy[1], mun.admin1_code, mun.code, 1 if same else 2, mun.name)


def geocode(
    session: Session,
    *,
    place: str | None,
    municipality: str | None,
    state: str | None,
    country: str | None = "Mexico",
) -> GeoResult | None:
    if country and place_key(country) in USA:
        return _geocode_us(session, place=place, municipality=municipality, state=state)
    if country and place_key(country) not in MEXICO:
        return None  # outside the AOI gazetteers
    base = _geocode_mx(session, place=place, municipality=municipality, state=state)
    slug = facility_slug(place) or facility_slug(municipality)
    if slug is None:
        return base
    node = session.execute(
        select(
            Node.id,
            Node.name,
            Node.admin1_code,
            func.ST_X(cast(Node.point, Geometry)),
            func.ST_Y(cast(Node.point, Geometry)),
        ).where(Node.slug == slug, Node.point.is_not(None))
    ).first()
    if node is None or (base is not None and base.admin1_code != node.admin1_code):
        return base  # a facility in another state than the one reported: keep the report's
    admin2 = base.admin2_code if base is not None else None
    return GeoResult(float(node[3]), float(node[4]), node.admin1_code, admin2, 2, node.name,
                     "MEX", node.id)  # fmt: skip


def _geocode_mx(
    session: Session, *, place: str | None, municipality: str | None, state: str | None
) -> GeoResult | None:
    st = resolve_state(session, state)
    if st is None and not state and (st := resolve_state(session, municipality)):
        municipality = None  # "Ciudad de México" given as the municipality, no state
    admin1 = st[0] if st else None
    mun = _find_municipality(session, municipality, admin1)

    hit = _find_locality(session, place, mun, admin1)
    if hit is None and mun is None:
        hit = _find_locality(session, municipality, None, admin1)
    if hit is not None:
        return hit

    if mun is None and admin1:
        # "Culiacán, Sinaloa": the place names the municipality (seat named differently).
        mun = _find_municipality(session, place, admin1)
    if mun is not None and (xy := _seat(session, mun) or _xy(session, mun)):
        return _municipality_result(mun, xy, place)
    if admin1 and (xy := _state_point(session, admin1)):
        return GeoResult(xy[0], xy[1], admin1, None, 3, st[1] if st else admin1)
    return None


def _geocode_us(
    session: Session, *, place: str | None, municipality: str | None, state: str | None
) -> GeoResult | None:
    key = place_key(state or "")
    if not key:
        return None
    area = next(
        (
            (name, code)
            for name, code in session.execute(
                select(ReferenceArea.name, ReferenceArea.admin1_code).where(
                    ReferenceArea.country_iso3 == "USA", ReferenceArea.area_type == "admin1"
                )
            )
            if code and (place_key(name) == key or code.removeprefix("US-").lower() == key)
        ),
        None,
    )
    if area is None:
        return None  # not a border state: outside the AOI
    name, code = area
    mentions = [place_key(m) for m in (municipality, place) if m]
    ports = session.execute(
        select(
            Node.id,
            Node.name,
            func.ST_X(cast(Node.point, Geometry)),
            func.ST_Y(cast(Node.point, Geometry)),
        ).where(Node.node_type == "poe", Node.admin1_code == code, Node.point.is_not(None))
    ).all()
    # Longest name first so "Calexico East" wins over "Calexico".
    for node_id, node_name, x, y in sorted(ports, key=lambda r: -len(r[1])):
        nk = place_key(node_name)
        if any(m == nk or f" {nk} " in f" {m} " for m in mentions):
            return GeoResult(float(x), float(y), code, None, 2, node_name, "USA", node_id)
    if xy := _state_point(session, code):
        return GeoResult(xy[0], xy[1], code, None, 3, name, "USA")
    return None


# INEGI names the State of Mexico "México"; spelled out so it is never read as the country.
ADMIN1_DISPLAY = {"MX-MEX": "Estado de México"}


def area_names(
    session: Session, admin1_code: str | None, admin2_code: str | None
) -> tuple[str | None, str | None]:
    """Gazetteer names for resolved codes, stored as a news event's state and municipality so
    one place has one name ("Culiacán", never also "Culiacan"). None where a code is missing
    or unknown; the article's own wording stays in the event's location attributes."""
    admin1 = admin2 = None
    if admin1_code:
        admin1 = ADMIN1_DISPLAY.get(admin1_code) or session.scalar(
            select(ReferenceArea.name).where(
                ReferenceArea.area_type == "admin1", ReferenceArea.admin1_code == admin1_code
            )
        )
    if admin2_code:
        admin2 = session.scalar(
            select(ReferenceArea.name).where(
                ReferenceArea.area_type == "admin2", ReferenceArea.admin2_code == admin2_code
            )
        )
    return admin1, admin2


def in_aoi(country: str | None, state: str | None) -> bool:
    """Whether an extracted location falls in the current AOI.

    Unknown country or U.S. state counts as inside (hide only what is clearly elsewhere):
    a national DOJ indictment with no state stays visible; one in South Carolina does not.
    """
    if not country:
        return True
    key = place_key(country)
    if key in MEXICO:
        return True
    if key in USA:
        return not state or place_key(state) in US_BORDER_STATES
    return False


def _from(session: Session, loc: dict[str, Any]) -> GeoResult | None:
    return geocode(session, place=loc.get("place"), municipality=loc.get("municipality"),
                   state=loc.get("state"), country=loc.get("country"))  # fmt: skip


def _link_facilities(session: Session, *, apply: bool) -> dict[str, int]:
    """Seizures that name a Mexican seaport or airport and have no node (repair)."""
    # Located seizures that name a Mexican seaport or airport but have no node (geocoded
    # before those nodes were matched) take the node's point and id.
    located = session.scalars(
        select(Seizure).where(
            Seizure.geom.is_not(None), Seizure.node_id.is_(None), Seizure.location.is_not(None)
        )
    ).all()
    out = {"seizures_to_facility": 0, "originals_to_facility": 0}
    for sz in located:
        loc = sz.location or {}
        if not (facility_slug(loc.get("place")) or facility_slug(loc.get("municipality"))):
            continue
        if (geo := _from(session, loc)) is None or geo.node_id is None:
            continue
        out["seizures_to_facility"] += 1
        if apply:
            sz.geom = func.ST_GeogFromText(geo.ewkt)
            sz.admin1_code = geo.admin1_code
            sz.node_id = geo.node_id
    # A counted-once record extracted before locations were stored takes the node its
    # duplicates name, when they all name the same one (totals count only that record).
    session.flush()
    named: dict[int, set[int]] = {}
    for original, node in session.execute(
        select(Seizure.duplicate_of_id, Seizure.node_id).where(
            Seizure.duplicate_of_id.is_not(None), Seizure.node_id.is_not(None)
        )
    ):
        if original is not None and node is not None:  # guaranteed by the query
            named.setdefault(original, set()).add(node)
    originals = session.scalars(
        select(Seizure).where(
            Seizure.id.in_(list(named)), Seizure.node_id.is_(None), Seizure.location.is_(None)
        )
    ).all()
    for sz in originals:
        if len(nodes := named[sz.id]) == 1:
            out["originals_to_facility"] += 1
            if apply:
                sz.node_id = next(iter(nodes))
    return out


def repair(session: Session, *, apply: bool = False) -> dict[str, int]:
    """Geocode again the news events and seizures left without a point, from the location
    their extraction stored (an event's ``attributes["location"]``, a seizure's ``location``),
    so a gazetteer or alias fix reaches stored records. Nothing changes without ``apply``.
    Seizures extracted before the column existed keep no location and are not counted."""
    events = session.scalars(
        select(Event).where(Event.geom.is_(None), Event.attributes.has_key("location"))
    ).all()
    seizures = session.scalars(
        select(Seizure).where(Seizure.geom.is_(None), Seizure.location.is_not(None))
    ).all()
    out = {"events_unlocated": len(events), "events_resolvable": 0,
           "seizures_unlocated": len(seizures), "seizures_resolvable": 0}  # fmt: skip
    for ev in events:
        loc = ev.attributes.get("location") or {}
        if (geo := _from(session, loc)) is None:
            continue
        out["events_resolvable"] += 1
        if apply:
            state_name, municipality_name = area_names(session, geo.admin1_code, geo.admin2_code)
            ev.geom = func.ST_GeogFromText(geo.ewkt)
            ev.country_iso3 = geo.country_iso3
            ev.admin1_code, ev.admin2_code = geo.admin1_code, geo.admin2_code
            ev.admin1_name = state_name or loc.get("state")
            ev.admin2_name = municipality_name or loc.get("municipality")
            ev.geo_precision = geo.precision
    for sz in seizures:
        if (geo := _from(session, sz.location or {})) is None:
            continue
        out["seizures_resolvable"] += 1
        if apply:
            sz.geom = func.ST_GeogFromText(geo.ewkt)
            sz.country_iso3 = geo.country_iso3
            sz.admin1_code = geo.admin1_code
            sz.node_id = geo.node_id
    out |= _link_facilities(session, apply=apply)
    if apply:
        session.commit()
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.enrich.geocode")
    parser.add_argument("--repair", action="store_true", required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    with session_factory()() as session:
        print(repair(session, apply=args.apply))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
