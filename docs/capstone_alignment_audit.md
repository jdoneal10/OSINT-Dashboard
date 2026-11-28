# Capstone alignment audit: drone panel, sources and PIRs

> UNCLASSIFIED — OPEN-SOURCE INFORMATION ONLY

- **Date:** 2026-11-28. **Scope:** read-only. No collectors, network or model calls were run for this audit, and nothing was changed except this file.
- **Evidence:** code paths with line numbers, `table.column` names, and read-only `SELECT` queries against the local PostGIS database.
- **ACLED attribution:** counts below include data from ACLED (Armed Conflict Location & Event Data), acleddata.com. Under the project's ACLED terms (ADR 0006), these aggregates are for non-profit professional use with attribution, and no ACLED record text is reproduced here. Check that use before the report leaves this machine.

## 1. Executive summary

About half of the capstone's data needs are met today (2 rows BUILT, 9 PARTIAL, 1 NOT BUILT; roughly 50–55%).

What already exists:
- A drone panel covering all 32 Mexican states, not just the border.
- 315 geocoded drone events, with source, Admiralty grade, model and prompt version on each record, and event clustering.
- A per-call AI-use log.
- An owner label set on 312 events.

The three biggest gaps:
1. **The time series breaks for a year.** Event-level drone records run from 2018 to 2025-11-08 (ACLED), then almost nothing until news collection began on 2026-11-11. ACLED releases events about 12 months late. Its weekly aggregates bridge the year only as "air/drone strike" counts per state (29 events).
2. **The schema can't test the thesis yet.** It has no fields for effect (control or coercion versus attrition), target type, injured, displacement or diffusion carrier (foreign training, veterans, alliance transfer, online footage, regulation). Platform is "unknown" on 310 of 315 events, so capability tier is mostly unknowable from current records.
3. **No tooling for blind hand-coding.** There is no export of a stratified sample for independent coding, no Cohen's kappa, and no CSV or Parquet export or dated snapshot. The existing labels are verdicts on the model's output, which is a different design from independent coding.

## 2. Status table (12 requirements)

