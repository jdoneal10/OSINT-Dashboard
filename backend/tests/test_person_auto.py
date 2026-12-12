"""Automatic person merges and U.S.-person deletion (ADR 0013 amendment 3). All people are
synthetic."""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import (
    Annotation,
    Document,
    Event,
    Label,
    Person,
    PersonAttribute,
    PersonDistinction,
    PersonMerge,
)
from app.enrich import identity, person_automerge, pipeline, us_persons
from app.enrich.person_automerge import confidence
from tests.test_extract import doc_id  # noqa: F401 — doc_id is a fixture
from tests.test_person_merge import FULL, docs, extract_doc, people  # noqa: F401 — fixtures
from tests.test_persons import _person

ORG = "Jalisco New Generation Cartel"
OTHER_ORG = "Sinaloa Cartel"
MASKED = 'Darío "N"'


# --------------------------------------------------------------------------- criteria


@pytest.mark.parametrize(
    ("names", "context", "level"),
    [
        (["same full name"], [], "moderate"),
        (["same full name"], ["same alias"], "high"),
        (["same full name"], ["reported within 14 days"], "moderate"),
        (["names agree"], ["same alias"], "moderate"),
        (["names agree"], ["same alias", "same organization"], "high"),
        (["names agree"], ["same organization", "same incident"], "moderate"),
        (["names agree"], ["same organization"], "low"),
        (
            ["partial name agrees"],
            ["same alias", "same organization", "reported within 14 days"],
            "moderate",
        ),
        (["partial name agrees"], ["same alias", "reported within 14 days"], "low"),
        (["name is the other's nickname"], ["same alias", "same organization"], "low"),
    ],
)
def test_confidence_levels(names: list[str], context: list[str], level: str) -> None:
    assert confidence(names, context) == level


@pytest.mark.parametrize(
    ("x", "y", "strong"),
    [
        ("Óscar Jiménez", "Óscar Enrique Jiménez Tapia", True),
        ("Audias Silva Flores", "Audias Flores Silva", True),
        ("José Antonio", "José Antonio García Rodríguez", False),  # two given names, maybe
        ("Juan de Dios", "Juan de Dios Murillo Avendaño", False),
        ('Darío "N"', FULL, False),
    ],
)
def test_names_agree_needs_more_than_leading_given_names(x: str, y: str, strong: bool) -> None:
    assert person_automerge._strong(x, y) is strong


# --------------------------------------------------------------------------- automatic merges


@pytest.fixture
def pair(seeded: Session, docs: list[int]) -> tuple[int, int]:  # noqa: F811
    """A full name and its masked form, sharing an alias and an organization."""
    extract_doc(seeded, docs[0], _person(FULL, aliases=["El Grillo"], organization=ORG))
    extract_doc(seeded, docs[1], _person(MASKED, aliases=["El Grillo"], organization=ORG))
    full, masked = (p.id for p in people(seeded))
    return full, masked


def test_moderate_match_merges_and_records_why(seeded: Session, pair: tuple[int, int]) -> None:
    full, masked = pair
    claims = {(a.id, a.person_id, a.evidence) for a in seeded.scalars(select(PersonAttribute))}
    made = person_automerge.plan(seeded)
    assert [(g.primary, [link.member for link in g.links]) for g in made.groups] == [
        (full, [masked])
    ]
    (link,) = person_automerge.apply(seeded, made)
    seeded.commit()
    assert (link.member_id, link.into_id) == (masked, full)
    assert (link.decided_by, link.confidence) == ("auto", "moderate")
    assert link.criteria is not None
    assert link.criteria["rules"] == person_automerge.RULES
    assert link.criteria["matched_with"] == full
    assert {"partial name agrees", "same alias", "same organization"} <= set(
        link.criteria["criteria"]
    )
    # Nothing moves: every claim keeps its record, citation and quote.
    after = {(a.id, a.person_id, a.evidence) for a in seeded.scalars(select(PersonAttribute))}
    assert after == claims
    assert person_automerge.plan(seeded).groups == []  # idempotent


