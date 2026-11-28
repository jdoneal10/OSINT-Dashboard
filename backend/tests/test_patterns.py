"""Emerging-pattern candidates (ADR 0015): firsts, firsts in a state, share shifts and emerging
phrases, with the independent-source and spread thresholds and the exclusions. All records are
synthetic."""

from __future__ import annotations

import datetime as dt
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analytics import patterns
from app.analytics.patterns import Record, count_sources, structured_candidates, term_candidates
from app.db.models import Document, Event, PatternCandidate, Source, event_documents

AS_OF = dt.date(2026, 11, 28)
RECENT = AS_OF - dt.timedelta(days=10)
OLD = AS_OF - dt.timedelta(days=200)
NOW = dt.datetime(2026, 11, 28, tzinfo=dt.UTC)


def rec(
    i: int,
    day: dt.date,
    *features: str,
    state: str = "MX-MIC",
    place: str = "16001",
    outlets: tuple[str, ...] = ("outlet a",),
    corpus: str = "acled",
    text: str = "",
    docs: list[tuple[int, str | None]] | None = None,
) -> Record:
    return Record(
        id=i,
        date=day,
        state=state,
        place=place,
        corpus=corpus,
        features=set(features),
        docs=docs or [],
        outlets=set(outlets),
        place_words={"apatzingan"},
        text=text,
    )


def kinds(cands: list[patterns.Candidate]) -> set[tuple[str, str, str]]:
    return {(c.kind, c.key, c.scope) for c in cands}


# --------------------------------------------------------------------------- sources


def test_acled_cited_outlets_count_as_sources_and_relays_count_once() -> None:
    two_outlets = [
        rec(1, RECENT, outlets=("milenio",)),
        rec(2, RECENT, outlets=("el norte", "milenio")),
    ]
    assert count_sources(two_outlets) == 2
    # An outlet seen both in ACLED's citation and as a document source counts once.
    news = rec(3, RECENT, outlets=("milenio",), corpus="news", docs=[(7, "https://a.example/1")])
    assert count_sources([rec(4, RECENT, outlets=("milenio",)), news]) == 1
    # Two documents relaying one X post count once (app.enrich.dedupe).
    post = "https://x.com/someone/status/1"
    relays = [
        rec(5, RECENT, corpus="news", outlets=("pix",), docs=[(8, post)]),
        rec(6, RECENT, corpus="news", outlets=("dataminr",), docs=[(9, post)]),
    ]
    assert count_sources(relays) == 1


# --------------------------------------------------------------------------- layer 1


def test_a_first_needs_two_sources_and_spread() -> None:
    history = [rec(i, OLD, "platform:suas_multirotor") for i in range(5)]
    one_source = [*history, rec(10, RECENT, "platform:fpv"), rec(11, RECENT, "platform:fpv")]
    assert not kinds(structured_candidates("uxs", one_source, AS_OF))  # one outlet only
    two = [
        *history,
        rec(10, RECENT, "platform:fpv", outlets=("outlet a",)),
        rec(11, RECENT - dt.timedelta(days=3), "platform:fpv", outlets=("outlet b",)),
    ]
    (c,) = structured_candidates("uxs", two, AS_OF)
    assert (c.kind, c.key, c.label) == ("first", "platform:fpv", "First reported: platform fpv")
    assert c.evidence["independent_sources"] == 2
    assert c.evidence["event_ids"] == [10, 11]


def test_first_in_a_state_compares_states_by_code() -> None:
    history = [rec(1, OLD, "grid:theft", state="MX-PUE", outlets=("x",))]
    recent = [
        rec(2, RECENT, "grid:theft", state="MX-SIN", place="25006", outlets=("a",)),
        rec(3, RECENT, "grid:theft", state="MX-SIN", place="25012", outlets=("b",)),
        rec(4, RECENT, "grid:theft", state="MX-PUE", place="21001", outlets=("c",)),
        rec(5, RECENT, "grid:theft", state="MX-PUE", place="21002", outlets=("d",)),
    ]
    found = kinds(structured_candidates("energy", history + recent, AS_OF, {"MX-SIN": "Sinaloa"}))
    assert ("first_in_state", "grid:theft", "MX-SIN") in found
    assert not any(scope == "MX-PUE" for _, _, scope in found)  # seen there before


