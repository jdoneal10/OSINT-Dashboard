"""Automatic merges of person records that are one person with moderate or high confidence
(ADR 0013 amendment 3).

A merge is a link (``app.enrich.identity``): nothing moves. Every claim keeps its record,
citation and Admiralty grade, and each link records ``decided_by="auto"``, its confidence,
the criteria met and the record it matched. The owner can undo any link from the person's
page or split it here; undoing an automatic merge also records "not the same person", so no
later pass redoes it.

Criteria, compared over everything each identity's records report:

- names: ``same full name`` (the same match key: three or more name words, no nickname and
  no "N"); ``names agree`` (one name holds the other, two or more name words, neither
  masked, and it includes a word past the fuller name's first two: "Óscar Jiménez" and "Óscar
  Enrique Jiménez Tapia"); ``partial name agrees`` (a masked "José N", a single given name, or
  the leading words only: "José Antonio" may be two given names); ``name is the other's
  nickname``;
- context: ``same alias``; ``same organization``; ``same incident`` (linked to events in one
  event cluster); ``same place within 3 days``; ``reported within 14 days``;
- conflicts: ``different organizations`` and ``different nationalities`` (each side reports
  one and they share none); ``different full names``.

Confidence:

- high: the same full name with a shared alias, organization, incident or place; or names
  that agree with a shared alias and the same organization, incident or place;
- moderate: the same full name alone; names that agree with a shared alias, or with the same
  organization and the same incident or place; a partial name or a nickname with a shared
  alias, the same organization, and the same incident, place or fortnight;
- low: any other match, and any pair with a conflict. Low pairs stay on the review page.

Never merged automatically: disputed records, U.S. persons, records flagged for U.S.-person
namesake review (``app.enrich.us_persons.flag_namesake``), records the owner marked "not
the same person" or whose merge the owner undid, two records named separately in one
article, and any group whose members are not all compatible (a chain A~B~C never joins two
people that conflict).

    python -m app.enrich.person_automerge              # dry run: what would merge, and why
    python -m app.enrich.person_automerge --apply      # merge
    python -m app.enrich.person_automerge log          # automatic merges in force
    python -m app.enrich.person_automerge split ID     # owner: undo merge ID, keep apart
"""

from __future__ import annotations

import argparse
import logging
from collections import defaultdict
from dataclasses import dataclass, field
from itertools import combinations, product
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analytics import person_matches
from app.analytics.person_matches import NEAR_DAYS, Profile, is_nickname, masked, names_agree
from app.db.models import Event, PersonAttribute, PersonEvent, PersonMerge
from app.enrich import identity
from app.enrich.persons import alias_forms, name_key, name_words
from app.enrich.us_persons import namesake_flags, nationality_code

log = logging.getLogger(__name__)
RULES = "automerge-v1"
CONTEXT_DAYS = person_matches.CONTEXT_DAYS
Confidence = Literal["high", "moderate", "low"]
_RANK = {"high": 2, "moderate": 1, "low": 0}
_SHARED = frozenset(
    {"same alias", "same organization", "same incident", f"same place within {NEAR_DAYS} days"}
)


@dataclass(frozen=True)
class Assessment:
    confidence: Confidence
    criteria: tuple[str, ...]


@dataclass(frozen=True)
class Link:
    """One record joining a group: the record it matched, and why."""

    member: int
    matched_with: int
    confidence: Confidence
    criteria: tuple[str, ...]


@dataclass
class Group:
    primary: int
    links: list[Link]


@dataclass
class Plan:
    groups: list[Group] = field(default_factory=list)
    low: int = 0  # low matches that share an alias, organization, incident or place
    held: dict[str, int] = field(default_factory=dict)  # moderate+ matches not merged, by reason


@dataclass
class Facts:
    """What the profiles lack: nationalities, incidents and the owner's decisions."""

    nationalities: dict[int, set[str]]
    clusters: dict[int, set[int]]
    excluded: dict[int, str]  # root -> why it is never merged automatically
    undone: frozenset[tuple[int, int]]  # identity roots whose merge the owner undid