def test_api_shows_who_merged_and_why(client: Any, seeded: Session, pair: tuple[int, int]) -> None:
    full, masked = pair
    person_automerge.run(seeded)
    seeded.commit()
    records = {r["id"]: r for r in client.get(f"/persons/{full}").json()["records"]}
    assert records[masked]["merged_by"] == "auto"
    assert records[masked]["confidence"] == "moderate"
    assert records[masked]["matched_with"] == full
    assert "same alias" in records[masked]["criteria"]
    assert records[full]["merged_by"] is None


def test_owner_undo_of_an_automatic_merge_keeps_them_apart(
    client: Any, seeded: Session, pair: tuple[int, int]
) -> None:
    _full, _masked = pair
    (link,) = person_automerge.apply(seeded, person_automerge.plan(seeded))
    seeded.commit()
    assert client.post(f"/persons/merges/{link.id}/undo").status_code == 204
    seeded.expire_all()
    undone = seeded.get_one(PersonMerge, link.id)
    assert undone.undone_by == "owner"
    assert seeded.scalars(select(PersonDistinction)).one()
    assert person_automerge.plan(seeded).groups == []


def test_split_keeps_an_owner_merge_apart_too(seeded: Session, pair: tuple[int, int]) -> None:
    full, masked = pair
    (link,) = identity.merge(seeded, [masked], full)
    assert person_automerge.split(seeded, link.id) is not None
    assert identity.load(seeded).marked_distinct(full, masked)
    assert person_automerge.split(seeded, link.id) is None  # already undone


def test_an_owner_undo_before_this_rule_also_blocks(seeded: Session, pair: tuple[int, int]) -> None:
    full, masked = pair
    (link,) = identity.merge(seeded, [masked], full)
    identity.undo(seeded, link.id)  # an owner merge: no distinction, but the undo is remembered
    assert not identity.load(seeded).marked_distinct(full, masked)
    made = person_automerge.plan(seeded)
    assert made.groups == []
    assert made.held == {"owner undid their merge": 1}


def test_disputed_records_are_never_merged(seeded: Session, pair: tuple[int, int]) -> None:
    full, _ = pair
    seeded.get_one(Person, full).disputed = True
    made = person_automerge.plan(seeded)
    assert made.groups == []
    assert made.held == {"disputed": 1}


def test_records_named_in_one_article_are_never_merged(
    seeded: Session,
    docs: list[int],  # noqa: F811
) -> None:
    extract_doc(
        seeded, docs[0],
        _person(FULL, aliases=["El Grillo"], organization=ORG),
        _person(MASKED, aliases=["El Grillo"], organization=ORG),
    )  # fmt: skip
    assert person_automerge.plan(seeded).groups == []


def test_conflicting_organizations_stay_for_review(
    seeded: Session,
    docs: list[int],  # noqa: F811
) -> None:
    extract_doc(seeded, docs[0], _person(FULL, aliases=["El Grillo"], organization=ORG))
    extract_doc(seeded, docs[1], _person(MASKED, aliases=["El Grillo"], organization=OTHER_ORG))
    made = person_automerge.plan(seeded)
    assert made.groups == []
    assert made.low == 1


def test_a_chain_never_joins_two_different_full_names(
    seeded: Session,
    docs: list[int],  # noqa: F811
) -> None:
    extract_doc(seeded, docs[0], _person(FULL, aliases=["El Grillo"], organization=ORG))
    extract_doc(seeded, docs[1], _person(MASKED, aliases=["El Grillo"], organization=ORG))
    other = "Darío de la Vega Ficticio"
    extract_doc(seeded, docs[2], _person(other, aliases=["El Grillo"], organization=ORG))
    made = person_automerge.plan(seeded)
    merged = [{g.primary, *(link.member for link in g.links)} for g in made.groups]
    assert len(merged) == 1
    assert len(merged[0]) == 2


def test_pipeline_step_can_be_turned_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(get_settings(), "person_auto_pass", False)
    assert pipeline.STAGES["persons"]() == {"skipped": "person_auto_pass is off"}
    assert list(pipeline.STAGES).index("persons") > list(pipeline.STAGES).index("cluster")


