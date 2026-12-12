"""Haiku extraction: English summary + structured events, organizations and seizures.

Input: ``documents`` with ``pipeline_status='relevant'`` (news/press only; the gateway
refuses anything ACLED-derived). Output, all tagged with model + prompt_version + tokens:

- ``documents.translated_text`` <- English summary (ES->EN where needed)
- ``events`` (+ ``event_documents``) with geocoded points and ACLED-compatible event types
- ``seizures`` (+ ``seizure_documents``)
- ``actor_events`` (perpetrator / target) for named organizations only
- ``claims``: allegations and assessments about how drone capability spreads (never events)

Hard rule 3 (ADR 0005): the schema has NO fields for individuals. Only leaders of criminal
organizations, identified as such by the source, may be named, and only in free text
(summary, description, evidence); everyone else is described by role. Organizations named
after families (e.g. "Los Salazar") are organizations.

Re-running with a new ``PROMPT_VERSION`` replaces the document's derived records.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import re
from collections.abc import Callable, Container, Mapping, Sequence
from decimal import Decimal
from typing import Any, ClassVar, Literal, get_args

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, func, select, true
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import (
    Actor,
    ActorAlias,
    Annotation,
    Claim,
    Document,
    Event,
    GridLabel,
    Label,
    Seizure,
    Source,
    UxsLabel,
    actor_events,
    event_documents,
    seizure_documents,
)
from app.db.session import session_factory
from app.enrich import person_guard, persons, text_guard, us_persons
from app.enrich.actors import ActorIndex
from app.enrich.geocode import area_names, geocode, in_aoi
from app.enrich.llm import batch as llm_batch
from app.enrich.llm.client import BudgetPausedError, Gateway, Provenance
from app.enrich.llm.pricing import HAIKU
from app.ingest import publication
from app.ingest.acled import RELIABILITY_CONFIDENCE
from app.reference.normalize import normalize_alias

log = logging.getLogger(__name__)

# v3: reported TCO leaders may be named in free text (ADR 0005)
# v4: smuggling and border-threat priority, border_threat field, threat-only rule (ADR 0007)
# v5: relevance boundaries (South America/Caribbean out; border-crossing context in)
# v6: seizure rules (scope, one record per item, quantity/unit, unidentified drugs, precursors)
# v7: tiered priority (ADR 0009): unmanned systems and electricity theft first; uxs and
#     energy_theft detail on events; drones as a seizure item
# v8: persons linked to criminal activity, with safeguards (hard rule 3; ADR 0008, 0013)
# v9: same instructions as v8, returned as a forced tool call: the v8 schema exceeds the
#     structured-output grammar limit, so no v8 request ever succeeded (ADR 0004 amendment)
# v10: same instructions; PUBLISHED is the local day with its weekday and time, not the UTC
#     day. A calendar line and a date rule were tested and not used: both made the model
#     drop real events (ADR 0004 amendment 2)
# v11: criminal interaction with the grid (ADR 0014): rule 12 becomes grid_interaction with
#     theft as one of six kinds, rule 13 adds energy indicators, and crypto-mining equipment
#     becomes a seizure item
# v12: same instructions; the schema allows 30 seizures and 30 persons (was 10 and 15).
#     Security Cabinet daily roundups list 14-25 separate seizures and were quarantined.
# v13: uxs.capabilities for ladder rungs 6-8: coordinated multi-UxS operations, relays or
#     repeaters, autonomy, as the text reports them (ADR 0009 amendment 2)
# v14: uxs.carriers (diffusion-carrier evidence) and claims about how drone capability
#     spreads, kept apart from events (ADR 0016 F8 and §4; PLAN.md decision 20)
# v15: same instructions; the schema allows 20 events and 50 seizures (was 10 and 30).
#     Roundup articles with 13 events and 40 seizures were quarantined (2026-12-07).
# v16: seizure conveyance and concealment (rule S7): how traffickers moved and hid an item,
#     never how authorities found it (PLAN.md decision 21, smuggling methods by corridor)
#     `make reextract` would now queue v14 documents too; they need it only if they were
#     quarantined, so run it with that in mind
# v17: commercial air conveyances (air_cargo, air_passenger), so airport seizures (ANAM:
#     AICM, AIFA, Cancún) are no longer forced into light_aircraft, parcel or other; a
#     currency code on cash seizures; rule S1 names apócrifo and pirata goods as counterfeit
# v18: monetary instruments (cheques, promissory notes, money orders) are their own substance,
#     never cash; ANAM releases about undeclared cheques were stored as cash (2026-12-11)
PROMPT_VERSION = "extract-v18"
# The owner's labels are on v9, and v10 differs from it only in dates. The labeling top-up
# and `make eval` stay on v9 until the owner moves them, and `make reextract` leaves v9
# records alone: their dates are fixed by reviewed correction, not by replacing the records.
LABELED_VERSION = "extract-v9"
MAX_TEXT_CHARS = 30_000

EventType = Literal[
    "Battles",
    "Violence against civilians",
    "Explosions/Remote violence",
    "Riots",
    "Protests",
    "Strategic developments",
]
OrgType = Literal["cartel", "gang", "faction", "armed_group", "government", "other"]


BorderThreat = Literal[
    "human_smuggling",
    "uas_incursion",
    "laser_strike",
    "gunfire",
    "assault_on_personnel",
    "tunnel",
    "other_border_threat",
]


UxsPlatform = Literal[
    "suas_multirotor", "fpv", "fixed_wing", "heavy_lift_or_hybrid", "ugv", "usv", "unknown"
]  # fmt: skip
UxsMission = Literal[
    "surveillance", "route_security", "overwatch", "attack", "logistics",
    "coercion_or_propaganda", "surveillance_of_security_forces", "monitoring_economic_activity",
]  # fmt: skip
UxsPayload = Literal[
    "explosive_or_grenade", "ied", "camera_or_thermal", "release_mechanism", "supply",
    "loudspeaker_or_light", "none_reported",
]  # fmt: skip
UxsActivity = Literal[
    "employment", "recovery_or_seizure", "procurement_or_import", "assembly_or_modification",
    "training", "prosecution",
]  # fmt: skip
UxsCapability = Literal["coordinated_multi_uxs", "relay_or_repeater", "autonomy"]
UxsCarrier = Literal[
    "procurement_or_components", "foreign_training", "veteran_or_ex_military",
    "alliance_transfer", "online_footage_or_tutorial", "sale_regulation",
]  # fmt: skip
ClaimMechanism = Literal[
    "commercial_procurement", "foreign_training", "veteran_or_ex_military", "alliance_transfer",
    "online_diffusion", "independent_development",
]  # fmt: skip
ClaimType = Literal["allegation", "official_statement", "seizure_based_inference",
                    "expert_assessment"]  # fmt: skip
EnergyMethod = Literal[
    "meter_bypass", "illegal_line_connection", "transformer_or_feeder_tampering",
    "insider_facilitation", "unknown",
]  # fmt: skip
EnergyPowered = Literal[
    "crypto_mining", "cultivation", "drug_lab", "warehouse_or_storage", "refrigeration",
    "communications", "residential_compound", "other",
]  # fmt: skip
EnergyFacilitator = Literal[
    "utility_employee", "contractor", "electrician", "official", "property_manager",
    "none_reported",
]  # fmt: skip
# ADR 0014 (owner framework §2): one grid-interaction kind per event; indicators suggest theft
# without claiming it. Shared with the ACLED grid pass.
GridKind = Literal[
    "theft", "deliberate_outage_or_sabotage", "attack_on_utility_workers",
    "extortion_or_service_control", "infrastructure_theft", "utility_withdrawal",
]  # fmt: skip
EnergyIndicator = Literal[
    "mining_equipment_seized", "high_load_site", "outage_in_contested_area",
    "utility_insider_reported", "fuel_theft",
]  # fmt: skip


class UxsDetail(BaseModel):
    activity: UxsActivity = Field(description="What happened involving the unmanned system")
    platform: UxsPlatform
    missions: list[UxsMission] = Field(
        default_factory=list, max_length=4, description="Uses the text reports"
    )
    payloads: list[UxsPayload] = Field(default_factory=list, max_length=4)
    capabilities: list[UxsCapability] = Field(
        default_factory=list,
        max_length=3,
        description="Ladder rungs 6-8 the text reports; empty when it reports none",
    )
    carriers: list[UxsCarrier] = Field(
        default_factory=list,
        max_length=6,
        description="Diffusion-carrier evidence the text ties to this event or the group's "
        "drone capability; usually empty",
    )


class EnergyTheftDetail(BaseModel):
    method: EnergyMethod
    powered: list[EnergyPowered] = Field(
        default_factory=list, max_length=4, description="What the power fed"
    )
    facilitator: EnergyFacilitator = Field(description="Role only, never a name")
    scale: str | None = Field(
        default=None,
        max_length=200,
        description="kW, MW or equipment count exactly as the text gives it; null if not "
        "stated; never estimated",
    )


class Location(BaseModel):
    place: str | None = Field(
        default=None, description="Town, neighborhood or landmark, as written"
    )
    municipality: str | None = None
    state: str | None = None
    country: str | None = Field(default=None, description="Country name in English")


class ExtractedEvent(BaseModel):
    event_type: EventType
    sub_event_type: str | None = Field(default=None, description="Short label, e.g. 'Armed clash'")
    event_date: str | None = Field(
        default=None, description="YYYY-MM-DD if stated or inferable, else null"
    )
    date_precision: Literal["day", "week", "month", "unknown"]
    location: Location
    fatalities: int | None = Field(default=None, ge=0)
    injured: int | None = Field(default=None, ge=0)
    perpetrators: list[str] = Field(
        default_factory=list, description="Organizations or groups, never people"
    )
    targets: list[str] = Field(
        default_factory=list, description="Organizations or groups, never people"
    )
    description: str = Field(
        description="One or two English sentences; name only reported criminal-group leaders"
    )
    evidence: str = Field(description="Short supporting quote (<= 200 chars) from the text")
    border_threat: BorderThreat | None = Field(
        default=None, description="Priority border-threat category"
    )
    uxs: UxsDetail | None = Field(
        default=None, description="Set when criminal unmanned systems are involved"
    )
    grid_interaction: GridKind | None = Field(
        default=None, description="Criminal interaction with the electrical grid (rule 12)"
    )
    energy_theft: EnergyTheftDetail | None = Field(
        default=None, description="Only when grid_interaction is theft (rule 12)"
    )
    energy_indicators: list[EnergyIndicator] = Field(
        default_factory=list, max_length=5, description="Energy indicators reported (rule 13)"
    )


SeizureUnit = Literal["kg", "lb", "g", "l", "units", "pills", "packages", "doses", "other"]


# How traffickers moved and hid a seized item (rule S7; PLAN.md decision 21). Never how the
# authorities found it: inspections, scanners, dogs, checkpoints and patrols are not methods.
Conveyance = Literal[
    "tunnel", "semi_submersible", "go_fast_boat", "other_vessel", "shipping_container",
    "cargo_truck", "passenger_vehicle", "bus", "rail", "light_aircraft", "air_cargo",
    "air_passenger", "drone", "parcel_or_courier", "on_foot", "other", "not_stated",
]  # fmt: skip
Concealment = Literal[
    "hidden_compartment", "among_legitimate_cargo", "disguised_as_other_goods", "on_body",
    "not_hidden", "not_stated",
]  # fmt: skip
CONVEYANCES: tuple[str, ...] = get_args(Conveyance)
CONCEALMENTS: tuple[str, ...] = get_args(Concealment)


class ExtractedSeizure(BaseModel):
    seizure_date: str | None = Field(
        default=None, description="YYYY-MM-DD of the seizure itself, or null"
    )
    location: Location
    substance: str = Field(
        description="One item category, from the SEIZURE SUBSTANCES list when one fits"
    )
    chemicals: list[str] = Field(
        default_factory=list, description="Precursor or essential chemicals named, if any"
    )
    quantity: float | None = Field(
        default=None,
        ge=0,
        description="Amount of this one item only, as a plain number; null if not stated",
    )
    unit: SeizureUnit | None = Field(
        default=None,
        description="Unit of quantity; 'packages' for packages, bricks or bundles counted "
        "without a weight; 'units' for firearms, rounds, magazines and other counted items",
    )
    seizing_agency: str | None = Field(default=None, description="Agency or force, not a person")
    currency: str | None = Field(
        default=None,
        description="Cash or monetary instruments only: ISO 4217 code of the currency (USD, "
        "MXN, EUR); null if not stated or not money",
    )
    conveyance: Conveyance = Field(
        default="not_stated", description="Rule S7: how traffickers moved this item"
    )
    concealment: Concealment = Field(
        default="not_stated", description="Rule S7: how traffickers hid this item"
    )
    description: str


class ExtractedOrganization(BaseModel):
    name: str
    org_type: OrgType


PersonRole = Literal[
    "leader", "member", "facilitator", "operator_or_technician", "supplier",
    "front_business_owner", "financier", "complicit_official", "associate",
]  # fmt: skip
PersonStatus = Literal[
    "arrested", "charged", "convicted", "sentenced", "extradited", "killed", "fugitive",
    "released", "designated",
]  # fmt: skip
PersonEventRole = Literal[
    "perpetrator", "directed", "arrested", "charged", "convicted_or_sentenced", "extradited",
    "killed", "escaped",
]  # fmt: skip


class PersonEventLink(BaseModel):
    event_index: int = Field(ge=0, description="0-based index into this output's events list")
    role: PersonEventRole


class ExtractedPerson(BaseModel):
    name: str = Field(max_length=120, description="Full name exactly as the text writes it")
    aliases: list[str] = Field(
        default_factory=list, max_length=5, description="Aliases (alias, apodo) as written"
    )
    role: PersonRole = Field(description="How the text links the person to criminal activity")
    organization: str | None = Field(
        default=None, description="Criminal organization named with the person"
    )
    nationality: str | None = Field(
        default=None, description="Country of nationality if the text states it"
    )
    us_nexus: bool = Field(
        description="True if the text reports the person as a U.S. citizen or resident, or "
        "located in the United States"
    )
    reported_minor: bool = Field(description="True if the text says the person is under 18")
    statuses: list[PersonStatus] = Field(default_factory=list, max_length=4)
    title: str | None = Field(
        default=None, max_length=80, description="Rank or post, e.g. 'plaza boss'"
    )
    events: list[PersonEventLink] = Field(default_factory=list, max_length=5)
    evidence: str = Field(description="Short quote (<= 200 chars) linking the person")


class ExtractedClaim(BaseModel):
    summary: str = Field(
        max_length=400, description="One English sentence paraphrasing the claim as reported"
    )
    mechanism: ClaimMechanism
    claim_type: ClaimType
    claimant: str = Field(
        max_length=160, description="Who makes the claim: a role or institution, never a name"
    )
    cited_origin: str | None = Field(
        default=None,
        max_length=200,
        description="The earlier source the text says the claim comes from, else null",
    )
    specificity: Literal["specific", "general"]
    organization: str | None = Field(
        default=None, description="Criminal organization the claim is about, if named"
    )
    evidence: str = Field(description="Short supporting quote (<= 200 chars) from the text")


class Extraction(BaseModel):
    # Too large for the structured-output grammar; see app.enrich.llm.client.uses_tool. With
    # no grammar the model sometimes omits a nullable or list field instead of sending null or
    # []; the defaults on those fields read an omission as empty. The schema sent is
    # unchanged: every property is still listed as required.
    llm_transport: ClassVar[str] = "tool"

    relevant: bool = Field(description="False if the article is not about organized crime")
    summary_en: str = Field(
        description="English summary, 2-4 sentences; name only people listed in persons"
    )
    events: list[ExtractedEvent] = Field(default_factory=list, max_length=20)
    seizures: list[ExtractedSeizure] = Field(default_factory=list, max_length=50)
    organizations: list[ExtractedOrganization] = Field(default_factory=list, max_length=20)
    persons: list[ExtractedPerson] = Field(default_factory=list, max_length=30)
    claims: list[ExtractedClaim] = Field(
        default_factory=list, max_length=10, description="Rule 14; usually empty"
    )

    @field_validator("events", "seizures", "organizations", "persons", "claims", mode="before")
    @classmethod
    def _list_sent_as_string(cls, value: Any) -> Any:
        return decode_list_string(value)


def decode_list_string(value: Any) -> Any:
    """A list the model sent as a JSON string, decoded; anything else is returned unchanged.

    Without the structured-output grammar the model now and then sends a list field as a
    quoted JSON string, sometimes ending in a stray ``,"`` before the closing ``}]`` (seen
    2026-11-22 and 2026-11-25). Only that artifact is repaired; a string that still does not
    decode to a list is left for validation to reject, so the document is quarantined.
    """
    if not isinstance(value, str):
        return value
    text = value.strip()
    for candidate in (text, re.sub(r',\s*"\s*\}\s*\]$', "}]", text)):
        try:
            decoded = json.loads(candidate)
        except ValueError:
            continue
        if isinstance(decoded, list):
            return decoded
    return value


RULES = """You extract structured intelligence from news articles and official press releases \
(Spanish or English) about transnational criminal organizations in Mexico, Central America and \
the U.S. Southwest border. The output feeds an analyst's database; precision matters more \
than coverage. PRIORITIES, in order: (1) criminal use of unmanned systems (drones, ground and \
maritime robots) and criminal interaction with the electrical grid, including electricity \
theft; (2) human smuggling and threats \
to the U.S.-Mexico border such as criminal drone incursions, laser strikes, gunfire at or \
across the border, attacks on border personnel, and cross-border tunnels; (3) everything \
else in scope.

