# ADR 0016: Drone (UAS) coding scheme, draft v0.2

- **Status:** Proposed, 2026-11-28 (draft v0.2). **Scope reduced 2026-11-29** (PLAN.md decision 20; see "Scope for the dashboard" below): the dashboard adopts F8 (carrier evidence) and §4 (claim records) in Phase 3b. The rest of the scheme, the blind validation and the reliability plan are the owner's paper method and are not on the dashboard's roadmap.
- **Relates to:** PLAN.md Phase 3b (IR 8 depth); owner framework `docs/framework/uxs-and-electricity-theft.md` §1 (escalation ladder, categories, PIRs); ADR 0008 (hard rules); ADR 0009 amendment 2 (rungs 6–8); ADR 0013 (person records); ADR 0006 (ACLED terms); ADR 0014 (prompt-change procedure); `docs/capstone_alignment_audit.md`.
- **History:** v0.1 was drafted in the owner's capstone research workspace without the framework in view. v0.2 reconciles it with the framework's escalation ladder, the dashboard's existing fields and the hard rules. The changes are listed under "Changes from v0.1".

## Context
IR 8's weakest part is how capability spreads (PIRs 3–5), and the owner's INTV 498 capstone tests five hypotheses about it (H1 foreign combat training, H2 veteran or mercenary carriers, H3 commercial supply and online diffusion, H4 transfer between cartels through alliances, H5 independent local innovation). The capstone audit found that the dashboard can't test them yet:

- there are no effect, target, casualty-attribution, displacement or carrier fields;
- platform is unknown on 310 of 315 drone events;
- allegations have no record type of their own;
- the 312 existing verdict labels were assigned after seeing the model's output, so they can't serve as independent coding.

This ADR defines the coding scheme the owner hand-codes against and the extraction model will be asked to produce, so the two can be compared field by field.

## Decision (proposed)

### 1. Principles
- **Two record types.** An **Incident** is something that happened. A **Claim** is an allegation or assessment about how capability spreads. A claim never becomes an incident, and an incident's text can also yield claims.
- **Code from the text only.** No outside knowledge, and no inference from location, date or a group's reputation. "Not stated" is a valid value for every coded field.
- **Hard rule 4.** Target category is recorded at category level only. Never unit identity, positions, movements, responses or counter-UAS capability of security forces. A TCO's *own* counter-drone equipment, for example anti-drone weapons in a cartel arsenal, is threat activity and may be recorded.
- **Unit of coding:** the record the model extracted from (an ACLED note or a news document). Cluster-level analysis comes later and is derived.

### 2. Capability: one ladder, two attributes
The framework's escalation ladder stays the single ordinal scale; v0.1's tiers T0–T5 map onto it. The distinctions v0.1 drew that the ladder doesn't are kept as two attributes, so there are never two competing ladders.

| Field | Values | Rule | v0.1 tier |
|---|---|---|---|
| **rung** (ordinal) | 1–2 observation or thermal reconnaissance · 3 FPV or low-level flight without a munition · 4 payload drop · 5 one-way attack (the aircraft is the munition) · 6 coordinated multi-drone operation · 7 relay or repeater · 8 more advanced autonomy · **?** indeterminate | Code the highest rung the text explicitly supports. "?" when the text says only "drone attack" or "drone" with no means stated. Never infer from the group or the date | T0 → 1–2; T1, T2 → 4; T3 → 3 (unarmed FPV) or 5 (one-way); T5 → 6, 7 or 8 |
| **drop_system** (rung 4 only) | improvised single munition · modified or multi-munition system · not stated | Multi-munition means more than one munition per sortie, or a purpose-built release rack the text describes | T1 versus T2 |
| **control_link** | fiber-optic · other jam-resistant (stated) · not stated | Only when the text says so. Independent of rung: a fiber-optic FPV one-way attack is rung 5 with control_link fiber-optic | T4 |
| **rung_basis** | named feature · described behavior | Named: the text names the platform or feature ("FPV", "fibra óptica"). Described: it describes the behavior without naming it | F2b |

