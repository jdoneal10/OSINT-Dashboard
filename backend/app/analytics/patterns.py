"""Emerging-pattern candidates for indications and warning (IR 7; ADR 0015).

Two local detectors, no API calls, over the priority topics the owner chose first (IRs 8 and 9):

- **Layer 1, structured firsts and shifts.** Each event's reported categories (UxS activity,
  platform, mission, payload and capability, and ladder rung 5; grid kind, theft method, what the
  power fed, facilitator and indicator) and its named criminal organizations become features.
  A feature is a candidate when it is reported for the first time in the area of interest
  (``first``), for the first time in a state (``first_in_state``), or when its **share** of the
  topic's records rises well above its baseline share (``share_shift``). Shares, not counts:
  counts track coverage and media attention.
- **Layer 2, emerging terms.** Two- and three-word phrases in the topic's records (event
  descriptions and the English text of their documents) whose rate rises against the baseline.
  Framework taxonomy terms, person names and phrases about security forces are excluded.

Every candidate needs at least ``MIN_SOURCES`` independent sources (relays of one post count once,
``app.enrich.dedupe``) and at least ``MIN_SPREAD`` distinct places or dates. Candidates are
detector output for the owner's review: never findings, and never indicators until the owner
writes one into framework §4 (hard rule 2). Security-force tactics, positions and responses are
never candidates (hard rule 4); people never are (ADR 0013).

    python -m app.analytics.patterns                     # detect as of today and store
    python -m app.analytics.patterns --as-of 2024-09-30  # backtest: print, store nothing
"""

from __future__ import annotations

import argparse
import datetime as dt
import logging
import math
import re
import sys
import unicodedata
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

import yaml
from sqlalchemy import Boolean, func, literal_column, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.analytics.priority import uxs_rung
from app.core.config import get_settings
from app.db.models import (
    Actor,
    Document,
    Event,
    PatternCandidate,
    Person,
    Source,
    actor_events,
    event_documents,
)
from app.db.session import session_factory
from app.enrich.dedupe import independent_sources

log = logging.getLogger(__name__)

MIN_SOURCES = 2  # owner decision 4 (ADR 0015)
MIN_SPREAD = 2  # distinct places or distinct dates
RECENT_DAYS = 90  # layer 1 window
BASELINE_DAYS = 365  # layer 1 baseline, just before the window
SHIFT_RATIO = 2.0  # recent share at least twice the (smoothed) baseline share
TERM_RECENT_DAYS = 30  # layer 2 window; its baseline is everything before it
TERM_RATIO = 3.0
MIN_TERM_BASELINE = 100  # older records a corpus needs before its terms are compared
MAX_TERMS_PER_TOPIC = 20
MAX_IDS = 25  # record IDs kept in a candidate's evidence
TCO_TYPES = ("tco", "faction", "armed_group")
SKIPPED_VALUES = {"unknown", "none_reported"}
RUNG_LABELS = {3: "FPV and low-level flight", 4: "Payload drops", 5: "One-way attacks",
               6: "Coordinated multi-drone operations", 7: "Relays and repeaters",
               8: "More advanced autonomy"}  # fmt: skip
TOPICS = ("uxs", "energy")


def _words(text: str) -> frozenset[str]:
    return frozenset(text.split())


# Layer 2: phrases about friendly forces never become candidates (hard rule 4), nor phrases
# about counter-drone measures (a security-force capability).
FORCE_TOKENS = _words("""
army military navy marina marines sedena semar defensa defense guard guardia national nacional
security seguridad federal federales soldier gendarmerie
police policia policias officers officer agents agentes soldiers soldados troops personnel
authorities autoridades checkpoint checkpoints patrol patrols patrullaje convoy convoys
counter anti antidrone jammer jammers jamming inhibidor inhibidores interceptor operativo
""")
STOPWORDS = _words("""
the and for with that this from into over under after before about against between during
were was are has have had been being its their his her they them there then than also not
but per via one two three four five six seven eight nine ten first second third other others
reported reportedly according report reports said says states state city town area areas
municipality municipal near around while which who whom whose what when where how all any
some several many more most least each both such only same new old year years month months
day days week weeks november october september december january february march april may june
july august monday tuesday wednesday thursday friday saturday sunday event events record
el la los las del de que por con una uno para tras fue sus se en al lo su como mas pero sin
""")
TOKEN = re.compile(r"[a-z][a-z]+")
CLAUSE_BREAK = re.compile(r"[.;:!?,()\[\]\n\"]+")


