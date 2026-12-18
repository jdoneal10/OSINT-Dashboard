from __future__ import annotations

import datetime as dt
import json
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import (
    Annotation,
    ClusterAssessment,
    Document,
    Event,
    EventCluster,
    LLMQuarantine,
    Source,
    event_documents,
)
from app.enrich import admiralty, analyze, dedupe, pipeline
from app.enrich.llm.client import Gateway

NOW = dt.datetime.now(dt.UTC)
TEXT = (
    "Un enfrentamiento entre dos grupos armados en la colonia centro dejó varios muertos y "
    "heridos, informaron autoridades estatales, que desplegaron un operativo en la zona tras "
    "reportes de disparos durante la madrugada del martes en el municipio. " * 3
)


def _source(session: Session, slug: str, grade: str) -> int:
    src = Source(slug=slug, name=slug.title(), source_type="rss", reliability=grade)
    session.add(src)
    session.flush()
    return src.id


def _doc(session: Session, sid: int, key: str, text: str = TEXT, status: str = "new") -> int:
    doc = Document(
        source_id=sid, source_key=key, retrieved_at=NOW, published_at=NOW, title=key,
        original_text=text, translated_text=f"Summary of {key}", pipeline_status=status,
    )  # fmt: skip
    session.add(doc)
    session.flush()
    return doc.id


def _event(
    session: Session, sid: int, doc_id: int | None, key: str, lon: float, lat: float,
    fatalities: int | None = 3, etype: str = "Battles", day: int = 10,
    precision: int | None = None, admin2: str = "25006",
) -> int:  # fmt: skip
    ev = Event(
        source_id=sid, source_key=key, retrieved_at=NOW, event_date=dt.date(2026, 11, day),
        event_type=etype, fatalities=fatalities, admin1_code="MX-SIN", admin2_code=admin2,
        geom=func.ST_GeogFromText(f"SRID=4326;POINT({lon} {lat})"), geo_precision=precision,
    )  # fmt: skip
    session.add(ev)
    session.flush()
    if doc_id is not None:
        session.execute(event_documents.insert().values(event_id=ev.id, document_id=doc_id))
    return ev.id


# --------------------------------------------------------------------------- documents


def test_simhash_distance() -> None:
    a = dedupe.simhash(TEXT)
    b = dedupe.simhash(TEXT.replace("martes", "miércoles", 1))
    c = dedupe.simhash("Resultados de la liga de fútbol y el clima del fin de semana. " * 6)
    assert dedupe.hamming(a, b) <= dedupe.SIMHASH_BITS
    assert dedupe.hamming(a, c) > 10


def test_syndicated_copy_marked_duplicate(seeded: Session) -> None:
    s1, s2 = _source(seeded, "out-a", "B"), _source(seeded, "out-b", "B")
    first = _doc(seeded, s1, "a")
    copy = _doc(seeded, s2, "b")
    other = _doc(seeded, s2, "c", text="Completely different story about elections. " * 10)
    assert dedupe.mark_duplicates(seeded) == 1
    assert seeded.get_one(Document, copy).duplicate_of_id == first
    assert seeded.get_one(Document, copy).pipeline_status == "skipped"
    assert seeded.get_one(Document, other).duplicate_of_id is None


# --------------------------------------------------------------------------- clusters


