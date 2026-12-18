"""Sonnet analytic layer: corroboration judgments for clusters with conflicting reports.

Only clusters whose member reports disagree (fatalities, municipality, event type, or dates
two or more days apart) are escalated, newest first, capped per run. Inputs are the
cluster's news-derived events with their documents' English summaries, plus the matched
ACLED event when one is attached (ACLED's written consent, ADR 0006). Everything is
declared as provenance to the gateway.

Output uses ICD 203 estimative language. Every judgment must cite document or ACLED event ids
that were actually provided; an assessment citing anything else is quarantined, not stored.

When the reports describe several incidents, the model also says which news events belong to
which incident, and the cluster is split on that (ADR 0022): the first incident keeps the
cluster, the others get new clusters, and the analysis re-runs on each part that still has a
conflict. A cluster the owner merged is never split.

A quarantined cluster is tried again on later passes, up to ``MAX_QUARANTINES`` open
quarantine entries; after that it waits for the owner, who resolves an entry to let it run
again. A valid assessment resolves the cluster's open analyze entries.
"""

from __future__ import annotations

import logging
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.db.models import (
    ClusterAssessment,
    Document,
    Event,
    EventCluster,
    LLMQuarantine,
    Source,
    event_documents,
)
from app.db.session import session_factory
from app.enrich.dedupe import owner_merged, split_cluster
from app.enrich.llm.client import BudgetPausedError, Gateway, Provenance
from app.enrich.llm.pricing import SONNET
from app.ingest.publication import published_day

log = logging.getLogger(__name__)

# v2: ACLED events as corroborating records (ADR 0006); v3: incidents, for splitting (ADR 0022)
PROMPT_VERSION = "analyze-v3"
MAX_QUARANTINES = 3  # open analyze quarantine entries before a cluster waits for the owner
ICD203 = Literal[
    "almost no chance",
    "very unlikely",
    "unlikely",
    "roughly even chance",
    "likely",
    "very likely",
    "almost certain",
]

SYSTEM = """You are an all-source analyst writing short corroboration judgments for an \
UNCLASSIFIED open-source dashboard on transnational criminal organizations in Mexico, \
Central America and the U.S. border. You receive several reports that appear to describe the \
same incident but disagree on some details.

Write in ICD 203 style:
- Use estimative language ("we assess", "likely", "almost certain") and pick the matching \
likelihood term exactly from: almost no chance, very unlikely, unlikely, roughly even chance, \
likely, very likely, almost certain.
- State analytic confidence (low, moderate, high) separately from likelihood, based on \
source quality, independence and corroboration.
- Distinguish what the reports say from your judgment. Note when sources are official \
claims, and when apparent agreement could come from one shared origin.
- Some clusters include an [acled event N] record: ACLED (Armed Conflict Location & Event \
Data) codes events from public reporting after review. Treat it as corroboration from a \
curated dataset, but it may draw on the same articles as the news reports, so agreement \
with them is not fully independent.
- Cite the document ids and ACLED event ids that support each judgment, using only ids \
given in the input; cite at least one document.
- Never name individual people; refer to roles.
- Keep "judgment" under 120 words.
- The reports were grouped by place and date only, so they may describe several separate \
incidents. Each report line is labeled with its news event id. If they describe one \
incident, set same_incident true and leave incidents empty. If not, set same_incident false \
and list the incidents: each gives the news event ids that describe it, the ACLED event ids \
that describe it, and a label under 15 words with no names. Put every news event id in \
exactly one incident, and list first the incident most reports describe. Write the judgment \
and resolved fields about that first incident."""


class Resolved(BaseModel):
    fatalities: int | None = Field(ge=0, description="Best-supported count, or null")
    municipality: str | None = Field(description="Best-supported municipality, or null")
    event_type: str | None


class IncidentOut(BaseModel):
    event_ids: list[int] = Field(min_length=1, description="News event ids in this incident")
    acled_event_ids: list[int] = Field(description="ACLED event ids in this incident, if any")
    label: str = Field(description="What happened, under 15 words, no names")


class AssessmentOut(BaseModel):
    same_incident: bool = Field(description="Do the reports describe one incident?")
    incidents: list[IncidentOut] = Field(
        description="When same_incident is false: every incident, the main one first"
    )
    judgment: str
    likelihood: ICD203
    analytic_confidence: Literal["low", "moderate", "high"]
    resolved: Resolved
    cited_document_ids: list[int] = Field(min_length=1)
    cited_acled_event_ids: list[int] = Field(description="ACLED event ids cited, if any")