def _norm(text: str) -> str:
    folded = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in folded if not unicodedata.combining(c)).replace("-", " ")


def _phrases(text: str) -> set[str]:
    """Two- and three-word phrases, never across a sentence or clause break."""
    out: set[str] = set()
    for clause in CLAUSE_BREAK.split(_norm(text)):
        out |= _clause_phrases(TOKEN.findall(clause))
    return out


def _clause_phrases(words: list[str]) -> set[str]:
    out: set[str] = set()
    for n in (2, 3):
        for i in range(len(words) - n + 1):
            gram = words[i : i + n]
            if gram[0] in STOPWORDS or gram[-1] in STOPWORDS:
                continue
            if any(len(w) < 3 for w in gram):
                continue
            out.add(" ".join(gram))
    return out


# --------------------------------------------------------------------------- records


@dataclass
class Record:
    """One topic event with what the detectors need.

    ``corpus`` is ``news`` for events extracted from documents and ``acled`` for ACLED's
    records; layer 2 compares each corpus only with its own history, because ACLED's notes and
    news articles are written differently. ``outlets`` are the outlets a record cites: the
    document sources for news, the outlets ACLED names for its records."""

    id: int
    date: dt.date
    state: str
    place: str
    corpus: str = "acled"
    features: set[str] = field(default_factory=set)
    docs: list[tuple[int, str | None]] = field(default_factory=list)  # (source_id, url)
    document_ids: list[int] = field(default_factory=list)
    outlets: set[str] = field(default_factory=set)
    place_words: set[str] = field(default_factory=set)
    text: str = ""


def _features(ev: Event, topic: str) -> set[str]:
    out: set[str] = set()

    def add(prefix: str, values: Iterable[str | None]) -> None:
        out.update(f"{prefix}:{v}" for v in values if v and v not in SKIPPED_VALUES)

    if topic == "uxs":
        add("activity", [ev.uxs_activity])
        add("platform", [ev.uxs_platform])
        add("mission", ev.uxs_missions or [])
        add("payload", ev.uxs_payloads or [])
        add("capability", ev.uxs_capabilities or [])
        # Rungs 3, 4 and 6-8 restate a platform, payload or capability feature; only rung 5
        # (an FPV carrying explosives) is a combination no single feature shows.
        if uxs_rung(ev.uxs_platform, ev.uxs_payloads or [], ev.uxs_capabilities or []) == 5:
            out.add("rung:5")
    else:
        add("grid", [ev.grid_interaction])
        add("method", [ev.energy_method])
        add("powered", ev.energy_powered or [])
        add("facilitator", [ev.energy_facilitator])
        add("indicator", ev.energy_indicators or [])
    return out


def _topic_clause(topic: str) -> Any:
    if topic == "uxs":
        return Event.uxs_activity.is_not(None)
    return (Event.grid_interaction.is_not(None)) | (func.cardinality(Event.energy_indicators) > 0)


def state_codes(session: Session) -> dict[str, str]:
    """State name (as any source wrote it, normalized) -> admin1 code, from events that carry
    both. ACLED writes "Mexico" and "Veracruz de Ignacio de la Llave", the news extraction "State
    of Mexico" and "Veracruz"; comparing states by code keeps a naming difference from looking
    like a first."""
    out: dict[str, str] = {}
    for name, code in session.execute(
        select(Event.admin1_name, Event.admin1_code)
        .where(Event.admin1_name.is_not(None), Event.admin1_code.is_not(None))
        .distinct()
    ):
        if name and code:
            out[_norm(name)] = code
    return out


