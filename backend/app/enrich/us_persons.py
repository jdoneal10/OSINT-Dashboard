"""No person record for a U.S. person (hard rule 3; ADR 0013 amendment 3).

A person is treated as a U.S. person when an open source reports them as a U.S. citizen or
resident or as located in the United States (extraction's ``us_nexus``), unless a non-U.S.
nationality is reported for them and no U.S. one. That follows EO 12333's presumption: someone
in the United States is presumed a U.S. person unless known to be a foreign national, so a
Mexican national reported in U.S. custody is not one. With no nationality reported at all,
the presumption applies while the ``us_person_presumed_from_location`` setting is on (the
owner's choice); off, such a record is stored hidden (``us_person``) instead of deleted.

A U.S. person is never stored: extraction drops them (``app.enrich.persons``), and this module
deletes the records stored before that rule, with every claim, link and label on them. The
reporting stays: documents, events and seizures are kept, and the model-written text derived
from them (summaries, event descriptions, claim summaries, cluster judgments) describes the
person by role instead of by name, such as "a U.S. citizen supplier", then "the U.S. citizen
supplier". A quote is never edited: an event quote naming them is withheld whole. Source
titles and article text stay as published. Records flagged before this rule whose only
reported nationality is foreign lose the flag and stay.

    python -m app.enrich.us_persons                 # dry run: counts and the rewritten text
    python -m app.enrich.us_persons --apply         # delete, unflag and rewrite
    python -m app.enrich.us_persons --all-flagged   # also delete reported foreign nationals

The report never prints a U.S. person's name: rewritten text is shown after the change only.
"""

from __future__ import annotations

import argparse
import re
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import (
    Annotation,
    ClusterAssessment,
    Document,
    Event,
    Label,
    Person,
    PersonAttribute,
    PersonEvent,
    PersonOrganization,
    event_documents,
)
from app.db.models import Claim as SourceClaim
from app.enrich import identity
from app.enrich.person_guard import PLACEHOLDERS
from app.reference.normalize import normalize_alias

ROLE_NOUNS = {
    "leader": "leader",
    "member": "member",
    "facilitator": "facilitator",
    "operator_or_technician": "operator",
    "supplier": "supplier",
    "front_business_owner": "front-business owner",
    "financier": "financier",
    "complicit_official": "official",
    "associate": "associate",
}
# Reported nationalities, normalized to a country code; a value not listed is not compared.
NATIONALITIES = {
    "united states": "USA", "us": "USA", "usa": "USA", "u s": "USA", "american": "USA",
    "estadounidense": "USA", "norteamericano": "USA", "norteamericana": "USA", "eeuu": "USA",
    "mexico": "MEX", "mexican": "MEX", "mexicano": "MEX", "mexicana": "MEX",
    "guatemala": "GTM", "guatemalan": "GTM", "guatemalteco": "GTM", "guatemalteca": "GTM",
    "honduras": "HND", "honduran": "HND", "hondureno": "HND", "hondurena": "HND",
    "el salvador": "SLV", "salvadoran": "SLV", "salvadoreno": "SLV", "salvadorena": "SLV",
    "colombia": "COL", "colombian": "COL", "colombiano": "COL", "colombiana": "COL",
    "venezuela": "VEN", "venezuelan": "VEN", "venezolano": "VEN", "venezolana": "VEN",
    "ecuador": "ECU", "ecuadorian": "ECU", "ecuatoriano": "ECU", "ecuatoriana": "ECU",
    "china": "CHN", "chinese": "CHN", "chino": "CHN",
    "spain": "ESP", "spanish": "ESP", "espanol": "ESP", "espanola": "ESP",
    "canada": "CAN", "canadian": "CAN", "canadiense": "CAN",
    "bolivia": "BOL", "bolivian": "BOL", "boliviano": "BOL", "boliviana": "BOL",
    "argentina": "ARG", "argentine": "ARG", "argentino": "ARG",
    "nigeria": "NGA", "nigerian": "NGA", "morocco": "MAR", "moroccan": "MAR",
    "dominican republic": "DOM", "dominican": "DOM", "dominicano": "DOM",
    "puerto rico": "USA", "puerto rican": "USA", "puertorriqueno": "USA",
    "puertorriquena": "USA", "american citizen": "USA",
}  # fmt: skip
# Values that report no nationality at all.
_NO_NATIONALITY = frozenset({
    "", "unknown", "not stated", "not reported", "not specified", "unspecified", "unreported",
    "none", "n a", "na", "desconocida", "desconocido", "no especificada", "no especificado",
    "sin especificar", "no reportada", "stateless",
})  # fmt: skip
# Wording that reports U.S. citizenship or residence anywhere in a value ("U.S. permanent
# resident", "Mexican-American", "EE. UU."), matched as whole words after normalizing.
_US_WORDS = (
    "u s", "us", "usa", "u s a", "united states", "united states of america", "america",
    "american", "americano", "americana", "estados unidos", "ee uu", "eeuu", "estadounidense",
    "norteamericano", "norteamericana", "north american", "puerto rico", "puerto rican",
    "puertorriqueno", "puertorriquena",
)  # fmt: skip
_NOT_US = ("latin american", "south american", "central american", "latinoamericano",
           "latinoamericana")  # fmt: skip