def build_input(
    session: Session, cluster: EventCluster
) -> tuple[str, list[int], list[int], list[int]]:
    """Prompt text, document ids, all event ids, and ACLED event ids for a cluster."""
    events = list(
        session.scalars(select(Event).where(Event.cluster_id == cluster.id).order_by(Event.id))
    )
    lines = [f"CLUSTER {cluster.id}: conflicting fields {sorted(cluster.conflicts)}", ""]
    doc_ids: list[int] = []
    acled_ids: list[int] = []
    acled = session.scalar(select(Source.id).where(Source.slug == "acled"))
    for ev in events:
        if ev.source_id == acled:
            acled_ids.append(ev.id)
            attrs = ev.attributes or {}
            actors = ", ".join(
                a for a in (attrs.get("actor1"), attrs.get("actor2")) if isinstance(a, str) and a
            )
            lines.append(
                f"[acled event {ev.id}] ACLED (reliability B), event {ev.source_key}\n"
                f"  coded: type={ev.event_type}; sub_type={ev.sub_event_type}; "
                f"date={ev.event_date}; fatalities={ev.fatalities}; place={ev.location_name}, "
                f"{ev.admin2_name}, {ev.admin1_name}; actors={actors or 'unknown'}\n"
                f"  notes: {ev.description or ''}"
            )
            continue
        docs = session.execute(
            select(Document, Source.name, Source.slug, Source.reliability)
            .join(event_documents, event_documents.c.document_id == Document.id)
            .join(Source, Source.id == Document.source_id)
            .where(event_documents.c.event_id == ev.id)
        ).all()
        for doc, src_name, slug, grade in docs:
            if doc.id not in doc_ids:
                doc_ids.append(doc.id)
            lines.append(
                f"[document {doc.id}, event {ev.id}] {src_name} (reliability {grade}), published "
                f"{published_day(doc, slug) if doc.published_at else 'unknown'}\n"
                f"  reported: type={ev.event_type}; date={ev.event_date}; "
                f"fatalities={ev.fatalities}; place={ev.location_name}, {ev.admin2_name}, "
                f"{ev.admin1_name}\n  summary: {doc.translated_text or doc.title or ''}"
            )
    return "\n".join(lines), doc_ids, [e.id for e in events], acled_ids


def _changed(session: Session, cid: int, event_ids: list[int]) -> bool:
    members = set(session.scalars(select(Event.id).where(Event.cluster_id == cid)))
    assessed = session.scalar(
        select(func.count()).where(
            ClusterAssessment.cluster_id == cid, ClusterAssessment.prompt_version == PROMPT_VERSION
        )
    )
    return members != set(event_ids) or bool(assessed)


def incident_groups(
    out: AssessmentOut, event_ids: list[int], acled_ids: list[int]
) -> tuple[list[list[int]], str]:
    """Event-id groups to split on, and a validation problem ("" if none).

    Nothing to split when the reports are one incident or the model gives fewer than two
    incidents. Ids outside the input, or an id in two incidents, invalidate the answer; a
    news event the model left out stays with the first incident."""
    if out.same_incident or len(out.incidents) < 2:
        return [], ""
    listed = [e for inc in out.incidents for e in (*inc.event_ids, *inc.acled_event_ids)]
    unknown = sorted(set(listed) - set(event_ids))
    if unknown:
        return [], f"incident ids not in input: {unknown}"
    if len(listed) != len(set(listed)):
        return [], "an event id is in two incidents"
    if any(e in acled_ids for inc in out.incidents for e in inc.event_ids) or any(
        e not in acled_ids for inc in out.incidents for e in inc.acled_event_ids
    ):
        return [], "news and ACLED event ids swapped"
    groups = [[*inc.event_ids, *inc.acled_event_ids] for inc in out.incidents]
    missing = [e for e in event_ids if e not in listed and e not in acled_ids]
    groups[0].extend(missing)
    return groups, ""