def state_names(session: Session) -> dict[str, str]:
    """admin1 code -> the name most events use for it, for labels."""
    rows = session.execute(
        select(Event.admin1_code, Event.admin1_name, func.count())
        .where(Event.admin1_code.is_not(None), Event.admin1_name.is_not(None))
        .group_by(Event.admin1_code, Event.admin1_name)
        .order_by(func.count())
    )
    # The most common name wins: rows come in ascending count order, so later ones overwrite.
    return {code: name for code, name, _ in rows if code and name}


def load_records(session: Session, topic: str, as_of: dt.date) -> list[Record]:
    """The topic's events in the area of interest up to ``as_of``, with their organizations,
    documents and the sources' own text: for news, each document's title, teaser and stored
    article text as the outlet wrote them, in its own language; for ACLED, ACLED's note. Model
    wording is left out: event descriptions are written by extraction, and
    ``documents.translated_text`` holds Haiku's English summary, not a translation."""
    events = list(
        session.scalars(
            select(Event).where(
                _topic_clause(topic), Event.in_aoi.is_(True), Event.event_date <= as_of
            )
        )
    )
    states = state_codes(session)
    records: dict[int, Record] = {}
    for ev in events:
        attrs = ev.attributes or {}
        cited = str(attrs.get("source") or "")  # ACLED: "Milenio; El Norte"
        places = [ev.admin1_name, ev.admin2_name, ev.location_name]
        records[ev.id] = Record(
            id=ev.id,
            date=ev.event_date,
            state=ev.admin1_code or states.get(_norm(ev.admin1_name or ""), ev.admin1_name or ""),
            place=ev.admin2_code or ev.admin2_name or ev.location_name or ev.admin1_name or "",
            features=_features(ev, topic),
            outlets={_norm(o).strip() for o in cited.split(";") if o.strip()},
            place_words={w for p in places if p for w in TOKEN.findall(_norm(p))},
            text=ev.description or "",  # ACLED's note; replaced below for news events
        )
    ids = list(records)
    if not ids:
        return []
    for event_id, actor_id, name in session.execute(
        select(actor_events.c.event_id, Actor.id, Actor.canonical_name)
        .join(Actor, Actor.id == actor_events.c.actor_id)
        .where(
            actor_events.c.event_id.in_(ids),
            Actor.actor_type.in_(TCO_TYPES),
            ~Actor.canonical_name.ilike("Unidentified%"),
        )
    ):
        records[event_id].features.add(f"actor:{actor_id}:{name}")
    for event_id, doc_id, sid, url, text, source_name in session.execute(
        select(
            event_documents.c.event_id,
            Document.id,
            Document.source_id,
            func.coalesce(Document.canonical_url, Document.source_url),
            func.concat_ws(
                "\n", Document.title, Document.summary, Document.original_text
            ),  # the outlet's own words; NULL parts are skipped
            Source.name,
        )
        .join(Document, Document.id == event_documents.c.document_id)
        .join(Source, Source.id == Document.source_id)
        .where(event_documents.c.event_id.in_(ids))
    ):
        rec = records[event_id]
        if rec.corpus == "acled":  # first document: a news record, text from its sources
            rec.corpus, rec.text, rec.outlets = "news", "", set()
        rec.docs.append((sid, url))
        rec.document_ids.append(doc_id)
        rec.outlets.add(_norm(source_name).strip())
        if text:
            rec.text += "\n" + text
    return sorted(records.values(), key=lambda r: (r.date, r.id))


def count_sources(records: list[Record]) -> int:
    """Independent sources behind the records. Documents that relay one original post count
    once (``app.enrich.dedupe``); each outlet ACLED cites counts once, and not again when the
    same outlet is also a document source."""
    docs = [d for r in records for d in r.docs]
    news_outlets = {o for r in records if r.corpus == "news" for o in r.outlets}
    acled_outlets = {o for r in records if r.corpus == "acled" for o in r.outlets}
    uncited = any(r.corpus == "acled" and not r.outlets for r in records)
    return (
        (independent_sources(docs, set()) if docs else 0)
        + len(acled_outlets - news_outlets)
        + (1 if uncited and not acled_outlets else 0)  # an ACLED record naming no outlet
    )