# --------------------------------------------------------------------------- U.S. persons


@pytest.mark.parametrize(
    ("value", "code"),
    [
        ("Mexican", "MEX"),
        ("México", "MEX"),
        ("United States (Dominican-born)", "USA"),
        ("Mexico, Spain", "MEX"),
        ("Estadounidense", "USA"),
        ("Martian", None),
        (None, None),
    ],
)
def test_nationality_codes(value: str | None, code: str | None) -> None:
    assert us_persons.nationality_code(value) == code


def test_foreign_only() -> None:
    assert us_persons.foreign_only(["Mexican", "Mexico"])
    assert not us_persons.foreign_only(["Mexican", "American"])  # dual: a U.S. person
    assert not us_persons.foreign_only([])
    assert us_persons.foreign_only(["Peruvian"])  # any stated non-U.S. nationality is foreign
    assert not us_persons.foreign_only(["unknown"])


@pytest.mark.parametrize(
    ("value", "us", "foreign"),
    [
        ("Peruvian", False, True),
        ("Italian national", False, True),
        ("U.S. citizen", True, False),
        ("Puerto Rican", True, False),
        ("Mexico and United States", True, False),  # dual: a U.S. person
        ("United States (Dominican-born)", True, False),
        ("Estados Unidos", True, False),
        ("EE. UU.", True, False),
        ("United States of America", True, False),
        ("Mexican-American", True, False),
        ("U.S. permanent resident", True, False),  # residence makes a U.S. person too
        ("dual U.S.-Mexican", True, False),
        ("americano", True, False),
        ("Latin American", False, True),
        ("Mexico, Spain", False, True),
        ("unknown", False, False),
        ("N/A", False, False),
        ("not reported", False, False),
        (None, False, False),
    ],
)
def test_us_citizen_and_foreign_national(value: str | None, us: bool, foreign: bool) -> None:
    assert us_persons.us_citizen(value) is us
    assert us_persons.foreign_national(value) is foreign


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Carl Synthetic Doe sold rifles.", "A U.S. supplier sold rifles."),
        ("Police said Doe paid cash.", "Police said the U.S. supplier paid cash."),
        ("Doe's truck", "The U.S. supplier's truck"),
        ('Carl Synthetic Doe, alias "El Gringo", fled.', "A U.S. supplier fled."),
        ("He fled to Doe County.", "He fled to Doe County."),  # part of a place name
        ("Shots in Doe and Juárez.", "Shots in Doe and Juárez."),  # after "in": a place
        ("CARL SYNTHETIC DOE was held.", "A U.S. supplier was held."),
        ("Carl Synthetic Doé and Carl Synthetic Doe", "A U.S. supplier and a U.S. supplier"),
    ],
)
def test_describe_by_role(text: str, expected: str) -> None:
    names = {"Carl Synthetic Doe": "a U.S. supplier", "El Gringo": "a U.S. supplier",
             "Carl Synthetic Doé": "a U.S. supplier"}  # fmt: skip
    assert us_persons.describe_by_role(text, names) == expected


@pytest.mark.parametrize(
    ("text", "names", "expected"),
    [
        # A given name written before a shorter recorded name goes with it.
        ("A judge sentenced Ismael Ficticio García.", {"Ficticio García": "a U.S. leader"},
         "A judge sentenced a U.S. leader."),
        # A lower-case word before the name is never taken for a given name.
        ("Police arrested Carl Synthetic Doe.", {"Carl Synthetic Doe": "a U.S. supplier"},
         "Police arrested a U.S. supplier."),
        # One-word aliases and surnames inside a place or a hyphenated name stay.
        ("Arrested in San Luis Río Colorado.", {"Luis": "a U.S. member"},
         "Arrested in San Luis Río Colorado."),
        ("Carlos R. Pérez-Camacho was held.", {"Ana Pérez": "a U.S. member"},
         "Carlos R. Pérez-Camacho was held."),
        # Group names are not a person's name.
        ("He led Los Prueba.", {"Los Prueba": "a U.S. leader"}, "He led Los Prueba."),
        # Two mentions side by side read as one.
        ("Ana Prueba Modelo Ana Prueba Modelo was held.", {"Ana Prueba Modelo": "a U.S. member"},
         "A U.S. member was held."),
        # A list of people never becomes one person.
        ("Carl Synthetic Doe, Ana Prueba Modelo and Juan Ficticio Gil were held.",
         {"Carl Synthetic Doe": "a U.S. member", "Ana Prueba Modelo": "a U.S. supplier",
          "Juan Ficticio Gil": "a U.S. member"},
         "A U.S. member, a U.S. supplier and a U.S. member were held."),
        ("Carl Synthetic Doe, Juan Ficticio Gil were held.",
         {"Carl Synthetic Doe": "a U.S. member", "Juan Ficticio Gil": "a U.S. member"},
         "A U.S. member, a U.S. member were held."),
    ],
)  # fmt: skip
def test_describe_by_role_edge_cases(text: str, names: dict[str, str], expected: str) -> None:
    assert us_persons.describe_by_role(text, names) == expected


