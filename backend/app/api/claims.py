"""Claims about how drone capability spreads (ADR 0016 §4; IR 8 PIRs 3-5): list, dispute, delete.

A claim is what one source asserts, shown as reported with that source's Admiralty grade,
never as an event or a finding. Corroboration across documents is the owner's analysis. The
owner can dispute or delete any claim; either marks its document hand-corrected, so
re-extraction leaves the owner's decision in place.
"""

from __future__ import annotations

import datetime as dt
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.db.models import CLAIM_MECHANISMS, Actor, Claim, Document, Source
from app.db.session import get_session
from app.enrich.extract import mark_corrected

router = APIRouter(prefix="/claims", tags=["claims"])
DB = Annotated[Session, Depends(get_session)]

CAVEAT = (
    "Claims as their sources report them, not findings. Repetition is not corroboration: "
    "several articles can trace back to one origin. Confidence is the owner's to assign."
)


class ClaimOut(BaseModel):
    id: int
    document_id: int
    document_title: str | None
    source: str
    source_url: str | None
    reported_on: dt.date
    summary: str
    mechanism: str
    claim_type: str
    claimant: str
    cited_origin: str | None
    specificity: str
    organization: str | None
    evidence: str | None
    reliability: str
    credibility: int
    status: str
    dispute_note: str | None
    prompt_version: str | None


class ClaimList(BaseModel):
    total: int
    mechanisms: dict[str, int]
    items: list[ClaimOut]
    caveat: str = CAVEAT


class DisputeIn(BaseModel):
    disputed: bool
    note: str | None = Field(default=None, max_length=2000)


def _out(c: Claim, title: str | None, source: str, org: str | None) -> ClaimOut:
    return ClaimOut(
        id=c.id, document_id=c.document_id, document_title=title, source=source,
        source_url=c.source_url, reported_on=c.reported_on, summary=c.summary,
        mechanism=c.mechanism, claim_type=c.claim_type, claimant=c.claimant,
        cited_origin=c.cited_origin, specificity=c.specificity, organization=org,
        evidence=c.evidence, reliability=c.reliability, credibility=c.credibility,
        status=c.status, dispute_note=c.dispute_note, prompt_version=c.prompt_version,
    )  # fmt: skip


def _query(claim_id: int | None = None) -> Select[Claim, str | None, str, str | None]:
    stmt = (
        select(Claim, Document.title, Source.name, Actor.canonical_name)
        .join(Document, Document.id == Claim.document_id)
        .join(Source, Source.id == Claim.source_id)
        .outerjoin(Actor, Actor.id == Claim.actor_id)
    )
    return stmt.where(Claim.id == claim_id) if claim_id is not None else stmt


@router.get("", response_model=ClaimList)
def list_claims(
    session: DB,
    mechanism: Annotated[str | None, Query()] = None,
    include_disputed: bool = True,
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
) -> ClaimList:
    """Claims, newest report first; ``mechanisms`` counts the claims shown by mechanism."""
    if mechanism is not None and mechanism not in CLAIM_MECHANISMS:
        raise HTTPException(422, f"unknown mechanism: {mechanism}")
    stmt = _query()
    counts = select(Claim.mechanism, func.count()).group_by(Claim.mechanism)
    if not include_disputed:
        stmt = stmt.where(Claim.status != "disputed")
        counts = counts.where(Claim.status != "disputed")
    if mechanism:
        stmt = stmt.where(Claim.mechanism == mechanism)
    by_mechanism = {m: n for m, n in session.execute(counts)}
    total = sum(by_mechanism.values()) if mechanism is None else by_mechanism.get(mechanism, 0)
    rows = session.execute(stmt.order_by(Claim.reported_on.desc(), Claim.id.desc()).limit(limit))
    return ClaimList(
        total=total,
        mechanisms=dict(sorted(by_mechanism.items(), key=lambda kv: -kv[1])),
        items=[_out(c, title, source, org) for c, title, source, org in rows],
    )


@router.put("/{claim_id}/dispute", response_model=ClaimOut)
def set_dispute(claim_id: int, body: DisputeIn, session: DB) -> ClaimOut:
    """Owner control: mark a claim disputed (or clear it), with an optional note."""
    row = session.execute(_query(claim_id)).first()
    if row is None:
        raise HTTPException(404, "claim not found")
    claim, title, source, org = row
    claim.status = "disputed" if body.disputed else "reported"
    claim.dispute_note = body.note if body.disputed else None
    verb = "disputed" if body.disputed else "dispute cleared"
    mark_corrected(session, claim.document_id, f"claim {claim.source_key} {verb}")
    session.commit()
    return _out(claim, title, source, org)


@router.delete("/{claim_id}", status_code=204)
def delete_claim(claim_id: int, session: DB) -> Response:
    """Owner control: delete a claim; re-extraction will not bring it back."""
    claim = session.get(Claim, claim_id)
    if claim is None:
        raise HTTPException(404, "claim not found")
    mark_corrected(session, claim.document_id, f"claim {claim.source_key} deleted")
    session.delete(claim)
    session.commit()
    return Response(status_code=204)
