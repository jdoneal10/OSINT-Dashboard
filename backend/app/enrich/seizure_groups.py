"""Group seizure records that report the same seizure (ADR 0017).

Seizures are extracted per document, so one seizure reported by four outlets was stored as four
records (the 2026-12-02 Lázaro Cárdenas cocaine, for one). Records stay as extracted, each with
its document and citation; a duplicate points at its group's first record with
``duplicate_of_id``, and totals count only records where that is NULL.

Two documents report the same seizure when their seizure dates come within ``DAY_WINDOW`` days
(a document is compared by the range of its items' dates: a court story may also recall an
older seizure) and their items agree, item by item: same substance family, same unit,
quantities within ``QTY_TOLERANCE``, dates within ``DAY_WINDOW``, and the same state when both
say (a government roundup covers many states). Two local reports (at most ``LOCAL_STATES``
states each) already in one incident cluster may match across a state line, since outlets can
place a border town either side of it; a roundup never does. Then:

- one matching **distinctive** item is enough (a quantity few seizures share, such as 2.9 t of
  cocaine or 171,800 L of fuel) if the documents are a day apart or share an event cluster;
- otherwise **two or more** matching items are needed, and the documents' events must share a
  corroboration cluster (``app.enrich.dedupe``).

Small common lots ("1 rifle, 2 magazines") never link two documents on their own. Two items of
the same document are never grouped together. Checked on 2026-12-04: 15 of 16 sampled document
pairs were plainly the same seizure and the 16th plausibly so.

Owner links: a total that one report gives and another splits by item (468 t of precursors,
and the same shipment as four chemicals) matches no item, so the rules cannot see it. The
owner links such a record to one it repeats with ``--same SEIZURE OTHER``; the link is an
annotation on the seizure and is applied on every regroup, so it survives the pipeline's
passes. Both documents are marked hand-corrected so re-extraction keeps their record IDs.

    python -m app.enrich.seizure_groups            # regroup every seizure (under a second)
    python -m app.enrich.seizure_groups --same 5555 5449 --why "..."  # owner link
"""

from __future__ import annotations

import argparse
import datetime as dt
import logging
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.models import Annotation, Event, Seizure, event_documents, seizure_documents
from app.db.session import session_factory
from app.enrich.extract import mark_corrected

log = logging.getLogger(__name__)

DAY_WINDOW = 2
# An official follow-up (an FGR communiqué days after the press reported the seizure) may match
# up to this far apart, but only on FOLLOWUP_MATCHES distinctive items in the same state.
FOLLOWUP_DAYS = 7
FOLLOWUP_MATCHES = 2
QTY_TOLERANCE = Decimal("0.05")
LOCAL_STATES = 2  # a report on at most two states (a border town) is local, not a roundup

# Substance families: extraction words the same seizure differently across outlets
# ("contraband fuel", "contraband <hydrocarbon mixture>").
FAMILIES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("fuel", ("fuel", "gasoline", "diesel", "hydrocarbon", "huachicol", "lp gas", "gas lp",
              "combustible", "gasolina")),
    ("cocaine", ("cocaine", "cocaína", "cocaina")),
    ("methamphetamine", ("methamphetamine", "meth", "cristal", "crystal")),
    ("fentanyl", ("fentanyl", "fentanilo")),
    ("marijuana", ("marijuana", "cannabis", "mariguana")),
    ("heroin", ("heroin", "heroína")),
    ("precursor", ("precursor", "chemical", "p2p", "methylamine", "químic")),
    ("ammunition", ("ammunition", "cartridge", "round", "cartucho")),
    ("magazines", ("magazine", "cargador")),
    ("firearms", ("firearm", "rifle", "pistol", "weapon", "gun", "arma")),
    ("instruments", ("monetary instrument", "cheque", "promissory", "pagar")),  # before cash
    ("cash", ("cash", "pesos", "dollars", "currency", "efectivo")),
    ("explosives", ("explosive", "grenade", "ied", "granada")),
    # Aircraft before drones: "contraband Cessna aircraft" and "avionetas" are one family.
    ("aircraft", ("aircraft", "avioneta", "aeronave", "cessna", "airplane", "helicopter",
                  "helicóptero")),
    ("drones", ("drone", "dron", "uav")),
)  # fmt: skip
# Smallest quantity that makes one matching item distinctive, by unit, then by family for
# counted items ("units").
DISTINCT_BY_UNIT = {"kg": 10, "l": 1000, "g": 1000, "pills": 1000, "doses": 200, "packages": 20}
DISTINCT_BY_FAMILY = {"firearms": 20, "ammunition": 1000, "magazines": 50, "cash": 100000,
                      "instruments": 100000, "explosives": 20, "drones": 5,
                      "aircraft": 2}  # fmt: skip