def test_role_phrases() -> None:
    assert us_persons.role_phrase("supplier", "American") == "a U.S. citizen supplier"
    assert us_persons.role_phrase("operator_or_technician") == "a U.S. operator"
    assert us_persons.role_phrase(None) == "a U.S. person"


def test_a_name_only_match_is_flagged_for_review_not_deleted(
    client: Any,
    seeded: Session,
    docs: list[int],  # noqa: F811
) -> None:
    """Another document's U.S. person may be a namesake: the stored identity stays, flagged."""
    extract_doc(seeded, docs[0], _person(FULL, organization=ORG))
    extract_doc(seeded, docs[1], _person(MASKED, aliases=["El Grillo"]))
    full, masked = (p.id for p in people(seeded))
    identity.merge(seeded, [masked], full)
    seeded.commit()
    extract_doc(seeded, docs[2], _person(FULL, us_nexus=True))
    assert [p.id for p in people(seeded)] == [full, masked]  # nothing deleted, nothing added
    assert us_persons.namesake_flags(seeded, [full, masked]) == {full: [docs[2]]}

    shown = client.get(f"/persons/{masked}").json()
    assert shown["namesake_review"] == [docs[2]]
    listed = {p["id"]: p for p in client.get("/persons").json()["items"]}
    assert listed[full]["namesake_review"] == [docs[2]]
    assert person_automerge.facts(seeded, identity.load(seeded)).excluded[full] == (
        "U.S.-person namesake review"
    )
    # The owner judges it a namesake: the flag goes, the record stays.
    assert client.delete(f"/persons/{full}/namesake-review").json()["namesake_review"] == []
    seeded.expire_all()
    assert us_persons.namesake_flags(seeded, [full, masked]) == {}
    assert len(people(seeded)) == 2


def test_deleting_a_flagged_record_removes_its_flag(
    client: Any,
    seeded: Session,
    docs: list[int],  # noqa: F811
) -> None:
    extract_doc(seeded, docs[0], _person(FULL, organization=ORG))
    extract_doc(seeded, docs[1], _person(FULL, us_nexus=True))
    (person,) = people(seeded)
    assert client.delete(f"/persons/{person.id}").status_code == 204
    seeded.expire_all()
    assert seeded.scalars(select(Annotation)).all() == []


def test_the_same_documents_record_is_deleted_when_re_extraction_reports_a_us_person(
    seeded: Session,
    docs: list[int],  # noqa: F811
) -> None:
    extract_doc(seeded, docs[0], _person(FULL, organization=ORG))
    (person,) = people(seeded)
    seeded.add(Label(document_id=docs[0], target_table="persons", target_id=person.id,
                     verdict="correct"))  # fmt: skip
    seeded.commit()
    extract_doc(seeded, docs[0], _person(FULL, organization=ORG, us_nexus=True))  # re-extraction
    assert people(seeded) == []  # this article's own record, and the owner's label on it
    assert seeded.scalars(select(Label)).all() == []
    assert seeded.scalars(select(Annotation)).all() == []