def _evidence(records: list[Record]) -> dict[str, Any]:
    """Counts the thresholds need, plus the newest record IDs."""
    newest = sorted(records, key=lambda r: (r.date, r.id), reverse=True)
    return {
        "records": len(records),
        "acled_records": sum(r.corpus == "acled" for r in records),  # ACLED attribution
        "independent_sources": count_sources(records),
        "outlets": sorted({o for r in records for o in r.outlets})[:MAX_IDS],
        "places": len({(r.state, r.place) for r in records}),
        "dates": len({r.date for r in records}),
        "first_seen": min(r.date for r in records).isoformat(),
        "last_seen": max(r.date for r in records).isoformat(),
        "event_ids": [r.id for r in newest[:MAX_IDS]],
        "document_ids": sorted({d for r in newest for d in r.document_ids})[-MAX_IDS:],
    }


def _qualifies(ev: dict[str, Any]) -> bool:
    spread = max(int(ev["places"]), int(ev["dates"]))
    return int(ev["independent_sources"]) >= MIN_SOURCES and spread >= MIN_SPREAD


# --------------------------------------------------------------------------- layer 1


@dataclass
class Candidate:
    topic: str
    kind: str
    key: str
    scope: str
    label: str
    score: float
    evidence: dict[str, Any]


def feature_label(feature: str) -> str:
    prefix, _, value = feature.partition(":")
    if prefix == "actor":
        return value.partition(":")[2]  # actor:<id>:<name>
    if prefix == "rung":
        return f"ladder rung {value} ({RUNG_LABELS.get(int(value), '')})"
    return f"{prefix} {value.replace('_', ' ')}"


def structured_candidates(
    topic: str,
    records: list[Record],
    as_of: dt.date,
    names: dict[str, str] | None = None,
) -> list[Candidate]:
    """Layer 1. ``names`` maps state codes to display names for labels."""
    names = names or {}
    start = as_of - dt.timedelta(days=RECENT_DAYS)
    base_start = start - dt.timedelta(days=BASELINE_DAYS)
    recent = [r for r in records if r.date > start]
    before = [r for r in records if r.date <= start]
    baseline = [r for r in before if r.date > base_start]
    seen_before = {f for r in before for f in r.features}
    seen_before_in = {(r.state, f) for r in before for f in r.features}
    out: list[Candidate] = []

    by_feature: dict[str, list[Record]] = defaultdict(list)
    for r in recent:
        for f in r.features:
            by_feature[f].append(r)
    for feature, recs in by_feature.items():
        label = feature_label(feature)
        if feature not in seen_before:
            ev = _evidence(recs)
            if _qualifies(ev):
                out.append(Candidate(topic, "first", feature, "", f"First reported: {label}",
                                     float(ev["independent_sources"]), ev))  # fmt: skip
        else:
            for state in sorted({r.state for r in recs if r.state}):
                if (state, feature) in seen_before_in:
                    continue
                in_state = [r for r in recs if r.state == state]
                ev = _evidence(in_state)
                if _qualifies(ev):
                    out.append(Candidate(topic, "first_in_state", feature, state,
                                         f"First reported in {names.get(state, state)}: {label}",
                                         float(ev["independent_sources"]), ev))  # fmt: skip
        # Share shift: the feature's share of the topic's records, recent against baseline.
        if not baseline or not recent:
            continue
        base_n = sum(feature in r.features for r in baseline)
        recent_share = len(recs) / len(recent)
        base_share = (base_n + 0.5) / (len(baseline) + 1)  # smoothed: never zero
        ratio = recent_share / base_share
        if ratio < SHIFT_RATIO or base_n == 0:  # a feature new to the baseline is a first
            continue
        ev = _evidence(recs) | {
            "recent_share": round(recent_share, 4),
            "baseline_share": round(base_n / len(baseline), 4),
            "recent_total": len(recent),
            "baseline_total": len(baseline),
        }
        if _qualifies(ev):
            out.append(Candidate(topic, "share_shift", feature, "",
                                 f"Rising share: {label}", round(ratio, 2), ev))  # fmt: skip
    return out


