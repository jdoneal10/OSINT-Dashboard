# ADR 0015: Emerging-pattern detection for indications and warning (IR 7)

- **Status:** Accepted by the owner, 2026-11-28, for layers 1 and 2 and the Candidates page (see Owner decisions). **Built 2026-11-28:** `app/analytics/patterns.py` (daily at 15:00 UTC), `/patterns/candidates`, the Emerging patterns page (migration 0024). Layer 3 follows after two weeks of candidates; layer 2a only if raw-text detection proves too noisy. The framework has an "Indicator candidates" section (§4) for promoted items.
- **Relates to:** PLAN.md IR 7 and Phase 5 (alerts), ADR 0008 (hard rules), ADR 0009 (priority
  tiers), ADR 0010 amendment 5 (topic search), ADR 0014 (layers kept apart; assessments as
  analysis), owner framework `docs/framework/uxs-and-electricity-theft.md`.

## Context
IR 7 asks which new indicators should trigger an alert. Today the dashboard can only alert on
what its categories already name: a new category, method or tactic is invisible until the owner
adds it to the framework by hand.

The crypto-farm case shows what is missed. Electricity stolen to power crypto mining, with a
suspected criminal link, appeared in open sources at Nuevo Necaxa, Puebla (January 2025), Tlaola,
Puebla (September 2026) and Culiacán, Sinaloa (November 2026). None of it reached the database
before 2026-11-28, and nothing would have flagged it as new if it had:

- **Collection.** No registered outlet carried the stories. Topic search (ADR 0010 amendment 5)
  addresses this in part.
- **Extraction.** The schemas are closed vocabularies. What a source reports outside them is
  kept only in an event's free-text description, so a new tactic is either forced into
  "other" or dropped. On 2026-11-28 a search hit on cartels using improvised landmines had no
  category to land in.
- **Detection.** No job compares what is reported now with what was reported before.

Baselines are uneven. ACLED holds 112,466 events from 2018-01-01 to 2025-11-15 (a long baseline
for structured fields, ending a year ago). The news corpus starts 2026-11-12: 7,704 documents,
1,836 extracted, about 2,000 news-derived events. A text baseline from news will mean little for
one to two months.

## Decision (proposed)
Detect candidate patterns in three layers, then let the owner decide what becomes an indicator.
Nothing is promoted automatically. Each layer is stored and shown under its own label.

### Layer 1: structured firsts and shifts (local, no API cost)
A daily job over events, by topic and state, reporting:

- **Firsts:** a category value, ladder rung, grid kind, indicator, method or named actor seen
  for the first time in the area of interest, or for the first time in a state.
- **Shifts:** a category's **share** of records rising well above its trailing baseline (for
  example 90 days against the prior 12 months). Shares, not counts, because counts track coverage
  and media attention (the same rule as route shifts).

Each candidate counts **independent sources** (relays of one post count once, as in
`app.enrich.dedupe`) and **distinct places and dates**, and needs at least two of each before it
is shown. One prolific outlet or one viral story never makes a candidate.

### Layer 2: emerging terms (local, no API cost)
Phrases in stored documents (Spanish and English, normalized for accents and case) whose use
rises across independent sources and distinct places against a trailing baseline. Examples of
the kind of phrase it should catch: "granja de criptomonedas", "dron de fibra óptica", "minas
improvisadas". Framework terms already in the taxonomy are excluded, so the list shows what is
new. Stopwords, outlet boilerplate and names of people are excluded; person names are never
candidates (ADR 0013).

### Layer 2a (optional, needs a prompt change): "novel elements" in extraction
One new extraction field: up to three short phrases for anything the source reports that the
event's categories do not cover (a weapon, method, platform, target type or financing scheme).
It feeds layers 1 and 2 with cleaner signal than raw text. Because past prompt additions caused
relevance regressions, it follows ADR 0014's procedure: the new prompt runs three times over a
fixed document set and is compared with the current one before it replaces it, and only then is
anything re-extracted.

### Layer 3: candidate indicators (analysis, labeled as such)
A weekly Sonnet pass over that week's layer 1 and 2 candidates and their cited records. For each
candidate it writes a short note in ICD 203 estimative language:

- what is reported and where, citing every record ID it rests on;
- whether it looks like a new behavior, a spread of a known one, or an artifact of coverage or
  media attention, with its confidence;
- which IR and framework section it would fall under, and a proposed indicator wording.

Notes that cite anything not provided are quarantined, as for cluster assessments. A note is an
analytic product, shown as one, never as sourced fact (hard rule 2). It is advisory: it decides
nothing.

### The owner's loop
A **Candidates** page lists layer 1 and 2 candidates and layer 3 notes, newest first. For each
one the owner can:

- **Promote** it: the owner writes the indicator into the framework as owner judgment, and it
  becomes some or all of an extraction category or indicator (with a prompt version), a search
  term (`search_queries.yaml`), and, in Phase 5, an alert rule.
- **Watch** it: kept on the page, re-scored weekly.
- **Dismiss** it, with an optional note. Dismissed candidates do not return unless their
  evidence at least doubles.

Analyst notes on candidates stay local and are never sent to an LLM (CLAUDE.md).

## Safeguards
- **Threats, not friendly forces (hard rule 4).** Candidates describe TCO behavior only. Reporting
  on security-force tactics, counter-drone measures, positions or responses is excluded from
  layers 1 and 2 and from layer 3's input, the same filter extraction already applies.
- **People (ADR 0013).** No candidate is a person. Person names are excluded from term
  detection, and layer 3 receives no person records.
- **Owner judgment stays labeled (hard rule 2).** A promoted indicator is the owner's, written
  in the framework as such. The detector's output is shown as candidates and analysis.
