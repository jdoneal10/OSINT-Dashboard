"""Carrier evidence and claims about how drone capability spreads (extract-v14; ADR 0016 F8 and
§4). All records are synthetic."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, get_args

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import models
from app.db.models import Annotation, Claim, Document, Event
from app.enrich import extract
from tests.test_extract import GOOD, _resp, _run, make_doc

DRONE = {
    "activity": "recovery_or_seizure",
    "platform": "fpv",
    "missions": [],
    "payloads": [],
    "capabilities": [],
    "carriers": ["procurement_or_components", "procurement_or_components", "foreign_training"],
}
CLAIM = {
    "summary": "A Proceso report alleges that foreign instructors trained the cell's drone pilots.",
    "mechanism": "foreign_training",
    "claim_type": "allegation",
    "claimant": "a Proceso reporter",
    "cited_origin": "a U.S. congressional hearing",
    "specificity": "specific",
    "organization": "Jalisco New Generation Cartel",
    "evidence": "fueron entrenados por instructores extranjeros",
}


@pytest.fixture
def doc_id(seeded: Session, raw_dir: Path) -> int:
    return make_doc(seeded, raw_dir)


def _payload(**changes: Any) -> dict[str, Any]:
    payload: dict[str, Any] = json.loads(json.dumps(GOOD))
    payload["events"][0]["uxs"] = DRONE
    payload["claims"] = [CLAIM]
    payload.update(changes)
    return payload


def test_v14_categories_match_the_database() -> None:
    assert get_args(extract.UxsCarrier) == models.UXS_CARRIERS
    assert get_args(extract.ClaimMechanism) == models.CLAIM_MECHANISMS
    assert get_args(extract.ClaimType) == models.CLAIM_TYPES


def test_prompt_states_carrier_and_claim_rules() -> None:
    rules = extract.RULES
    for phrase in ("carriers, evidence of how the capability spread", "14. claims.",
                   "never turn it into an event", "never a person's name"):  # fmt: skip
        assert phrase in rules, phrase


def test_carriers_and_claims_are_stored_cited_and_graded(seeded: Session, doc_id: int) -> None:
    _run(_resp(_payload()))
    ev = seeded.scalars(select(Event)).one()
    assert ev.uxs_carriers == ["procurement_or_components", "foreign_training"]  # deduplicated
    claim = seeded.scalars(select(Claim)).one()
    assert claim.source_key == f"doc{doc_id}:c0"
    assert (claim.mechanism, claim.claim_type, claim.specificity) == (
        "foreign_training", "allegation", "specific",
    )  # fmt: skip
    assert claim.claimant == "a Proceso reporter"
    assert claim.cited_origin == "a U.S. congressional hearing"
    assert claim.reliability in "ABCDEF"
    assert 1 <= claim.credibility <= 6
    assert claim.reported_on is not None
    assert claim.actor_id is not None  # the known cartel
    assert (claim.prompt_version, claim.status) == (extract.PROMPT_VERSION, "reported")
    # A claim never becomes an event.
    assert seeded.scalar(select(func.count()).select_from(Event)) == 1


def test_a_named_claimant_is_replaced_by_a_placeholder(seeded: Session, doc_id: int) -> None:
    named = CLAIM | {"claimant": "journalist Ana Sintética Pérez", "cited_origin": None}
    _run(_resp(_payload(claims=[named])))
    claim = seeded.scalars(select(Claim)).one()
    assert claim.claimant == extract.UNNAMED_CLAIMANT
    assert "Ana" not in claim.claimant


def test_reextraction_replaces_claims_and_not_relevant_stores_none(
    seeded: Session, doc_id: int
) -> None:
    _run(_resp(_payload()))
    with seeded.begin():
        seeded.get_one(Document, doc_id).pipeline_status = "relevant"
    _run(_resp(_payload(claims=[CLAIM, CLAIM | {"mechanism": "alliance_transfer"}])))
    assert seeded.scalar(select(func.count()).select_from(Claim)) == 2
    seeded.get_one(Document, doc_id).pipeline_status = "relevant"
    seeded.commit()
    _run(_resp({**_payload(), "relevant": False, "events": [], "claims": [CLAIM]}))
    assert seeded.scalar(select(func.count()).select_from(Claim)) == 0


def test_drones_only_reextraction_queues_only_drone_documents(seeded: Session, doc_id: int) -> None:
    _run(_resp(_payload()))
    drone = seeded.get_one(Document, doc_id)
    other = Document(source_id=drone.source_id, source_key="https://full.example.org/y",
                     retrieved_at=drone.retrieved_at, title="Robo sintético",
                     original_text="TEXTO SINTÉTICO sin aeronaves.", pipeline_status="extracted",
                     prompt_version="extract-v13")  # fmt: skip
    seeded.add(other)
    with seeded.begin_nested():
        drone.prompt_version = "extract-v13"
        drone.original_text = "TEXTO SINTÉTICO. Aseguraron un dron con explosivos."
    seeded.commit()
    assert extract.mark_for_reextraction(drones_only=True) == 1
    seeded.expire_all()
    assert seeded.get_one(Document, doc_id).pipeline_status == "relevant"
    assert seeded.get_one(Document, other.id).pipeline_status == "extracted"


def test_owner_disputes_and_deletes_claims_and_reextraction_keeps_them(
    seeded: Session, doc_id: int, client: TestClient
) -> None:
    _run(_resp(_payload(claims=[CLAIM, CLAIM | {"mechanism": "alliance_transfer"}])))
    listing = client.get("/claims").json()
    assert listing["total"] == 2
    assert listing["mechanisms"] == {"foreign_training": 1, "alliance_transfer": 1}
    first = next(c for c in listing["items"] if c["mechanism"] == "foreign_training")
    assert "Jalisco" in first["organization"]  # the canonical actor name
    assert first["source"]
    assert first["reliability"]

    body = {"disputed": True, "note": "single source"}
    disputed = client.put(f"/claims/{first['id']}/dispute", json=body)
    assert disputed.status_code == 200
    assert (disputed.json()["status"], disputed.json()["dispute_note"]) == (
        "disputed", "single source",
    )  # fmt: skip
    assert client.get("/claims", params={"include_disputed": False}).json()["total"] == 1
    assert client.get("/claims", params={"mechanism": "alliance_transfer"}).json()["total"] == 1
    assert client.get("/claims", params={"mechanism": "telepathy"}).status_code == 422

    other = next(c for c in listing["items"] if c["mechanism"] == "alliance_transfer")
    assert client.delete(f"/claims/{other['id']}").status_code == 204
    assert client.delete(f"/claims/{other['id']}").status_code == 404
    # The owner's decisions mark the document hand-corrected, so re-extraction skips it.
    seeded.expire_all()
    notes = seeded.scalars(select(Annotation.body).where(Annotation.target_id == doc_id)).all()
    assert any(n.startswith(extract.CORRECTED) for n in notes)
    seeded.get_one(Document, doc_id).prompt_version = "extract-v13"
    seeded.commit()
    assert extract.mark_for_reextraction() == 0


def test_a_claim_whose_summary_names_a_person_is_not_stored(seeded: Session, doc_id: int) -> None:
    named = [
        CLAIM | {"summary": "U.S. Secretary Omar Sintético Ruiz asserted that cartels buy drones."},
        CLAIM | {"summary": "Analyst Ana Sintética Pérez alleges that a cell builds drone bombs."},
        CLAIM | {"summary": "Ana Sintética Pérez, a columnist, alleges that cartels buy drones."},
        CLAIM | {"summary": "A report alleges that foreign instructors trained drone pilots."},
    ]
    _run(_resp(_payload(claims=named)))
    (kept,) = seeded.scalars(select(Claim)).all()
    assert kept.source_key == f"doc{doc_id}:c3"


@pytest.mark.parametrize(
    ("summary", "problem"),
    [
        ("A report alleges that foreign instructors trained the cell's drone pilots.", None),
        ("A U.S. official asserts that cartels influence migrant caravans.",
         "not about unmanned systems"),
        ("A report alleges that a US drone surveillance program helped locate cartel leaders.",
         "mentions security forces"),
        ("A columnist reads drone flights from Texas as a sign of a U.S. operation against "
         "the group.", "mentions security forces"),
        ("A report alleges cartels began using drones to spot law enforcement.",
         "mentions security forces"),
    ],
)  # fmt: skip
def test_claims_stay_on_unmanned_systems_and_off_security_forces(
    summary: str, problem: str | None
) -> None:
    assert extract.claim_problem(summary, []) == problem


def test_prompt_keeps_claims_to_drones_and_off_security_forces() -> None:
    rules = extract.RULES
    for phrase in ("Only claims about drones or other unmanned systems",
                   "Never a claim about what governments, militaries, police or intelligence",
                   "Name no one in it"):  # fmt: skip
        assert phrase in rules, phrase


@pytest.mark.parametrize(
    ("text", "government"),
    [
        ("A suspect was arrested in an operation that reportedly used drone overflights.", True),
        ("The operation reportedly used U.S. intelligence and drones.", True),
        ("State police used a drone to search for a missing hiker.", True),
        ("Members of a gang attacked military officers using drones.", False),
        ("Armed men repelled the Navy operation with drones.", False),
        ("Soldiers seized two drones and 40 explosive devices from a camp.", False),
    ],
)
def test_security_force_drone_phrasings(text: str, government: bool) -> None:
    assert extract.government_drone(text) is government


def test_security_forces_drone_is_never_stored_as_uxs(seeded: Session, doc_id: int) -> None:
    """Hard rule 4 (2026-12-03): the event is kept, its drone fields are not."""
    events = [
        GOOD["events"][0] | {"description": "A cell leader was arrested in an operation that "
                             "reportedly used drones to locate him.", "uxs": DRONE},
        GOOD["events"][0] | {"description": "Gunmen attacked soldiers using explosive drones.",
                             "uxs": DRONE},
    ]  # fmt: skip
    _run(_resp(_payload(events=events, claims=[])))
    kept = {e.description: e.uxs_activity for e in seeded.scalars(select(Event))}
    assert len(kept) == 2
    assert kept["Gunmen attacked soldiers using explosive drones."] == "recovery_or_seizure"
    arrest = next(d for d in kept if d.startswith("A cell leader"))
    assert kept[arrest] is None