def test_a_foreign_national_in_us_custody_is_kept(
    seeded: Session,
    docs: list[int],  # noqa: F811
) -> None:
    extract_doc(seeded, docs[0], _person(FULL, nationality="Mexican"))
    extract_doc(seeded, docs[1], _person(FULL, us_nexus=True))  # "held in Texas"
    (person,) = people(seeded)
    assert (person.display_name, person.us_person) == (FULL, False)


def test_a_reported_us_nationality_is_never_stored_without_the_nexus_flag(
    seeded: Session,
    docs: list[int],  # noqa: F811
) -> None:
    extract_doc(seeded, docs[0], _person(FULL, nationality="United States"))  # us_nexus false
    assert people(seeded) == []


def test_an_unlisted_foreign_nationality_in_us_custody_is_kept(
    seeded: Session,
    docs: list[int],  # noqa: F811
) -> None:
    extract_doc(seeded, docs[0], _person(FULL, nationality="Peruvian", us_nexus=True))
    (person,) = people(seeded)
    assert (person.display_name, person.us_person) == (FULL, False)


def test_purge_deletes_an_unflagged_record_reporting_us_nationality(
    seeded: Session,
    docs: list[int],  # noqa: F811
) -> None:
    extract_doc(seeded, docs[0], _person(FULL, nationality="Peruvian"))
    (person,) = people(seeded)
    peruvian = seeded.scalars(
        select(PersonAttribute).where(PersonAttribute.attribute == "nationality")
    ).one()
    peruvian.value = "Peru and United States"  # a later report: dual national
    seeded.commit()
    purge = us_persons.plan(seeded)
    assert purge.records == [person.id]  # dual national: a U.S. person, flag or not


@pytest.fixture
def legacy(seeded: Session, docs: list[int]) -> dict[str, int]:  # noqa: F811
    """Records flagged under the old rule: one presumed U.S. person, one Mexican national."""
    extract_doc(seeded, docs[0], _person(FULL, role="supplier", evidence=f"{FULL} vendía armas"),
                summary_en=f"{FULL} sold rifles. Sintético was arrested.")  # fmt: skip
    event = seeded.scalars(select(Event)).one()
    event.description = f"Police arrested {FULL}."
    event.attributes = event.attributes | {"evidence": f"detuvieron a {FULL}"}
    extract_doc(seeded, docs[1], _person("Lucía Prueba Modelo", nationality="Mexican"))
    for p in people(seeded):
        p.us_person = True
    full, lucia = (p.id for p in people(seeded))
    seeded.add(Label(document_id=docs[0], target_table="persons", target_id=full,
                     verdict="correct"))  # fmt: skip
    seeded.commit()
    return {"full": full, "lucia": lucia, "doc": docs[0], "event": event.id}


def test_purge_deletes_us_persons_and_keeps_the_reporting(
    seeded: Session, legacy: dict[str, int]
) -> None:
    purge = us_persons.plan(seeded)
    assert (purge.identities, purge.records, purge.unflag) == (
        1,
        [legacy["full"]],
        [legacy["lucia"]],
    )
    assert len(purge.labels) == 1
    assert not any(FULL in (r.text or "") for r in purge.rewrites)
    seeded.rollback()  # a dry run writes nothing
    assert len(people(seeded)) == 2

    us_persons.run(apply_changes=True, session=seeded)
    seeded.commit()
    seeded.expire_all()
    assert [(p.id, p.us_person) for p in people(seeded)] == [(legacy["lucia"], False)]
    assert seeded.scalars(select(Label)).all() == []
    document = seeded.get_one(Document, legacy["doc"])
    assert document.translated_text == (
        "A U.S. supplier sold rifles. The U.S. supplier was arrested."
    )
    event = seeded.get_one(Event, legacy["event"])  # the event stays
    assert event.description == "Police arrested a U.S. supplier."
    assert event.attributes["evidence"] is None  # a quote is withheld, never edited
    assert event.attributes["us_person_described_by_role"] is True
    assert us_persons.plan(seeded).records == []  # idempotent


def test_purge_can_include_flagged_foreign_nationals(
    seeded: Session, legacy: dict[str, int]
) -> None:
    purge = us_persons.plan(seeded, keep_foreign_nationals=False)
    assert purge.records == sorted([legacy["full"], legacy["lucia"]])
    assert purge.unflag == []