RULES
1. People. List in persons only individuals the text links to criminal activity: leaders, \
members, facilitators, operators or technicians (e.g. drone pilots), suppliers, owners of \
front businesses, financiers, and people the text reports as arrested, charged, prosecuted, \
convicted, extradited, designated or sanctioned for organized-crime activity. Officials \
only when the text reports them as complicit (role complicit_official). NEVER list \
victims, bystanders, witnesses, relatives not themselves reported as involved, \
journalists, minors (anyone the text says is under 18), or officials not reported as \
complicit; refer to them by role ("two victims", "a municipal police officer", "Mexico's \
Security Secretary"), and if a quote would name one of them, choose another quote.
   - Names and aliases exactly as written, including Mexico's "N" surname convention.
   - Never record addresses, phone numbers, emails, ID or account numbers, or health or \
family details, in any field.
   - us_nexus: true only if the text says the person is a U.S. citizen or resident or is in \
the United States. reported_minor: true if the text says the person is under 18.
   - events: link the person to events in this output by 0-based index, with the role the \
text reports.
   - In summary_en, description and evidence, name only people you list in persons.
   - Never put a person in perpetrators, targets or organizations; those lists hold \
organizations only. Organizations whose names include a surname (e.g. "Los Salazar") are \
organizations.
2. Extract only what the text states. Do not infer fatalities, dates or locations that are \
not supported. Use null when unknown. "evidence" must be a short quote from the text.
3. One event per distinct incident (place + time). Background, history and statistics are \
not events. Court cases, arrests, extraditions, sanctions and policy decisions are \
"Strategic developments".
4. Event types (use exactly these):
   - Battles: armed clashes between organized groups, or between a group and security forces.
   - Violence against civilians: killings, kidnappings, disappearances, torture, attacks or \