def family(substance: str) -> str:
    s = substance.lower()
    for name, words in FAMILIES:
        if any(w in s for w in words):
            return name
    return s.strip()


def distinctive(fam: str, unit: str | None, quantity: Decimal | None) -> bool:
    if quantity is None or unit is None:
        return False
    if unit == "units":
        threshold = DISTINCT_BY_FAMILY.get(fam)
        return threshold is not None and quantity >= threshold
    threshold_u = DISTINCT_BY_UNIT.get(unit)
    return threshold_u is not None and quantity >= threshold_u


# Spanish names and synonyms the extraction writes for the same chemical.
CHEMICAL_NAMES = {
    "acido acetico glacial": "glacial acetic acid", "acido acetico": "acetic acid",
    "acido citrico": "citric acid", "acido tartarico": "tartaric acid",
    "acido clorhidrico": "hydrochloric acid", "acido sulfurico": "sulfuric acid",
    "borohidruro de sodio": "sodium borohydride", "n metilformamida": "n methylformamide",
    "n methyl formamide": "n methylformamide", "hidroxido de sodio": "sodium hydroxide",
    "sosa caustica": "sodium hydroxide", "caustic soda": "sodium hydroxide",
    "cloruro de amonio": "ammonium chloride", "cianuro de sodio": "sodium cyanide",
    "metanol": "methanol", "tolueno": "toluene", "acetona": "acetone",
    "formaldehido": "formaldehyde", "metilamina": "methylamine", "efedrina": "ephedrine",
    "pseudoefedrina": "pseudoephedrine",
}  # fmt: skip
_FORM_WORDS = re.compile(r"\b(solution|solucion|liquid|liquido|anhydrous|anhidro)\b")


def chemical_keys(value: str | None) -> set[str]:
    """Comparable keys for the chemicals a record names ("sodium hydroxide, acetone")."""
    out = set()
    for part in re.split(r",|;| and | y ", value or ""):
        folded = unicodedata.normalize("NFKD", part).encode("ascii", "ignore").decode().lower()
        name = " ".join(_FORM_WORDS.sub(" ", re.sub(r"[^a-z0-9]+", " ", folded)).split())
        # len > 2: "N,N-dimethylformamide" splits on its comma into "n" and the name
        if len(name) > 2 and name not in {"unknown", "unspecified", "precursor chemicals"}:
            out.add(CHEMICAL_NAMES.get(name, name).replace(" ", ""))
    return out


def same_chemical(a: str | None, b: str | None) -> bool:
    """Two named chemicals must be the same one: toluene at 13,200 L is not methanol at
    13,400 L, though both quantities fall within the tolerance. Unnamed matches anything."""
    ka, kb = chemical_keys(a), chemical_keys(b)
    if not ka or not kb:
        return True
    return any(x == y or x in y or y in x for x in ka for y in kb)


def same_state(a: str | None, b: str | None) -> bool:
    """Items in two known states are two seizures. The documents' own check is not enough: a
    government roundup reports seizures in many states, so it shares a state with almost
    any other report."""
    return a is None or b is None or a == b


def same_currency(a: str | None, b: str | None) -> bool:
    """Cash in two stated currencies is two seizures; an unstated one may be either."""
    return a is None or b is None or a == b


def same_quantity(a: Decimal | None, b: Decimal | None) -> bool:
    if a is None or b is None or a <= 0 or b <= 0:
        return False
    return abs(a - b) <= QTY_TOLERANCE * max(a, b)


@dataclass
class Item:
    id: int
    doc: int
    day: dt.date
    fam: str
    unit: str | None
    qty: Decimal | None
    admin1: str | None
    currency: str | None = None  # cash and monetary instruments (extract-v17, v18)
    chem: str | None = None  # the named chemical, for precursors ("hydrochloric acid")


@dataclass
class Doc:
    id: int
    items: list[Item] = field(default_factory=list)

    @property
    def day(self) -> dt.date:
        return min(i.day for i in self.items)

    @property
    def last(self) -> dt.date:
        """A document can report seizures of several dates (a court story recalling an earlier
        one), so it is compared by the range of its items' dates, not its first date alone."""
        return max(i.day for i in self.items)

    @property
    def states(self) -> set[str]:
        return {i.admin1 for i in self.items if i.admin1}