def facts(session: Session, ids: identity.Identities) -> Facts:
    nationalities: dict[int, set[str]] = defaultdict(set)
    for pid, value in session.execute(
        select(PersonAttribute.person_id, PersonAttribute.value).where(
            PersonAttribute.attribute == "nationality"
        )
    ):
        if (code := nationality_code(value)) is not None:
            nationalities[ids.root_of[pid]].add(code)
    clusters: dict[int, set[int]] = defaultdict(set)
    for pid, cluster in session.execute(
        select(PersonEvent.person_id, Event.cluster_id).join(
            Event, Event.id == PersonEvent.event_id
        )
    ):
        if cluster is not None:
            clusters[ids.root_of[pid]].add(cluster)
    excluded: dict[int, str] = {}
    flagged = {ids.root_of[r] for r in namesake_flags(session, ids.people) if r in ids.root_of}
    for root in ids.groups:
        if ids.us_person(root):
            excluded[root] = "U.S. person"
        elif ids.disputed(root):
            excluded[root] = "disputed"
        elif root in flagged:
            excluded[root] = "U.S.-person namesake review"
    undone = set()
    for m in session.scalars(select(PersonMerge).where(PersonMerge.undone_by == "owner")):
        if m.member_id in ids.root_of and m.into_id in ids.root_of:
            a, b = sorted((ids.root_of[m.member_id], ids.root_of[m.into_id]))
            undone.add((a, b))
    return Facts(dict(nationalities), dict(clusters), excluded, frozenset(undone))


def _keys(p: Profile) -> set[str]:
    return {k for n in p.names if (k := name_key(n))}


def _name_criteria(a: Profile, b: Profile) -> list[str]:
    if _keys(a) & _keys(b):
        return ["same full name"]
    out = []
    for x, y in product(sorted(a.names), sorted(b.names)):
        if names_agree(x, y):
            out.append("names agree" if _strong(x, y) else "partial name agrees")
    if is_nickname(a, b):
        out.append("name is the other's nickname")
    if "names agree" in out:
        return ["names agree"]
    return sorted(set(out))


def _strong(x: str, y: str) -> bool:
    """Agreeing names that share more than leading given names."""
    if masked(x) or masked(y):
        return False
    short, long = sorted((name_words(x), name_words(y)), key=len)
    return len(short) >= 2 and bool(set(short) & set(long[2:]))


def conflicts(a: Profile, b: Profile, fa: Facts) -> list[str]:
    out = []
    if a.orgs and b.orgs and not a.orgs & b.orgs:
        out.append("different organizations")
    na, nb = fa.nationalities.get(a.root, set()), fa.nationalities.get(b.root, set())
    if na and nb and not na & nb:
        out.append("different nationalities")
    full_a = [n for n in a.names if name_key(n)]
    full_b = [n for n in b.names if name_key(n)]
    if any(not names_agree(x, y) for x, y in product(full_a, full_b)):
        out.append("different full names")
    return out


def assess(a: Profile, b: Profile, fa: Facts) -> Assessment | None:
    """How sure it is that identities ``a`` and ``b`` are one person; None if no match."""
    names = _name_criteria(a, b)
    if not names:
        return None
    context = []
    if a.aliases & b.aliases or a.aliases & b.name_forms or a.name_forms & b.aliases:
        context.append("same alias")
    if a.orgs & b.orgs:
        context.append("same organization")
    if fa.clusters.get(a.root, set()) & fa.clusters.get(b.root, set()):
        context.append("same incident")
    if any(p == q and abs((d - e).days) <= NEAR_DAYS for p, d in a.places for q, e in b.places):
        context.append(f"same place within {NEAR_DAYS} days")
    if any(abs((d - e).days) <= CONTEXT_DAYS for d in a.reported for e in b.reported):
        context.append(f"reported within {CONTEXT_DAYS} days")
    against = conflicts(a, b, fa)
    level = "low" if against else confidence(names, context)
    return Assessment(level, tuple(names + context + against))