- **Small numbers.** Most candidates will rest on two or three reports. The page shows the
  evidence count beside every candidate, and nothing is called a trend in the UI: candidates are
  "emerging patterns" until the owner promotes them.

## Cost
Layers 1 and 2 run locally. Layer 3 sends about ten candidates a week with their cited records:
roughly 20–40k input tokens per week through the Batch API, well under $1 a month, inside the
$75 cap. Layer 2a adds a few output tokens per extraction plus the comparison runs (a few dollars,
once).

## How it is built and tested
1. **Owner sign-off** on this ADR and on the open questions.
2. **Layer 1** with fixture tests on synthetic events (firsts, share shifts, the
   independent-source and distinct-place thresholds, the rule 4 exclusion).
3. **Layer 2** with fixture tests on synthetic documents (relays counted once, framework terms
   and person names excluded).
4. **Candidates page** and API, read-only at first.
5. **Layer 3** once layers 1 and 2 have produced candidates for two weeks, with a pydantic schema,
   citation checks and quarantine.
6. **Layer 2a** only if layers 1 and 2 prove too noisy on raw text, and only after the
   three-run comparison.
7. **Backtest:** run layers 1 and 2 over ACLED and the news corpus as of fixed past dates and
   check what they would have flagged. For example, did ACLED's 2024 rise in deliberate outages
   in Chiapas show up as a share shift, and when? This is the only check on lead time available
   before live use.

## Out of scope / needs a separate decision
- Automatic alerts or notifications from candidates (Phase 5 alert rules, after promotion).
- New sources to confirm candidates (each needs its own ADR, as now).
- Any detection of friendly-force patterns (hard rule 4).

## Consequences
- IR 7 gets a concrete mechanism: candidates → owner judgment → indicators → alerts.
- The owner's review load rises by one weekly page. The thresholds and the weekly cadence keep
  it bounded.
- Starting this in Phase 3 moves part of IR 7 ahead of its tier-3 priority (ADR 0009). Layers 1
  and 2 also serve IRs 8 and 9 directly (new UxS methods, new theft methods), which is the
  argument for doing it now.

## Open questions for the owner
1. **Timing:** build now (layers 1, 2 and the page), or after the Phase 3 gate?
2. **Scope:** IRs 8 and 9 only at first, or all topics?
3. **Layer 2a:** try the "novel elements" extraction field now, or only if raw-text detection
   proves too noisy?
4. **Cadence and thresholds:** weekly layer 3 notes; candidates need at least two independent
   sources and two distinct places or dates. Adjust?
5. **Framework:** add an "Indicator candidates" section to the framework where promoted items
   are recorded with their date and the records that prompted them?

## Owner decisions (2026-11-28)
1. **Timing:** build layers 1 and 2 and the read-only Candidates page now, during Phase 3, so they
   gather history while the phase closes. Layer 3 (weekly Sonnet notes) waits for two weeks of
   candidates, as in step 5 above.
2. **Scope:** IRs 8 and 9 first (UxS, grid interactions and energy indicators). Other topics once
   the thresholds are tuned.
3. **Layer 2a:** not now. Term detection runs on stored text; the "novel elements" field is tried
   only if those candidates prove too noisy.
4. **Thresholds:** the defaults stand: at least two independent sources and two distinct places
   or dates per candidate; layer 3 notes weekly.
5. **Framework:** yes. Promoted indicators are recorded in framework §4, "Indicator candidates",
   with their date, the owner's wording, the records that prompted them and the changes they call
   for, all labeled as owner judgment.

## Build notes (2026-11-28)
Decisions made while building, each checked against a backtest:

- **ACLED's cited outlets are its sources.** ACLED is an aggregator: each record names the outlets
  it rests on ("Milenio; El Norte"). Counted as one source, ACLED could never meet the
  two-source threshold, and no backtest would work. Each outlet ACLED cites counts once, and not
  again when the same outlet is also a document source; relays of one post still count once.
- **States are compared by code.** ACLED writes "Mexico" and "Veracruz de Ignacio de la Llave",
  the news extraction "State of Mexico" and "Veracruz"; by name, those looked like firsts.
- **Ladder rungs.** Rungs 3, 4 and 6–8 restate a platform, payload or capability feature, so only
  rung 5 (an FPV carrying explosives) is a feature of its own.
- **Phrases come from the sources' own words and stay within one corpus.** Event descriptions
  are written by extraction, so their wording ("does not name", "the text does") is the model's;
  layer 2 reads the outlet's own words for news (title, teaser and stored article text, in the
  outlet's language) and ACLED's note for ACLED. Corrected 2026-11-28: the first build read
  `documents.translated_text`, which is Haiku's English summary, not a translation, so news
  phrases would have been model wording. No candidate was affected, because the news baseline
  was still building. ACLED notes
  and news articles are written differently, so each corpus is compared only with its own
  history, and a corpus needs 100 older records before its phrases are compared. On 2026-11-28
  the news corpus has 3–4 (UxS, energy), so news phrases start in about a month.
- **Exclusions.** Phrases never cross a sentence or clause break. Phrases with a security-force
  word (rule 4, including counter-drone terms), a person's name (ADR 0013), a place name from the
  records, or a framework taxonomy term are never candidates.
- **Backtest.** As of 2024-09-30 the detector flags the rising share of deliberate outages and
  sabotage (26 records, 6 independent sources, 15 places: the July 2024 Chiapas roadblocks) and
  CJNG's rising share of drone events. As of 2025-06-30 it flags rising fuel-theft indicators and
  the phrase "hazardous materials" beside drone explosive devices (June 2025). As of 2026-11-28 it
  finds one candidate: FPV platforms reported for the first time (2026-10-04 and 2026-11-18, two
  sources).