def needs_analysis(session: Session, limit: int, *, oldest_first: bool = False) -> list[int]:
    assessed = select(ClusterAssessment.cluster_id).where(
        ClusterAssessment.prompt_version == PROMPT_VERSION
    )
    held = (
        select(LLMQuarantine.cluster_id)
        .where(
            LLMQuarantine.stage == "analyze",
            LLMQuarantine.cluster_id.is_not(None),
            LLMQuarantine.resolved.is_(False),
        )
        .group_by(LLMQuarantine.cluster_id)
        .having(func.count() >= MAX_QUARANTINES)
    )
    return list(
        session.scalars(
            select(EventCluster.id)
            .where(
                EventCluster.conflicts != {},
                EventCluster.id.not_in(assessed),
                EventCluster.id.not_in(held),
            )
            .order_by(
                EventCluster.last_date.asc() if oldest_first else EventCluster.last_date.desc()
            )
            .limit(limit)
        )
    )


def run_analyze(
    limit: int = 20, gateway: Gateway | None = None, *, oldest_first: bool = False
) -> dict[str, int]:
    """Assess up to ``limit`` conflicted clusters. ``oldest_first`` is for a backlog run by
    hand while the pipeline works newest first."""
    gateway = gateway or Gateway()
    counts = {"assessed": 0, "quarantined": 0, "split": 0}
    with session_factory()() as session:
        ids = needs_analysis(session, limit, oldest_first=oldest_first)
    for cid in ids:
        with session_factory()() as session:
            cluster = session.get_one(EventCluster, cid)
            user, doc_ids, event_ids, acled_ids = build_input(session, cluster)
        if not doc_ids:
            continue
        try:
            result = gateway.call(
                stage="analyze",
                model=SONNET,
                prompt_version=PROMPT_VERSION,
                system=SYSTEM,
                user=user,
                output_model=AssessmentOut,
                provenance=Provenance(
                    document_ids=tuple(doc_ids), event_ids=tuple(event_ids), cluster_id=cid
                ),
                max_tokens=4000,
                effort="medium",
            )
        except BudgetPausedError:
            log.warning("budget paused; stopping analysis")
            break
        with session_factory()() as session, session.begin():
            if _changed(session, cid, event_ids):
                # Another run assessed or split the cluster meanwhile; the answer is stale.
                log.info("cluster %d changed during analysis; answer not stored", cid)
                continue
            out = result.parsed
            problems: list[str] = []
            groups: list[list[int]] = []
            if out is not None:
                bad_cites = sorted(
                    (set(out.cited_document_ids) - set(doc_ids))
                    | (set(out.cited_acled_event_ids) - set(acled_ids))
                )
                if bad_cites:
                    problems.append(f"cited ids not in input: {bad_cites}")
                groups, bad_groups = incident_groups(out, event_ids, acled_ids)
                if bad_groups:
                    problems.append(bad_groups)
            if not result.ok or out is None or problems:
                if out is not None and problems:
                    session.add(
                        LLMQuarantine(
                            stage="analyze",
                            cluster_id=cid,
                            document_id=doc_ids[0],
                            model=SONNET,
                            prompt_version=PROMPT_VERSION,
                            reason="validation",
                            error="; ".join(problems),
                            raw_output=out.model_dump_json(),
                        )
                    )
                counts["quarantined"] += 1
                continue
            if groups and not owner_merged(session, cid):
                labels = "; ".join(f"({i}) {inc.label}" for i, inc in enumerate(out.incidents, 1))
                if split_cluster(session, cid, groups, why=f"{PROMPT_VERSION}: {labels}"):
                    counts["split"] += 1
            session.add(
                ClusterAssessment(
                    cluster_id=cid,
                    judgment=out.judgment,
                    likelihood=out.likelihood,
                    analytic_confidence=out.analytic_confidence,
                    resolved=out.resolved.model_dump() | {"same_incident": out.same_incident},
                    cited_document_ids=out.cited_document_ids,
                    cited_event_ids=out.cited_acled_event_ids,
                    llm_model=SONNET,
                    prompt_version=PROMPT_VERSION,
                    llm_input_tokens=result.input_tokens,
                    llm_output_tokens=result.output_tokens,
                )
            )
            session.execute(
                update(LLMQuarantine)
                .where(
                    LLMQuarantine.stage == "analyze",
                    LLMQuarantine.cluster_id == cid,
                    LLMQuarantine.resolved.is_(False),
                )
                .values(resolved=True)
            )
            counts["assessed"] += 1
    log.info("analysis: %s", counts)
    return counts