def confidence(names: list[str], context: list[str]) -> Confidence:
    """The confidence the module docstring defines, for a pair with no conflict."""
    alias = "same alias" in context
    org = "same organization" in context
    together = "same incident" in context or f"same place within {NEAR_DAYS} days" in context
    soon = together or f"reported within {CONTEXT_DAYS} days" in context
    if "same full name" in names:
        return "high" if alias or org or together else "moderate"
    if "names agree" in names:
        if alias and (org or together):
            return "high"
        return "moderate" if alias or (org and together) else "low"
    return "moderate" if alias and org and soon else "low"


def _blocked(a: int, b: int, prof: dict[int, Profile], fa: Facts, ids: identity.Identities) -> str:
    """Why roots ``a`` and ``b`` may never share an automatic identity ("" if they may)."""
    if ids.marked_distinct(a, b):
        return "owner marked not the same person"
    if tuple(sorted((a, b))) in fa.undone:
        return "owner undid their merge"
    if prof[a].docs & prof[b].docs:
        return "named separately in the same article"
    if found := conflicts(prof[a], prof[b], fa):
        return found[0]
    return ""


def candidates(prof: dict[int, Profile]) -> list[tuple[int, int]]:
    """The pairs ``assess`` can match, without comparing every pair: every name criterion
    needs a shared name word, except a nickname, which is one record's name among the other's
    aliases."""
    by_word: dict[str, set[int]] = defaultdict(set)
    by_alias: dict[str, set[int]] = defaultdict(set)
    for root, p in prof.items():
        for name in p.names:
            for word in name_words(name):
                by_word[word].add(root)
        for alias in p.aliases:
            by_alias[alias].add(root)
    pairs = {pair for roots in by_word.values() for pair in combinations(sorted(roots), 2)}
    for root, p in prof.items():
        for name in p.names:
            for form in alias_forms(name):
                pairs |= {(min(root, o), max(root, o)) for o in by_alias.get(form, ()) if o != root}
    return sorted(pairs)


def plan(session: Session, ids: identity.Identities | None = None) -> Plan:
    """The merges the rules would make now. Writes nothing."""
    ids = ids or identity.load(session)
    out = Plan()
    if len(ids.groups) < 2:
        return out
    prof = person_matches.profiles(session, ids)
    fa = facts(session, ids)
    held: dict[str, int] = defaultdict(int)
    edges: list[tuple[int, int, Assessment]] = []
    for a, b in candidates(prof):
        found = assess(prof[a], prof[b], fa)
        if found is None:
            continue
        if found.confidence == "low":
            out.low += bool(_SHARED & set(found.criteria))
            continue
        why = fa.excluded.get(a) or fa.excluded.get(b) or _blocked(a, b, prof, fa, ids)
        if why:
            held[why] += 1
            continue
        edges.append((a, b, found))
    edges.sort(key=lambda e: (-_RANK[e[2].confidence], -len(e[2].criteria), e[0], e[1]))

    group_of = {r: r for r in prof}
    members: dict[int, list[int]] = {r: [r] for r in prof}
    joined: dict[int, list[tuple[int, int, Assessment]]] = defaultdict(list)
    for a, b, found in edges:
        ga, gb = group_of[a], group_of[b]
        if ga == gb:
            joined[ga].append((a, b, found))
            continue
        why = next(
            (
                w
                for x, y in product(members[ga], members[gb])
                if (w := _blocked(x, y, prof, fa, ids))
            ),
            "",
        )
        if why:
            held[f"would join conflicting records: {why}"] += 1
            continue
        for r in members[gb]:
            group_of[r] = ga
        members[ga] += members.pop(gb)
        joined[ga] += [*joined.pop(gb, []), (a, b, found)]
    for root, group in members.items():
        if len(group) < 2:
            continue
        primary = max(group, key=lambda r: prof[r].rank())
        links = []
        for r in sorted(set(group) - {primary}):
            a, b, best = max(
                (e for e in joined[root] if r in e[:2]),
                key=lambda e: (_RANK[e[2].confidence], len(e[2].criteria), -e[0], -e[1]),
            )
            links.append(Link(r, b if a == r else a, best.confidence, best.criteria))
        out.groups.append(Group(primary, links))
    out.groups.sort(key=lambda g: g.primary)
    out.held = dict(held)
    return out