| # | Capstone need | Status | Evidence | Notes |
|---|---|---|---|---|
| 1 | Incident record schema | PARTIAL | `events` table (§5); `backend/app/enrich/extract.py:110-160` (UxS schema) | Of the 20 listed items, 11 exist in full, 3 in part, 5 are missing and 1 is barred by hard rule 4; see the field map below |
| 2 | Diffusion-carrier records | PARTIAL | `events.uxs_activity` values `procurement_or_import`, `assembly_or_modification`, `training`, `recovery_or_seizure`, `prosecution` (`extract.py:121`); `seizures.substance` | Stored: 234 employment, 80 seizure, 1 training, 0 procurement or assembly. Seizures name "drones" 11 times, never spools, batteries or components. No tags for foreign training, veterans, alliance transfer, online footage or sales regulation |
| 3 | Geographic coverage | BUILT | `backend/app/core/config.py:60` `acled_aoi_phase = 2`; `data/reference/aoi_phase2.geojson` (26 states) plus `aoi_phase1.geojson` (6 border states); `backend/app/enrich/geocode.py:234` | No border-only restriction: all 32 states are in scope. Covered (event counts): MIC 142, SIN 51, GRO 46, JAL 17, CHH 12, SON 9, CHP 8, VER 8, TAM 7, BCN 4, ZAC 2, DUR 2, BCS 2, and 1 each in GUA, MOR, MEX and SLP |
| 4 | Time coverage | PARTIAL | §6 by-year and by-month counts; ADR 0006 line 42 (ACLED ~12-month lag) | 2021 baseline exists (16 events). Continuous from 2023 to 2025-11. **Gap 2025-11-09 to 2026-11-01** (1 event in 2026-07, 1 in 2026-10). News only from 2026-11-11. GDELT reaches back ~3 months only |
| 5 | Source diversity | PARTIAL | §3 | Has Spanish national, regional and government sources, ACLED, think tanks (InSight Crime, Small Wars Journal), drone and defense trade press, and social media relayed by PiX and Dataminr. Missing: academic journals, Mexican security think tanks, Mexican drone-sale regulation (DOF, AFAC), direct Telegram or X |
| 6 | Sourcing and audit trail | PARTIAL | `documents.source_url`, `published_at`, `retrieved_at`, `content_sha256`, `raw_path`; `events.source_key`, `events.attributes->>'source'` | Of 1,847 extracted docs: URL 1,839, hash 1,847, archived raw copy 1,335 (72%; feed-text items keep only the feed snapshot). No author or byline field for APA. ACLED records cite outlet names, not URLs |
| 7 | Validation tooling | PARTIAL | `uxs_labels` (verdict, `wrong[]`, `judged_*`); `backend/app/enrich/evaluate.py:290` `phase3`; `backend/app/api/labels.py:249` (stratified sample for document labels); `docs/evaluations/` | Owner labels on 312 drone events (309 correct, 3 partial). Precision and field-error counts exist. No blind coding export, no kappa or other agreement statistic, no recall by field |
| 8 | Rumor and claim handling | PARTIAL | `sources.reliability`; `events.credibility`; `event_clusters.n_independent_sources`, `reliability`, `credibility`; `backend/app/enrich/admiralty.py`; `backend/app/enrich/analyze.py:53-58` | Single-source items stay low: PiX and Dataminr sources are graded D, and their events carry credibility 6 ("cannot be judged"). A single news report gets 3; multi-source clusters reach 1. No separate "allegation" record type: a claim like Ukraine training would become an event or nothing |
| 9 | Analysis and export | PARTIAL | `frontend/src/pages/PriorityPage.tsx`; `backend/app/api/priority.py:99`; `data/raw/_backups/*.dump` | Has a map, monthly trend by activity, ladder, and breakdowns by platform, mission, payload, capability and state. No breakdown by actor, no CSV or Parquet export, no dated snapshot other than whole-database dumps |
| 10 | AI-use documentation | BUILT | `llm_usage` (called_at, stage, model, prompt_version, tokens, cost); `events.llm_model`, `prompt_version`; `uxs_classifications.classified_at`, `llm_model`, `prompt_version` | Prompt **text** is versioned only through git history (e.g. `extract.py:81` `PROMPT_VERSION = "extract-v13"`), not archived per version |
| 11 | Collection management view | NOT BUILT | `PLAN.md:48-58` (source-to-IR table, docs only) | No PIR-to-indicator-to-source matrix and no gap view. The Emerging patterns page and the topic-search leads list are related but are not collection management |
| 12 | Unmanned ground or maritime | PARTIAL | `events.uxs_platform` values `ugv`, `usv` | The categories exist; 0 records use them |

**Field map for row 1:**

| Status | Fields |
|---|---|
| Present | event date (`event_date`, `time_precision`); location and precision (`geom`, `admin1/2`, `geo_precision`); actor (`actor_events`, `actors.actor_type`); payload (`uxs_payloads`); drone type (`uxs_platform`); source URL and type (`source_url`, `sources.source_type`); source reliability (`sources.reliability`); information credibility (`events.credibility`); extraction confidence (`events.confidence`); model and prompt version; human-validated (`uxs_labels`); cluster id (`cluster_id`) |
| Partial | capability tier: derived ladder rung (`backend/app/analytics/priority.py:46`) plus `uxs_capabilities` (rungs 6–8), but no fiber-optic value. Killed: `fatalities` is the event total, not drone-caused. Language: on documents, not on ACLED events. (Faction is counted under actor, but appears only where the source names it.) |
| Missing | target type (only `surveillance_of_security_forces` as a mission, and ACLED actor roles); injured; unknown casualties; displacement indicator; effect category (`coercion_or_propaganda` mission is a partial proxy) |
| Barred | counter-UAS interaction: CLAUDE.md hard rule 4 excludes security-force capabilities and responses |

## 3. Source inventory (drone-relevant)

Record counts are drone events traced to the source. Docs are all stored documents from it. Status is from `ingest_runs` over the last 7 days.