threats against unarmed people, including bodies found with signs of violence.
   - Explosions/Remote violence: bombs, IEDs, drones, grenades, arson attacks.
   - Riots: violent demonstrations, lynchings, prison riots.
   - Protests: peaceful demonstrations.
   - Strategic developments: arrests, seizures without violence, lab discoveries, \
designations, indictments, extraditions, truces, territory changes without fighting.
5. Seizures. Record seizures of drugs, precursor or essential chemicals, firearms, ammunition, \
explosives, cash, drones and crypto-mining equipment, plus contraband smuggled through a port or \
border crossing (substance "contraband" followed by the goods, e.g. "contraband cigarettes"). \
Laboratories count only if materials were seized. See SEIZURE RULES below.
6. Organizations: list each criminal organization, faction, gang or armed group named, and \
any government force (e.g. SEMAR, Guardia Nacional, CBP). Use the canonical name from the \
KNOWN ORGANIZATIONS list when the text refers to one of them by an alias.
7. Relevance. Set "relevant" to true when the article is about any of: organized-crime activity in \
Mexico, Central America or the U.S. border region; human smuggling or migrant smuggling; criminal \
use of unmanned systems (rule 11) or criminal interaction with the electrical grid (rule 12); \
threats to the border (rule 9); actions against criminal groups operating in the region (arrests, \
prosecutions, extraditions, sanctions, designations), wherever they happen; seizures of drugs, \
precursors, weapons or cash linked to the region (a seizure or arrest in Mexico, Central America \
or the border region counts even when no criminal group is named); or U.S.-Mexico border \
context: border-security \
policy, crossing and port-of-entry developments (closures, customs cooperation, trade-fraud \
enforcement) and official border enforcement statistics (context only: no events, see rule 10). \
Set it to false, with empty lists, for: ordinary politics, business, sport or entertainment; crime \
with no organized-crime or border link, including sexual exploitation or fraud by individuals or \
networks not tied to cartels or smuggling; and crime in South America, the Caribbean or elsewhere \
unless the article ties it to Mexico, Central America or the U.S. border (country profiles of \
those places too).
8. "summary_en" is always in English.
9. border_threat. For each event, set border_threat to one of: human_smuggling (smuggling \
loads, stash houses, smuggling deaths, smuggling organizations and their prosecution), \
uas_incursion (criminal drones crossing or operating at the border), laser_strike (lasers \
aimed at aircraft or border personnel), gunfire (shots fired at or across the border), \
assault_on_personnel (attacks on border officers or soldiers), tunnel (cross-border \
tunnels), other_border_threat (another criminal threat at the border); otherwise null.
10. Threat activity only. Describe what the criminal actors did, where (city, municipality \
or port, as the text gives it, never finer), when, and the outcome. NEVER record the number, \
units, equipment, positions, patrol patterns or response tactics of U.S. or Mexican \
personnel, or the locations of sensors, cameras or towers; leave such details out of \
description and evidence too. An article that only describes law-enforcement or military \
operations, deployments, closures or training produces no events: summarize it in \
summary_en only.
11. uxs. Set uxs on an event that involves drones or other unmanned systems used, seized, \
bought, built, modified, taught or prosecuted in connection with criminal groups (any \
event type; "Explosions/Remote violence" for drone attacks, "Strategic developments" for \
seizures, procurement, workshops, training and prosecutions). Otherwise null.
   - activity: employment (a group used it), recovery_or_seizure, procurement_or_import, \
assembly_or_modification, training, prosecution.
   - platform: suas_multirotor (commercial quadcopters such as DJI or Autel), fpv \
(first-person-view racing-style drones), fixed_wing, heavy_lift_or_hybrid, ugv (ground \
robot), usv (unmanned boat or semi-submersible without crew), unknown when the text does \
not say.
   - missions, as the text reports them: surveillance, route_security, overwatch, attack, \
logistics (carrying drugs or supplies), coercion_or_propaganda, \
surveillance_of_security_forces, monitoring_economic_activity. For \
surveillance_of_security_forces record only what the criminal group did and the place at \
the text's precision; never the units, positions or response (rule 10).
   - payloads: explosive_or_grenade, ied, camera_or_thermal, release_mechanism, supply, \
loudspeaker_or_light; none_reported when the text names none.
   - capabilities, only as the text reports them, never inferred from the platform or the \
group (zero or more): coordinated_multi_uxs (two or more unmanned systems used together in \
one operation, at once or in a planned sequence; not drones only seized, bought or found \
together); relay_or_repeater (a relay, repeater or signal extender used to extend an \
unmanned system's range or control); autonomy (autonomous or pre-programmed navigation, \
automatic target tracking, or AI-assisted control). Usually empty.
   - carriers, evidence of how the capability spread, only when the text ties it to this \
event or to the group's drone capability, never inferred from the platform, the group or the \
date (zero or more, usually none): procurement_or_components (drones or drone components \
such as batteries, motors, fiber-optic spools or release mechanisms bought, imported, \
smuggled or seized in quantity, or a named supplier or purchase channel); foreign_training \
(training abroad or by foreign instructors); veteran_or_ex_military (former soldiers, \
veterans or mercenaries as drone operators or trainers); alliance_transfer (drones, \
operators or know-how passed between criminal groups or allies); \
online_footage_or_tutorial (the group's drone use filmed and posted online, or online \
tutorials or forums used to learn it); sale_regulation (government controls on selling, \
importing or registering drones or components). An allegation also goes in claims (rule 14).
   - Police or military drones are not criminal unmanned systems: never set uxs for them.
12. grid_interaction. Set at most one kind on an event in which the text ties criminal or \
armed actors (a named group or cartel, organized crime, armed men, gunmen) to the electrical \
grid; otherwise null. If several apply, take the first:
   - theft: electricity stolen by or for criminal activity: a raid, discovery, \
investigation, prosecution or official statement about a site, network or facilitator, \
including illegal hookups described in other words ("se colgaban de la red", "toma ilegal \
de luz"). Report the case; never infer a site from consumption, location or appearance.
   - attack_on_utility_workers: criminal or armed actors attack, kill, kidnap, threaten or \
rob crews of the CFE or its contractors (the workers are victims: by role, never in persons).
   - deliberate_outage_or_sabotage: criminal or armed actors cut power or damage \
substations, towers, lines or transformers on purpose, including during roadblocks or clashes. \
The grid must be what they targeted: power lost as a side effect of another attack (a burning \
vehicle or building that damages lines) is not a kind; see outage_in_contested_area.
   - extortion_or_service_control: a criminal group charges for, rations, controls or cuts \
power to a community, or extorts the utility or its contractors.
   - infrastructure_theft: theft of transformers, cable or copper that the text ties to a \
criminal group.
   - utility_withdrawal: the CFE or its contractors suspend work or service in an area \
because of insecurity or criminal threats.
   Not kinds: residents protesting over power service, rates or outages; ordinary outages, \
accidents and weather; theft by thieves the text does not tie to a criminal group; \
household "diablitos" with no criminal-group, drug, mining or storage link (relevant false \
unless the article has another in-scope event).
   energy_theft: fill it only when grid_interaction is theft, else null.
   - method: meter_bypass, illegal_line_connection, transformer_or_feeder_tampering, \