For weighted kappa, "?" is handled as its own category, not as an ordinal value. The paper may present a derived T-tier view; the rung and the two attributes remain the stored values.

### 3. Incident fields (the blind-coded set)
Kept small: one coder labels 120+ records, and every added field costs reliability and time.

| # | Field | Values | Rule |
|---|---|---|---|
| F1 | **activity** | use · seizure · procurement or import · assembly or modification · training · prosecution | The six existing values (framework §1). Procurement and assembly stay separate: they are PIR 3–5 evidence |
| F2 | **rung**, **drop_system**, **control_link**, **rung_basis** | see §2 | see §2 |
| F3 | **actor_named** | the organization as named in the text · not named | Exact text; the dashboard's actor normalization is applied after coding, for comparison |
| F3b | **actor_basis** | claimed by the group · official attribution · media attribution · not attributed | Never "inferred from location" |
| F4 | **purpose_effect** (primary; optional secondary) | attrition · area denial · coercion · ISR or targeting · contraband delivery · signaling or propaganda only · not stated | The effect the text describes, not the probable motive. *Attrition:* killing or degrading an armed rival or force. *Area denial:* restricting access, harassing, or driving residents out. *Coercion:* intimidating civilians, officials or businesses |
| F5 | **target_category** | rival armed group · state security forces · civilians or community · community self-defense group · infrastructure or facility · mixed · not stated | Category only (rule 4) |
| F6 | **casualty_attribution** | drone-attributed explicitly · event total only · none reported · not stated | If explicit, also **killed_drone** and **injured_drone** (counts as stated). Counts only, never persons: victims are never recorded as persons (rule 3) |
| F7 | **displacement_reported** | yes (count if stated) · no · not stated | A reported consequence only |
| F8 | **carrier_evidence** (multi-select) | procurement or component seizure · foreign training mentioned · veteran or ex-military mentioned · alliance transfer · online footage or tutorial · sale regulation (state controls on drone or component sales) · none | Tag only when the text ties it to this incident or to the actor's drone capability. Allegations also produce a Claim record |

**The existing mission field stays** (surveillance, route security, overwatch, attack, logistics, coercion or propaganda, surveillance of security forces, monitoring economic activity). Mission is what the drone did; F4 is the effect the text reports. Codebook links: ISR or targeting corresponds to the surveillance missions, and contraband delivery to logistics. Mission and payload are extracted and compared, but they are not in the blind-coded set unless the pilot shows they are needed.

**Derived, not blind-coded:** date and time precision, location and geo precision, source and source type, Admiralty reliability and credibility, extraction confidence, model and prompt version, cluster ID, corpus (ACLED or news).

**Thesis composite:** *control share* = incidents with F4 equal to area denial or coercion ÷ incidents with a stated F4. Report the share of "not stated" beside it, for F4 and for rung, so the reader sees how much each finding rests on.

### 4. Claim records (kept apart from incidents)