# --------------------------------------------------------------------------- layer 2


def taxonomy_terms() -> set[str]:
    """Phrases already in the owner framework's search taxonomy (§3) and the search queries:
    known, so never "emerging"."""
    root = get_settings().repo_root
    terms: set[str] = set()
    framework = root / "docs" / "framework" / "uxs-and-electricity-theft.md"
    if framework.exists():
        text = framework.read_text(encoding="utf-8")
        section = text.split("## 3.", 1)[-1].split("\n## ", 1)[0]
        for line in section.splitlines():
            if line.startswith("  - "):
                terms.update(_norm(t).strip() for t in line[4:].split(","))
    queries = get_settings().reference_dir / "search_queries.yaml"
    if queries.exists():
        for topic in yaml.safe_load(queries.read_text(encoding="utf-8")).get("topics", []):
            for t in [*topic.get("terms", []), *topic.get("proposed_terms", [])]:
                terms.add(_norm(t).strip())
    return {t for t in terms if t}


def person_tokens(session: Session) -> set[str]:
    """Name parts of every person record: a phrase containing one is never a candidate."""
    tokens: set[str] = set()
    for name in session.scalars(select(Person.display_name)):
        tokens.update(w for w in TOKEN.findall(_norm(name or "")) if len(w) >= 4)
    return tokens


def _corpus_terms(
    topic: str,
    mine: list[Record],
    start: dt.date,
    excluded: set[str],
    names: set[str],
) -> list[Candidate]:
    """Rising phrases in one corpus: its records after ``start`` against those before."""
    recent = [r for r in mine if r.date > start]
    baseline = [r for r in mine if r.date <= start]
    if not recent or len(baseline) < MIN_TERM_BASELINE:
        return []
    places = {w for r in mine for w in r.place_words}
    phrases = {r.id: _phrases(r.text) for r in mine}
    base_counts: dict[str, int] = defaultdict(int)
    for r in baseline:
        for p in phrases[r.id]:
            base_counts[p] += 1
    by_phrase: dict[str, list[Record]] = defaultdict(list)
    for r in recent:
        for p in phrases[r.id]:
            by_phrase[p].append(r)
    out: list[Candidate] = []
    for phrase, recs in by_phrase.items():
        words = set(phrase.split())
        if len(recs) < MIN_SOURCES or phrase in excluded:
            continue
        if words & FORCE_TOKENS or words & names or words & places:
            continue
        ratio = (len(recs) / len(recent)) / ((base_counts[phrase] + 0.5) / (len(baseline) + 1))
        ev = _evidence(recs)
        if ratio < TERM_RATIO or not _qualifies(ev):
            continue
        ev |= {
            "corpus": mine[0].corpus,
            "recent_records": len(recs),
            "baseline_records": base_counts[phrase],
            "recent_total": len(recent),
            "baseline_total": len(baseline),
        }
        score = round(ratio * math.log1p(int(ev["independent_sources"])), 2)
        out.append(Candidate(topic, "emerging_term", f"term:{phrase}", "",
                             f'Emerging phrase: "{phrase}"', score, ev))  # fmt: skip
    return out


def term_candidates(
    topic: str,
    records: list[Record],
    as_of: dt.date,
    *,
    known: set[str],
    names: set[str],
) -> list[Candidate]:
    """Layer 2. Each corpus is compared only with its own history; a corpus with fewer than
    ``MIN_TERM_BASELINE`` older records yields nothing yet, since its rates would only reflect
    how young it is."""
    start = as_of - dt.timedelta(days=TERM_RECENT_DAYS)
    out: list[Candidate] = []
    for corpus in ("news", "acled"):
        mine = [r for r in records if r.corpus == corpus]
        if mine:
            out += _corpus_terms(topic, mine, start, known, names)
    # A longer phrase on the same records says the same as its parts: keep the longest.
    out.sort(key=lambda c: (-len(c.key), -c.score))
    kept: list[Candidate] = []
    for c in out:
        ids = set(c.evidence["event_ids"])
        phrase = c.key.removeprefix("term:")
        if any(phrase in k.key and set(k.evidence["event_ids"]) == ids for k in kept):
            continue
        kept.append(c)
    kept.sort(key=lambda c: -c.score)
    return kept[:MAX_TERMS_PER_TOPIC]