# Words around a nationality that do not change it ("U.S. citizen", "Mexican national").
_QUALIFIERS = frozenset({
    "citizen", "citizens", "national", "nationals", "born", "origin", "descent", "dual",
    "nationality", "ciudadano", "ciudadana", "naturalized",
})  # fmt: skip
_NOUNS = "|".join(re.escape(n) for n in sorted({*ROLE_NOUNS.values(), "person"}, key=len)[::-1])
_ROLE = rf"U\.S\.(?: citizen)? (?:{_NOUNS})"
_PHRASE = rf"(?:an?|the) {_ROLE}"
_ALIAS = r"(?:alias|a\.k\.a\.|aka|known as)"
_QUOTE_OPEN, _QUOTE_CLOSE = "\"'“‘«", "\"'”’»"  # noqa: RUF001
_SHORTEST = 3  # a name or alias shorter than this is too common a string to replace
_PARTICLES = frozenset({"de", "del", "la", "las", "los", "el", "y", "da", "van", "von"})
# A bare surname after one of these is more likely a place ("in Juárez") than the person.
_PLACE_WORDS = frozenset({"in", "en", "at", "near", "from", "to", "of", "de", "del", "toward"})
# Capitalized words that can precede a name without being part of it.
_NOT_GIVEN = frozenset({
    "The", "A", "An", "In", "On", "At", "By", "For", "With", "And", "But", "Or", "As", "He",
    "She", "They", "His", "Her", "Their", "Police", "Judge", "President", "Agent", "Officer",
    "Prosecutor", "Prosecutors", "Authorities", "Officials", "Former", "Alleged", "Then", "When",
    "After", "Before", "While", "Mexican", "American", "Colombian", "Guatemalan", "Honduran",
    "Don", "Doña", "Señor", "Mr", "Mrs", "Ms", "Alias", "Defendant", "Suspect", "Federal",
})  # fmt: skip


def nationality_code(value: str | None) -> str | None:
    """ "Mexican" -> "MEX"; "United States (Dominican-born)" and "Mexico, Spain" read the first."""
    text = normalize_alias(value or "")
    if text in NATIONALITIES:
        return NATIONALITIES[text]
    head = re.split(r" and |,| y |\(", (value or "").lower())[0]
    return NATIONALITIES.get(normalize_alias(head))


def _says_us(text: str) -> bool:
    """Normalized ``text`` reports U.S. citizenship or residence somewhere in it."""
    padded = f" {text} "
    for phrase in _NOT_US:
        padded = padded.replace(f" {phrase} ", " ")
    return any(f" {w} " in padded for w in _US_WORDS)