| Field | Values or rule |
|---|---|
| claim_summary | One-sentence paraphrase |
| hypothesis | H1 foreign training · H2 veteran carriers · H3 commercial supply and online diffusion · H4 alliance transfer inside Mexico · H5 independent innovation |
| claim_type | allegation · official statement · seizure-based inference · expert assessment |
| claimant | **Role or institution only** ("SSPC statement", "a Proceso reporter", "a U.S. congressional hearing"). Never a person record: journalists are never recorded as persons, and officials only when a source reports them complicit (rule 3) |
| original_source | The earliest traceable source of the claim, as a document or outlet |
| citation_chain | Every stored document that repeats it, in order |
| independent_sources | Count after collapsing derivative reports; reports of one origin count once (the dashboard's relay rule, `app.enrich.dedupe`) |
| specificity | names a person or event · general |
| status | single-source · corroborated · contested · refuted |
| source_rating | Admiralty reliability and credibility of the originating source |
| confidence | low · moderate · high; assigned by the owner at analysis time, never by the model (ICD 203 practice) |

**People named in claims.** If a claim names someone as a trainer, veteran carrier or supplier, the person rules apply (ADR 0013). They are recorded only when the source links them to TCO activity, every attribute is cited and graded and shown as reported, U.S. persons are flagged and hidden by default, and there are no contact or personal-life details. Someone reported only as a foreign-legion volunteer, with no TCO link, is not recorded.

The first test case is the alleged Ukraine training pipeline: trace how many independent originating sources sit behind the articles that repeat it.

### 5. Process before any schema or prompt change
*As of 2026-11-29 this process applies only if the owner takes up the full scheme for the paper; the dashboard's Phase 3b follows "Scope for the dashboard" below and needs no frozen v1.*

1. **Pilot.** *Drawn 2026-11-29: sample `pilot-20261129`, seed 336574904, 20 records (8 news, 12 ACLED), registered in `coding_samples` so validation draws exclude it; packet in `data/raw/coding/pilot-20261129/` (`python -m app.coding.pilot`).* The owner codes 20 records with this draft. They're drawn with a different random seed from the validation sample, their IDs are logged, and they are excluded from validation. Every ambiguity becomes a written rule.
2. **Freeze v1.** Record the final scheme in this ADR, with status Accepted.
3. **Schema and prompt.**
   - Add the v1 fields: new columns or a drone-coding table, plus a `claims` table.
   - Write the new extraction prompt version.
   - Run the ADR 0014 procedure: three runs over a fixed document set, compared with the current prompt.
   - Re-extract drone records through the Batch API, including the ACLED drone pass.
4. **Validation sample.** About 120 records, stratified by corpus (ACLED or news), year, state group (Michoacán, Sinaloa, Guerrero, other) and activity:
   - oversample rare strata, including every non-ACLED record and every 2026 record;
   - add 30–40 Spanish-language outlet articles once news collection has volume, to test extraction on full text;
   - adjust counts after re-extraction.
5. **Blind export.** The model's codes are hidden, order is randomized, and the coder sees only the text and its metadata.
6. **The 312 existing verdict labels are not validation data.** They were assigned after seeing the model's output.

### 6. Reliability plan
- Per field: precision, recall and F1 for the model against the owner's coding, plus Cohen's kappa (weighted for rung, with "?" as its own category).
- Where one value dominates a field (often "not stated"), kappa becomes unstable, so report prevalence-adjusted agreement (PABAK) as well.
- One coder: re-code 30 records after at least two weeks and report intra-rater agreement.
- A second coder may code a subset only within licence limits (see Safeguards).
- The owner's coding is the reference standard, not ground truth. Agreement is not accuracy.

### 7. Anchor incidents for the 2025-11 to 2026-10 gap
Leads from secondary reporting, to verify in primary Spanish-language reporting before anything enters the dataset. A lead whose only source is the capstone's internal reference notes needs a primary report before it can be cited.

| Approx. date | Lead | Surfaced in |
|---|---|---|
| Oct 2025 | Explosive drones detonated outside a prosecutor's office in Tijuana | Secondary press and think-tank commentary |
| Jan 2026 | Explosives dropped on a civilian encampment in Tepalcatepec, Michoacán, filmed and posted | Mexico News Daily |
| May 2026 | Cárteles Unidos armed wing filmed a drone-dropped attack on a CJNG convoy near Cotija | Capstone reference notes (unsourced) |
| May 2026 | Drone-dropped IEDs injured six soldiers and Guardia Nacional members in Michoacán | Capstone reference notes (unsourced). Code target = state security forces with the injured count; never units, positions or the response |
| May 2026 | Arrest of a suspected Gulf Cartel member near the Texas border with 151 drone explosives, 18 drones and anti-drone weapons | Capstone reference notes (unsourced). The anti-drone weapons are the TCO's own capability |
| May 2026 | Reported displacement of up to 1,000 families in Guerrero after drone attacks | Rio Times (low reliability; treat with caution) |
| Oct 2026 | Seizure of 15 FPV drones and 15 spools of fiber-optic cable in Sinaloa | Texas Public Radio; Small Wars Journal |

**Getting verified anchors in:** the dashboard has no manual-entry path today. A verified anchor enters either through its outlet being registered as a feed (the topic-search leads review, ADR 0010 amendment 5), or through a small owner import tool to be built in Phase 3b. That tool would take a cited record (URL, outlet, date) and push it through the normal extraction, never as a hand-typed event.

## Scope for the dashboard (2026-11-29)
The dashboard's end state is the owner's understanding of the southern border mission; the capstone is a side goal. So Phase 3b takes only what IR 8 needs:

- **Adopted:** F8 carrier evidence, with the values and rule in §3 (ADR 0013 for any named facilitator), and §4 claim records. The model proposes claims, shown as reported with their source grade; the owner can dispute or delete them, and confidence stays the owner's (this settles open question 3 for the dashboard unless the owner says otherwise). F1 activity already exists.
- **Measured instead of blind-validated:** after re-extraction the owner labels the news-derived drone records (up to 50) for strict precision in the existing labeling view, as in the Phase 2 and 3 gates.
- **Not adopted:** F2–F7, the blind validation sample and export, the reliability plan (§6), the anchor-import tool (§7) and a data freeze. The pilot export (`pilot-20261129`) stays available; coding it is optional and its notes may refine F8's definitions.

The paper may use the dashboard's records through the CSV export. If the owner wants the full scheme for the paper, it is weighed against the dashboard's roadmap first, and §5 applies.

### Implementation (2026-11-29)
- **Schema (migration 0026):** `events.uxs_carriers` and `uxs_labels.judged_carriers` (F8 values as stored: `procurement_or_components`, `foreign_training`, `veteran_or_ex_military`, `alliance_transfer`, `online_footage_or_tutorial`, `sale_regulation`), both starting empty so existing labels stay current; a `claims` table.
- **Claims as stored:** summary, mechanism (`commercial_procurement`, `foreign_training`, `veteran_or_ex_military`, `alliance_transfer`, `online_diffusion`, `independent_development`; the capstone's H1–H5 map onto these), claim type, claimant (role or institution), cited origin, specificity, the organization if named, an evidence quote, and the source document's citation date and Admiralty grade. §4's citation chain, independent-source count and corroboration status are not stored: they are the owner's analysis across claims.
- **Safeguards in code:** a claimant that the person guards catch as a name becomes a placeholder; evidence quotes go through the third-party and family-detail guards; summaries through the family-detail filter. These reduce the risk and do not prove its absence. The owner's dispute or deletion marks the document hand-corrected, so re-extraction keeps the decision.
- **Prompts:** `extract-v14` (rule 11 carriers, rule 14 claims) and `uxs-v6` (carriers). ACLED verdicts from v4 and v5 stay current; only notes matching the carrier pattern are re-run, on the owner's say (`--requeue-carriers --apply`). News re-extraction is limited to drone documents (`make reextract DRONES=1`).
- **Views:** carrier counts on the unmanned-systems page and a claims list there with dispute and delete (`/claims`); carriers in the UxS labeling view.

- **Test (ADR 0014 procedure), 2026-11-29:** v13 and v14 were each run three times over a fixed set of 252 stored news documents: 120 labeled `extract-v9` documents, 99 extracted drone documents, and 40 drone documents Haiku had judged not relevant (seeded draw). Dry runs: nothing stored; 2,502 calls including retries, $1.97.
  - Round 1: relevance held (labeled set 107 relevant in all three runs under v13, 106 plus one mixed under v14; none of the 40 became relevant). Claims over-fired: off-topic claims (migrant caravans, extortion, bank hacking), two about U.S. or Mexican government operations (hard rule 4), and two summaries naming an official and a columnist (hard rule 3). Rule 14 was narrowed to unmanned systems, barred claims about government or security-force action, and barred names in summaries.
  - Round 2: no summary named a person; claims repeated in three of three runs are on topic (the Ukraine volunteer pipeline, Colombian specialists training operators, component procurement for fiber-optic drones, local manufacture of drone bombs). Off-topic and security-force claims remained in one run of three on a few documents, so storage drops any claim whose summary names a person, has no unmanned-system term, or mentions security forces (conservative: it also drops a few on-topic claims worded around security forces). Events per document were unchanged (266 against 266 on the 245 documents valid in every run). Relevance flips: two documents, one each way.
  - Open: on the same 245 documents v14 recorded about 5% fewer seizures (178 against 188 per run), concentrated in law-enforcement-heavy articles (the capture of "El Chapo Isidro", an army plantation sweep). Whether that is lost recall or stricter reading is not measured.
  - ACLED, `uxs-v6` on the 19 carrier candidates, three runs: carriers on 8 notes (mostly `online_footage_or_tutorial` for attacks filmed and posted; one note with foreign training and veterans), consistent across runs on 7. On 3 notes, all labeled correct, the other fields drifted (missions or payloads); requeueing them would make those labels stale.

## Safeguards
- **Rule 4:** see Principles. The codebook and the prompt both say it.
- **Rule 3 and ADR 0013:** victims, bystanders, journalists and minors are never persons; casualty and displacement fields are counts; claimants are roles or institutions.
- **ACLED licence (ADR 0006):** ACLED notes may be coded by the owner and processed with Claude. Giving them to a second coder, such as a classmate, would likely be redistribution: a second coder's subset should be non-ACLED, freely licensed texts, or cleared with ACLED first. Some outlets' terms (Proceso, Milenio) also bar sharing. Confirm that ACLED's consent covers ACLED-derived figures in a course paper and briefing.
- **Owner judgment:** the scheme, its definitions and the confidence values are the owner's. They shape prompts and analysis and are never stored or shown as sourced fact (rule 2).

## Limits the paper must state
- About 90% of drone events (284 of 315) come from ACLED, so trend findings are ACLED-derived. Reporting intensity may have grown over time, so drone events should be normalized against all ACLED events in the same states before claiming a rise in use. The dashboard stores those events and can produce the denominator.
- About 60% of events (190 of 315) name no actor, which limits actor comparisons.
- Platform is unknown on nearly every record, so rung findings rest on a small explicit subset and on qualitative cases, not on counts. Report the rung "?" share.
- Event-level data has a gap from 2025-11 to 2026-10. ACLED's ~12-month release lag closes only part of it by the data freeze on 2027-02-05 (events through about 2026-01); weekly ACLED counts and verified anchors cover the rest.
- Fatalities are event totals, so lethality can be attributed to drones only where F6 is explicit.
- The capstone's reference notes state the diffusion mechanism (imitation from Ukraine, commercial availability, a freelance pilot labor market) as settled. It is an assumption for the Key Assumptions Check, not a finding.

## Changes from v0.1
1. **Capability:** T0–T5 replaced by the framework ladder (rung 1–8 and "?"), plus drop_system and control_link, so there is one ladder. v0.1's T3 merged unarmed FPV flight (rung 3) with one-way attack (rung 5); they are now separate. T4 (fiber-optic) is a control attribute, not a rung.
2. **Activity:** six values, not four, so procurement and assembly stay visible for PIRs 3–5.
3. **Mission kept** beside purpose_effect, with codebook links between them.
4. **Claimant** is a role or institution, never a person record; the person rules for named carriers are spelled out.
5. **Pilot isolation:** pilot records come from a separate seed and are logged.
6. **Kappa handling:** PABAK added, and "?" handled outside the ordinal scale.
7. **Anchor incidents:** sources marked; rule 4 handling for the security-force case; the ingest path for verified anchors named.
8. **Second-coder licence limits** added.

## Open questions for the owner
1. **Ladder:** keep the framework ladder with the two attributes (this draft), or revise the framework ladder to v0.1's T-order? The second is a framework edit and replaces the rungs the dashboard already derives.
2. **Mission and payload in the blind set:** leave them out (this draft) or add them after the pilot?
3. **Claims extraction:** should the model propose Claim records for the owner to accept, or should claims be owner-coded only?
4. **Corpus for validation:** the stratification includes both ACLED notes and outlet articles. Is that balance right for what "model accuracy" should mean in the paper?
5. **Anchor import tool:** build it in Phase 3b, or verify anchors only through feed registration?