def test_clustering_counts_independent_sources_and_conflicts(seeded: Session) -> None:
    s1, s2 = _source(seeded, "out-a", "A"), _source(seeded, "out-b", "B")
    e1 = _event(seeded, s1, _doc(seeded, s1, "a"), "a:e0", -107.39, 24.80, fatalities=3)
    e2 = _event(seeded, s2, _doc(seeded, s2, "b"), "b:e0", -107.35, 24.79, fatalities=4,
                etype="Violence against civilians", day=11)  # fmt: skip
    far = _event(seeded, s2, _doc(seeded, s2, "c"), "c:e0", -106.40, 23.20)  # ~200 km away
    acled = seeded.scalars(select(Source.id).where(Source.slug == "acled")).one()
    acled_ev = _event(seeded, acled, None, "MEX-1", -107.39, 24.80)
    counts = dedupe.cluster_events(seeded)
    assert counts == {"new": 2, "joined": 1, "acled": 0}  # news events lack municipal precision
    c = seeded.get_one(Event, e1).cluster_id
    assert seeded.get_one(Event, e2).cluster_id == c
    assert seeded.get_one(Event, far).cluster_id not in (None, c)
    assert seeded.get_one(Event, acled_ev).cluster_id is None  # ACLED never clustered
    cluster = seeded.get_one(EventCluster, c)
    assert (cluster.n_events, cluster.n_documents, cluster.n_independent_sources) == (2, 2, 2)
    assert cluster.reliability == "A"
    assert cluster.conflicts["fatalities"] == [3, 4]
    assert (cluster.first_date, cluster.last_date) == (dt.date(2026, 11, 10), dt.date(2026, 11, 11))


# --------------------------------------------------------------------------- ACLED (ADR 0006)

TODAY = dt.date(2026, 11, 20)


def _acled_id(session: Session) -> int:
    return session.scalars(select(Source.id).where(Source.slug == "acled")).one()


def _acled_scene(session: Session) -> dict[str, int]:
    """A municipal-precision news report plus three ACLED candidates."""
    s1 = _source(session, "out-a", "C")
    acled = _acled_id(session)
    ids = {"doc": _doc(session, s1, "a")}
    ids["news"] = _event(session, s1, ids["doc"], "a:e0", -107.39, 24.80, fatalities=3,
                         precision=2)  # fmt: skip
    ids["match"] = _event(session, acled, None, "MEX-1", -107.40, 24.81, fatalities=4, day=11)
    ids["other_mun"] = _event(session, acled, None, "MEX-2", -107.39, 24.80, admin2="25012")
    ids["too_late"] = _event(session, acled, None, "MEX-3", -107.39, 24.80, day=13)
    ids["wrong_type"] = _event(session, acled, None, "MEX-4", -107.39, 24.80, etype="Protests")
    return ids


def test_acled_event_corroborates_matching_cluster(seeded: Session) -> None:
    ids = _acled_scene(seeded)
    assert dedupe.cluster_events(seeded, TODAY)["acled"] == 1
    admiralty.score_clusters(seeded)
    cid = seeded.get_one(Event, ids["news"]).cluster_id
    assert seeded.get_one(Event, ids["match"]).cluster_id == cid
    for k in ("other_mun", "too_late", "wrong_type"):
        assert seeded.get_one(Event, ids[k]).cluster_id is None
    cluster = seeded.get_one(EventCluster, cid)
    # One outlet (C) + ACLED (B): two independent sources, best reliability B.
    assert (cluster.n_events, cluster.n_documents, cluster.n_independent_sources) == (2, 1, 2)
    assert cluster.reliability == "B"
    assert cluster.conflicts["fatalities"] == [3, 4]  # ACLED disagreement feeds Sonnet
    assert seeded.get_one(Event, ids["match"]).credibility is None  # ACLED row untouched
    assert dedupe.attach_acled(seeded, TODAY) == 0  # one ACLED event per cluster


