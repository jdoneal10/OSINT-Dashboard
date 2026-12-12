from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import Actor, Designation, Person, designation_actors
from app.ingest import designations
from app.ingest.http import PoliteClient

FIX = Path(__file__).parent / "fixtures" / "designations"


class Gov:
    def __init__(self) -> None:
        self.sdn = (FIX / "sdn.xml").read_bytes()
        self.etag = '"v1"'
        self.calls: list[httpx.Request] = []

    def handler(self, req: httpx.Request) -> httpx.Response:
        self.calls.append(req)
        if req.url.path == "/robots.txt":
            return httpx.Response(404)
        if req.url.path.endswith("SDN.XML"):
            if req.headers.get("if-none-match") == self.etag:
                return httpx.Response(304)
            return httpx.Response(200, content=self.sdn, headers={"ETag": self.etag})
        if req.url.path == "/api/v1/documents.json":
            return httpx.Response(200, content=(FIX / "fr.json").read_bytes())
        return httpx.Response(404)

    def client(self) -> PoliteClient:
        return PoliteClient(
            transport=httpx.MockTransport(self.handler), min_interval=0, sleep=lambda _s: None
        )


def _run(gov: Gov) -> None:
    with gov.client() as client:
        designations.run_designations(client)


def _by_key(session: Session) -> dict[str, Designation]:
    session.expire_all()
    return {d.source_key: d for d in session.scalars(select(Designation))}


def _linked(session: Session, designation: Designation) -> set[str]:
    return set(
        session.scalars(
            select(Actor.slug)
            .join(designation_actors, designation_actors.c.actor_id == Actor.id)
            .where(designation_actors.c.designation_id == designation.id)
        )
    )


@pytest.mark.parametrize(
    ("title", "names"),
    [
        (
            "Foreign Terrorist Organization Designations of Tren de Aragua, Cartel de Sinaloa, "
            "and La Nueva Familia Michoacana",
            ["Tren de Aragua", "Cartel de Sinaloa", "La Nueva Familia Michoacana"],
        ),
        (
            "Foreign Terrorist Organization Designation of Juarez Cartel and Los Viagras",
            ["Juarez Cartel", "Los Viagras"],
        ),
        (
            "Designation of Example Group as a Specially Designated Global Terrorist",
            ["Example Group"],
        ),
        ("Notice of Public Meeting", []),
    ],
)
def test_names_from_title(title: str, names: list[str]) -> None:
    assert designations.names_from_title(title) == names


def test_sdn_filtering_and_individual_privacy(seeded: Session) -> None:
    _run(Gov())
    rows = _by_key(seeded)
    sdn = {k: v for k, v in rows.items() if k.startswith("sdn:")}
    assert set(sdn) == {"sdn:900001", "sdn:900002"}  # CUBA program / Colombia-only excluded

    cjng = sdn["sdn:900001"]
    assert (cjng.designation_type, cjng.action, cjng.action_date) == (
        "sdn",
        "listed",
        dt.date(2026, 11, 9),
    )
    assert "cjng" in _linked(seeded, cjng)

    person = sdn["sdn:900002"]
    assert person.listed_parties == [{"name": "SINTETICO, Persona", "type": "individual"}]
    assert person.title == "SDN listing"
    assert _linked(seeded, person) == set()  # OFAC states no link for this one
    stored = json.dumps([person.listed_parties, person.title, person.program])
    for secret in ("X9999999", "1980", "Culiacan", "Passport"):
        assert secret not in stored


def test_unchanged_list_is_skipped_by_etag(seeded: Session) -> None:
    gov = Gov()
    _run(gov)
    _run(gov)
    sdn_calls = [c for c in gov.calls if c.url.path.endswith("SDN.XML")]
    assert sdn_calls[-1].headers.get("if-none-match") == '"v1"'
    assert len(_by_key(seeded)) == 4  # 2 SDN + 2 FR designation notices


