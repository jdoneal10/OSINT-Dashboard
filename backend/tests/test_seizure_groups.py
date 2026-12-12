"""Seizure records that report the same seizure are grouped (ADR 0017). All records are
synthetic."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    Annotation,
    Document,
    Event,
    EventCluster,
    Seizure,
    Source,
    event_documents,
    seizure_documents,
)
from app.enrich import seizure_groups as sg
from app.enrich.seizure_groups import Doc, Item

NOW = dt.datetime(2026, 12, 4, tzinfo=dt.UTC)
DAY = dt.date(2026, 12, 2)


def _item(
    i: int, doc: int, fam: str, unit: str, qty: str, day: int = 0, state: str = "MX-MIC"
) -> Item:
    return Item(i, doc, DAY + dt.timedelta(days=day), fam, unit, Decimal(qty), state)


@pytest.mark.parametrize(
    ("substance", "fam"),
    [("contraband fuel", "fuel"), ("contraband <hydrocarbon mixture>", "fuel"),
     ("Cocaína", "cocaine"), ("crystal methamphetamine", "methamphetamine"),
     ("AR-15 rifles", "firearms"), ("explosive devices for drones", "explosives"),
     ("contraband Cessna aircraft", "aircraft"), ("drones", "drones"),
     ("monetary instruments", "instruments"), ("pagarés", "instruments"), ("cash", "cash")],
)  # fmt: skip
def test_families(substance: str, fam: str) -> None:
    assert sg.family(substance) == fam


def test_one_distinctive_item_a_day_apart_is_enough() -> None:
    a = Doc(1, [_item(1, 1, "cocaine", "kg", "2942")])
    b = Doc(2, [_item(2, 2, "cocaine", "kg", "2976", day=1)])  # 1.1% apart
    assert sg.same_seizure(a, b, shared_cluster=False)


def test_small_common_lots_never_link_on_their_own() -> None:
    a = Doc(1, [_item(1, 1, "firearms", "units", "1"), _item(2, 1, "magazines", "units", "2")])
    b = Doc(2, [_item(3, 2, "firearms", "units", "1"), _item(4, 2, "magazines", "units", "2")])
    assert not sg.same_seizure(a, b, shared_cluster=False)
    # The same two items do link when the documents' events share a cluster.
    assert len(sg.same_seizure(a, b, shared_cluster=True)) == 2


def test_a_document_recalling_an_older_seizure_still_matches_its_new_one() -> None:
    """A court story names an earlier seizure too: its first date is months back."""
    court = Doc(1, [_item(1, 1, "cocaine", "kg", "900", day=-75),
                    _item(2, 1, "cocaine", "kg", "400")])  # fmt: skip
    arrest = Doc(2, [_item(3, 2, "cocaine", "kg", "400", day=1)])
    assert sg.same_seizure(court, arrest, shared_cluster=False) == [
        (court.items[1], arrest.items[0])
    ]
    assert sg.same_seizure(arrest, court, shared_cluster=False)


def test_a_roundup_never_joins_items_from_another_state() -> None:
    """A government roundup covers many states: only items in one state can be one seizure,
    unless the two reports are already one incident (a border town placed either side)."""
    roundup = Doc(1, [_item(1, 1, "cocaine", "kg", "400", state="MX-SIN"),
                      _item(2, 1, "firearms", "units", "1", state="MX-VER")])  # fmt: skip
    local = Doc(2, [_item(3, 2, "cocaine", "kg", "400", state="MX-SIN"),
                    _item(4, 2, "firearms", "units", "1", state="MX-SIN")])  # fmt: skip
    assert sg.same_seizure(roundup, local, shared_cluster=False) == [
        (roundup.items[0], local.items[0])
    ]
    assert len(sg.same_seizure(roundup, local, shared_cluster=True)) == 2
    # A roundup of three or more states never crosses a state line, even in one cluster.
    roundup.items.append(_item(5, 1, "marijuana", "kg", "50", state="MX-GRO"))
    assert len(sg.same_seizure(roundup, local, shared_cluster=True)) == 1


def test_cash_in_two_stated_currencies_never_links() -> None:
    def cash(i: int, currency: str | None) -> Doc:
        item = _item(i, i, "cash", "units", "150000")
        item.currency = currency
        return Doc(i, [item])

    assert not sg.same_seizure(cash(1, "USD"), cash(2, "MXN"), shared_cluster=False)
    assert sg.same_seizure(cash(1, "USD"), cash(2, "USD"), shared_cluster=False)
    assert sg.same_seizure(cash(1, "USD"), cash(2, None), shared_cluster=False)


def test_other_state_other_week_or_other_quantity_never_link() -> None:
    a = Doc(1, [_item(1, 1, "cocaine", "kg", "400")])
    assert not sg.same_seizure(
        a, Doc(2, [_item(2, 2, "cocaine", "kg", "400", state="MX-CHP")]), True
    )
    assert not sg.same_seizure(a, Doc(3, [_item(3, 3, "cocaine", "kg", "400", day=3)]), True)
    assert not sg.same_seizure(a, Doc(4, [_item(4, 4, "cocaine", "kg", "450")]), True)
    # A distinctive item two days apart needs a shared cluster.
    far = Doc(5, [_item(5, 5, "cocaine", "kg", "400", day=2)])
    assert not sg.same_seizure(a, far, False)
    assert sg.same_seizure(a, far, True)


def _chem(i: int, doc: int, chem: str, unit: str, qty: str, day: int = 0) -> Item:
    item = _item(i, doc, "precursor", unit, qty, day, state="MX-SIN")
    item.chem = chem
    return item


def test_an_official_follow_up_days_later_links_on_several_distinctive_items() -> None:
    press = Doc(1, [_chem(1, 1, "hydrochloric acid", "l", "30600"),
                    _chem(2, 1, "toluene", "l", "13200")])  # fmt: skip
    fgr = Doc(2, [_chem(3, 2, "hydrochloric acid", "l", "30599.995", day=3),
                  _chem(4, 2, "toluene", "l", "13199.995", day=3)])  # fmt: skip
    assert len(sg.same_seizure(press, fgr, shared_cluster=False)) == 2
    # One distinctive item is not enough that far apart, nor is any match past a week.
    one = Doc(3, [_chem(5, 3, "hydrochloric acid", "l", "30600", day=3)])
    assert not sg.same_seizure(press, one, shared_cluster=True)
    late = Doc(4, [_chem(6, 4, "hydrochloric acid", "l", "30600", day=8),
                   _chem(7, 4, "toluene", "l", "13200", day=8)])  # fmt: skip
    assert not sg.same_seizure(press, late, shared_cluster=True)


def test_named_chemicals_must_agree_across_languages() -> None:
    assert sg.same_chemical("ácido acético glacial", "glacial acetic acid")
    assert sg.same_chemical("N-Methyl Formamide", "N-metilformamida")
    assert sg.same_chemical("sodium hydroxide, acetone", "caustic soda")
    assert sg.same_chemical(None, "toluene")
    assert not sg.same_chemical("toluene", "methanol")
    assert not sg.same_chemical("N,N-dimethylformamide", "methanol")  # no stray "n" key
    a = Doc(1, [_chem(1, 1, "toluene", "l", "13200")])
    b = Doc(2, [_chem(2, 2, "methanol", "l", "13400")])  # quantities within tolerance
    assert not sg.same_seizure(a, b, shared_cluster=True)


# --------------------------------------------------------------------------- database


def _doc(session: Session, key: str) -> int:
    sid = session.scalars(select(Source.id).where(Source.slug == "dataminr")).one()
    doc = Document(source_id=sid, source_key=f"https://example.org/{key}", retrieved_at=NOW,
                   title=f"Synthetic {key}", pipeline_status="extracted")  # fmt: skip
    session.add(doc)
    session.flush()
    return doc.id


def _seizure(session: Session, doc_id: int, substance: str, qty: str, unit: str,
             day: int = 0, state: str = "MX-MIC") -> int:  # fmt: skip
    sid = session.scalars(select(Source.id).where(Source.slug == "dataminr")).one()
    sz = Seizure(source_id=sid, source_key=f"doc{doc_id}:s{substance}{qty}", retrieved_at=NOW,
                 seizure_date=DAY + dt.timedelta(days=day), substance=substance,
                 quantity=Decimal(qty), unit=unit, admin1_code=state)  # fmt: skip
    session.add(sz)
    session.flush()
    session.execute(seizure_documents.insert().values(seizure_id=sz.id, document_id=doc_id))
    return sz.id


def test_grouping_marks_duplicates_and_keeps_every_record(seeded: Session) -> None:
    d1, d2, d3, d4 = (_doc(seeded, k) for k in ("a", "b", "c", "d"))
    first = _seizure(seeded, d1, "cocaine", "2942", "kg")
    second = _seizure(seeded, d2, "cocaine", "2976", "kg")
    third = _seizure(seeded, d3, "presunta cocaína", "2942", "kg", day=1)
    other = _seizure(seeded, d4, "firearms", "1", "units")  # an unrelated small seizure
    seeded.commit()
    out = sg.group_seizures(seeded)
    assert (out["duplicates"], out["groups"]) == (2, 1)
    seeded.expire_all()
    dup = {s.id: s.duplicate_of_id for s in seeded.scalars(select(Seizure))}
    assert dup == {first: None, second: first, third: first, other: None}
    assert sg.group_seizures(seeded) == out  # idempotent


def test_two_items_of_one_document_are_never_grouped_together(seeded: Session) -> None:
    d1, d2 = _doc(seeded, "a"), _doc(seeded, "b")
    a1 = _seizure(seeded, d1, "cocaine", "500", "kg")
    a2 = _seizure(seeded, d1, "cocaine", "505", "kg")  # a second lot in the same report
    b1 = _seizure(seeded, d2, "cocaine", "500", "kg")
    seeded.commit()
    sg.group_seizures(seeded)
    seeded.expire_all()
    dup = {s.id: s.duplicate_of_id for s in seeded.scalars(select(Seizure))}
    assert dup[a2] is None  # never a duplicate of its own document's lot
    assert dup[b1] == a1


def test_shared_cluster_links_common_lots(seeded: Session) -> None:
    d1, d2 = _doc(seeded, "a"), _doc(seeded, "b")
    for d in (d1, d2):
        _seizure(seeded, d, "firearms", "1", "units")
        _seizure(seeded, d, "magazines", "2", "units")
    cluster = EventCluster(first_date=DAY, last_date=DAY, event_type="Strategic developments")
    seeded.add(cluster)
    seeded.flush()
    sid = seeded.scalars(select(Source.id).where(Source.slug == "dataminr")).one()
    for i, d in enumerate((d1, d2)):
        ev = Event(source_id=sid, source_key=f"ev{i}", retrieved_at=NOW, event_date=DAY,
                   event_type="Strategic developments", cluster_id=cluster.id)  # fmt: skip
        seeded.add(ev)
        seeded.flush()
        seeded.execute(event_documents.insert().values(event_id=ev.id, document_id=d))
    seeded.commit()
    assert sg.group_seizures(seeded)["duplicates"] == 2


def test_document_page_shows_how_many_documents_report_the_seizure(
    seeded: Session, client: TestClient
) -> None:
    d1, d2 = _doc(seeded, "a"), _doc(seeded, "b")
    first = _seizure(seeded, d1, "contraband fuel", "171800", "l", state="MX-COA")
    _seizure(seeded, d2, "contraband <hydrocarbon mixture>", "171800", "l", state="MX-COA")
    seeded.commit()
    sg.group_seizures(seeded)
    seeded.commit()
    seizure = client.get(f"/documents/{d2}").json()["seizures"][0]
    assert (seizure["duplicate_of_id"], seizure["reports"]) == (first, 2)
    assert client.get(f"/documents/{d1}").json()["seizures"][0]["duplicate_of_id"] is None


def test_owner_link_joins_a_total_to_its_itemized_report(seeded: Session) -> None:
    whole, parts = _doc(seeded, "total"), _doc(seeded, "itemized")
    total = _seizure(seeded, whole, "precursor chemicals", "468000", "kg")
    acid = _seizure(seeded, parts, "precursor chemicals", "169728", "kg")
    citric = _seizure(seeded, parts, "precursor chemicals", "27108", "kg")
    seeded.commit()
    assert sg.group_seizures(seeded)["duplicates"] == 0  # no item matches the total

    sg.link_same(seeded, total, acid, "the announced total of the same shipment")
    seeded.commit()
    for _ in range(2):  # the link is re-applied on every regroup
        sg.group_seizures(seeded)
        seeded.commit()
        seeded.expire_all()
        dup = {s.id: s.duplicate_of_id for s in seeded.scalars(select(Seizure))}
        assert dup == {total: acid, acid: None, citric: None}
    notes = seeded.scalars(select(Annotation.body).where(Annotation.target_table == "documents"))
    assert sum(n.startswith("Hand-corrected:") for n in notes) == 2  # kept from re-extraction
    with pytest.raises(ValueError, match="no seizure"):
        sg.link_same(seeded, total, 999_999, "missing")
