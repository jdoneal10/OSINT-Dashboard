"""The drone coding scheme's fields and values, as in ADR 0016 draft v0.2.

Owner judgment, not sourced fact (CLAUDE.md rule 2). This is the *draft* the owner pilots
before freezing v1; when v1 is frozen, this module changes with ADR 0016 and ``VERSION`` moves
with it. Nothing here touches stored records or extraction prompts.
"""

from __future__ import annotations

from dataclasses import dataclass

VERSION = "ADR 0016 draft v0.2"
NOT_STATED = "not stated"


@dataclass(frozen=True)
class Field:
    name: str
    label: str
    values: tuple[str, ...] | None  # None: free text or a number
    rule: str
    numeric: bool = False


FIELDS: tuple[Field, ...] = (
    Field(
        "activity", "F1 Activity",
        ("use", "seizure", "procurement or import", "assembly or modification", "training",
         "prosecution", NOT_STATED),
        "What happened involving the drone. Procurement and assembly stay separate: they are "
        "PIR 3-5 evidence.",
    ),
    Field(
        "rung", "F2 Ladder rung",
        ("1-2 observation or thermal", "3 FPV or low-level flight, no munition", "4 payload drop",
         "5 one-way attack", "6 coordinated multi-drone", "7 relay or repeater",
         "8 advanced autonomy", "? indeterminate"),
        "The highest rung the text explicitly supports. '?' when the text says only 'drone "
        "attack' or 'drone' with no means stated. Never infer from the group or the date.",
    ),
    Field(
        "drop_system", "F2 Drop system (rung 4 only)",
        ("improvised single munition", "modified or multi-munition", NOT_STATED),
        "Only for rung 4. Multi-munition: more than one munition per sortie, or a purpose-built "
        "release rack the text describes.",
    ),
    Field(
        "control_link", "F2 Control link",
        ("fiber-optic", "other jam-resistant (stated)", NOT_STATED),
        "Only when the text says so. Independent of rung.",
    ),
    Field(
        "rung_basis", "F2 Rung basis",
        ("named feature", "described behavior", NOT_STATED),
        "Named: the text names the platform or feature ('FPV', 'fibra óptica'). Described: it "
        "describes the behavior without naming it.",
    ),
    Field(
        "actor_named", "F3 Actor named", None,
        "The organization exactly as the text names it, or 'not named'.",
    ),
    Field(
        "actor_basis", "F3b Actor basis",
        ("claimed by the group", "official attribution", "media attribution", "not attributed"),
        "Never 'inferred from location'.",
    ),
    Field(
        "purpose_effect_primary", "F4 Purpose or effect (primary)",
        ("attrition", "area denial", "coercion", "ISR or targeting", "contraband delivery",
         "signaling or propaganda only", NOT_STATED),
        "The effect the text describes, not the probable motive. Attrition: killing or degrading "
        "an armed rival or force. Area denial: restricting access, harassing, or driving "
        "residents out. Coercion: intimidating civilians, officials or businesses.",
    ),
    Field(
        "purpose_effect_secondary", "F4 Purpose or effect (secondary)",
        ("attrition", "area denial", "coercion", "ISR or targeting", "contraband delivery",
         "signaling or propaganda only", NOT_STATED),
        "Optional. Same values and rules as the primary.",
    ),
    Field(
        "target_category", "F5 Target category",
        ("rival armed group", "state security forces", "civilians or community",
         "community self-defense group", "infrastructure or facility", "mixed", NOT_STATED),
        "Category only (hard rule 4): never units, positions, movements or the response.",
    ),
    Field(
        "casualty_attribution", "F6 Casualty attribution",
        ("drone-attributed explicitly", "event total only", "none reported", NOT_STATED),
        "If drone-attributed explicitly, also fill the killed and injured counts.",
    ),
    Field("killed_drone", "F6 Killed by the drone", None,
          "A number, only when drone-attributed explicitly.", numeric=True),
    Field("injured_drone", "F6 Injured by the drone", None,
          "A number, only when drone-attributed explicitly.", numeric=True),
    Field(
        "displacement_reported", "F7 Displacement reported",
        ("yes", "no", NOT_STATED),
        "A reported consequence only.",
    ),
    Field("displacement_count", "F7 Displacement count", None,
          "A number, only if the text states one.", numeric=True),
)  # fmt: skip

# F8 is multi-select: one yes/blank column per value, so agreement can be scored per value.
CARRIERS: tuple[tuple[str, str], ...] = (
    ("carrier_procurement", "procurement or component seizure"),
    ("carrier_foreign_training", "foreign training mentioned"),
    ("carrier_veteran", "veteran or ex-military mentioned"),
    ("carrier_alliance", "alliance transfer"),
    ("carrier_online", "online footage or tutorial"),
    ("carrier_regulation", "sale regulation"),
)
CARRIER_RULE = (
    "F8 Carrier evidence: mark 'yes' only when the text ties it to this incident or to the "
    "actor's drone capability. An allegation also goes in the claim columns."
)

# Free columns after the scheme's fields.
NOTE_COLUMNS: tuple[tuple[str, str], ...] = (
    ("claim_noted", "Claim in the text? (yes/no)"),
    ("claim_note", "Claim summary (one sentence; claimant by role or institution)"),
    ("minutes", "Minutes spent"),
    ("coder_notes", "Notes and ambiguities"),
)

PRINCIPLES = (
    "Code from the text only: no outside knowledge, and no inference from location, date or a "
    "group's reputation.",
    "'not stated' is a valid value for every field.",
    "Hard rule 4: target category only. Never security-force units, positions, movements, "
    "responses or counter-UAS capability. A cartel's own counter-drone equipment is threat "
    "activity and may be noted.",
    "Hard rule 3: victims, bystanders, journalists and minors are never persons; casualty and "
    "displacement fields are counts. A claimant is a role or institution.",
    "Each row is one record. For news, the row gives the record's date and place: in a long "
    "article or a document that reports several incidents, code only that one.",
    "A 'PiX record' line at the end of a PiX text is PiX's own summary (its event date, its "
    "organization attribution and its categories). Treat its organization as media attribution.",
)