def baseline_status(records: list[Record], as_of: dt.date) -> dict[str, dict[str, int]]:
    """Per corpus: older records available as layer 2's baseline, and how many it needs."""
    start = as_of - dt.timedelta(days=TERM_RECENT_DAYS)
    return {
        corpus: {
            "baseline": sum(r.corpus == corpus and r.date <= start for r in records),
            "recent": sum(r.corpus == corpus and r.date > start for r in records),
            "needed": MIN_TERM_BASELINE,
        }
        for corpus in ("news", "acled")
    }


# --------------------------------------------------------------------------- runs


def detect(session: Session, as_of: dt.date, topics: Iterable[str] = TOPICS) -> list[Candidate]:
    known = taxonomy_terms()
    people = person_tokens(session)
    labels = state_names(session)
    out: list[Candidate] = []
    for topic in topics:
        records = load_records(session, topic, as_of)
        out += structured_candidates(topic, records, as_of, labels)
        out += term_candidates(topic, records, as_of, known=known, names=people)
    return out


def store(session: Session, candidates: list[Candidate], as_of: dt.date) -> dict[str, int]:
    """Upsert this run's candidates; those not found again are marked inactive. The owner's
    ``status`` is never touched."""
    seen: list[int] = []
    new = 0
    for c in candidates:
        base = insert(PatternCandidate).values(
            topic=c.topic, kind=c.kind, key=c.key[:200], scope=c.scope, label=c.label,
            score=c.score, evidence=c.evidence, as_of=as_of, active=True, status="new",
        )  # fmt: skip
        stmt = base.on_conflict_do_update(
            constraint="uq_pattern_candidates_identity",
            set_={
                "label": base.excluded.label,
                "score": base.excluded.score,
                "evidence": base.excluded.evidence,
                "as_of": base.excluded.as_of,
                "active": True,
                "last_detected_at": func.now(),
                "updated_at": func.now(),
            },
        ).returning(PatternCandidate.id, literal_column("(xmax = 0)", Boolean))
        cid, inserted = session.execute(stmt).one()
        seen.append(cid)
        new += bool(inserted)
    stale = session.execute(
        update(PatternCandidate)
        .where(PatternCandidate.active.is_(True), PatternCandidate.id.not_in(seen or [-1]))
        .values(active=False, updated_at=func.now())
    )
    return {"active": len(seen), "new": new, "retired": int(getattr(stale, "rowcount", 0) or 0)}


def run(as_of: dt.date | None = None) -> dict[str, int]:
    as_of = as_of or dt.datetime.now(dt.UTC).date()
    with session_factory()() as session, session.begin():
        counts = store(session, detect(session, as_of), as_of)
    log.info("pattern candidates as of %s: %s", as_of, counts)
    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.analytics.patterns", description=__doc__)
    parser.add_argument(
        "--as-of",
        type=dt.date.fromisoformat,
        help="backtest: detect as of this date and print, storing nothing",
    )
    parser.add_argument("--topic", choices=TOPICS, action="append")
    args = parser.parse_args(argv)
    if args.as_of is None:
        print(run())
        return 0
    with session_factory()() as session:
        candidates = detect(session, args.as_of, args.topic or TOPICS)
    for c in sorted(candidates, key=lambda c: (c.topic, c.kind, -c.score)):
        ev = c.evidence
        print(
            f"{c.topic:6} {c.kind:15} {c.score:7.2f}  {c.label}  "
            f"[{ev['records']} rec, {ev['independent_sources']} src, {ev['places']} places, "
            f"{ev['first_seen']}..{ev['last_seen']}]"
        )
    print(f"{len(candidates)} candidate(s) as of {args.as_of}; nothing stored")
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    sys.exit(main())