| Source | Type | Access | Cadence | Lang | Geography | Stored range | Drone events / docs | Status | ToS or licence concern |
|---|---|---|---|---|---|---|---|---|---|
| ACLED events | event data | API (OAuth) | daily 11:00 UTC | en | all Mexico | 2018-01-29 – 2025-11-08 | 284 / — | working (0 new rows: ~12-month release lag) | No raw redistribution; attribution; non-profit (ADR 0006) |
| ACLED weekly aggregates | event data | owner file | manual | en | admin1 | weeks 2025-11 – 2026-11 | 29 drone strikes (counts) | working | Same as ACLED |
| PiX (pixtoday.net) | social aggregator | owner CSV export | manual | en/es | all Mexico | posts 2026-11-02 – 11-25 | 10 / 539 | working (file import only; robots.txt bars fetching) | Owner permission (ADR 0010); grade D |
| Dataminr First Alert | social and media alerts | email digest → inbox | daily 10:00 HST | en | Mexico watchlists | 2026-11-17 – 11-28 | 2 / 1,459 | working | Owner licence and permission (ADR 0012); grade D; 100-alert digest cap |
| Infobae México | news | RSS | hourly | es | national | 2026-11-20 – 11-28 | 5 / 1,522 | working | none noted |
| Línea Directa (Sinaloa) | news | RSS | hourly | es | Sinaloa | 2026-11-21 – 11-28 | 3 / 848 | working | reliability C |
| Quadratín Michoacán | news | RSS | hourly | es | Michoacán | 2026-11-21 – 11-28 | 0 / 665 | working (1 drone-word article in 8 days) | none noted |
| Changoonga (Michoacán) | news | RSS | hourly | es | Michoacán | 2026-11-20 – 11-28 | 0 / 314 | working | reliability C |
| Zeta Tijuana | news | RSS | hourly | es | Baja California | 2026-11-11 – 11-28 | 1 / 407 | working | none noted |
| El Financiero | news | RSS | hourly | es | national | 2026-11-19 – 11-28 | 1 / 102 | working | none noted |
| El Norte | news | RSS (summary only) | hourly | es | Nuevo León | 2026-11-11 – 11-28 | 0 / 638 | working | paywall: title and teaser only |
| Proceso, Aristegui, La Silla Rota, Eje Central, OEM, El Imparcial | news | GDELT discovery | 6-hourly | es | national, Sonora | 2026-11 | 0 / 70 | working, often deferred (GDELT 429s) | Proceso's terms bar reproduction (processed, not redistributed) |
| Milenio, Noroeste, Latinus | news | GDELT | — | es | national, Sinaloa | — | 0 | paused (GDELT returns nothing for them) | Milenio's terms bar copying |
| SEMAR, Defensa, Guardia Nacional, SSPC, FGR | government | listing pages | hourly | es | national | 2026-11-14 – 11-28 | 6 / 275 | working (FGR had 4 transient 404s) | gob.mx: personal, non-commercial |
| InSight Crime | think tank | RSS | hourly | en | regional | 2026-11-02 – 11-27 | 0 / 37 | working | no reuse licence stated |
| Small Wars Journal | journal and analysis | RSS + Marginalia hits | hourly | en | regional | 2025-06 – 2026-11 | 3 / 44 | working | none noted |
| Borderland Beat | blog | RSS | hourly | en | Mexico | 2019 – 2026-11 | 0 / 35 | working | relays social media; grade C |
| DroneLife, sUAS News, Unmanned Airspace | trade press | RSS | hourly | en | global | 2026-11-18 – 11-27 | 0 / 99 | working (2 timeouts) | DroneLife written permission (ADR 0010 amdt 2) |
| Defense News, Defensa.com, Infodefensa, Army Recognition | defense press | RSS / GDELT | hourly / 6-hourly | en/es | global | 2026-06 – 11-28 | 0 / 175 | working | trade press |
| Marginalia topic search (`uxs`, `energy`) | search | API (key in header) | daily 14:30 UTC | en | any | 2026-11-28 | leads only (not fetched unless the site has a feed) | working (first runs) | CC BY-NC-SA 4.0 results |
| GDELT topic search (`energy`) | search | API | 6-hourly | es | Mexico | — | — | **not yet succeeded** (query too long, then 429) | free with citation |