def nationality_codes(value: str | None) -> set[str]:
    """Every nationality ``value`` reports: "USA" wherever U.S. wording appears, a code for a
    listed one, "OTHER" for any other stated nationality ("Peruvian"), nothing for "unknown"
    or "N/A". "Mexico and United States" and "Mexican-American" give both, so a dual national
    with U.S. citizenship reads as a U.S. citizen. Reading doubtful wording as U.S. keeps the
    error on the side of not storing a U.S. person."""
    whole = normalize_alias(value or "")
    if whole in _NO_NATIONALITY:
        return set()
    out = {"USA"} if _says_us(whole) else set()
    for part in re.split(r" and |,| y |/|;|\(|\)|-", (value or "").lower()):
        words = [w for w in normalize_alias(part).split() if w not in _QUALIFIERS]
        key = " ".join(words)
        if key in _NO_NATIONALITY:
            continue
        code = NATIONALITIES.get(key)
        if code is not None:
            out.add(code)
        elif not _says_us(key):
            out.add("OTHER")
    return out


def us_citizen(nationality: str | None) -> bool:
    return "USA" in nationality_codes(nationality)


def foreign_national(nationality: str | None) -> bool:
    """A stated nationality that is not U.S. ("Mexican", "Peruvian")."""
    codes = nationality_codes(nationality)
    return bool(codes) and "USA" not in codes


def foreign_only(nationalities: Iterable[str]) -> bool:
    """Some foreign nationality reported, and no U.S. one."""
    codes = {c for v in nationalities for c in nationality_codes(v)}
    return bool(codes) and "USA" not in codes


def identity_nationalities(session: Session, person_id: int) -> list[str]:
    """Every nationality the identity ``person_id`` belongs to reports."""
    ids = identity.load(session)
    if person_id not in ids.people:
        return []
    return list(
        session.scalars(
            select(PersonAttribute.value).where(
                PersonAttribute.person_id.in_(ids.groups[ids.root_of[person_id]]),
                PersonAttribute.attribute == "nationality",
            )
        )
    )


def role_phrase(role: str | None, nationality: str | None = None) -> str:
    """How derived text refers to a U.S. person: "a U.S. supplier", "a U.S. citizen leader"."""
    noun = ROLE_NOUNS.get(role or "", "person")
    return f"a U.S. citizen {noun}" if us_citizen(nationality) else f"a U.S. {noun}"


def tidy(text: str) -> str:
    """Clean up after names were replaced by role phrases.

    "a U.S. supplier, alias 'a U.S. supplier'" reads as one phrase, a quoted phrase loses its
    quotes, and a phrase that starts a sentence is capitalized.
    """
    text = re.sub(rf"[{_QUOTE_OPEN}]({_PHRASE})[{_QUOTE_CLOSE}]", r"\1", text)
    # A name and its own alias give the same phrase twice, side by side or as an aside. A list
    # ("a U.S. member, a U.S. member and ...") may be two people, so it stays.
    same = r"(?:an?|the) \2"
    aside = rf",\s+{_ALIAS}\s+{same},?|\s+{_ALIAS}\s+{same}|\s+\({same}\)|(?:\s+{same})+"
    text = re.sub(rf"((?:an?|the) ({_ROLE}))(?:{aside})", r"\1", text)
    return re.sub(
        r"(^|[.!?]\s+)(a|an|the) U\.S\.", lambda m: f"{m[1]}{m[2].capitalize()} U.S.", text
    )


def _strip_accents(text: str) -> str:
    return text.translate(str.maketrans("áéíóúüñÁÉÍÓÚÜÑ", "aeiouunAEIOUUN"))


def surnames(name: str) -> list[str]:
    """Forms of ``name`` a later sentence may use alone: "Pérez López", "Pérez", "López"."""
    words = [
        w.strip("\"'“”‘’«».,")  # noqa: RUF001
        for w in re.sub(r"[\"“«‘'][^\"”»’']*[\"”»’']", " ", name).split()  # noqa: RUF001
    ]
    words = [w for w in words if w and w.lower() not in _PARTICLES | PLACEHOLDERS]
    if len(words) < 2:
        return []
    tail = words[1:]
    forms = [" ".join(tail[-2:])] if len(tail) >= 2 else []
    forms += [w for w in tail[-2:] if len(w) >= _SHORTEST and w[0].isupper()]
    return forms