def test_pipeline_step_deletes_and_merges_when_on(
    monkeypatch: pytest.MonkeyPatch, seeded: Session, legacy: dict[str, int]
) -> None:
    monkeypatch.setattr(get_settings(), "person_auto_pass", True)
    out = pipeline.STAGES["persons"]()
    assert out["us_person_records_deleted"] == 1
    assert out["auto_merged"] == 0
    seeded.expire_all()
    assert [p.id for p in people(seeded)] == [legacy["lucia"]]


def test_without_the_presumption_an_unknown_nationality_is_kept_hidden(
    monkeypatch: pytest.MonkeyPatch,
    seeded: Session,
    docs: list[int],  # noqa: F811
) -> None:
    monkeypatch.setattr(get_settings(), "us_person_presumed_from_location", False)
    extract_doc(seeded, docs[0], _person(FULL, us_nexus=True))  # "held in Texas"
    extract_doc(seeded, docs[1], _person("Lucía Prueba Modelo", us_nexus=True,
                                         nationality="American"))  # fmt: skip
    (person,) = people(seeded)  # a reported U.S. nationality is never stored
    assert (person.display_name, person.us_person) == (FULL, True)
    purge = us_persons.plan(seeded)
    assert (purge.records, purge.held) == ([], [person.id])
    assert us_persons.plan(seeded, presume=True).records == [person.id]


def test_a_surname_another_person_shares_is_left_alone() -> None:
    names = {"Ana Guzmán Prueba": "a U.S. member"}
    text = "Ana Guzmán Prueba was charged. Guzmán was extradited."
    assert us_persons.describe_by_role(text, names, keep=["Joaquín Guzmán Ficticio"]) == (
        "A U.S. member was charged. Guzmán was extradited."
    )
    assert us_persons.describe_by_role(text, names) == (
        "A U.S. member was charged. The U.S. member was extradited."
    )


def test_claim_and_other_person_quotes_naming_a_us_person_are_withheld(
    seeded: Session,
    docs: list[int],  # noqa: F811
) -> None:
    from app.db.models import Claim  # noqa: PLC0415
    from tests.test_claims import CLAIM  # noqa: PLC0415

    claim = CLAIM | {"evidence": f"según {FULL}"}
    extract_doc(
        seeded, docs[0],
        _person(FULL, us_nexus=True),
        _person("Lucía Prueba Modelo", evidence=f"Lucía Prueba Modelo trabajaba con {FULL}"),
        claims=[claim],
    )  # fmt: skip
    (lucia,) = people(seeded)
    quotes = seeded.scalars(
        select(PersonAttribute.evidence).where(PersonAttribute.person_id == lucia.id)
    )
    assert set(quotes) == {None}
    assert [c.evidence for c in seeded.scalars(select(Claim))] == [None]


def test_purge_withholds_quotes_of_people_who_stay(
    seeded: Session,
    docs: list[int],  # noqa: F811
) -> None:
    extract_doc(
        seeded, docs[0],
        _person(FULL),
        _person("Lucía Prueba Modelo", evidence=f"Lucía Prueba Modelo trabajaba con {FULL}"),
    )  # fmt: skip
    full, lucia = (p.id for p in people(seeded))
    seeded.get_one(Person, full).us_person = True
    seeded.commit()
    us_persons.run(apply_changes=True, session=seeded)
    seeded.commit()
    seeded.expire_all()
    assert [p.id for p in people(seeded)] == [lucia]
    quotes = seeded.scalars(
        select(PersonAttribute.evidence).where(PersonAttribute.person_id == lucia)
    )
    assert set(quotes) == {None}


def test_a_stale_planned_merge_is_skipped(seeded: Session, pair: tuple[int, int]) -> None:
    _, masked = pair
    made = person_automerge.plan(seeded)
    seeded.delete(seeded.get_one(Person, masked))  # re-extraction removed it meanwhile
    seeded.flush()
    assert person_automerge.apply(seeded, made) == []