**Source registry:** BUILT. The `sources` table has `reliability` (Admiralty A–F), `source_type`, `license_notes`, `terms_url` and `redistribution_allowed`. It is filled from `data/reference/sources.yaml` and from `feeds.yaml`, which records `reliability`, `terms_note` and citations per feed. Information credibility (1–6) is set per event and per cluster.

**Per-record provenance:** source URL (`documents.source_url`), publication date (`published_at`), retrieval date (`retrieved_at`), content hash (`content_sha256`, all docs) and archived copy (`raw_path`, 72% of extracted docs). Raw ACLED pages are under `data/raw/acled/`, gitignored.

## 4. PIR inventory

**Where defined:**
- IR 8 is in `PLAN.md:25`.
- The seven UxS PIRs are in `docs/framework/uxs-and-electricity-theft.md`, §1 "PIRs", labeled as owner judgment.

The PIRs, verbatim:
1. Which cartels are using UxS, and for what missions?
2. Are groups moving from commercial camera drones to FPV or weaponized systems?
3. What countries, suppliers or marketplaces are associated with procurement?
4. Where are training and assembly sites reported?
5. Which individuals or entities are reported as providing technical knowledge, parts or instruction?
6. Are groups using UxS in coordinated attacks, route security or area surveillance?
7. Are there signs of more advanced autonomy, networking, relays or multi-system operations?

**How code uses them:** documentation only. No code references a PIR. The framework's **category lists** (platform, mission, payload, activity, capability) are what drive:
- the extraction schema and prompt (`extract.py:110-160`, `RULES` at `extract.py:344`);
- the ACLED drone pass (`backend/app/enrich/acled_uxs.py:108`);
- the relevance filter's top-priority rule (`backend/app/enrich/local_filter.py:49`);
- the panel breakdowns and ladder (`backend/app/analytics/priority.py:124`).

**PIR → indicator → source mapping:** not built. `PLAN.md:48-58` maps sources to IRs only. The emerging-pattern detector (ADR 0015) and framework §4 "Indicator candidates" are the nearest equivalents.

**Spread of capability:** PIRs 3–5 ask about procurement, training sites and facilitators, which is part of the diffusion question. None asks about alliances, inter-cartel transfer, foreign combat veterans or online diffusion. Stored data hardly answers PIRs 3–5: 1 training event, 0 procurement or assembly events, and no persons recorded as suppliers or technicians.

## 5. Schema dump (drone incident tables)

| Table | Columns (type; NN = not null) |
|---|---|
| `events` | id int NN; event_date date NN; event_type varchar NN; sub_event_type varchar; description text; fatalities int; geom geography(Point); country_iso3, admin1_code, admin2_code, admin1_name, admin2_name, location_name varchar; geo_precision, time_precision smallint; source_id int NN; source_key varchar NN; source_url text; retrieved_at timestamptz NN; confidence numeric; credibility int; llm_model, prompt_version varchar; llm_input_tokens, llm_output_tokens bigint; attributes jsonb NN; cluster_id int; in_aoi bool NN; border_threat varchar; **uxs_activity, uxs_platform** varchar; **uxs_missions, uxs_payloads, uxs_capabilities** varchar[] NN; energy_* and grid fields; created_at, updated_at timestamptz NN |
| `uxs_classifications` (ACLED drone pass) | event_id int NN; notes_sha256 varchar NN; status varchar NN; evidence varchar; classified_at timestamptz; llm_model, prompt_version varchar; token counts; created_at, updated_at |
| `uxs_labels` (owner review) | id int NN; event_id int NN; verdict varchar NN; wrong varchar[] NN; judged_activity, judged_platform varchar NN; judged_missions, judged_payloads, judged_capabilities varchar[] NN; prompt_version varchar; note text; created_at, updated_at |
| `event_clusters` | id int NN; first_date, last_date date NN; event_type varchar NN; centroid geography; admin1_code varchar; n_events, n_documents, n_independent_sources int NN; reliability varchar; credibility smallint; confidence numeric; conflicts jsonb NN |
| `actor_events` | actor_id int NN; event_id int NN; role varchar NN (actor1, actor2, assoc_actor1/2, perpetrator, target) |
| `event_documents` | event_id int NN; document_id int NN |
| `sources` | id; slug; name; source_type; reliability; homepage_url; terms_url; license_notes; redistribution_allowed bool NN |