def _sub(form: str, phrase: str, text: str, *, bare: bool) -> str:
    """Replace ``form`` with ``phrase``.

    A bare surname or one-word name is replaced only where it is capitalized and not part of
    a longer name ("Ciudad Juárez", "González-Camacho") or a place ("in Juárez"). A fuller
    name takes a given name written just before it ("Ismael" + "Zambada García").
    """
    word = r"[A-ZÁÉÍÓÚÑÜ][a-záéíóúñü]+"
    pattern = rf"(?:(?<![\w-])(?-i:({word}))\s+)?(?<![\w-]){re.escape(form)}(?![\w-])"

    def swap(m: re.Match[str]) -> str:
        given = m.group(1)
        if bare:
            before = text[: m.start()].rstrip().split()
            last = given or (before[-1] if before else "")
            after = text[m.end() :].split()
            if last.lower() in _PLACE_WORDS or (last[:1].isupper() and last[-1:].isalpha()):
                return m.group()
            if after and after[0][:1].isupper() and text[m.end() : m.end() + 1] == " ":
                return m.group()
            return phrase
        if given and given not in _NOT_GIVEN:
            return phrase
        return f"{given} {phrase}" if given else phrase

    return re.sub(pattern, swap, text, flags=0 if bare else re.IGNORECASE)


def describe_by_role(text: str, names: Mapping[str, str], keep: Iterable[str] = ()) -> str:
    """``text`` with each name in ``names`` replaced by its role phrase; a later bare surname
    becomes "the ..." ("a U.S. supplier ... the U.S. supplier"). Group names ("Los Guzmán")
    are not a person's name and stay. ``keep`` holds the names of other people the text may
    name: a bare surname or one-word name they share is left alone, since it may be theirs."""
    out = text
    kept = {w for n in keep for w in normalize_alias(n).split()}
    forms: list[tuple[str, str, bool]] = []
    for raw, phrase in names.items():
        name = raw.strip()
        if name.split()[:1] and name.split()[0].lower() in {"los", "las"}:
            continue
        forms.append((name, phrase, len(name.split()) == 1))
        later = re.sub(r"^an? ", "the ", phrase)
        forms += [(s, later, True) for s in surnames(name)]
    for form, phrase, bare in sorted(forms, key=lambda f: (-len(f[0]), f[2])):
        if len(form) < _SHORTEST or (bare and set(normalize_alias(form).split()) & kept):
            continue
        for variant in dict.fromkeys((form, _strip_accents(form))):
            out = _sub(variant, phrase, out, bare=bare)
    return tidy(out) if out != text else text


def withhold(quote: str | None, names: Mapping[str, str], keep: Iterable[str] = ()) -> str | None:
    """A quote is never edited: one that names a U.S. person is withheld whole."""
    if quote and describe_by_role(quote, names, keep) != quote:
        return None
    return quote


def leftover(text: str, names: Iterable[str]) -> bool:
    """True if ``text`` still has a word of one of ``names`` (for the owner's review)."""
    words = {
        w
        for n in names
        for w in normalize_alias(n).split()
        if len(w) >= 4 and w not in _PARTICLES | PLACEHOLDERS
    }
    return bool(words & set(normalize_alias(text).split()))


@dataclass(frozen=True)
class Rewrite:
    table: str
    row_id: int
    field: str
    text: str | None  # after the change (None: a quote withheld); the text before names them
    review: bool  # a word of the person's name is still there


@dataclass
class Purge:
    identities: int = 0
    records: list[int] = field(default_factory=list)
    unflag: list[int] = field(default_factory=list)  # reported foreign nationals: kept
    held: list[int] = field(default_factory=list)  # no nationality, presumption off: kept hidden
    claims: dict[str, int] = field(default_factory=dict)
    labels: list[int] = field(default_factory=list)
    documents: list[int] = field(default_factory=list)
    rewrites: list[Rewrite] = field(default_factory=list)