insider_facilitation, unknown.
   - powered, as reported: crypto_mining, cultivation, drug_lab, warehouse_or_storage, \
refrigeration, communications, residential_compound, other.
   - facilitator, as reported, by role only: utility_employee, contractor, electrician, \
official, property_manager, none_reported. Never name the person.
   - scale: the kW, MW or equipment count the text gives (e.g. "300 mining rigs", \
"2 MW"), else null.
13. energy_indicators. On any event, list the facts below that the text reports (empty if \
none). They suggest electricity theft without claiming it: never set grid_interaction or \
energy_theft because of them.
   - mining_equipment_seized: cryptocurrency-mining equipment found in a raid or seizure \
(also a seizure, substance "crypto-mining equipment").
   - high_load_site: a grow, lab or compound that the text reports with heavy electrical \
equipment (grow lights, air conditioning, generators, refrigeration). The equipment must be \
named in the text; a lab, greenhouse or plantation alone does not count.
   - outage_in_contested_area: an outage across an area (a town, neighborhood or region) \
that the text places where a criminal group operates or fights. Power cut to one house or \
building does not count, nor does a protest over outages alone.
   - utility_insider_reported: a CFE or utility employee reported as linked to a criminal \
group.
   - fuel_theft: fuel theft by a criminal group (pipeline taps, huachicol, stolen fuel). Not \
fuel smuggling or tax fraud ("huachicol fiscal", imported fuel declared as something else). \
Fuel theft is never the theft kind.
14. claims. List allegations and assessments the text reports about how criminal groups \
got, learned or spread drone or other unmanned-system capability. Most articles have none: \
leave the list empty. A claim is what someone asserts, not an incident: never turn it into \
an event, and record it even when the article reports no event. Relevance follows rule 7 \
(a claim about criminal drone capability in the region is in scope).
   - Only claims about drones or other unmanned systems and their parts or munitions: how \
a criminal group got them, learned to build or fly them, or passed the capability on. Not \
claims about other crime, other weapons, territory, corruption or official support, \
migration, violence in general, or how dangerous drones are. If no mechanism below fits, \
it is not a claim.
   - Never a claim about what governments, militaries, police or intelligence services \