## 6. Data profile (read-only queries, 2026-11-28)

- **Total:** 315 drone events (`uxs_activity IS NOT NULL`), all inside the area of interest. They run from 2018-01-29 to 2026-11-27, and 284 are ACLED-derived.
- **By year:** 2018: 2 · 2021: 16 · 2022: 13 · 2023: 37 · 2024: 88 · 2025: 129 · 2026: 30.
- **By month, from 2024-07:**
  - 2024: Jul 15, Aug 12, Sep 4, Oct 4, Nov 7, Dec 9.
  - 2025: Jan 19, Feb 14, Mar 17, Apr 16, May 4, Jun 12, Jul 13, Aug 8, Sep 8, Oct 14, Nov 4.
  - 2025-12 to 2026-06: none.
  - 2026: Jul 1, Oct 1, Nov 28.
- **ACLED weekly drone-strike counts for 2025-11-16 onward (29 events):** Michoacán 8, Sinaloa 8, Guerrero 5, Chihuahua 3, Morelos 2, and 1 each in Jalisco, Guanajuato and Baja California.
- **By actor** (named organizations; one event can have several):
  - Unidentified armed group 117, unidentified gang 64.
  - CJNG 53, La Familia Michoacana 28, Los Viagras 12, CMNG 6, Los Ardillos 5, Sinaloa Cartel 4, Los Mayitos 2.
  - Community militias 13.
  - 190 of 315 events name no organization at all.
- **By source:** see §3. ACLED 284, PiX 10, Infobae 5, and 1–3 each from Línea Directa, Small Wars Journal, SSPC, SEMAR, Dataminr, Zeta Tijuana, FGR and El Financiero.
- **Activity:** employment 234, recovery or seizure 80, training 1.
- **Platform:** unknown 310, FPV 2, small multirotor 2, fixed wing 1.
- **Geocoding:**
  - Point: 314 of 315 (99.7%). Municipality: 308 (98%).
  - `geo_precision`: 1 (exact) 236, 2 (near) 71, 3 (admin-level) 7, null 1.
  - `time_precision`: 1 (day) 260, 2 (week) 44, 3 (month or vaguer) 11.
- **Duplicates and clusters:**
  - Events in clusters: 31. Events in multi-event clusters: 17. Events whose cluster has more than one independent source: 13.
  - Deduplication works in two steps: documents are deduplicated by URL and content hash (`backend/app/enrich/dedupe.py`), then events are clustered by date, place and type. Relays of one X post count as one source (`dedupe.py:57`).
  - ACLED events are not clustered with each other: ACLED already deduplicates its own records. 35 date-and-state pairs still hold more than one drone event, and most are distinct incidents.
- **Human review:**
  - Owner verdicts on 312 of 315 events (`uxs_labels`): 309 correct, 3 partial.
  - These are verdicts on the model's output (the judged fields are frozen copies), not independent coding.
  - On 2026-11-25 the owner accepted these labels as the Phase 3 gate. Most were saved within minutes of each other, which the owner noted at the time.
- **Fatalities:** recorded on 286 events, summing to 108 across 30 events. These are ACLED-style event totals, not deaths caused by the drone.
- **Extraction lineage:**
  - The 284 ACLED events carry their drone verdict in `uxs_classifications` (uxs-v4: 307 rows, uxs-v5: 11), not on the event row.
  - News events show `extract-v13` 22, `extract-v9` 8, `extract-v11` 1, all `claude-haiku-5-5`.
- **Ten most recent drone records:**