def _identity_facts(
    session: Session, records: list[int]
) -> tuple[dict[int, str | None], dict[int, list[str]], dict[int, set[str]]]:
    """(first role, nationalities, aliases) per record."""
    roles: dict[int, str | None] = {}
    nationality: dict[int, list[str]] = defaultdict(list)
    aliases: dict[int, set[str]] = defaultdict(set)
    for a in session.scalars(
        select(PersonAttribute)
        .where(PersonAttribute.person_id.in_(records))
        .order_by(PersonAttribute.id)
    ):
        if a.attribute == "role":
            roles.setdefault(a.person_id, a.value)
        elif a.attribute == "nationality":
            nationality[a.person_id].append(a.value)
        elif a.attribute == "alias":
            aliases[a.person_id].add(a.value)
    return roles, nationality, aliases


# Quote fields: withheld whole, never edited.
QUOTES = frozenset({"evidence"})
CLAIM_TABLES: tuple[type[PersonAttribute | PersonOrganization | PersonEvent], ...] = (
    PersonAttribute,
    PersonOrganization,
    PersonEvent,
)


def _texts(
    session: Session, doc_ids: set[int], deleted: Iterable[int]
) -> Iterable[tuple[str, int, str, str]]:
    """(table, row id, field, text) for the model-written text derived from ``doc_ids``,
    including the quotes on claims about the people who stay."""
    for d in session.scalars(select(Document).where(Document.id.in_(doc_ids))):
        if d.translated_text:
            yield "documents", d.id, "translated_text", d.translated_text
    event_ids = set(
        session.scalars(
            select(event_documents.c.event_id).where(event_documents.c.document_id.in_(doc_ids))
        )
    )
    for e in session.scalars(select(Event).where(Event.id.in_(event_ids))):
        if e.description:
            yield "events", e.id, "description", e.description
        if isinstance(quote := e.attributes.get("evidence"), str) and quote:
            yield "events", e.id, "evidence", quote
    for c in session.scalars(select(SourceClaim).where(SourceClaim.document_id.in_(doc_ids))):
        yield "claims", c.id, "summary", c.summary
        if c.evidence:
            yield "claims", c.id, "evidence", c.evidence
    gone = set(deleted)
    for model in CLAIM_TABLES:
        rows: list[PersonAttribute | PersonOrganization | PersonEvent]
        rows = list(session.scalars(select(model).where(model.document_id.in_(doc_ids))))
        for row in rows:
            if row.evidence and row.person_id not in gone:
                yield model.__tablename__, row.id, "evidence", row.evidence
    for a in session.scalars(select(ClusterAssessment).order_by(ClusterAssessment.id)):
        if doc_ids & set(a.cited_document_ids or ()):  # a JSONB list of ids
            yield "cluster_assessments", a.id, "judgment", a.judgment