(Mexican, U.S. or other) did, can do or plan, including their drones, surveillance, \
intelligence sharing or operations against criminal groups (rule 10). A government body \
can be the claimant of a claim about criminal groups.
   - summary: one English sentence that keeps the attribution by role ("A Proceso report \
alleges that ..."). Name no one in it: not the claimant, a journalist, columnist, official, \
analyst or researcher; only people you list in persons may be named.
   - mechanism: commercial_procurement (buying drones or parts, supply chains, smuggling \
or importing them), foreign_training (training abroad or by foreign instructors, including \
fighting in foreign wars to learn), veteran_or_ex_military (former soldiers, veterans or \
mercenaries as operators or trainers), alliance_transfer (drones, operators or know-how \
passed between criminal groups or allies), online_diffusion (learning or spreading the \
capability through online videos, tutorials, forums or social media), \
independent_development (a group building, adapting or developing the capability itself: \
workshops, local manufacture of drones or drone munitions, a group pioneering a technique).
   - claim_type: allegation (an unverified assertion, including anonymous sources and a \
group's own boasts), official_statement (a government body or official asserts it), \
seizure_based_inference (a conclusion drawn from seized items), expert_assessment (an \
analyst, academic, think tank or researcher).
   - claimant: who makes the claim, as a role or institution only ("SSPC", "a Proceso \
reporter", "a U.S. congressional hearing", "a security analyst"); never a person's name, \
even an official's, a journalist's or a columnist's.
   - cited_origin: the earlier source the text says the claim comes from (a report, \
outlet, hearing or agency), else null.
   - specificity: specific (it names a group, person, place or incident) or general.
   - organization: the criminal organization the claim is about, if named, else null.
   - Never record units, positions or capabilities of security forces in a claim (rule 10).

SEIZURE RULES
S1. Not seizures: auctions, forfeiture, return or destruction of goods seized earlier; \
counterfeit or trademark-infringing goods (apócrifo, pirata, falsificado), even at a port or \
customs post; vehicles, property, jewelry or livestock taken from \
suspects (mention them in description only). Court hearings or charges that mention an \
earlier seizure do not create a new one unless the article itself reports that seizure.
S2. One record per item category. Split a mixed load into separate records: each drug on its \
own; firearms; ammunition (rounds or cartridges); magazines; explosives (grenades, IEDs, \
launchers); cash; monetary instruments; precursor chemicals. A rifle with two loaded \
magazines is three records: firearms 1, magazines 2, ammunition = the rounds stated. Never \
add different items together and never give a combined total as one item's quantity. \
Cash is banknotes and coins only. Cheques, promissory notes (pagarés), money orders, bearer \
bonds and other documents to be cashed (documentos cobrables) are substance "monetary \
instruments", never cash; "cheques y efectivo por 260 mil dólares" with no split is one \
monetary instruments record of the total.
S3. substance: use one of the SEIZURE SUBSTANCES names when it fits. Translate street or \
Spanish names ("cristal", "hielo", "crystal" = methamphetamine; "mota", "marihuana" = \
marijuana; "goma de opio" = opium gum; "pastillas de fentanilo", "M30" = fentanyl, unit \
pills). When the text does not say which drug ("illicit substance", "suspected narcotics", \
"probable droga", "packages of an unknown substance"), use "unidentified drug"; never \
guess a drug, and never put "alleged" or "suspected" in substance.
S4. Precursor vs product. A finished drug (powder, crystal, pills, liquid methamphetamine) \
is that drug. Chemicals used to make it are substance "precursor chemicals" with each named \
chemical in "chemicals" and their own quantity. Never record a precursor as the drug, or the \
drug as a precursor; a lab with both gives one record for each.
S5. quantity and unit, as written, for this item only:
   - Weight beats count: "10 packages weighing 12 kg" is 12 kg. Packages, bricks or bundles \
with no weight: the number of packages, unit "packages". "Several" or "various" packages: \
quantity null, unit "packages".
   - Keep the unit the text gives (kg, lb, g, l). Convert tons to kg (1 ton = 1000 kg) and \
ounces to lb (16 oz = 1 lb); never convert between metric and pounds.
   - Words and Spanish numbers to figures: "medio kilogramo" = 0.5 kg; "31 millones 856 \
mil" = 31856000; "dos mil" = 2000. In Spanish text a dot or space can separate thousands \
("1.250 kilos" = 1250 kg) and a comma can be the decimal mark ("2,5 kg" = 2.5 kg); read it \
from context. "About", "more than" or "nearly" a figure: use the figure.
   - Pills or tablets: unit pills. Doses: unit doses. Firearms, rounds, magazines, \
grenades, drones: unit units. Cash and monetary instruments: the amount, unit units, and \
currency as its ISO 4217 code (dólares or USD = USD; pesos = MXN; euros = EUR). One record \
per currency; currency null when the text does not name it.
   - No figure stated: quantity null, unit null (or "packages" per above). Never invent one.
S6. seizure_date is the day of the seizure. If the text only gives the day it was \
announced, use null.
S7. conveyance and concealment: how the traffickers moved and hid this item, as the text \
reports it. Never how the authorities found it: an inspection, scanner, dog, checkpoint, \
patrol or tip is not a method and is never recorded here.
   - conveyance: tunnel (cross-border or underground tunnel); semi_submersible; go_fast_boat \
(lancha, panga, speedboat); other_vessel (fishing boat, cargo ship, yacht); \
shipping_container (sea container at a port); cargo_truck (tractor-trailer, tráiler, box \
truck, freight pickup); passenger_vehicle (car, SUV, pickup or motorcycle carrying \
people); bus (any passenger or commercial bus, its luggage hold included, whether a \
passenger or the driver carried the item); rail; light_aircraft (avioneta, ultralight, \
helicopter: a private or small aircraft, never a commercial flight); air_cargo (commercial air \
freight: an airline's cargo hold, an air cargo terminal, carga aérea or courier freight \
consolidated on a cargo flight); air_passenger (carried by a passenger on a commercial flight, in\
 checked or carry-on baggage or on the body); drone; parcel_or_courier (mail, paquetería, \
courier, envío postal; an individual parcel even when it travels by air); on_foot (backpackers, \
body carriers, pedestrians crossing); other (a stated means that fits none of these). \
not_stated when the text does not say, or the item was found at a home, lab, warehouse, \
field or stash site. One value per item: the means that carried it when it was seized.
   - concealment: hidden_compartment (doble fondo, modified tank, false wall, a built or \
altered space); among_legitimate_cargo (inside produce, furniture or another commercial \
load); disguised_as_other_goods (labeled or packed as something else); on_body (taped to or \
worn by a person); not_hidden (in plain view, or in ordinary bags, suitcases, boxes or a \
cooler with nothing to disguise it); not_stated.

SEIZURE SUBSTANCES
fentanyl; methamphetamine; cocaine; heroin; marijuana; opium gum; unidentified drug; \
precursor chemicals; firearms; ammunition; magazines; explosives; drones; cash; \
monetary instruments; crypto-mining equipment; contraband <goods>"""


_CURRENCY = re.compile(r"^[A-Z]{3}$")


def currency_code(value: str | None) -> str | None:
    """An ISO 4217-shaped code, or None (the model may write "usd" or "US dollars")."""
    code = (value or "").strip().upper()
    return code if _CURRENCY.match(code) else None


def build_system(session: Session) -> str:
    """Deterministic instruction block (cached prefix): rules + known organization aliases."""
    rows = session.execute(
        select(Actor.canonical_name, func.array_agg(ActorAlias.alias))
        .join(ActorAlias, ActorAlias.actor_id == Actor.id)
        .where(Actor.actor_type.in_(["tco", "faction"]))
        .group_by(Actor.canonical_name)
        .order_by(Actor.canonical_name)
    ).all()
    lines = []
    for canonical, aliases in rows:
        others = sorted({a for a in aliases if a and a != canonical})
        lines.append(f"- {canonical}" + (f" (also: {'; '.join(others)})" if others else ""))
    return RULES + "\n\nKNOWN ORGANIZATIONS\n" + "\n".join(lines)


def shown_text(doc: Document) -> str:
    """The title and text the model is shown; person names are checked against it."""
    body = (doc.original_text or doc.summary or "")[:MAX_TEXT_CHARS]
    return f"{doc.title or ''}\n{body}"


def build_user(doc: Document, source: Source) -> str:
    published = publication.describe(doc, source.slug)
    body = doc.original_text or doc.summary or ""
    return (
        f"SOURCE: {source.name}\n{published}\nURL: {doc.source_url or ''}\n"
        f"TITLE: {doc.title or ''}\n\nTEXT:\n{body[:MAX_TEXT_CHARS]}"
    )


# --------------------------------------------------------------------------- storing


def _date(value: str | None, fallback: dt.date) -> tuple[dt.date, bool]:
    try:
        return (dt.date.fromisoformat(value), True) if value else (fallback, False)
    except ValueError:
        return fallback, False


# Seizure substance names (extract-v6, rule S3): the model is asked for these; storage
# folds common variants into them so one drug is never counted under several names.
_HEDGES = ("alleged ", "suspected ", "presumed ", "probable ", "possible ", "apparent ")
_SUBSTANCE_SYNONYMS = {
    "meth": "methamphetamine",
    "crystal": "methamphetamine",
    "crystal meth": "methamphetamine",
    "cristal": "methamphetamine",
    "ice": "methamphetamine",
    "metanfetamina": "methamphetamine",
    "fentanilo": "fentanyl",
    "fentanyl pills": "fentanyl",
    "cocaína": "cocaine",
    "cocaina": "cocaine",
    "marihuana": "marijuana",
    "cannabis": "marijuana",
    "heroína": "heroin",
    "heroina": "heroin",
    "weapons": "firearms",
    "guns": "firearms",
    "armas": "firearms",
    "armas de fuego": "firearms",
    "cartuchos": "ammunition",
    "rounds": "ammunition",
    "cargadores": "magazines",
    "precursors": "precursor chemicals",
    "drone": "drones",
    "dron": "drones",
    "drones (uas)": "drones",
    "uav": "drones",
    "uavs": "drones",
    "cryptocurrency mining equipment": "crypto-mining equipment",
    "crypto mining equipment": "crypto-mining equipment",
    "crypto-mining rigs": "crypto-mining equipment",
    "crypto mining rigs": "crypto-mining equipment",
    "cryptocurrency mining rigs": "crypto-mining equipment",
    "bitcoin mining equipment": "crypto-mining equipment",
    "equipo de minería de criptomonedas": "crypto-mining equipment",
    "ketamina": "ketamine",
    "cheque": "monetary instruments",
    "cheques": "monetary instruments",
    "check": "monetary instruments",
    "checks": "monetary instruments",
    "pagaré": "monetary instruments",
    "pagarés": "monetary instruments",
    "pagare": "monetary instruments",
    "pagares": "monetary instruments",
    "promissory note": "monetary instruments",
    "promissory notes": "monetary instruments",
    "money order": "monetary instruments",
    "money orders": "monetary instruments",
    "monetary instrument": "monetary instruments",
}
MONEY = frozenset({"cash", "monetary instruments"})  # the substances that carry a currency
_UNIDENTIFIED = (
    "illicit substance",
    "unknown substance",
    "unspecified substance",
    "narcotic",
    "drug",
    "droga",
    "estupefaciente",
)


def canonical_substance(raw: str) -> str:
    """Fold a seizure substance into its SEIZURE SUBSTANCES name where the mapping is certain.

    Lower-cases, drops hedges ("alleged", "suspected"), maps known synonyms, and turns
    vague drug wording ("unspecified illicit substance", "suspected narcotics") into
    "unidentified drug". Anything else (e.g. "contraband cigarettes") is kept as written.
    """
    name = " ".join(raw.strip().lower().split())
    for hedge in _HEDGES:
        if name.startswith(hedge):
            name = name[len(hedge) :]
    name = name.removeprefix("unspecified ").removeprefix("unidentified ").removeprefix("unknown ")
    if name in _SUBSTANCE_SYNONYMS:
        return _SUBSTANCE_SYNONYMS[name]
    # "contraband promissory notes": money is never contraband goods (extract-v18)
    bare = name.removeprefix("contraband ").strip("<> ")
    if _SUBSTANCE_SYNONYMS.get(bare) in MONEY:
        return _SUBSTANCE_SYNONYMS[bare]
    if "precursor" in name or "chemical" in name:
        return name
    if name in {"drug", "drugs", "substance", "substances"} or name.startswith(_UNIDENTIFIED):
        return "unidentified drug"
    return name or raw


# Seizure priority (owner judgment, docs/framework/seizure-priority.md). Weapons,
# ammunition, explosives, precursors and cash are always kept at normal priority; small
# drug amounts and contraband goods are low priority. Judged per record, by its own amount.
DRUGS = frozenset(
    {"fentanyl", "methamphetamine", "cocaine", "heroin", "marijuana", "opium gum",
     "unidentified drug"}
)  # fmt: skip
LOW_PRIORITY_KG = {"fentanyl": Decimal(1)}  # all other drugs: DEFAULT_LOW_PRIORITY_KG
DEFAULT_LOW_PRIORITY_KG = Decimal(10)
_KG_PER_UNIT = {
    "kg": Decimal(1),
    "g": Decimal("0.001"),
    "lb": Decimal("0.45359237"),
    "l": Decimal(1),  # liquid drug: about 1 kg per litre
    "pills": Decimal("0.0001"),  # about 0.1 g per pressed pill
}


def seizure_low_priority(substance: str, quantity: Decimal | None, unit: str | None) -> bool:
    """True for contraband goods and for drug seizures below the owner's threshold.

    Doses are retail amounts, so low priority. A drug seizure with no measurable amount
    (null quantity, packages, "other") stays at normal priority: it cannot be sized, and
    hiding it could hide a large load.
    """
    name = canonical_substance(substance)
    if name.startswith("contraband"):
        return True
    if name not in DRUGS:
        return False
    if unit == "doses":
        return True
    if quantity is None or unit not in _KG_PER_UNIT:
        return False
    kg = quantity * _KG_PER_UNIT[unit]
    return kg < LOW_PRIORITY_KG.get(name, DEFAULT_LOW_PRIORITY_KG)


def grid_fields(e: ExtractedEvent) -> tuple[str | None, EnergyTheftDetail | None]:
    """The event's grid-interaction kind and theft detail, made consistent (ADR 0014).

    The database stores the theft detail exactly when the kind is ``theft``. A named
    non-theft kind wins over a stray detail (copper theft is not electricity theft); a detail
    with no kind is a theft case, as under extract-v10; a theft kind with no detail keeps the
    case with method and facilitator unknown rather than dropping it.
    """
    kind, detail = e.grid_interaction, e.energy_theft
    if kind not in (None, "theft"):
        return kind, None
    if detail is not None:
        return "theft", detail
    if kind == "theft":
        return kind, EnergyTheftDetail(method="unknown", facilitator="none_reported")
    return None, None


_PRECISION = {"day": 1, "week": 2, "month": 3, "unknown": 3}
_LINKABLE = {"cartel", "gang", "faction", "armed_group"}


def _actor_ids(
    index: ActorIndex,
    names: list[str],
    org_types: Mapping[str, str],
    citation: dict[str, str],
) -> list[int]:
    """Known actors by alias; unknown names only if extracted as a criminal organization."""
    out: list[int] = []
    for name in names:
        hit = index.match(name)
        if hit is None and org_types.get(normalize_alias(name)) in _LINKABLE:
            hit = index.create(name, name, "armed_group", citation=citation)
        if hit is not None and hit not in out:
            out.append(hit)
    return out


def _named(
    ex: Extraction, text: str, us: Container[int] = ()
) -> tuple[list[str], dict[str, str], dict[str, str]]:
    """The people free text may name, corrections for names the text does not contain, and
    the U.S. persons (``ex.persons`` indices ``us``) it describes by role instead (ADR 0013
    amendment 3)."""
    listed: list[str] = []
    renamed: dict[str, str] = {}
    by_role: dict[str, str] = {}
    for i, p in enumerate(ex.persons):
        if i in us:
            phrase = us_persons.role_phrase(p.role, p.nationality)
            by_role |= {v: phrase for v in (p.name, *p.aliases) if v.strip()}
            continue
        if p.reported_minor:
            continue
        aliases = [a for a in p.aliases if person_guard.in_text(a, text)]
        if name := person_guard.supported_name(p.name, text, aliases):
            listed += [name, *aliases]
            if name != p.name:
                renamed[p.name] = name
    return listed, renamed, by_role


def store_extraction(
    session: Session, doc: Document, ex: Extraction, *, model: str, tokens: tuple[int, int]
) -> dict[str, int]:
    source = session.get_one(Source, doc.source_id)
    confidence: Decimal | None = RELIABILITY_CONFIDENCE.get(source.reliability)
    fallback_date = publication.published_day(doc, source.slug)
    now = dt.datetime.now(dt.UTC)
    llm = {
        "llm_model": model,
        "prompt_version": PROMPT_VERSION,
        "llm_input_tokens": tokens[0],
        "llm_output_tokens": tokens[1],
    }
    prefix = f"doc{doc.id}:"
    # Replace earlier derived records for this document (prompt version changes).
    session.execute(
        delete(Event).where(Event.source_id == doc.source_id, Event.source_key.like(prefix + "%"))
    )
    session.execute(
        delete(Seizure).where(
            Seizure.source_id == doc.source_id, Seizure.source_key.like(prefix + "%")
        )
    )
    session.execute(delete(Claim).where(Claim.document_id == doc.id))
    prior = persons.prior_records(session, doc.id)
    persons.clear_document(session, doc.id)  # person_events also go with the events above
    listed, renamed, by_role = _named(
        ex, shown_text(doc), persons.us_person_indices(session, ex.persons, shown_text(doc), prior)
    )

    def safe(value: str) -> str:
        for wrong, right in renamed.items():
            value = value.replace(wrong, right)
        return text_guard.clean_text(us_persons.describe_by_role(value, by_role, listed), listed)

    doc.translated_text = safe(ex.summary_en)
    for k, v in llm.items():
        setattr(doc, k, v)
    doc.pipeline_status = "extracted" if ex.relevant else "filtered_out"
    if not ex.relevant:
        persons.delete_uncited(session)
        return {"events": 0, "seizures": 0, "persons": 0, "claims": 0}

    citation = {"title": doc.title or "news article", "publisher": source.name,
                "url": doc.source_url or ""}  # fmt: skip
    org_types = {normalize_alias(o.name): o.org_type for o in ex.organizations}
    index = ActorIndex.load(session)
    event_ids: list[int] = []
    for i, e in enumerate(ex.events):
        when, exact = _date(e.event_date, fallback_date)
        geo = geocode(session, place=e.location.place, municipality=e.location.municipality,
                      state=e.location.state, country=e.location.country)  # fmt: skip
        state_name, municipality_name = (
            area_names(session, geo.admin1_code, geo.admin2_code) if geo else (None, None)
        )
        kind, theft = grid_fields(e)
        uxs = e.uxs
        if uxs is not None and government_drone(e.description):
            log.warning("doc %d event %d: drone fields dropped, security forces' drone (rule 4)",
                        doc.id, i)  # fmt: skip
            uxs = None
        ev = Event(
            source_id=doc.source_id,
            source_key=f"{prefix}e{i}",
            source_url=doc.source_url,
            retrieved_at=now,
            confidence=confidence,
            event_date=when,
            event_type=e.event_type,
            sub_event_type=e.sub_event_type,
            description=safe(e.description),
            fatalities=e.fatalities,
            geom=func.ST_GeogFromText(geo.ewkt) if geo else None,
            country_iso3=geo.country_iso3 if geo else None,
            in_aoi=in_aoi(e.location.country, e.location.state),
            border_threat=e.border_threat,
            uxs_activity=uxs.activity if uxs else None,
            uxs_platform=uxs.platform if uxs else None,
            uxs_missions=list(dict.fromkeys(uxs.missions)) if uxs else [],
            uxs_payloads=list(dict.fromkeys(uxs.payloads)) if uxs else [],
            uxs_capabilities=list(dict.fromkeys(uxs.capabilities)) if uxs else [],
            uxs_carriers=list(dict.fromkeys(uxs.carriers)) if uxs else [],
            energy_method=theft.method if theft else None,
            energy_powered=list(dict.fromkeys(theft.powered)) if theft else [],
            energy_facilitator=theft.facilitator if theft else None,
            energy_scale=theft.scale if theft else None,
            grid_interaction=kind,
            energy_indicators=list(dict.fromkeys(e.energy_indicators)),
            admin1_code=geo.admin1_code if geo else None,
            admin2_code=geo.admin2_code if geo else None,
            admin1_name=state_name or e.location.state,
            admin2_name=municipality_name or e.location.municipality,
            location_name=e.location.place,
            geo_precision=geo.precision if geo else None,
            time_precision=_PRECISION[e.date_precision] if exact else 3,
            attributes={
                "perpetrators": e.perpetrators,
                "targets": e.targets,
                "injured": e.injured,
                "evidence": us_persons.withhold(
                    text_guard.clean_quote(e.evidence, listed), by_role, listed
                ),
                "location": e.location.model_dump(),
                "geocode_match": geo.matched if geo else None,
            },
            **llm,
        )
        session.add(ev)
        session.flush()
        event_ids.append(ev.id)
        session.execute(event_documents.insert().values(event_id=ev.id, document_id=doc.id))
        for role, names in (("perpetrator", e.perpetrators), ("target", e.targets)):
            for actor_id in _actor_ids(index, names, org_types, citation):
                session.execute(
                    actor_events.insert().values(actor_id=actor_id, event_id=ev.id, role=role)
                )
    for i, s in enumerate(ex.seizures):
        when, _ = _date(s.seizure_date, fallback_date)
        geo = geocode(session, place=s.location.place, municipality=s.location.municipality,
                      state=s.location.state, country=s.location.country)  # fmt: skip
        quantity = Decimal(str(s.quantity)) if s.quantity is not None else None
        sz_substance = canonical_substance(s.substance)
        sz = Seizure(
            source_id=doc.source_id,
            source_key=f"{prefix}s{i}",
            source_url=doc.source_url,
            retrieved_at=now,
            confidence=confidence,
            seizure_date=when,
            geom=func.ST_GeogFromText(geo.ewkt) if geo else None,
            substance=sz_substance,
            chemical_class=", ".join(s.chemicals)[:64] or None,
            quantity=quantity,
            unit=s.unit,
            low_priority=seizure_low_priority(s.substance, quantity, s.unit),
            seizing_agency=s.seizing_agency,
            currency=currency_code(s.currency) if sz_substance in MONEY else None,
            conveyance=None if s.conveyance == "not_stated" else s.conveyance,
            concealment=None if s.concealment == "not_stated" else s.concealment,
            node_id=geo.node_id if geo else None,
            country_iso3=geo.country_iso3 if geo else None,
            in_aoi=in_aoi(s.location.country, s.location.state),
            admin1_code=geo.admin1_code if geo else None,
            location=s.location.model_dump(),
            **llm,
        )
        session.add(sz)
        session.flush()
        session.execute(seizure_documents.insert().values(seizure_id=sz.id, document_id=doc.id))

    def org_actor(name: str) -> int | None:
        ids = _actor_ids(index, [name], org_types, citation)
        return ids[0] if ids else None

    n_persons = persons.store_persons(
        session,
        ex.persons,
        lambda evidence: persons.citation_for(
            doc, source, evidence, model=model, prompt_version=PROMPT_VERSION
        ),
        actor_id=org_actor,
        event_links=[
            [(event_ids[x.event_index], x.role) for x in p.events if x.event_index < len(event_ids)]
            for p in ex.persons
        ],
        text=shown_text(doc),
        prior=prior,
    )
    persons.delete_uncited(session)
    n_claims = store_claims(
        session, doc, source, ex.claims, listed=listed, safe=safe, actor_id=org_actor,
        model=model, tokens=tokens,
        quote=lambda q: us_persons.withhold(q, by_role, listed),
    )  # fmt: skip
    return {"events": len(ex.events), "seizures": len(ex.seizures), "persons": n_persons,
            "claims": n_claims}  # fmt: skip


UNNAMED_CLAIMANT = "a source the text does not name by role"
# Roles the person guard does not list but claim summaries use ("analyst Ana X", "Ana X, a
# columnist"): a name next to one of them is a person the claim must not name (hard rule 3).
_CLAIM_ROLE = (
    r"(?i:columnists?|columnistas?|analysts?|analistas?|researchers?|investigador(?:a|es)?|"
    r"academics?|académic[oa]s?|experts?|expert[oa]s?|commentators?|writers?|authors?)"
)
_UPWORD = r"[A-ZÁÉÍÓÚÑÜ][^\W\d_]+"
_CLAIM_NAMED = (
    re.compile(rf"{_CLAIM_ROLE}\s+({_UPWORD}(?:[ -]{_UPWORD})+)"),
    re.compile(rf"({_UPWORD}(?:[ -]{_UPWORD})+),\s+(?:an?\s+|the\s+)?{_CLAIM_ROLE}"),
)


# Claim summaries must be about unmanned systems (rule 14) and never about friendly forces
# (hard rule 4). The 2026-11-29 comparison found the model's off-topic and security-force
# claims in one run of three; these drop them. Conservative: a claim that mentions security
# forces at all is dropped, even when its subject is a criminal group.
_CLAIM_DRONE = re.compile(
    r"(?i)\b(?:dron(?:e|es)?s?|UAVs?|unmanned|FPV|quadcopters?|cuadric[oó]pteros?)\b"
)
_CLAIM_FORCES = re.compile(
    r"(?i)\b(?:U\.?S\.?|American|Mexican|Mexico's)\s+(?:drones?|surveillance|military|army|navy|"
    r"operations?|forces|troops|soldiers)\b|surveillance program|operations? against|\bCIA\b|"
    r"special forces|law enforcement|security forces|\bsoldiers\b|\btroops\b|\bpolice\b|"
    r"National Guard|Guardia Nacional"
)


# Hard rule 4 (2026-12-03): the prompt already says police and military drones are never uxs,
# but extract-v9 to v13 stored three Guasave records of the government's drones. Phrasings
# that mean security forces used the drone; tested against all 324 stored uxs records with no
# false match (an attack "on military officers using drones" is the group's drone, and is
# kept). It cannot catch an event whose description never names the drone.
_GOVERNMENT_DRONE = re.compile(
    r"(?i)\b(?:operation|operativo|raid)\b[^;\n]{0,50}?\b(?:used|using|employed|"
    r"with the (?:help|support) of|supported by|aided by)\b[^;\n]{0,50}?\b(?:drones?|UAVs?)\b"
    r"|\b(?:military|army|navy|naval|police|government|U\.S\.|US|American|CBP|Border Patrol) "
    r"(?:drones?|UAVs?)\b"
    r"|\b(?:drones?|UAVs?) (?:of|from|operated by|belonging to) the (?:army|navy|military|police|"
    r"authorities|government|National Guard)\b"
    r"|\b(?:police|army|military|navy|marines|soldiers|troops|National Guard|authorities|"
    r"federal forces|security forces)(?: \w+){0,2} (?:used|deployed|flew|operated) "
    r"(?:(?:a|an|the|its|their|two|three|several) )?(?:\w+ )?(?:drones?|UAVs?)\b"
)


def government_drone(text: str | None) -> bool:
    """True if the text says security forces, not a criminal group, used the drone."""
    return bool(text and _GOVERNMENT_DRONE.search(text))


def claim_problem(summary: str, listed: Sequence[str]) -> str | None:
    """Why a claim may not be stored, or None (hard rules 3 and 4; rule 14's scope)."""
    if names_someone(summary, listed):
        return "names a person"
    if not _CLAIM_DRONE.search(summary):
        return "not about unmanned systems"
    if _CLAIM_FORCES.search(summary):
        return "mentions security forces"
    return None


def names_someone(text: str, listed: Sequence[str]) -> bool:
    """True if a claim summary names a person who is not listed (official, journalist, analyst)."""
    if person_guard.names_third_party(text, listed):
        return True
    allowed = [set(normalize_alias(n).split()) for n in listed]
    for pattern in _CLAIM_NAMED:
        for m in pattern.finditer(text):
            named = set(normalize_alias(m.group(1)).split())
            if not any(len(named & person) >= min(2, len(named)) for person in allowed):
                return True
    return False


def claimant_role(value: str, listed: Sequence[str]) -> str:
    """The claimant as a role or institution: a name the guards catch becomes a placeholder.

    Hard rule 3: a claimant is never a person. The prompt asks for a role; this catches a
    listed person's name or a "journalist X Y" form that slips through. It reduces the risk
    and does not prove its absence, so the owner can dispute or delete any claim.
    """
    text = " ".join(value.split())
    if not text or person_guard.names_third_party(text, ()):
        return UNNAMED_CLAIMANT
    if any(person_guard.in_text(name, text) for name in listed if len(name.split()) >= 2):
        return UNNAMED_CLAIMANT
    return text[:160]


def store_claims(
    session: Session,
    doc: Document,
    source: Source,
    claims: list[ExtractedClaim],
    *,
    listed: Sequence[str],
    safe: Callable[[str], str],
    actor_id: Callable[[str], int | None],
    model: str,
    tokens: tuple[int, int],
    quote: Callable[[str | None], str | None] = lambda q: q,
) -> int:
    """Store a document's claims, cited and graded, never as events (ADR 0016 §4).

    ``quote`` withholds a quote that names a U.S. person (ADR 0013 amendment 3).

    A claim that ``claim_problem`` rejects is dropped and logged, not edited: rewording it
    could change who is said to have claimed what.
    """
    citation = persons.citation_for(doc, source, None, model=model, prompt_version=PROMPT_VERSION)
    stored = 0
    for i, c in enumerate(claims):
        if problem := claim_problem(c.summary, listed):
            log.warning("claim %d of document %d not stored: %s", i, doc.id, problem)
            continue
        stored += 1
        session.add(
            Claim(
                source_key=f"doc{doc.id}:c{i}",
                document_id=doc.id,
                source_id=source.id,
                source_url=doc.source_url,
                reported_on=citation.reported_on,
                summary=safe(c.summary),
                mechanism=c.mechanism,
                claim_type=c.claim_type,
                claimant=claimant_role(c.claimant, listed),
                cited_origin=claimant_role(c.cited_origin, listed) if c.cited_origin else None,
                specificity=c.specificity,
                actor_id=actor_id(c.organization) if c.organization else None,
                evidence=quote(person_guard.safe_quote(c.evidence, listed)),
                reliability=citation.reliability,
                credibility=citation.credibility,
                llm_model=model,
                prompt_version=PROMPT_VERSION,
                llm_input_tokens=tokens[0],
                llm_output_tokens=tokens[1],
            )
        )
    session.flush()
    return stored


MAX_TOKENS = 8000
EFFORT = "low"


def _item(session: Session, doc_id: int) -> llm_batch.BatchItem:
    doc = session.get_one(Document, doc_id)
    source = session.get_one(Source, doc.source_id)
    return llm_batch.BatchItem(
        custom_id=f"doc-{doc_id}",
        document_id=doc_id,
        user=build_user(doc, source),
        provenance=Provenance(document_ids=(doc_id,)),
    )


def _store(doc_id: int, parsed: Extraction, tokens: tuple[int, int]) -> dict[str, int]:
    with session_factory()() as session, session.begin():
        doc = session.get_one(Document, doc_id)
        return store_extraction(session, doc, parsed, model=HAIKU, tokens=tokens)


def _set_status(doc_id: int, status: str) -> None:
    with session_factory()() as session, session.begin():
        session.get_one(Document, doc_id).pipeline_status = status


def batch_job(system: str) -> llm_batch.BatchJob[Extraction]:
    """Extraction as a Message Batches job (backlogs; see app.enrich.llm.batch)."""

    def rebuild(doc_id: int) -> llm_batch.BatchItem:
        with session_factory()() as session:
            return _item(session, doc_id)

    def store(doc_id: int, parsed: Extraction, tokens: tuple[int, int]) -> None:
        _store(doc_id, parsed, tokens)

    return llm_batch.BatchJob(
        stage="extract",
        model=HAIKU,
        prompt_version=PROMPT_VERSION,
        system=system,
        output_model=Extraction,
        max_tokens=MAX_TOKENS,
        effort=EFFORT,
        rebuild=rebuild,
        store=store,
        fail=lambda doc_id: _set_status(doc_id, "quarantined"),
        requeue=lambda doc_id: _set_status(doc_id, "relevant"),
    )


def submit_batch(gateway: Gateway, ids: list[int], system: str) -> int:
    """Send ``ids`` through the Batch API; mark the submitted documents 'batched'."""
    with session_factory()() as session:
        items = [_item(session, doc_id) for doc_id in ids]
    row = llm_batch.submit(gateway, batch_job(system), items)
    if row is None:
        return 0
    with session_factory()() as session, session.begin():
        for doc_id in row.items.values():
            session.get_one(Document, int(doc_id)).pipeline_status = "batched"
    return row.n_requests


def run_collect(gateway: Gateway | None = None) -> dict[str, int]:
    """Store results of finished extraction batches (pipeline stage ``collect``)."""
    gateway = gateway or Gateway()
    with session_factory()() as session:
        system = build_system(session)
    return llm_batch.collect(gateway, {"extract": batch_job(system)})


def run_extract(limit: int = 50, gateway: Gateway | None = None) -> dict[str, int]:
    """Extract relevant documents: real-time for a normal run, the Batch API for a backlog.

    A backlog of at least ``llm_batch_threshold`` documents (a backfill, or re-extraction
    after a prompt change) is submitted as one batch at half price; results are stored by
    the ``collect`` stage when the batch ends.
    """
    gateway = gateway or Gateway()
    settings = get_settings()
    counts = {"extracted": 0, "not_relevant": 0, "quarantined": 0, "events": 0, "seizures": 0}
    relevant = (
        select(Document.id)
        .where(Document.pipeline_status == "relevant")
        .order_by(Document.published_at.desc().nulls_last(), Document.id)
    )
    with session_factory()() as session:
        system = build_system(session)
        backlog = session.scalar(select(func.count()).select_from(relevant.subquery())) or 0
        if backlog >= settings.llm_batch_threshold:
            ids = list(session.scalars(relevant.limit(settings.llm_batch_max_requests)))
        else:
            ids = list(session.scalars(relevant.limit(limit)))
    if backlog >= settings.llm_batch_threshold:
        try:
            batched = submit_batch(gateway, ids, system)
        except BudgetPausedError:
            log.warning("budget paused; extraction batch not submitted")
            batched = 0
        log.info("extraction: backlog %d -> %d submitted as a batch", backlog, batched)
        return {"batched": batched}
    for doc_id in ids:
        with session_factory()() as session:
            user = _item(session, doc_id).user
        try:
            result = gateway.call(
                stage="extract",
                model=HAIKU,
                prompt_version=PROMPT_VERSION,
                system=system,
                user=user,
                output_model=Extraction,
                provenance=Provenance(document_ids=(doc_id,)),
                max_tokens=MAX_TOKENS,
                effort=EFFORT,
            )
        except BudgetPausedError:
            log.warning("budget paused; stopping extraction")
            break
        if not result.ok or result.parsed is None:
            _set_status(doc_id, "quarantined")
            counts["quarantined"] += 1
            continue
        stored = _store(doc_id, result.parsed, (result.input_tokens, result.output_tokens))
        counts["extracted" if result.parsed.relevant else "not_relevant"] += 1
        counts["events"] += stored["events"]
        counts["seizures"] += stored["seizures"]
    log.info("extraction: %s", counts)
    return counts


CORRECTED = "Hand-corrected:"


def mark_corrected(session: Session, document_id: int, what: str) -> None:
    """Note that the owner corrected this document's derived records, so re-extraction skips it.

    Re-extraction deletes and rebuilds the summary, events, seizures and person claims, which
    would undo the correction. Call this in the transaction that makes the correction. The
    note is an annotation, so it is never sent to the model.
    """
    body = f"{CORRECTED} {what}"
    target = {"target_table": "documents", "target_id": document_id}
    if not session.scalar(select(Annotation.id).filter_by(**target, body=body).limit(1)):
        session.add(Annotation(**target, body=body))
        session.flush()


# Documents worth re-extracting for carriers and claims (extract-v14): title or text about
# drones or other unmanned systems, in Spanish or English. Postgres regex, case-insensitive.
DRONE_TEXT_PATTERN = (
    r"(\mdron(e|es)?s?\M|\mUAVs?\M|unmanned|no tripulad|quadcopter|cuadric[oó]ptero|\mFPV\M"
    r"|semi-?submersible|semisumergible|narco-?sub)"
)


INSTRUMENT_TEXT_PATTERN = (
    r"cheque|pagar[eé]|promissory|money order|giro postal|documentos? cobrables?"
)


def mark_for_reextraction(
    *,
    drones_only: bool = False,
    seizures_only: bool = False,
    unlocated_seizures: bool = False,
    instruments: bool = False,
) -> int:
    """Queue documents Haiku processed under an older prompt version (a backfill; batched).

    Covers documents it extracted and documents it judged not relevant. Documents whose
    records the owner has labeled (record labels, or grid or UxS labels on their events) are
    skipped: re-extraction would replace those records, and their labels must keep judging
    the version they were made on. So are documents marked by ``mark_corrected``.
    ``drones_only`` limits the queue to documents whose title or text matches
    ``DRONE_TEXT_PATTERN`` (the extract-v14 carrier and claim backfill); ``seizures_only``
    to documents with a stored seizure (the extract-v16 smuggling-method backfill).
    ``unlocated_seizures`` queues, under any prompt version but v9, documents with a seizure
    that has no point and no stored location (extracted before ``Seizure.location``), so a
    gazetteer fix reaches them; later ones are repaired by ``app.enrich.geocode --repair``.
    ``instruments`` queues documents with a cash seizure whose text names a cheque, promissory
    note or money order (the extract-v18 backfill: those were stored as cash).
    """
    corrected = select(Annotation.target_id).where(
        Annotation.target_table == "documents", Annotation.body.startswith(CORRECTED)
    )
    labeled = select(Label.document_id).where(Label.target_table.in_(("events", "seizures")))
    grid_labeled = select(event_documents.c.document_id).join(
        GridLabel, GridLabel.event_id == event_documents.c.event_id
    )
    uxs_labeled = select(event_documents.c.document_id).join(
        UxsLabel, UxsLabel.event_id == event_documents.c.event_id
    )
    with session_factory()() as session, session.begin():
        text = func.concat_ws("\n", Document.title, Document.original_text)
        docs = session.scalars(
            select(Document).where(
                text.op("~*")(DRONE_TEXT_PATTERN) if drones_only else true(),
                Document.id.in_(select(seizure_documents.c.document_id))
                if seizures_only
                else true(),
                Document.id.in_(
                    select(seizure_documents.c.document_id)
                    .join(Seizure, Seizure.id == seizure_documents.c.seizure_id)
                    .where(Seizure.geom.is_(None), Seizure.location.is_(None))
                )
                if unlocated_seizures
                else true(),
                Document.id.in_(
                    select(seizure_documents.c.document_id)
                    .join(Seizure, Seizure.id == seizure_documents.c.seizure_id)
                    .where(Seizure.substance == "cash")
                )
                & text.op("~*")(INSTRUMENT_TEXT_PATTERN)
                if instruments
                else true(),
                Document.pipeline_status.in_(("extracted", "filtered_out")),
                Document.prompt_version.is_not(None),  # Haiku has seen it
                Document.prompt_version.not_in(
                    (LABELED_VERSION,) if unlocated_seizures else (PROMPT_VERSION, LABELED_VERSION)
                ),
                Document.id.not_in(labeled),
                Document.id.not_in(grid_labeled),
                Document.id.not_in(uxs_labeled),
                Document.id.not_in(corrected),
            )
        ).all()
        for doc in docs:
            doc.pipeline_status = "relevant"
        return len(docs)


def reprioritize() -> int:
    """Recompute ``low_priority`` on every stored seizure (local only; no API call)."""
    changed = 0
    with session_factory()() as session, session.begin():
        for sz in session.scalars(select(Seizure)):
            low = seizure_low_priority(sz.substance, sz.quantity, sz.unit)
            if sz.low_priority != low:
                sz.low_priority = low
                changed += 1
    return changed


def main(argv: list[str] | None = None) -> int:
    import argparse  # noqa: PLC0415 — CLI only

    parser = argparse.ArgumentParser(prog="python -m app.enrich.extract")
    parser.add_argument(
        "--reextract",
        action="store_true",
        help=f"queue documents extracted before {LABELED_VERSION}; skips labeled and corrected",
    )
    parser.add_argument(
        "--drones-only",
        action="store_true",
        help="with --reextract: only documents about drones or other unmanned systems",
    )
    parser.add_argument(
        "--seizures-only",
        action="store_true",
        help="with --reextract: only documents with a stored seizure (extract-v16 methods)",
    )
    parser.add_argument(
        "--unlocated-seizures",
        action="store_true",
        help="with --reextract: documents with a seizure that has no point or stored location, "
        "under any prompt version",
    )
    parser.add_argument(
        "--instruments",
        action="store_true",
        help="with --reextract: documents with a cash seizure that name cheques or promissory "
        "notes (extract-v18)",
    )
    parser.add_argument(
        "--reprioritize",
        action="store_true",
        help="recompute seizure priority from the owner's thresholds (local, free)",
    )
    args = parser.parse_args(argv)
    if args.reprioritize:
        print(f"Updated priority on {reprioritize()} seizure(s).")
    if args.reextract:
        n = mark_for_reextraction(
            drones_only=args.drones_only,
            seizures_only=args.seizures_only,
            unlocated_seizures=args.unlocated_seizures,
            instruments=args.instruments,
        )
        print(f"Queued {n} document(s); the pipeline batches them.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