| id | date | state | precision (geo) | source | activity | platform | mission | payload | credibility | cluster | prompt |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 270002 | 2026-11-27 | JAL | 1 | El Financiero | seizure | unknown | — | none | 1 | 996 | extract-v13 |
| 269997 | 2026-11-27 | JAL | 2 | Zeta Tijuana | seizure | unknown | — | none | 1 | 996 | extract-v13 |
| 269995 | 2026-11-27 | JAL | 1 | Infobae | seizure | unknown | — | none | 1 | 996 | extract-v13 |
| 269993 | 2026-11-27 | JAL | 1 | SEMAR | seizure | unknown | — | none | 1 | 996 | extract-v13 |
| 269985 | 2026-11-27 | JAL | 1 | FGR | seizure | unknown | — | none | 1 | 996 | extract-v13 |
| 269924 | 2026-11-26 | JAL | 1 | SSPC | seizure | unknown | — | none | 1 | 996 | extract-v13 |
| 268305 | 2026-11-21 | SIN | 1 | Infobae | use | unknown | attack | explosive | 3 | 279 | extract-v9 |
| 270007 | 2026-11-20 | SIN | 1 | Infobae | use | unknown | surveillance | none | 3 | 237 | extract-v13 |
| 269542 | 2026-11-20 | MIC | 2 | PiX | use | unknown | — | none | 6 | 909 | extract-v13 |
| 269190 | 2026-11-20 | SIN | 1 | Infobae | use | fixed wing | overwatch | none | 3 | 444 | extract-v11 |

The six Jalisco rows are one seizure in Ocotlán reported by six sources: cluster 996 groups them as one event with credibility 1.

## 7. Ranked gap list

**Must-have for the thesis:**

| # | Gap | Effort | Depends on |
|---|---|---|---|
| M1 | Fill 2025-11 to 2026-10 at event level, by one or more of: owner PiX export of earlier months, a news-archive backfill for the priority outlets (needs per-site checks), ACLED weekly counts as a stated bridge, or waiting for ACLED's lagged release | M | Source terms (ADR for any new archive access) |
| M2 | Thesis fields: effect category (control and coercion versus attrition), target category (military, police, civilian, rival), injured, displacement indicator, a fiber-optic platform value, and a drone-caused-casualty flag separate from event totals | M | A coding scheme (the next step); a new extraction prompt version with the three-run comparison (ADR 0014 procedure) |
| M3 | Diffusion-carrier tags: procurement channel, seizure items (spools, batteries, components), foreign-training allegation, veteran or mercenary, alliance transfer, online footage or tutorial, regulation | M | M2; rule-3 person safeguards apply to named facilitators |
| M4 | Blind hand-coding workflow: stratified sample export (CSV) with the model's codes hidden, import of your codes, then Cohen's kappa and precision and recall per field | M | M2's field list |

**Should-have:**

| # | Gap | Effort | Depends on |
|---|---|---|---|
| S1 | Claim records kept apart from events: allegations like Ukraine training stored as graded claims with their source, never as incidents | S–M | M3 |
| S2 | CSV or Parquet export plus a dated, read-only snapshot of the drone dataset and its codebook, for reproducibility | S | — |
| S3 | Collection-management matrix: PIR → indicator → source → coverage, with a gap view | M | PIR revision (H1–H5 indicators) |
| S4 | Author and byline field, plus an APA citation string per document | S | — |
| S5 | Panel breakdown by actor and by capability tier over time | S | M2 for tier |

**Nice-to-have:**

| # | Gap | Effort | Depends on |
|---|---|---|---|
| N1 | Archived copy for feed-text documents (28% lack `raw_path`) | S | — |
| N2 | Archive prompt text per version (today only in git history) | S | — |
| N3 | Get GDELT topic search running (split queries are in place; it keeps hitting rate limits) | S | — |
| N4 | UGV and USV watch list (the categories exist; no records) | S | — |

## 8. Risks and unknowns