def plan(
    session: Session, *, keep_foreign_nationals: bool = True, presume: bool | None = None
) -> Purge:
    """What deleting every U.S. person would remove, unflag and rewrite. Writes nothing.

    ``presume`` (default: the ``us_person_presumed_from_location`` setting) deletes records
    flagged with no nationality reported; otherwise they stay flagged and hidden.
    """
    if presume is None:
        presume = get_settings().us_person_presumed_from_location
    ids = identity.load(session)
    citizens = {
        pid
        for pid, value in session.execute(
            select(PersonAttribute.person_id, PersonAttribute.value).where(
                PersonAttribute.attribute == "nationality"
            )
        )
        if us_citizen(value) and pid in ids.people
    }
    roots = sorted(
        {ids.root_of[p.id] for p in ids.people.values() if p.us_person or p.id in citizens}
    )
    flagged = sorted(m for r in roots for m in ids.groups[r])
    roles, nationality, aliases = _identity_facts(session, flagged)
    out = Purge()
    names: dict[str, str] = {}
    for root in roots:
        group = ids.groups[root]
        reported = [v for m in group for v in nationality[m]]
        if keep_foreign_nationals and foreign_only(reported):
            out.unflag += [m for m in group if ids.people[m].us_person]
            continue
        if not presume and not any(us_citizen(v) for v in reported) and not foreign_only(reported):
            out.held += group
            continue
        out.identities += 1
        out.records += group
        role = next((roles[m] for m in group if roles.get(m)), None)
        phrase = role_phrase(role, next((v for v in reported if us_citizen(v)), None))
        for m in group:
            for name in (ids.people[m].display_name, *sorted(aliases[m])):
                names.setdefault(name, phrase)
    out.records.sort()
    if not out.records:
        return out
    doc_ids: set[int] = set()
    for model in (PersonAttribute, PersonOrganization, PersonEvent):
        rows = list(
            session.execute(
                select(model.id, model.document_id).where(model.person_id.in_(out.records))
            )
        )
        out.claims[model.__tablename__] = len(rows)
        doc_ids |= {d for _, d in rows if d is not None}
    out.documents = sorted(doc_ids)
    out.labels = list(
        session.scalars(
            select(Label.id).where(
                Label.target_table == "persons", Label.target_id.in_(out.records)
            )
        )
    )
    keep = _other_names(session, doc_ids, out.records)
    for table, row_id, name, text in _texts(session, doc_ids, out.records):
        if (new := describe_by_role(text, names, keep)) == text:
            continue
        if name in QUOTES:
            out.rewrites.append(Rewrite(table, row_id, name, None, review=False))
        else:
            out.rewrites.append(Rewrite(table, row_id, name, new, leftover(new, names)))
    return out


def _other_names(session: Session, doc_ids: set[int], deleted: Iterable[int]) -> list[str]:
    """Names and aliases of the people who stay and are cited by ``doc_ids``."""
    gone = set(deleted)
    cited = {
        pid
        for model in (PersonAttribute, PersonOrganization, PersonEvent)
        for pid in session.scalars(select(model.person_id).where(model.document_id.in_(doc_ids)))
    } - gone
    names = list(session.scalars(select(Person.display_name).where(Person.id.in_(cited))))
    names += session.scalars(
        select(PersonAttribute.value).where(
            PersonAttribute.person_id.in_(cited), PersonAttribute.attribute == "alias"
        )
    )
    return names


def apply(session: Session, purge: Purge) -> None:
    """Rewrite the derived text, unflag foreign nationals, then delete the U.S. persons with
    their claims, links and labels."""
    models = {m.__tablename__: m for m in (Document, SourceClaim, ClusterAssessment,
              PersonAttribute, PersonOrganization, PersonEvent)}  # fmt: skip
    for r in purge.rewrites:
        if r.table == "events":
            event = session.get_one(Event, r.row_id)
            if r.field == "evidence":
                event.attributes = event.attributes | {"evidence": None}
            else:
                event.description = r.text
            event.attributes = event.attributes | {"us_person_described_by_role": True}
        else:
            setattr(session.get_one(models[r.table], r.row_id), r.field, r.text)
    for pid in purge.unflag:
        session.get_one(Person, pid).us_person = False
    if purge.labels:
        session.execute(delete(Label).where(Label.id.in_(purge.labels)))
    if purge.records:  # claims, merges and "not the same" decisions cascade
        clear_namesake_flags(session, purge.records)
        session.execute(delete(Person).where(Person.id.in_(purge.records)))
    session.flush()


# The owner's review flag on a stored record that a U.S.-person report matched by full name only
# (a namesake, perhaps): an annotation holding the report's document id, never the name.
NAMESAKE = "U.S.-person namesake: document "


def flag_namesake(session: Session, person_id: int, document_id: int) -> None:
    """Flag ``person_id`` for the owner: a report in ``document_id`` names a U.S. person with
    the same full name. The record stays; the owner decides whether it is that person."""
    body = f"{NAMESAKE}{document_id}"
    exists = session.scalar(
        select(Annotation.id).where(
            Annotation.target_table == "persons",
            Annotation.target_id == person_id,
            Annotation.body == body,
        )
    )
    if exists is None:
        session.add(Annotation(target_table="persons", target_id=person_id, body=body))
        session.flush()