def test_acled_matching_requires_consent_and_recency(
    seeded: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ids = _acled_scene(seeded)
    monkeypatch.setattr(get_settings(), "acled_llm_consent", False)
    assert dedupe.cluster_events(seeded, TODAY)["acled"] == 0
    assert dedupe.attach_acled(seeded, dt.date(2028, 6, 1)) == 0  # outside the look-back
    assert seeded.get_one(Event, ids["match"]).cluster_id is None


def test_acled_never_keeps_a_cluster_alive(seeded: Session) -> None:
    ids = _acled_scene(seeded)
    dedupe.cluster_events(seeded, TODAY)
    cid = seeded.get_one(Event, ids["news"]).cluster_id
    seeded.execute(delete(Event).where(Event.id == ids["news"]))  # re-extraction
    dedupe.cluster_events(seeded, TODAY)
    assert seeded.get(EventCluster, cid) is None
    assert seeded.get_one(Event, ids["match"]).cluster_id is None


def test_analysis_includes_and_cites_acled(seeded: Session) -> None:
    ids = _acled_scene(seeded)
    dedupe.cluster_events(seeded, TODAY)
    seeded.commit()
    payload = _assessment([ids["doc"]]) | {"cited_acled_event_ids": [ids["match"]]}
    fake = _sonnet(payload)
    assert analyze.run_analyze(gateway=Gateway(fake)) == {
        "assessed": 1,
        "quarantined": 0,
        "split": 0,
    }
    prompt = fake.requests[0]["messages"][0]["content"]
    assert f"[acled event {ids['match']}]" in prompt
    assert seeded.scalars(select(ClusterAssessment)).one().cited_event_ids == [ids["match"]]


def test_invented_acled_citation_is_quarantined(seeded: Session) -> None:
    ids = _acled_scene(seeded)
    dedupe.cluster_events(seeded, TODAY)
    seeded.commit()
    payload = _assessment([ids["doc"]]) | {"cited_acled_event_ids": [ids["other_mun"]]}
    assert analyze.run_analyze(gateway=Gateway(_sonnet(payload))) == {
        "assessed": 0,
        "quarantined": 1,
        "split": 0,
    }


def test_reextraction_prunes_and_invalidates_clusters(seeded: Session) -> None:
    cid, docs = _conflicted_cluster(seeded)
    seeded.add(ClusterAssessment(cluster_id=cid, judgment="old", cited_document_ids=docs))
    seeded.commit()
    # Re-extraction of one document deletes its event: the cluster shrinks, assessment drops.
    seeded.execute(delete(Event).where(Event.source_key == "b:e0"))
    dedupe.cluster_events(seeded)
    assert seeded.get_one(EventCluster, cid).n_events == 1
    assert seeded.scalar(select(func.count()).select_from(ClusterAssessment)) == 0
    # ...and when the last event goes, the cluster goes.
    seeded.execute(delete(Event).where(Event.source_key == "a:e0"))
    dedupe.cluster_events(seeded)
    assert seeded.get(EventCluster, cid) is None


@pytest.mark.parametrize(
    ("n", "grade", "conflicted", "expected"),
    [(3, "B", False, 1), (3, "B", True, 3), (2, "C", False, 2), (2, "A", True, 3),
     (1, "A", False, 2), (1, "B", False, 3), (1, "C", False, 4), (1, "E", False, 6),
     (0, None, False, 6)],
)  # fmt: skip
def test_admiralty_credibility(n: int, grade: str | None, conflicted: bool, expected: int) -> None:
    assert admiralty.credibility(n, grade, conflicted) == expected


def test_scores_propagate_to_events(seeded: Session) -> None:
    s1 = _source(seeded, "out-a", "B")
    e1 = _event(seeded, s1, _doc(seeded, s1, "a"), "a:e0", -107.39, 24.80)
    dedupe.cluster_events(seeded)
    admiralty.score_clusters(seeded)
    ev = seeded.get_one(Event, e1)
    assert (ev.credibility, str(ev.confidence)) == (3, "0.600")


# --------------------------------------------------------------------------- Sonnet


def _sonnet(payload: dict[str, Any]) -> Any:
    reply = SimpleNamespace(
        content=[SimpleNamespace(type="text", text=json.dumps(payload))],
        stop_reason="end_turn", stop_details=None, model="claude-sonnet-5-5",
        usage=SimpleNamespace(input_tokens=1500, output_tokens=300,
                              cache_creation_input_tokens=0, cache_read_input_tokens=0),
        _request_id="req_s",
    )  # fmt: skip
    fake = SimpleNamespace(requests=[])
    fake.beta = SimpleNamespace(
        messages=SimpleNamespace(create=lambda **kw: fake.requests.append(kw) or reply)
    )
    return fake


def _conflicted_cluster(session: Session) -> tuple[int, list[int]]:
    s1, s2 = _source(session, "out-a", "A"), _source(session, "out-b", "B")
    d1, d2 = _doc(session, s1, "a"), _doc(session, s2, "b")
    _event(session, s1, d1, "a:e0", -107.39, 24.80, fatalities=3)
    _event(session, s2, d2, "b:e0", -107.38, 24.80, fatalities=5)
    dedupe.cluster_events(session)
    session.commit()
    cid = session.scalars(select(EventCluster.id)).one()
    return cid, [d1, d2]


def _assessment(cited: list[int]) -> dict[str, Any]:
    return {
        "same_incident": True,
        "judgment": "We assess it is likely that one clash occurred; counts differ.",
        "likelihood": "likely",
        "analytic_confidence": "moderate",
        "resolved": {"fatalities": 3, "municipality": "Culiacán", "event_type": "Battles"},
        "cited_document_ids": cited,
        "cited_acled_event_ids": [],
        "incidents": [],
    }


def test_analysis_stores_cited_assessment(seeded: Session) -> None:
    cid, docs = _conflicted_cluster(seeded)
    fake = _sonnet(_assessment(docs))
    assert analyze.run_analyze(gateway=Gateway(fake)) == {
        "assessed": 1,
        "quarantined": 0,
        "split": 0,
    }
    a = seeded.scalars(select(ClusterAssessment)).one()
    assert (a.cluster_id, a.likelihood, a.analytic_confidence) == (cid, "likely", "moderate")
    assert a.cited_document_ids == docs
    assert "[document" in fake.requests[0]["messages"][0]["content"]
    assert analyze.run_analyze(gateway=Gateway(fake)) == {
        "assessed": 0,
        "quarantined": 0,
        "split": 0,
    }


def test_invented_citation_is_quarantined(seeded: Session) -> None:
    _conflicted_cluster(seeded)
    out = analyze.run_analyze(gateway=Gateway(_sonnet(_assessment([999_999]))))
    assert out == {"assessed": 0, "quarantined": 1, "split": 0}
    q = seeded.scalars(select(LLMQuarantine).where(LLMQuarantine.stage == "analyze")).one()
    assert "999999" in (q.error or "")


def test_a_valid_retry_resolves_the_clusters_quarantine(seeded: Session) -> None:
    _, docs = _conflicted_cluster(seeded)
    analyze.run_analyze(gateway=Gateway(_sonnet(_assessment([999_999]))))
    out = analyze.run_analyze(gateway=Gateway(_sonnet(_assessment(docs))))
    assert out == {"assessed": 1, "quarantined": 0, "split": 0}
    seeded.expire_all()
    q = seeded.scalars(select(LLMQuarantine).where(LLMQuarantine.stage == "analyze")).one()
    assert q.resolved


def test_a_cluster_quarantined_three_times_waits_for_the_owner(seeded: Session) -> None:
    _conflicted_cluster(seeded)
    bad = _sonnet(_assessment([999_999]))
    for _ in range(analyze.MAX_QUARANTINES):
        assert analyze.run_analyze(gateway=Gateway(bad)) == {
            "assessed": 0,
            "quarantined": 1,
            "split": 0,
        }
    calls = len(bad.requests)
    assert analyze.run_analyze(gateway=Gateway(bad)) == {
        "assessed": 0,
        "quarantined": 0,
        "split": 0,
    }
    assert len(bad.requests) == calls  # no further Sonnet call
    # The owner resolving an entry lets the cluster run again.
    seeded.expire_all()
    first = seeded.scalars(select(LLMQuarantine).order_by(LLMQuarantine.id)).first()
    assert first is not None
    first.resolved = True
    seeded.commit()
    assert analyze.run_analyze(gateway=Gateway(bad)) == {
        "assessed": 0,
        "quarantined": 1,
        "split": 0,
    }


# --------------------------------------------------------------------------- pipeline


def test_pipeline_skips_unavailable_ollama(
    seeded: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "ollama_url", "http://127.0.0.1:9")  # nothing listens
    s1 = _source(seeded, "out-a", "B")
    _doc(seeded, s1, "a")
    seeded.commit()
    results = pipeline.run_pipeline(["dedupe", "filter", "cluster"])
    assert "skipped" in results["filter"]
    assert results["cluster"] == {"new": 0, "joined": 0, "acled": 0, "scored": 0}


def test_owner_merges_a_split_incident(seeded: Session) -> None:
    sid = _source(seeded, "merge-test", "B")
    a, b = _doc(seeded, sid, "a", status="extracted"), _doc(seeded, sid, "b", status="extracted")
    _event(seeded, sid, a, "a", -107.39, 24.80, day=10)
    _event(seeded, sid, b, "b", -105.0, 22.0, day=14)  # far apart in place and time
    dedupe.cluster_events(seeded)
    keep, drop = sorted(set(seeded.scalars(select(Event.cluster_id))))
    assert dedupe.merge_clusters(seeded, keep, drop) == 1
    seeded.commit()
    assert seeded.get(EventCluster, drop) is None
    merged = seeded.get_one(EventCluster, keep)
    assert (merged.n_events, merged.n_documents) == (2, 2)
    assert dedupe.cluster_events(seeded)  # a later clustering pass leaves the merge alone
    assert set(seeded.scalars(select(Event.cluster_id))) == {keep}
    notes = seeded.scalars(select(Annotation.body).where(Annotation.target_id == b))
    assert any(n.startswith("Hand-corrected:") for n in notes)
    with pytest.raises(ValueError, match="cannot merge"):
        dedupe.merge_clusters(seeded, keep, keep)


# --------------------------------------------------------------------------- splitting (ADR 0022)


def _mixed_cluster(session: Session) -> tuple[int, list[int], list[int]]:
    """Two reports a few km and a day apart that clustering joined: cluster, docs, events."""
    s1, s2 = _source(session, "out-a", "A"), _source(session, "out-b", "B")
    d1, d2 = _doc(session, s1, "a"), _doc(session, s2, "b")
    e1 = _event(session, s1, d1, "a:e0", -107.39, 24.80, fatalities=3)
    e2 = _event(session, s2, d2, "b:e0", -107.38, 24.80, fatalities=0, day=11)
    dedupe.cluster_events(session)
    session.commit()
    cid = session.scalars(select(EventCluster.id)).one()
    return cid, [d1, d2], [e1, e2]


def _split(docs: list[int], groups: list[list[int]]) -> dict[str, Any]:
    return _assessment(docs) | {
        "same_incident": False,
        "incidents": [
            {"event_ids": g, "acled_event_ids": [], "label": f"incident {i}"}
            for i, g in enumerate(groups)
        ],
    }


def test_reports_days_apart_are_a_dates_conflict(seeded: Session) -> None:
    sid = _source(seeded, "out-a", "B")
    _event(seeded, sid, _doc(seeded, sid, "a"), "a:e0", -107.39, 24.80, day=10)
    _event(seeded, sid, _doc(seeded, sid, "b"), "b:e0", -107.38, 24.80, day=11)
    dedupe.cluster_events(seeded)
    assert "dates" not in seeded.scalars(select(EventCluster)).one().conflicts
    # A later pass chains the next day onto the cluster's grown date range.
    _event(seeded, sid, _doc(seeded, sid, "c"), "c:e0", -107.38, 24.80, day=12)
    dedupe.cluster_events(seeded)
    cluster = seeded.scalars(select(EventCluster)).one()
    assert cluster.conflicts["dates"] == ["2026-11-10", "2026-11-12"]


def test_analysis_splits_a_cluster_of_two_incidents(seeded: Session) -> None:
    cid, docs, (e1, e2) = _mixed_cluster(seeded)
    fake = _sonnet(_split(docs, [[e1], [e2]]))
    out = analyze.run_analyze(gateway=Gateway(fake))
    assert out == {"assessed": 1, "quarantined": 0, "split": 1}
    assert f"event {e1}]" in fake.requests[0]["messages"][0]["content"]
    seeded.expire_all()
    assert seeded.get_one(Event, e1).cluster_id == cid
    new = seeded.get_one(Event, e2).cluster_id
    assert new not in (None, cid)
    assert seeded.get_one(EventCluster, cid).n_events == 1
    assert seeded.get_one(EventCluster, new).n_events == 1
    # The assessment is about the first incident, so it stays with the cluster that kept it.
    assert seeded.scalars(select(ClusterAssessment.cluster_id)).all() == [cid]
    note = seeded.scalars(
        select(Annotation.body).where(Annotation.target_table == "event_clusters")
    ).one()
    assert f"[{new}]" in note
    assert "incident 1" in note
    assert dedupe.cluster_events(seeded)["joined"] == 0  # clustering leaves the split alone


def test_a_left_out_event_stays_with_the_first_incident(seeded: Session) -> None:
    cid, docs, (e1, e2) = _mixed_cluster(seeded)
    sid = seeded.scalars(select(Source.id).where(Source.slug == "out-a")).one()
    e3 = _event(seeded, sid, _doc(seeded, sid, "c"), "c:e0", -107.39, 24.80, day=10)
    dedupe.cluster_events(seeded)
    seeded.commit()
    analyze.run_analyze(gateway=Gateway(_sonnet(_split(docs, [[e1], [e2]]))))
    seeded.expire_all()
    assert seeded.get_one(Event, e3).cluster_id == cid


@pytest.mark.parametrize("bad", ["unknown", "twice"])
def test_an_invalid_incident_list_is_quarantined(seeded: Session, bad: str) -> None:
    cid, docs, (e1, e2) = _mixed_cluster(seeded)
    groups = [[e1], [999_999]] if bad == "unknown" else [[e1, e2], [e2]]
    out = analyze.run_analyze(gateway=Gateway(_sonnet(_split(docs, groups))))
    assert out == {"assessed": 0, "quarantined": 1, "split": 0}
    seeded.expire_all()
    assert seeded.get_one(Event, e2).cluster_id == cid


def test_an_owner_merged_cluster_is_never_split(seeded: Session) -> None:
    sid = _source(seeded, "merge-test", "B")
    a, b = _doc(seeded, sid, "a", status="extracted"), _doc(seeded, sid, "b", status="extracted")
    e1 = _event(seeded, sid, a, "a", -107.39, 24.80, day=10, fatalities=3)
    e2 = _event(seeded, sid, b, "b", -105.0, 22.0, day=14, fatalities=5)
    dedupe.cluster_events(seeded)
    keep, drop = sorted(set(seeded.scalars(select(Event.cluster_id))))
    dedupe.merge_clusters(seeded, keep, drop)
    seeded.commit()
    out = analyze.run_analyze(gateway=Gateway(_sonnet(_split([a, b], [[e1], [e2]]))))
    assert out == {"assessed": 1, "quarantined": 0, "split": 0}
    seeded.expire_all()
    assert {seeded.get_one(Event, e).cluster_id for e in (e1, e2)} == {keep}


def test_an_answer_for_a_cluster_that_changed_meanwhile_is_dropped(seeded: Session) -> None:
    cid, docs, (e1, e2) = _mixed_cluster(seeded)
    fake = _sonnet(_split(docs, [[e1], [e2]]))

    def moved_meanwhile(**kw: Any) -> Any:
        # Another run splits the cluster while this one waits for the model.
        seeded.execute(update(Event).where(Event.id == e2).values(cluster_id=None))
        seeded.commit()
        fake.requests.append(kw)
        return reply

    reply = fake.beta.messages.create()
    fake.requests.clear()
    fake.beta.messages.create = moved_meanwhile
    out = analyze.run_analyze(gateway=Gateway(fake))
    assert out == {"assessed": 0, "quarantined": 0, "split": 0}
    assert seeded.scalars(select(ClusterAssessment)).all() == []
    assert seeded.get_one(Event, e1).cluster_id == cid