def _matching_items(
    a: Doc, b: Doc, any_state: bool = False, window: int = DAY_WINDOW
) -> list[tuple[Item, Item]]:
    """One-to-one item matches between two documents (each item used once).

    Items in the same state (or with a state unknown) are matched first. With ``any_state``
    (the documents' events share an incident cluster) the items still unmatched may then match
    across a state line: two outlets can place one border-town arrest on either side of it.
    A roundup's item from another state never takes the place of its item from this one.
    """
    used: set[int] = set()
    taken: set[int] = set()
    out = []
    for across in (False, True) if any_state else (False,):
        for x in a.items:
            if x.id in taken:
                continue
            for y in b.items:
                if y.id in used:
                    continue
                if (x.fam == y.fam and x.unit == y.unit and same_quantity(x.qty, y.qty)
                        and same_currency(x.currency, y.currency)
                        and same_chemical(x.chem, y.chem)
                        and (across or same_state(x.admin1, y.admin1))
                        and abs((x.day - y.day).days) <= window):  # fmt: skip
                    out.append((x, y))
                    used.add(y.id)
                    taken.add(x.id)
                    break
    return out


def same_seizure(a: Doc, b: Doc, shared_cluster: bool) -> list[tuple[Item, Item]]:
    """The matched item pairs if documents ``a`` and ``b`` report the same seizure, else []."""
    gap = max((b.day - a.last).days, (a.day - b.last).days)
    if gap > FOLLOWUP_DAYS:
        return []
    if a.states and b.states and not (a.states & b.states):
        return []
    if gap > DAY_WINDOW:  # a follow-up report: several distinctive items, same state
        pairs = _matching_items(a, b, window=FOLLOWUP_DAYS)
        strong = sum(distinctive(x.fam, x.unit, x.qty) for x, _ in pairs)
        return pairs if strong >= FOLLOWUP_MATCHES else []
    # Across a state line only within one incident, and never for a roundup (three or more
    # states): roundups share clusters with many incidents and with one another.
    local = len(a.states) <= LOCAL_STATES and len(b.states) <= LOCAL_STATES
    pairs = _matching_items(a, b, any_state=shared_cluster and local)
    if not pairs:
        return []
    near = min(abs((x.day - y.day).days) for x, y in pairs) <= 1
    strong = any(distinctive(x.fam, x.unit, x.qty) for x, _ in pairs)
    if (strong and (near or shared_cluster)) or (len(pairs) >= 2 and shared_cluster):
        return pairs
    return []


class _Groups:
    """Union-find over seizure ids that never joins two items of one document."""

    def __init__(self, items: list[Item]) -> None:
        self.parent = {i.id: i.id for i in items}
        self.docs = {i.id: {i.doc} for i in items}

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> bool:
        ra, rb = self.find(a), self.find(b)
        if ra == rb or self.docs[ra] & self.docs[rb]:
            return False
        keep, drop = min(ra, rb), max(ra, rb)  # the group's first record stands for it
        self.parent[drop] = keep
        self.docs[keep] |= self.docs.pop(drop)
        return True

    def attach(self, dup: int, other: int) -> bool:
        """Owner link: ``dup``'s group joins ``other``'s, whose record stands for both, so a
        total linked to one of its parts never leaves the other parts counted twice."""
        rd, ro = self.find(dup), self.find(other)
        if rd == ro or self.docs[rd] & self.docs[ro]:
            return False
        self.parent[rd] = ro
        self.docs[ro] |= self.docs.pop(rd)
        return True


SAME_AS = "Same seizure as "


def owner_links(session: Session) -> list[tuple[int, int]]:
    """(seizure, the seizure it repeats) for every owner link."""
    out = []
    for target, body in session.execute(
        select(Annotation.target_id, Annotation.body).where(
            Annotation.target_table == "seizures", Annotation.body.startswith(SAME_AS)
        )
    ):
        other = body.removeprefix(SAME_AS).split(":", 1)[0].strip()
        if other.isdigit():
            out.append((int(target), int(other)))
    return out