def test_removed_listing_recorded_once(seeded: Session) -> None:
    gov = Gov()
    _run(gov)
    gov.sdn = gov.sdn.replace(b"<uid>900001</uid>", b"<uid>900099</uid>").replace(
        b"11/09/2026", b"11/16/2026"
    )
    gov.etag = '"v2"'
    _run(gov)
    _run(gov)  # unchanged v2: no duplicate removal
    rows = _by_key(seeded)
    removed = [r for r in rows.values() if r.action == "removed"]
    assert [r.source_key for r in removed] == ["sdn:900001:removed:2026-11-16"]
    assert rows["sdn:900001"].action_date == dt.date(2026, 11, 9)  # first-seen date kept


def test_federal_register_notices_link_actors(seeded: Session) -> None:
    _run(Gov())
    rows = _by_key(seeded)
    fto = rows["2099-00001"]
    assert (fto.designation_type, fto.program, fto.action) == ("fto", "INA 219", "designated")
    assert [p["name"] for p in fto.listed_parties] == [
        "Cartel del Golfo",
        "Synthetic Cartel",
        "La Nueva Familia Michoacana",
    ]
    assert _linked(seeded, fto) == {"cartel-del-golfo", "la-nueva-familia-michoacana"}
    sdgt = rows["2099-00002"]
    assert (sdgt.designation_type, sdgt.program) == ("sdgt", "EO 13224")
    assert "2099-00003" not in rows  # not a designation notice
    assert "2099-00004" not in rows  # designation outside the AOI (no regional link)


# --------------------------------------------------------------------------- OFAC's links


def _sdn_entry(
    uid: int,
    name: str,
    *links: str,
    first: str = "",
    address: str = "Mexico",
    nationality: str = "",
) -> str:
    remarks = f"<remarks>({'; '.join(f'Linked To: {x}' for x in links)})</remarks>"
    national = (
        f"<nationalityList><nationality><uid>1</uid><country>{nationality}</country>"
        "</nationality></nationalityList>"
    )
    return (
        f"<sdnEntry><uid>{uid}</uid><lastName>{name}</lastName>"
        + (f"<firstName>{first}</firstName>" if first else "")
        + f"<sdnType>{'Individual' if first else 'Entity'}</sdnType>"
        + (remarks if links else "")
        + "<programList><program>ILLICIT-DRUGS-EO14059</program></programList>"
        + f"<addressList><address><uid>1</uid><country>{address}</country></address></addressList>"
        + (national if nationality else "")
        + "</sdnEntry>"
    )


def _with(*entries: str) -> Gov:
    gov = Gov()
    gov.sdn = gov.sdn.replace(b"</sdnList>", "".join(entries).encode() + b"</sdnList>")
    return gov


def _bases(session: Session, designation: Designation) -> dict[str, str]:
    rows = session.execute(
        select(Actor.slug, designation_actors.c.basis)
        .join(designation_actors, designation_actors.c.actor_id == Actor.id)
        .where(designation_actors.c.designation_id == designation.id)
    )
    return {slug: basis for slug, basis in rows}


@pytest.mark.parametrize(
    ("remarks", "names"),
    [
        ("(Linked To: SINALOA CARTEL)", ["SINALOA CARTEL"]),
        ("(Linked To: A, S.A.; Linked To: PEREZ, Ana)", ["A, S.A.", "PEREZ, Ana"]),
        ("(Linked To: FOO (BAR), S.A.; Linked To: BAZ (QUX))", ["FOO (BAR), S.A.", "BAZ (QUX)"]),
        ("", []),
        (None, []),
    ],
)
def test_linked_names(remarks: str | None, names: list[str]) -> None:
    assert designations.linked_names(remarks) == names