def apply(session: Session, made: Plan) -> list[PersonMerge]:
    """Make the planned merges, each recording its confidence and criteria.

    A link whose records changed since the plan (re-extraction deleted or relinked one, or
    the owner decided meanwhile) is skipped; the next pass plans it again.
    """
    links: list[PersonMerge] = []
    for g in made.groups:
        for link in g.links:
            basis = {"rules": RULES, "matched_with": link.matched_with,
                     "criteria": list(link.criteria)}  # fmt: skip
            try:
                links += identity.merge(
                    session, [link.member], g.primary, decided_by="auto",
                    confidence=link.confidence, criteria={link.member: basis},
                )  # fmt: skip
            except identity.MergeError as exc:
                log.warning("automatic merge of record %d skipped: %s", link.member, exc)
    return links


def run(session: Session) -> dict[str, int]:
    """Pipeline step: merge what the rules allow now."""
    made = plan(session)
    links = apply(session, made)
    return {"auto_merged": len(links), "low_left_for_review": made.low}


def split(session: Session, merge_id: int) -> PersonMerge | None:
    """Owner correction: undo a merge and keep the two records apart from now on."""
    link = identity.undo(session, merge_id)
    if link is not None and link.decided_by != "auto":
        identity.mark_distinct(session, link.member_id, [link.into_id])
    return link


def _name(ids: identity.Identities, pid: int) -> str:
    return f"#{pid} {ids.people[pid].display_name}"


def _print_plan(session: Session, made: Plan) -> None:
    ids = identity.load(session)
    n = sum(len(g.links) for g in made.groups)
    print(f"  {len(made.groups)} identities would absorb {n} records")
    for g in made.groups:
        print(f"  {_name(ids, g.primary)}")
        for link in g.links:
            print(f"    <- {_name(ids, link.member)}  [{link.confidence}] matched "
                  f"#{link.matched_with}: {', '.join(link.criteria)}")  # fmt: skip
    print(f"  low-confidence matches with shared context, left for review: {made.low}")
    for why, count in sorted(made.held.items()):
        print(f"  not merged ({why}): {count}")


def _print_log(session: Session, include_undone: bool) -> None:
    ids = identity.load(session)
    query = select(PersonMerge).where(PersonMerge.decided_by == "auto").order_by(PersonMerge.id)
    if not include_undone:
        query = query.where(PersonMerge.undone_at.is_(None))
    for m in session.scalars(query):
        state = f"undone by {m.undone_by}" if m.undone_at else "in force"
        basis = m.criteria or {}
        member = _name(ids, m.member_id) if m.member_id in ids.people else f"#{m.member_id}"
        into = _name(ids, m.into_id) if m.into_id in ids.people else f"#{m.into_id}"
        print(f"  merge {m.id} ({state}, {m.created_at:%Y-%m-%d}): {member} -> {into}  "
              f"[{m.confidence}] {', '.join(basis.get('criteria', []))}")  # fmt: skip


def main(argv: list[str] | None = None) -> int:
    from app.db.session import session_factory  # noqa: PLC0415

    parser = argparse.ArgumentParser(description="Automatic person merges (ADR 0013 am. 3)")
    parser.add_argument("--apply", action="store_true", help="merge (default: report only)")
    sub = parser.add_subparsers(dest="command")
    log = sub.add_parser("log", help="list automatic merges")
    log.add_argument("--all", action="store_true", help="include undone merges")
    cut = sub.add_parser("split", help="undo a merge and keep the two records apart")
    cut.add_argument("merge_id", type=int)
    args = parser.parse_args(argv)
    with session_factory()() as session:
        if args.command == "log":
            _print_log(session, args.all)
            return 0
        if args.command == "split":
            link = split(session, args.merge_id)
            if link is None:
                print(f"no merge {args.merge_id} in force")
                return 1
            session.commit()
            print(f"split merge {link.id}: #{link.member_id} and #{link.into_id} kept apart")
            return 0
        made = plan(session)
        _print_plan(session, made)
        if args.apply:
            apply(session, made)
            session.commit()
    print("applied" if args.apply else "dry run: nothing written")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