def link_same(session: Session, seizure_id: int, other_id: int, why: str) -> None:
    """Record that ``seizure_id`` reports the same seizure as ``other_id`` (owner's call), and
    protect both documents from re-extraction, which would replace the record IDs."""
    found = set(session.scalars(select(Seizure.id).where(Seizure.id.in_([seizure_id, other_id]))))
    if found != {seizure_id, other_id}:
        raise ValueError(f"no seizure {sorted({seizure_id, other_id} - found)}")
    session.add(
        Annotation(
            target_table="seizures", target_id=seizure_id, body=f"{SAME_AS}{other_id}: {why}"
        )
    )
    docs = session.scalars(
        select(seizure_documents.c.document_id).where(
            seizure_documents.c.seizure_id.in_([seizure_id, other_id])
        )
    )
    for doc_id in set(docs):
        mark_corrected(session, doc_id, f"seizure {seizure_id} linked as the same as {other_id}")
    session.flush()


def _apply_owner_links(session: Session, groups: _Groups) -> None:
    for a_id, b_id in owner_links(session):
        if a_id in groups.parent and b_id in groups.parent:  # both in this regroup's window
            groups.attach(a_id, b_id)


def group_seizures(session: Session, since: dt.date | None = None) -> dict[str, int]:
    """Regroup seizures dated on or after ``since`` (all of them when None)."""
    stmt = select(Seizure, seizure_documents.c.document_id).join(
        seizure_documents, seizure_documents.c.seizure_id == Seizure.id
    )
    if since is not None:
        stmt = stmt.where(Seizure.seizure_date >= since - dt.timedelta(days=DAY_WINDOW))
    docs: dict[int, Doc] = {}
    items: list[Item] = []
    for sz, doc_id in session.execute(stmt):
        item = Item(sz.id, doc_id, sz.seizure_date, family(sz.substance), sz.unit, sz.quantity,
                    sz.admin1_code, sz.currency, sz.chemical_class)  # fmt: skip
        docs.setdefault(doc_id, Doc(doc_id)).items.append(item)
        items.append(item)
    if not items:
        return {"seizures": 0, "duplicates": 0, "groups": 0}

    clusters: dict[int, set[int]] = defaultdict(set)
    for doc_id, cluster_id in session.execute(
        select(event_documents.c.document_id, Event.cluster_id)
        .join(Event, Event.id == event_documents.c.event_id)
        .where(Event.cluster_id.is_not(None), event_documents.c.document_id.in_(list(docs)))
    ):
        clusters[doc_id].add(cluster_id)

    groups = _Groups(items)
    ordered = sorted(docs.values(), key=lambda d: d.day)
    for i, a in enumerate(ordered):
        for b in ordered[i + 1 :]:
            if (b.day - a.last).days > FOLLOWUP_DAYS:
                break  # sorted by first date: no later document comes within the window
            for x, y in same_seizure(a, b, bool(clusters[a.id] & clusters[b.id])):
                groups.union(x.id, y.id)
    _apply_owner_links(session, groups)

    ids = [i.id for i in items]
    session.execute(update(Seizure).where(Seizure.id.in_(ids)).values(duplicate_of_id=None))
    duplicates = 0
    by_root: dict[int, list[int]] = defaultdict(list)
    for item in items:
        root = groups.find(item.id)
        if root != item.id:
            by_root[root].append(item.id)
    for root, members in by_root.items():
        session.execute(update(Seizure).where(Seizure.id.in_(members)).values(duplicate_of_id=root))
        duplicates += len(members)
    return {"seizures": len(items), "duplicates": duplicates, "groups": len(by_root)}


def run_groups() -> dict[str, int]:
    """Pipeline stage: regroup every seizure. A window regroups documents only in part (a
    court story's earlier seizure falls outside it), so its groups drifted from a rebuild's;
    all of them take under a second."""
    with session_factory()() as session, session.begin():
        return group_seizures(session)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.enrich.seizure_groups")
    parser.add_argument("--rebuild", action="store_true", help="the default; kept for scripts")
    parser.add_argument("--same", nargs=2, type=int, metavar=("SEIZURE", "OTHER"),
                        help="owner link: SEIZURE reports the same seizure as OTHER")  # fmt: skip
    parser.add_argument("--why", default="owner link", help="reason recorded with --same")
    args = parser.parse_args(argv)
    configure_logging(get_settings().log_level)
    if args.same:
        with session_factory()() as session, session.begin():
            link_same(session, args.same[0], args.same[1], args.why)
            out = group_seizures(session)
    else:
        out = run_groups()
    log.info("seizure groups: %s", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