- **ACLED lag:** about 12 months, so the newest event-level ACLED drone record is 2025-11-08 (ADR 0006). Any 2026 trend rests on news, PiX and Dataminr, which are young and differently graded. Mixing the two corpora risks a coverage artifact being read as a trend.
- **Platform almost always unknown** (310 of 315). ACLED notes rarely name the aircraft, so a capability-tier time series from current data would mostly show the payload ladder (drops), not platform tiers.
- **Fatalities are event totals.** Lethality claims would overstate drone effects without a drone-caused field.
- **Counter-UAS interaction conflicts with hard rule 4.** The rule says to track threats, not friendly forces. Recording downings, jamming or responses is excluded by design; changing that is your decision and needs an ADR.
- **The existing labels aren't intercoder data.** They're verdicts on frozen model output, mostly on ACLED notes, saved quickly. Treating them as independent coding would overstate agreement.
- **Defect found during this audit (mine, from today):** the emerging-pattern detector and ADR 0015's build notes say layer 2 reads "the outlet's text (translated)" for news. In fact `documents.translated_text` is Haiku's English **summary** (`extract.py:309`, `summary_en`; `backend/app/analytics/patterns.py:265`). News phrases would therefore reflect model wording, which ADR 0015 meant to avoid. No candidate was affected, because the news phrase baseline wasn't large enough yet. **Fixed after this audit (2026-11-28):** layer 2 now reads each document's title, teaser and article text as the outlet wrote them.
- **Collector health over the last 7 days:**
  - The GDELT topic search hasn't succeeded yet.
  - FGR had 4 transient 404s, and Unmanned Airspace 2 timeouts.
  - Milenio, Noroeste and Latinus are paused because GDELT returns nothing for them.
  - CBP and OFAC errors are not drone-relevant.
- **Doc drift:**
  - `README.md:25` says only Phases 0 and 1 are complete. Phase 2 is done and Phase 3 is in progress.
  - `README.md:17` still names ADR 0007 (border threats) as the priority focus, not ADR 0009 (UxS and electricity theft).
  - `PLAN.md:53` says Dataminr digests are 12-hour windows; they are now 6-hour, with a second list.
- **Terms of service:**
  - Proceso and Milenio prohibit reproduction, and Milenio is paused. Quoting them in the paper is fair-use citation, not redistribution, but check before quoting at length.
  - PiX disallows automated fetching, so the project imports owner exports only.
- **Classification boundary:** no control markings were found in code, configuration or reference data. The only hits are rule text (`CLAUDE.md:14`, `README.md:73`, ADRs) and a test proving the banner can't be set to "CUI" (`backend/tests/test_charts.py:44`). The database was not scanned for markings in this pass. Earlier scans of PiX and ACLED files found none (ADR 0011, ADR 0010 amendment 4).
- **Not verified:**
  - Whether Dataminr's new electricity list arrives as separate digest files; the parser assumes one list per file (`backend/app/ingest/dataminr.py:291`).
  - What the earlier PiX history holds.
  - Whether the course accepts dataset coding as the "field research study".

## 9. Questions for you

1. **Counter-UAS interaction:** do you want any of it recorded, for example only "drone downed: yes or no" with no unit or response detail? That would need an ADR against hard rule 4.
2. **The 2025-11 to 2026-10 gap:** can you export PiX history for that year, or do you hold any other event-level access, such as a different ACLED tier (a paid-data ADR)? Or will the paper state the gap and use ACLED weekly counts as the bridge?
3. **Intercoder design:** will you code blind, without seeing the model's codes? That decides whether kappa is meaningful and what the export must hide.
4. **Which corpus to sample:** ACLED notes (ACLED-written, licence-bound) or the outlets' own articles? This changes what "model accuracy" measures.
5. **Claims:** should analytic articles (Small Wars Journal, GNET, The War Zone) be coded as sources of claims (H1, H2) separate from incidents?
6. **The ACLED-derived figures** in the paper and briefing: do you have ACLED's consent covering a course deliverable shown to faculty and classmates? ADR 0006 covers professional, non-profit display with attribution.
7. **Geography:** should Zacatecas and Baja California get dedicated regional outlets? Today they have 2 and 4 events, mostly via ACLED and Zeta Tijuana.