def namesake_flags(session: Session, records: Iterable[int]) -> dict[int, list[int]]:
    """Record id -> the documents whose U.S.-person report matched it by name only."""
    out: dict[int, list[int]] = defaultdict(list)
    for target, body in session.execute(
        select(Annotation.target_id, Annotation.body)
        .where(
            Annotation.target_table == "persons",
            Annotation.target_id.in_(list(records)),
            Annotation.body.startswith(NAMESAKE),
        )
        .order_by(Annotation.id)
    ):
        doc = body.removeprefix(NAMESAKE)
        if doc.isdigit():
            out[int(target)].append(int(doc))
    return dict(out)


def clear_namesake_flags(session: Session, records: Iterable[int]) -> None:
    """Remove the flags (the owner judged it a namesake, or the record is deleted)."""
    session.execute(
        delete(Annotation).where(
            Annotation.target_table == "persons",
            Annotation.target_id.in_(list(records)),
            Annotation.body.startswith(NAMESAKE),
        )
    )


def delete_identity(session: Session, person_id: int) -> list[int]:
    """Delete the identity ``person_id`` belongs to, with its labels; returns the record ids.

    Used when a newly extracted report shows a stored person to be a U.S. person.
    """
    ids = identity.load(session)
    if person_id not in ids.people:
        return []
    records = ids.groups[ids.root_of[person_id]]
    session.execute(
        delete(Label).where(Label.target_table == "persons", Label.target_id.in_(records))
    )
    clear_namesake_flags(session, records)
    session.execute(delete(Person).where(Person.id.in_(records)))
    session.flush()
    return records


def run(
    *,
    apply_changes: bool,
    session: Session,
    keep_foreign_nationals: bool = True,
    presume: bool | None = None,
) -> Purge:
    purge = plan(session, keep_foreign_nationals=keep_foreign_nationals, presume=presume)
    if apply_changes:
        apply(session, purge)
    return purge


def main(argv: list[str] | None = None) -> int:
    from app.db.session import session_factory  # noqa: PLC0415

    parser = argparse.ArgumentParser(description="Delete stored U.S. person records")
    parser.add_argument("--apply", action="store_true", help="write (default: report only)")
    parser.add_argument(
        "--all-flagged", action="store_true", help="also delete reported foreign nationals"
    )
    parser.add_argument(
        "--presume",
        choices=("yes", "no"),
        help="delete records with no nationality reported (default: the setting)",
    )
    args = parser.parse_args(argv)
    presume = None if args.presume is None else args.presume == "yes"
    with session_factory()() as session:
        purge = run(
            apply_changes=args.apply,
            session=session,
            keep_foreign_nationals=not args.all_flagged,
            presume=presume,
        )
        if args.apply:
            session.commit()
        else:
            session.rollback()
    print("applied" if args.apply else "dry run: nothing written")
    print(f"  U.S. person identities deleted: {purge.identities}  records: {len(purge.records)}")
    print(f"  reported foreign nationals unflagged and kept: {len(purge.unflag)} {purge.unflag}")
    print(f"  no nationality reported, kept hidden (presumption off): {len(purge.held)}")
    print(f"  claims: {purge.claims}")
    print(f"  owner labels on deleted records: {len(purge.labels)}")
    print(f"  documents citing them (kept): {len(purge.documents)}")
    by_field: dict[str, int] = defaultdict(int)
    for r in purge.rewrites:
        by_field[f"{r.table}.{r.field}"] += 1
    print(f"  derived text described by role: {dict(by_field)}")
    review = sum(r.review for r in purge.rewrites)
    print(f"  rewritten text where a name word remains (review): {review}")
    for r in purge.rewrites:
        mark = " [review]" if r.review else ""
        print(f"    {r.table}.{r.field} #{r.row_id}{mark}: {r.text or '[quote withheld]'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