def test_company_links_direct_and_through_a_person(seeded: Session) -> None:
    _run(
        _with(
            _sdn_entry(910001, "DIRECTA S.A.", "CARTEL DE JALISCO NUEVA GENERACION"),
            _sdn_entry(910002, "INDIRECTA S.A.", "EJEMPLO, Persona"),
            _sdn_entry(910003, "EJEMPLO", "CARTEL DE JALISCO NUEVA GENERACION", first="Persona"),
        )
    )
    rows = _by_key(seeded)
    direct = rows["sdn:910001"]
    assert direct.linked_to == [
        {
            "name": "CARTEL DE JALISCO NUEVA GENERACION",
            "type": "group",
            "source_url": designations.SDN_DETAIL.format(uid=900001),
        }
    ]
    assert _bases(seeded, direct) == {"cjng": "linked"}

    via = rows["sdn:910002"]
    assert [(p["name"], p["type"]) for p in via.linked_to] == [("EJEMPLO, Persona", "individual")]
    assert [p["type"] for p in via.linked_to[0]["linked_to"]] == ["group"]
    assert _bases(seeded, via) == {"cjng": "linked_via"}

    # the person's own listing carries OFAC's link too, and still nothing but a name
    person = rows["sdn:910003"]
    assert person.listed_parties == [{"name": "EJEMPLO, Persona", "type": "individual"}]
    assert [p["type"] for p in person.linked_to] == ["group"]
    assert _bases(seeded, person) == {"cjng": "linked"}
    assert seeded.scalar(select(func.count()).select_from(Person)) == 0
    # and the group's own listing is named, not linked
    assert _bases(seeded, rows["sdn:900001"]) == {"cjng": "named"}


def test_links_stop_at_two_steps(seeded: Session) -> None:
    _run(
        _with(
            _sdn_entry(910001, "UNO S.A.", "DOS S.A."),
            _sdn_entry(910002, "DOS S.A.", "TRES S.A."),
            _sdn_entry(910003, "TRES S.A.", "CARTEL DE JALISCO NUEVA GENERACION"),
        )
    )
    uno = _by_key(seeded)["sdn:910001"]
    assert uno.linked_to[0]["linked_to"][0]["name"] == "TRES S.A."
    assert "linked_to" not in uno.linked_to[0]["linked_to"][0]
    assert _bases(seeded, uno) == {}


def test_linked_us_person_is_stored_without_a_name(seeded: Session) -> None:
    cartel = "CARTEL DE JALISCO NUEVA GENERACION"
    _run(
        _with(
            _sdn_entry(910001, "EMPRESA S.A.", "ONE, Pat", "TWO, Pat", "THREE, Pat", "GHOST, Pat"),
            _sdn_entry(910002, "ONE", cartel, first="Pat", address="United States"),
            _sdn_entry(910003, "TWO", cartel, first="Pat", nationality="United States"),
            _sdn_entry(910004, "THREE", first="Pat", address="United States", nationality="Mexico"),
        )
    )
    company = _by_key(seeded)["sdn:910001"]
    stored = json.dumps(company.linked_to)
    for name in ("ONE, Pat", "TWO, Pat", "GHOST"):
        assert name not in stored
    for uid in ("910002", "910003"):  # the OFAC page would name them
        assert uid not in stored
    assert [p.get("us_person", False) for p in company.linked_to] == [True, True, False, False]
    assert company.linked_to[2]["name"] == "THREE, Pat"  # a foreign national, by nationality
    assert company.linked_to[3] == {"name": None, "type": "unknown"}
    assert _bases(seeded, company) == {"cjng": "linked_via"}
    # the U.S. person's own listing (in scope by its address in Mexico) gets no link or group
    listing = _by_key(seeded)["sdn:910003"]
    assert (listing.linked_to, _bases(seeded, listing)) == ([], {})


def test_dropped_link_is_removed_and_relink_is_idempotent(
    seeded: Session, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cartel = "CARTEL DE JALISCO NUEVA GENERACION"
    _run(_with(_sdn_entry(910001, "EMPRESA S.A.", cartel)))
    assert _bases(seeded, _by_key(seeded)["sdn:910001"]) == {"cjng": "linked"}

    stored = tmp_path / "SDN.XML"
    monkeypatch.setattr(designations, "newest_sdn_file", lambda: stored)
    stored.write_bytes(_with(_sdn_entry(910001, "EMPRESA S.A.", cartel)).sdn)
    expected = {"with_links": 1, "linked_to_group": 1, "linked_via": 0, "us_persons_skipped": 0}
    assert designations.relink() == designations.relink() == expected

    stored.write_bytes(_with(_sdn_entry(910001, "EMPRESA S.A.")).sdn)
    designations.relink()
    company = _by_key(seeded)["sdn:910001"]
    assert (company.linked_to, _bases(seeded, company)) == ([], {})
    assert _bases(seeded, _by_key(seeded)["sdn:900001"]) == {"cjng": "named"}