def test_a_rising_share_is_flagged_but_a_steady_one_is_not() -> None:
    base_day = AS_OF - dt.timedelta(days=150)
    baseline = [
        rec(i, base_day, "mission:attack", *(["mission:surveillance"] if i < 2 else []))
        for i in range(20)
    ]
    recent = [
        rec(100, RECENT, "mission:surveillance", outlets=("a",), place="1"),
        rec(101, RECENT, "mission:surveillance", outlets=("b",), place="2"),
        rec(102, RECENT, "mission:surveillance", outlets=("c",), place="3"),
        rec(103, RECENT, "mission:attack", outlets=("d",)),
    ]
    cands = {c.key: c for c in structured_candidates("uxs", baseline + recent, AS_OF)}
    shift = cands["mission:surveillance"]
    assert shift.kind == "share_shift"
    assert (shift.evidence["baseline_share"], shift.evidence["recent_share"]) == (0.1, 0.75)
    assert "mission:attack" not in cands  # 100% -> 25%: falling


# --------------------------------------------------------------------------- layer 2


@pytest.fixture
def small_baseline(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(patterns, "MIN_TERM_BASELINE", 5)


def _phrase_records(recent_text: str, n_recent: int = 3) -> list[Record]:
    old = [
        rec(i, OLD, corpus="news", outlets=(f"o{i}",), docs=[(i, f"https://o{i}.example/a")],
            text="Gunmen attacked a ranch with rifles.")
        for i in range(6)
    ]  # fmt: skip
    new = [
        rec(100 + i, RECENT - dt.timedelta(days=i), corpus="news", place=str(i),
            outlets=(f"n{i}",), docs=[(100 + i, f"https://n{i}.example/b")], text=recent_text)
        for i in range(n_recent)
    ]  # fmt: skip
    return old + new


def test_a_rising_phrase_is_a_candidate(small_baseline: None) -> None:
    records = _phrase_records("Officials found a fiber optic drone in the hills.")
    found = {c.key for c in term_candidates("uxs", records, AS_OF, known=set(), names=set())}
    assert "term:fiber optic drone" in found
    assert "term:fiber optic" not in found  # same records as the longer phrase


@pytest.mark.parametrize(
    ("text", "excluded"),
    [
        ("The National Guard convoy was ambushed.", "national guard convoy"),  # rule 4
        ("Anti drone jammers were installed.", "anti drone jammers"),  # rule 4
        ("Juanito Perezoso was detained.", "juanito perezoso"),  # a person's name
        ("Clashes near Apatzingan Michoacan today.", "apatzingan michoacan"),  # a place
        ("A granja de criptomonedas was raided.", "granja criptomonedas"),  # taxonomy
    ],
)
def test_excluded_phrases(small_baseline: None, text: str, excluded: str) -> None:
    records = _phrase_records(text)
    found = {
        c.key
        for c in term_candidates(
            "uxs", records, AS_OF, known={"granja criptomonedas"}, names={"perezoso"}
        )
    }
    assert f"term:{excluded}" not in found


def test_phrases_never_cross_a_sentence_break() -> None:
    assert "injured fatalities" not in patterns._phrases("Two were injured. Fatalities: 3.")


def test_a_young_corpus_yields_no_phrases() -> None:
    records = _phrase_records("Officials found a fiber optic drone in the hills.")
    assert term_candidates("uxs", records, AS_OF, known=set(), names=set()) == []
    status = patterns.baseline_status(records, AS_OF)
    assert status["news"] == {"baseline": 6, "recent": 3, "needed": patterns.MIN_TERM_BASELINE}


# --------------------------------------------------------------------------- store and API


def _event(session: Session, sid: int, key: str, day: dt.date, **kw: Any) -> int:
    ev = Event(source_id=sid, source_key=key, retrieved_at=NOW, event_date=day,
               event_type="Explosions/Remote violence", in_aoi=True, prompt_version="test",
               **kw)  # fmt: skip
    session.add(ev)
    session.flush()
    return ev.id


def test_run_stores_candidates_keeps_the_owners_status_and_retires_stale_ones(
    seeded: Session, client: TestClient
) -> None:
    acled = seeded.scalars(select(Source.id).where(Source.slug == "acled")).one()
    press = Source(slug="synthetic-press", name="Synthetic Press", source_type="rss",
                   reliability="B")  # fmt: skip
    seeded.add(press)
    seeded.flush()
    for i in range(3):
        _event(seeded, acled, f"OLD{i}", OLD, uxs_activity="employment",
               uxs_platform="suas_multirotor", admin1_code="MX-MIC",
               attributes={"source": "Milenio"})  # fmt: skip
    _event(seeded, acled, "NEW1", RECENT, uxs_activity="employment", uxs_platform="fpv",
           admin1_code="MX-MIC", admin2_code="16001",
           attributes={"source": "El Norte; Milenio"})  # fmt: skip
    news = _event(seeded, press.id, "doc1:e0", RECENT - dt.timedelta(days=2),
                  uxs_activity="employment", uxs_platform="fpv", admin1_code="MX-MIC",
                  admin2_code="16002")  # fmt: skip
    doc = Document(source_id=press.id, source_key="d1", retrieved_at=NOW,
                   canonical_url="https://press.example/fpv", title="Aseguran dron FPV",
                   original_text="Elementos aseguraron un dron FPV sintético.",
                   translated_text="Haiku summary: an FPV drone was seized.",
                   pipeline_status="extracted")  # fmt: skip
    seeded.add(doc)
    seeded.flush()
    seeded.execute(event_documents.insert().values(event_id=news, document_id=doc.id))
    seeded.commit()

    # Layer 2 reads the outlet's own words, never the model's summary or description.
    news_rec = next(r for r in patterns.load_records(seeded, "uxs", AS_OF) if r.id == news)
    assert news_rec.corpus == "news"
    assert "Aseguran dron FPV" in news_rec.text
    assert "aseguraron un dron FPV" in news_rec.text
    assert "Haiku summary" not in news_rec.text

    assert patterns.run(AS_OF) == {"active": 1, "new": 1, "retired": 0}
    cand = seeded.scalars(select(PatternCandidate)).one()
    assert (cand.kind, cand.key, cand.status) == ("first", "platform:fpv", "new")
    assert cand.evidence["independent_sources"] == 3  # El Norte, Milenio, Synthetic Press
    assert cand.evidence["acled_records"] == 1
    assert cand.evidence["document_ids"] == [doc.id]

    cand.status = "watch"  # the owner's call, never overwritten by the detector
    seeded.commit()
    assert patterns.run(AS_OF) == {"active": 1, "new": 0, "retired": 0}
    seeded.expire_all()
    assert seeded.get_one(PatternCandidate, cand.id).status == "watch"

    body = client.get("/patterns/candidates").json()
    (item,) = body["items"]
    assert item["label"] == "First reported: platform fpv"
    assert body["acled_events"] == 1
    assert "Candidates, not findings" in body["caveat"]
    assert body["term_baselines"]["uxs"]["acled"]["needed"] == patterns.MIN_TERM_BASELINE

    # Months later the feature is no longer new: the candidate is retired, not deleted.
    assert patterns.run(AS_OF + dt.timedelta(days=200))["retired"] == 1
    assert client.get("/patterns/candidates").json()["items"] == []
    inactive = client.get("/patterns/candidates", params={"include_inactive": True}).json()
    assert inactive["items"][0]["active"] is False
