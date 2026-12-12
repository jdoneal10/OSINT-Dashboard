# PLAN.md — Cartel OSINT Dashboard

**Owner:** Justin O'Neal
**Classification of this workspace:** UNCLASSIFIED — open-source information only
**Platform:** Mac Mini M5 Pro, local-first
**Last updated:** 2026-12-07

---

## 1. Purpose

A personal, unclassified OSINT workspace that collects, geolocates, and analyzes open-source reporting on transnational criminal organizations (TCOs) operating between Central America and the U.S. Southwest Border. It gives the owner an initial look before their own analysis. It complements, and never substitutes for or ingests from, official systems (ADR 0008).

**Audience:** the owner, for personal use. Code and UI stay presentable to a professional audience.

**End state (owner, 2026-12-09; decision 24):**
1. **Main goal:** advanced, critical analysis that answers the IRs, with expert-level recommendations for the owner to weigh.
2. **After that:** automated executive-level visuals that present that analysis.

Panels serve these goals; they are not goals in themselves. A new source does not need a panel of its own, and views will be consolidated as the analysis matures.

## Status (2026-12-11)

**Where we are.** Phases 0–2 are complete (the Phase 2 extraction gate passed on 2026-11-19 at 88.1% strict precision). **Phase 3 passed its gate with caveats on 2026-11-29** (owner decision; PR #5). **Phase 3b closed on 2026-12-07** (owner decision; news precision 57/57, see below). **Phase 4 passed its gate with caveats on 2026-12-11** (owner decision 26; `docs/evaluations/2026-12-11-phase4-exit-review.md`). Phase 5 is next.

| Phase 4 exit criterion | State |
|---|---|
| IR 4 answerable, with confidence and caveats | Met: 54 watchlist HS codes with Comtrade imports and six mirror partners. "Through which ports" is met but thin: 25 counted-once seizures at five Mexican airports |
| IR 5 answerable, with confidence and caveats | Met: CBP flow shares, attacks on state forces, deduplicated news seizures, stated methods, and ATF southbound firearm traces |
| Route shifts from TCO-side indicators only | Met: all nine route families audited against decision 21 and hard rule 4 |

**Caveats carried forward from the Phase 4 gate:**
- Port evidence is thin: no seaport seizure has been reported since collection began, and Tijuana and Cancún airports are not on the corridor graph.
- The corridor graph has no Gulf or Texas corridors and no southbound firearm edges.
- About 17% of seizures state a smuggling method; news-seizure and method series are too short for change points.
- China's Comtrade figures end in December 2024, and 20 watchlist codes are visible only as mirror trade.
- Designations were barely linked to groups (IR 6): the review named the 34 recorded since 2026-12-09, but only 36 of all 1,440 had a link. **Closed 2026-12-11** (ADR 0021): OFAC's own "Linked To" statements now tie 359 of 1,440 to a known group, each marked as named, linked directly, or linked through one other party. The rest carry no OFAC link, or one that leads to no known group. U.S. persons' listings get none

The Phase 3 gate:

| Phase 3 exit criterion | State |
|---|---|
| ≥ 85% strict precision on UxS and energy samples | Met: UxS 291/292, energy 390/393; accepted by the owner 2026-11-25. Labels are mostly ACLED; news-extraction precision is thinly sampled (8 UxS, 4 energy) |
| Zero person-safeguard violations | Met: 42/42 person labels, none violated |
| IRs 8 and 9 answerable from the dashboard with cited records | Walked through 2026-11-28. IR 8: PIRs 1, 2, 6 and 7 answered; 3–5 (procurement, training sites, facilitators) thin. IR 9: the electricity panel now shows reported grid interactions (70) and indicators (386) on separate tabs, but no reported theft case exists: a collection gap, now targeted by topic search and a Dataminr electricity list. Passed with caveats by the owner on 2026-11-29 |

**Caveats carried forward from the Phase 3 gate:**
- IR 9 has no reported electricity-theft case yet: a collection gap, targeted by topic search and the Dataminr electricity list. ADR 0014 layer 3 (municipal assessments) is not built.
- IR 8 PIRs 3–5 are thin: Phase 3b's diffusion-carrier tags and claim records address them.
- The precision labels were mostly ACLED (news: 8 UxS, 4 energy). **Closed by Phase 3b's news precision check (2026-12-07):** news UxS 57/57 (100%, 95% CI 93.7–100%) and news grid 62/62 (`docs/evaluations/2026-12-07-extraction-extract-v9.md`).
- Still open: the PiX organization importer (waits for the owner's export). GDELT topic search first succeeded on 2026-12-02 and has run since, between rate limits.

**Built in Phase 3b (2026-11-29 to 12-07):** carrier tags and claim records (`extract-v14`, `uxs-v6`); the drone-records CSV export; the IR 8 collection-gap table; map snapshots; seizure deduplication (ADR 0017); the Mexico infrastructure layer (ADR 0018); news sitemaps in place of stalled GDELT feeds; new and restored outlets (ADR 0010 amendments 6–11).

**Next, in order:**
1. **Phase 4 merged 2026-12-11** (PR #7). Next: designation links (ADR 0021, branch `designation-links`).
2. **Phase 5** (Central America, analysis and alerts), on a fresh branch, starting with the Phase 4 caveat that fits it: the missing corridors.
3. **ADR 0015 follow-ups:** weekly layer 3 notes once candidates have run two weeks (from about 2026-12-12); news phrases start when that corpus has 100 older records (about late December).
4. **Owner exports:** the PiX organization dataset; earlier PiX event history if available.

**Open owner items:** Dataminr delivery (the 12:00–18:00 HST digest never arrives, and the Energy list has sent nothing since 2026-12-03); Energía Estratégica (paused; Milenio, Noroeste and Latinus are back via sitemaps); the optional pilot coding; confirming that ACLED's consent covers a course paper and briefing.

**Known data limits:** ACLED event-level data lags about 12 months (newest 2025-11); news collection starts 2026-11-11, so 2025-11 to 2026-10 is covered only by ACLED weekly counts. GDELT throttles this client often.

## 2. Intelligence requirements (IRs)

1. **Violence and activity.** Where is TCO violence occurring, by whom, and how is it trending?
2. **Territorial contestation.** Which groups are contesting which territory, and where are frontlines moving (e.g., Sinaloa Cartel internal conflict, CJNG expansion)?
3. **Border correlation.** How do events south of the border correlate with CBP encounter and seizure trends by sector and port of entry?
4. **Foreign precursor movement.** Which precursor and essential chemicals are entering Mexico, through which ports, from which origin countries, and how are those patterns changing?
5. **Smuggling route shifts.** How are drugs, people, and precursors moving along land, maritime, and air corridors, and when does flow measurably shift away from established routes?
6. **U.S. legal and policy actions.** What FTO designations, OFAC sanctions, and DOJ indictments target these groups, and when?
7. **Indications and warning.** What new indicators should trigger an alert? (Emerging-pattern candidates reviewed by the owner before any becomes an indicator: ADR 0015, accepted 2026-11-28; layers 1–2 for IRs 8 and 9 built 2026-11-28, Emerging patterns page; weekly analytic notes follow after two weeks of candidates.)
8. **Unmanned systems (top priority).** Which cartels use drones, UGVs and USVs, for what missions, acquired and adapted how, and is their use escalating (from camera drones to FPV and weaponized systems, coordinated operations)? Seven PIRs are listed in `docs/framework/uxs-and-electricity-theft.md` §1 (ADR 0009).
9. **Electricity theft (top priority).** Which criminal organizations and facilitators steal electricity, by what methods, to power what (crypto mining, cultivation, labs, storage), where and at what scale? Seven PIRs are listed in framework §2 (ADR 0009). Covers criminal interaction with the grid (sabotage, attacks on utility workers, extortion or control of service, infrastructure theft, utility withdrawal) and reported indicators, with municipal assessments labeled as analysis (ADR 0014).

Priority tiers (ADR 0009): IRs 8 and 9 first; human smuggling and border threats (ADR 0007) second; all other IRs third.

IRs 4 and 5 form one supply chain (ports → labs → corridors → crossings) and are modeled as a connected graph.

## 3. Area of interest by phase

| Phase | AOI |
|---|---|
| 1 | U.S.–Mexico border: 6 Mexican border states (BC, SON, CHIH, COAH, NL, TAMPS), 4 U.S. border states, 9 USBP sectors, SW land ports of entry |
| 2–4 | All of Mexico, including interior production regions (Sinaloa, Jalisco, Michoacán, Guerrero) and seaports (Manzanillo, Lázaro Cárdenas, Veracruz, others) |
| 5 | Central American transit corridor (GT, BZ, HN, SV, NI, CR, PA) and Eastern Pacific / Caribbean maritime approaches |

## 4. Data sources (open source; ADR 0008)

| Source | Use | IRs | Phase | Access notes |
|---|---|---|---|---|
| ACLED | Geocoded violence events with named actors (MX/CA coverage from 2018) | 1, 2, 3, 7 | 1 | Free myACLED account; OAuth for API; living dataset (reconcile deletions); no raw redistribution |
| CBP Public Data Portal | SW border encounters; drug seizures by AOR | 3, 5 | 1 | Free CSV; figures revised until FY close — snapshot monthly |
| GDELT 2.0 DOC/GEO API | Multilingual news discovery | 1, 2, 4, 5 | 2 | Free, no key; noisy — local filter first |
| RSS / press releases | InSight Crime, Border Report, CTC Sentinel, CRS, Mexican outlets, DOJ, DEA, USCG, SEMAR, FGR | All | 2 | Free; honor robots.txt and rate limits |
| State Dept FTO list, OFAC SDN list | Designations and sanctions | 6 | 2 | Free; SDN available as XML/CSV |
| SESNSP | Mexican municipal crime incidence | 1, 2 | 2 | Free downloads |
| Official bulletins (Guardia Nacional, Defensa, SSPC with SEMAR and FGR) and ~40 robots-cleared outlets: Mexican national and regional press, drone, defense and energy press, blogs | UxS and electricity-theft cases, seizures, prosecutions | 8, 9 | 3 | Listing pages and RSS; terms recorded per feed; CFE via GDELT and press (ADR 0010) |
| Pixtoday.net exports (events, organization profiles; precursor entities in Phase 4) | Geocoded cartel events incl. drone use; cited organization profiles | 8, 9, 1 | 3 | Owner exports and file import; owner-reported permission; low Admiralty for social-media-derived events (ADR 0010) |
| Telegram public channels | — | — | — | Owner holds a written agreement from Telegram (ADR 0010, Amendment 1); collected through Dataminr First Alert digests (ADR 0012) |
| Dataminr First Alert digests (lists: Southern Border; electricity theft) | Social-media, Telegram and press alerts | 1, 3, 8, 9 | 2 | Email digests in 6-hour windows → local inbox, imported daily; owner's personal licence and written permission (ADR 0012); reliability D; gaps checked per list |
| Marginalia Search API + GDELT taxonomy queries | Framework taxonomy over blogs, small sites and news (topics: energy, UxS) | 8, 9 | 3 | Built 2026-11-28 (ADR 0010 amendment 5): only registered feed sites are fetched; other hits wait as leads for the owner. Free non-commercial Marginalia key; Mojeek is the paid fallback |
| ACLED weekly aggregates (owner download) | Weekly event and fatality counts by admin1 and sub-event type, covering the event-level release lag | 1, 2, 3, 7 | 2 | Joined with ACLED events into one weekly series; ADR 0006 terms (ADR 0011) |
| Strategic-competition sites (owner download; Pixtoday-compiled, cited) | Chinese, Russian and Iranian ports, logistics, drone retail and installations in MX/CA | 4, 8 | 4 | Context layer only; partner security sites dropped under rule 4 (ADR 0011) |
| UN Comtrade | Monthly Mexico imports by HS code and partner (precursors; drones and mining hardware) | 4, 8, 9 | 4 | Free tier with registration |
| DEA Special Surveillance List, INCB precursor tables, InSight Crime precursor research | Build the chemical watchlist and HS mapping | 4 | 4 | Reference only |
| USCG / JIATF-South releases, Central American press | Maritime interdictions, CA seizures | 5 | 5 | Free |
| AIS, Sentinel-2, owner's commercial imagery account | Port calls, imagery supporting reported cases | 4, 5, 8, 9 | 6 (optional) | Licence terms recorded in an ADR first |

Paid trade data (Panjiva, ImportGenius, Sayari, Altana) is out of scope for now. The owner may revisit it later through an ADR (ADR 0008), and the schema leaves a slot for it.

## 5. Architecture

```
Ingestion (APScheduler worker)
  acled · cbp · gdelt · rss · fto/ofac · sesnsp · comtrade
        │  raw snapshots → data/raw/
        ▼
Enrichment pipeline
  local filter (MLX/Ollama) → Haiku 5.5 extract + translate → geocode
  → actor normalization → dedupe/cluster → Sonnet 5.5 escalation
  → Admiralty scoring
        ▼
PostgreSQL + PostGIS  ◄──►  FastAPI  ◄──►  React + MapLibre/deck.gl + ECharts
```

## 6. Data model (core tables)

- `sources` — name, type, Admiralty reliability, license/terms notes
- `documents` — raw article/report, original language text, translation, URL, retrieved_at
- `events` — date, geography point, admin1/admin2, event type, fatalities, confidence, source links
- `actors` + `actor_aliases` — canonical TCO records and every known alias/spelling
- `actor_events` — actor ↔ event with role (perpetrator, target, other)
- `seizures` — date, node, substance, chemical class, quantity + unit, seizing agency, country, source, confidence
- `watchlist` (was `chemical_watchlist`, migration 0029) — slug, name, aliases, CAS, HS code and whether it names the item, control status, role (precursor / pre-precursor / essential / drone component / mining hardware / firearm / ammunition)
- `trade_flows` — Comtrade aggregates by reporter, partner, HS code, month
- `border_metrics` — CBP encounters and seizures by sector/POE, month, snapshot date
- `designations` — FTO, SDN, indictment actions with dates and linked actors
- `nodes` / `edges` — corridor graph (ports, crossings, lab regions, transit hubs; mode per edge)
- `alerts` — rule, trigger time, linked records, status
- `annotations` — analyst notes on any record
- `llm_usage` — model, prompt version, tokens, cost, timestamp

## 7. AI enrichment pipeline

| Stage | Engine | Job |
|---|---|---|
| Relevance filter | Local model (MLX/Ollama) | Drop off-topic GDELT/RSS hits before any API spend |
| Extraction + translation | `claude-haiku-5-5` | ES→EN summary, structured events, actors, locations, seizures, chemicals |
| Analytic layer | `claude-sonnet-5-5` | Resolve conflicting reports, corroboration judgments, route-shift assessments, INTSUM drafts |

**Cost estimate (Nov 2026 pricing):** ~$50/month typical, ~$170/month heavy, ~$50 one-time backfill via Batch API. Budget cap enforced in `llm_usage` (default $75/month). Check whether subscription API credits apply.

**Controls:** pydantic-validated outputs, quarantine on failure, prompt caching on the shared instruction block, Batch API for non-urgent work, model and prompt version stored on every derived record.

## 8. Dashboard views

1. **Operational map** — events (heat + points), time slider, actor and event-type filters, USBP sector and POE overlays
2. **Border panel** — encounters and seizures by sector/POE vs. violence in adjacent Mexican states
3. **News feed** — translated, deduplicated reporting with Admiralty ratings; original text one click away
4. **Actor profiles** — area of activity over time, rivals/allies, designations and indictments timeline
5. **Precursor panel** — Comtrade trends for watchlist HS codes by origin, port seizure timeline, origin → port flow map, caveats displayed
6. **Route view** — corridor graph map (edge weight = volume, color = change), Sankey, route-shift alerts
7. **Alerts** — spike detection, new actor names, new designations, route shifts
8. **INTSUM export** — draft summary for a selected window and AOI, every judgment linked to source records
9. **UxS panel** — map and trend of reported drone, UGV and USV activity by platform, mission and actor; escalation-ladder view; procurement and training reporting
10. **Electricity-theft panel** — reported cases by method, powered activity and facilitator; map and trend; no suspect-site inference
11. **Person view** — people as open sources link them to TCO activity, every attribute cited and graded; U.S. persons not recorded (ADR 0008; ADR 0013 amendment 3)
12. **Emerging patterns** — candidate firsts, rising shares and rising phrases for the owner's review; a candidate becomes an indicator only when the owner writes it into framework §4 (IR 7; ADR 0015)

## 9. Phased roadmap

### Phase 0 — Foundation (~1 week)
- Repo, pre-commit (ruff, mypy, eslint, prettier, gitleaks), Makefile, GitHub Actions (private repo)
- Docker Compose with PostgreSQL 16 + PostGIS; Alembic baseline schema
- FastAPI skeleton with health check; config via pydantic-settings; secrets via `keyring`
- React + TS + Vite skeleton; MapLibre with local PMTiles basemap; classification banner
- Reference data: Phase 1 AOI GeoJSON, USBP sectors and POEs as `nodes`, seed `actor_aliases.yaml` (all entries cited)
- `docs/data-sources.md` with terms of use for each source

**Exit criteria:** `make dev` brings up db, api, worker, and web; the map renders the Phase 1 AOI; CI passes.

### Phase 1 — Border MVP (2–3 weeks)
- ACLED ingester: OAuth, incremental pulls, upsert, deleted-endpoint reconciliation, AOI filter
- CBP ingester: SW encounters + drug seizures, monthly snapshots
- Rule-based actor normalization v1
- API: `/events`, `/events/geojson`, `/border/metrics`, `/seizures`, `/actors`
- Views: operational map, border panel; ACLED attribution in UI

**Exit criteria:** border-state ACLED events 2018–present on the map; CBP data FY20–present in the border panel; ingesters idempotent with fixture tests.

### Phase 2 — Unstructured layer + all of Mexico (~3 weeks)
- AOI expands to all of Mexico
- GDELT and RSS ingesters; SESNSP; FTO and OFAC SDN designations tracker
- Full hybrid AI pipeline with budget cap and usage ledger
- Geocoding, dedupe/clustering, Admiralty scoring
- News feed and document detail views

**Exit criteria:** pipeline runs unattended daily; extraction precision ≥ 85% on a 100-article hand-labeled test set; spend inside budget.

### Phase 3 — Unmanned systems, electricity theft and people (~3–4 weeks; ADR 0009)
- Sources (ADR 0010): Guardia Nacional, Defensa and SSPC listings (done 2026-11-20, with SEMAR and FGR reactivated); outlets added in vetted batches (batch 1 done 2026-11-20: Michoacán, Sinaloa, drone press; batch 2 done 2026-11-20: national security press, Sonora, blogs, energy, defense, U.S. border); PiX event importer (done 2026-11-26, ADR 0010 amendment 4) and organization importer (waits for the owner's export); Marginalia and GDELT taxonomy queries (done 2026-11-28 for IR 9's energy terms, ADR 0010 amendment 5; hits on unregistered sites wait as leads for the owner's review); Telegram once a collection method is approved; outbound allowlist enforced in config (done: `data/reference/outbound.yaml`)
- Prompts `filter-v3` and `extract-v7` with the tiered priority (`extract-v6` went to the Phase 2 seizure fixes) (done 2026-11-20: migration 0013 adds typed UxS and electricity-theft columns on `events`; the `energy_theft` "event type" is an `energy_theft` detail on an event, so ACLED-style event types stay unchanged); UxS fields (platform, mission, payload, activity) and an `energy_theft` event type (method, powered activity, facilitator, reported scale) from the owner framework
- Person records under ADR 0008: `persons`, person–organization and person–event links, every attribute cited and graded, dispute/delete (done 2026-11-20 in `extract-v8` and the `/persons` API; ADR 0013. SDN individuals follow once their citizenship and address country are kept). Since 2026-12-10 U.S. persons are not recorded and duplicates merge automatically at moderate or high confidence (ADR 0013 amendment 3)
- Person safeguards enforced at storage and reviewed, reversible merges of duplicate identities (2026-11-22; ADR 0013 amendment 1: `/persons/review`, migration 0016)
- Views: UxS and electricity-theft panels (map, trend, escalation ladder), person view, labeling fields for the new categories and the person safeguards (done 2026-11-20: `/priority` page and API, People list and detail with dispute/delete, `uxs`/`energy_theft` event label fields, per-document person labels with safeguard flags, Phase 3 section in `make eval`; ladder rungs 6–8 captured from reported capabilities on 2026-11-25 in `extract-v13` and `uxs-v5`, ADR 0009 amendment 2; electricity panel split into ADR 0014's reported and indicator tabs on 2026-11-28, with municipal assessments (layer 3) still to build)
- Re-extraction through the Batch API

**Exit criteria:** IRs 8 and 9 answerable from the dashboard with cited records; ≥ 85% strict precision on the new fields over a labeled UxS sample and, separately, a labeled energy sample (50 records each; ADR 0009 amendment 1); zero labeled person-safeguard violations (contact details, victims or journalists recorded as persons, uncited attributes).

### Phase 3b — IR 8 depth, slim (2026-11-30 to 2026-12-07, closed)
IR 8 is the top priority (ADR 0009), and its weakest part is how capability spreads: PIRs 3–5 (procurement, training sites, facilitators) have almost no records. This short block fills that gap and measures news extraction, then Phase 4 starts. **Slimmed on 2026-11-29 (decision 20):** the dashboard's end state is the owner's understanding of the southern border mission. The owner's INTV 498 capstone may use the dashboard's data, but paper-grade method work (blind coding, agreement statistics, a data freeze) is not on the dashboard's roadmap.

- **Diffusion-carrier tags** for PIRs 3–5, with ADR 0016 F8's values and rule: procurement or component seizure (spools, batteries, motors), foreign training mentioned, veteran or ex-military mentioned, alliance transfer, online footage or tutorial, sale regulation. Tagged only when the text ties it to the incident or to the actor's drone capability. Named facilitators follow the person safeguards (ADR 0013).
- **Claim records kept apart from incidents** (ADR 0016 §4): allegations, such as foreign training pipelines, are stored as claims with their source, Admiralty grade and citation chain, shown as reported, never as events. The model proposes them; the owner can dispute or delete them. Confidence stays the owner's.
- **New extraction prompt version** with the ADR 0014 procedure (three runs over a fixed document set, compared with the current prompt), then re-extraction of drone records through the Batch API, including the ACLED drone pass.
- **News precision check:** after re-extraction, the owner labels every news-derived drone record up to 50 (about 30 exist today) in the existing labeling view, with the Phase 3 strict-precision rule. About an hour; it replaces the thin 8-record news sample behind the Phase 3 gate. **Done 2026-12-07:** 57 news-derived drone records labeled (more than the 50 planned, as the corpus grew), 57 strict-correct: 100%, 95% Wilson interval 93.7–100%. By prompt: `extract-v14` 29, `extract-v13` 21 and `extract-v9` 7. Re-extraction skips labeled documents so their labels keep judging the version they were made on. Report: `docs/evaluations/2026-12-07-extraction-extract-v9.md`.
- **Collection-gap table:** PIR → indicator → source → coverage for IR 8, as a static table in `docs/`. The UI gap view comes later, next to ADR 0015's candidates. **Done 2026-12-03:** `docs/collection-gaps-ir8.md`. PIRs 1–2 are usable for missions and payloads, PIRs 4 and 6 are thin, and PIRs 3, 5 and 7 have no records. Procurement (PIR 3) waits on Phase 4 Comtrade and an ANAM feed.
- **CSV export** of drone records with their citations and the export date (about half a day). The capstone can use it as is. **Done 2026-12-03:** `app.reports.drone_export` and the Unmanned systems page's Export CSV; news-derived records only (ACLED excluded under ADR 0006). The three Guasave records of government drone use were removed first (hard rule 4), and both drone passes now drop a security force's drone.

**Schedule:**

| By | Milestone | Who |
|---|---|---|
| 2026-11-29 | Phase 3 merged; Phase 3b on a fresh branch; blind pilot exported (`pilot-20261129`) — **done** | owner, Claude Code |
| 2026-12-09 | Carrier tags and claims schema; new prompt; three-run comparison — **built and compared 2026-11-29** (migration 0026, `extract-v14`, `uxs-v6`; results in ADR 0016); switch waits for the owner | Claude Code |
| 2026-12-11 | Re-extraction of drone records (Batch API) | Claude Code |
| 2026-12-16 | News precision check — **done 2026-12-07** (57/57) | owner |
| 2026-12-18 | Collection-gap table; CSV export — **both done 2026-12-03**; **Phase 3b closed 2026-12-07** | Claude Code |

**Optional for the owner:** coding the 20-record pilot (about two hours). If it is coded by 2026-12-04, its notes sharpen the carrier-tag definitions; otherwise the tags use ADR 0016 v0.2 as written. The timing column in the pilot sheet can be left blank.

**Not on the dashboard's roadmap (the owner's paper method, if the owner wants it):** ADR 0016's full incident scheme (F2–F7: rung basis, drop system, purpose or effect, target category, casualty attribution, displacement), the blind validation sample, the intra-rater re-code, kappa and PABAK, a data freeze with a codebook, the anchor-import tool, and author or APA fields. Any of these can be added later by owner request; each is weighed against the dashboard's own roadmap first.

**Boundaries:** counter-UAS interaction stays out of the dashboard (hard rule 4). ACLED-derived figures go into the course paper or briefing only after the owner confirms ACLED's consent covers them (ADR 0006). The dashboard supplies cited records; the owner's coding and judgments are the owner's analysis.

**Exit criteria:** IR 8 PIRs 3–5 answerable from the dashboard with cited records, or their absence documented as a collection gap; ≥ 85% strict precision on the news-derived drone records labeled in the precision check; drone records exportable as a dated CSV with citations.

**Exit (2026-12-07, owner decision 22): met.** PIRs 3–5: carrier tags and claim records are built; PIRs 3 and 5 still have no records, documented in `docs/collection-gaps-ir8.md` (procurement waits on Phase 4's Comtrade and ANAM work). News precision 57/57. The CSV export is on the Unmanned systems page.

### Phase 4 — Precursors and routes (~3 weeks)
- `watchlist.yaml` with HS-code mapping — **done 2026-12-07:** 76 cited entries (64 chemicals from EU Annex I and U.S. Lists I and II; 12 goods), 40 with an HS code that names the item. Grouping by drug waits for a citable source (INCB Red List, DEA threat assessment)
- **Goods TCOs procure (decision 23)**, in the same watchlist and trade pull, each tied to an existing IR rather than to export-control status:
  - **Drone components (IR 8 PIR 3):** unmanned aircraft, lithium batteries, brushless motors, optical fibre and fibre cable, thermal and night-vision cameras.
  - **Crypto-mining hardware (IR 9):** mining machines, linked to seized mining equipment and the "power crypto mining" indicator.
  - **Southbound firearms and ammunition (IR 5):** U.S.-origin weapons flow, from ATF's published Mexico trace figures, U.S. prosecutions (IR 6) and seized firearms counted once (ADR 0017). Shown as a southbound series beside the drug routes, never as U.S. enforcement activity (hard rule 4).
  - **Caveat shown in the UI:** most of these goods are ordinary commercial imports, so country-level trade data shows market size, not diversion. Seizures, customs bulletins and prosecutions carry the signal.
  - **Not included:** TCO cyber activity has no IR and a thin open-source record; cases such as surveillance of officials are recorded as TCO action against security forces. A cyber IR would need its own ADR.
- Comtrade ingester; seizure extraction from SEMAR/FGR/ANAM/Guardia Nacional reporting. **Comtrade built 2026-12-07** (ADR 0019 part 2): 26,561 monthly rows, 2018 to August 2026 (China to December 2024). Mexico reports only 34 of the 54 watchlist codes; for 20 codes, including NPP, ANPP, P2P, phenylacetic acid, benzaldehyde, pistols and rifles, only the mirror (U.S., Indian or Chinese exports to Mexico) shows trade. A mirror gap is a cue to examine, not evidence of diversion: Mexico may report those goods under other codes or withhold them as confidential
- Strategic-competition context layer: ports, logistics and drone-supply sites joined to route and UxS views (ADR 0011). **Built 2026-12-11** (ADR 0011 amendment 2): 576 cited sites from the owner's PiX export (3 dropped under rule 4); an optional map layer; state-linked terminal operators at corridor ports, airports and crossings on the route view; commercial drone supply by state on the unmanned-systems view. Mexico only until Phase 5; context, not TCO activity
- Corridor graph (`nodes`/`edges`); route-shift detection on share-of-flow with change-point methods. **Graph started 2026-12-07:** 20 Mexican nodes (9 seaports and 6 airports from the UVA NSDPI port-of-unlading table, located from OpenStreetMap and NGA GeoNames; 3 production regions; 2 transit states) and 8 cited edges in `data/reference/edges.yaml`, served at `GET /reference/corridors`. An edge records that a source reports the link, never a volume; the UVA road routes are modelled, not verified. Still to add: cocaine and maritime routes from South America (Phase 5 AOI), Gulf and Texas corridors, southbound firearms (ATF, ADR 0019)
- **TCO-side route indicators (decision 21).** Route shifts are measured only from what TCOs do, never from where security forces are. Each indicator is a series per corridor node or port, for the change-point detection above:
  - **Share of flow:** each crossing's, port's and corridor node's share of CBP encounters and seizures by drug (the fentanyl shift toward San Diego is one), and of news-reported seizures. Seizures are counted once each (ADR 0017), located at the source's precision.
  - **Methods:** reported smuggling methods by corridor over time, such as tunnels, maritime and semi-submersible routes, drone deliveries and cargo concealment (produce, buses, tractor-trailers).
  - **TCO action against security forces,** as threat activity: attacks, blockades and drone strikes by target category and location at the source's precision. Never the units, positions or response (hard rule 4).
  - **Displacement pairs:** when one node's share falls, which neighbors' shares rise in the same window, so a decline is read as possible displacement rather than success (CLAUDE.md analytic standards).
  - **Built 2026-12-07** (`app.analytics.routes`, `GET /routes/indicators`):
    - **Families:** share of flow per node for CBP seizure events by drug (ports by field office; between ports by sector, with weight shares alongside), CBP encounters, ACLED armed-group attacks on state forces by Mexican state, and news seizures counted once (too short for change points until it has a year).
    - **Method:** penalized mean-shift change points (segments of 6 or more months, shifts of 5 or more points of share) and displacement pairs.
    - **On 2019–2026 data:** event shares moved about half as often as weight shares; the attack series places a Sinaloa rise in August 2024, about when the Sinaloa Cartel's internal war began.
    - **Smuggling methods (owner asked 2026-12-07):** `extract-v16` adds each seizure's conveyance (tunnel, semi-submersible, cargo truck, passenger vehicle, drone, parcel and others) and concealment, as the source reports them and never how authorities found the item (rule S7, hard rule 4); migration 0030. Three-run comparison with v15 passed 2026-12-08 (`docs/evaluations/2026-12-08-prompt-compare-extract-v16.md`: relevance unchanged within noise; stated conveyance the same in all runs on 53 of 60 method documents). Seizure re-extraction done 2026-12-08 (813 documents by Batch API). **Methods by corridor built 2026-12-08:** route families `news-seizure-methods` and `news-seizure-concealment` give each stated method's share of news-reported drug and precursor seizures (firearms, ammunition and cash left out: mostly found on people at arrests), for all of Mexico or one state of the cited corridor graph, with a coverage notice (16% of loads since 2026-11-01 state a conveyance). Too short for change points until history builds.
  - **Out of scope (hard rule 4):** checkpoints, bases, patrols and deployments of U.S. or partner forces, and any series that infers them. The dashboard shows that a route shifted and where flow went. Why it shifted, including enforcement, stays the owner's analysis outside the dashboard.
- Precursor panel and route view, with caveats shown in the UI. **Precursor panel built 2026-12-07** (`/precursors`): watchlist HS codes grouped by role and IR, marked specific or basket and mirror-only; Mexico's imports by origin with partner-reported exports overlaid; a yearly mirror comparison; recent precursor seizures counted once; Comtrade caveats on the page. **Comtrade analytics added 2026-12-08** (owner asked; ADR 0019 amendment 1; `app/analytics/trade.py`): quarterly origin-share change points per code with displacement, a yearly mirror-gap ratio over six mirror partners (Germany, Hong Kong and the Netherlands added), price-per-kg outliers on lots of a tonne or more, imports by origin summed over a role (drone components for IR 8, firearms, mining hardware) with the codes that carry the total, and cited policy events (`data/reference/trade_events.yaml`) marked on the charts. Firearm exports against ATF traces wait for ADR 0019 part 4. **ATF Mexico trace importer built 2026-12-09** (ADR 0019 part 4, amendment 1): `firearm_traces` holds the 2020–2025 edition by source category and firearm type; the route view (`/routes`) shows it as a Southbound firearms (IR 5) panel: source and type shares by year, totals, revisions between editions, and ATF's caveats (`GET /firearms/traces`). **Route view built 2026-12-08** (`/routes`): every route family with its groups; each node's monthly share (stacked; bars when under a year of data), monthly totals, change points marked on the chart and listed with the nodes that rose at the same time, untested nodes, CBP event or weight shares, the methods coverage line, and each family's caveats

**Exit criteria:** IR 4 and IR 5 answerable from the dashboard with documented confidence and caveats; route shifts shown from TCO-side indicators only.

**Exit (2026-12-11, owner decision 26): passed with caveats.** Both IRs are answerable. The one gap the review found, Mexican port seizures missing from the corridor graph, was fixed the same day. The five caveats carried forward are in the status section; the evidence is in `docs/evaluations/2026-12-11-phase4-exit-review.md`.

### Phase 5 — Central America + analysis and alerts (2–3 weeks)
- AOI expands to Central America and maritime approaches; USCG/JIATF-South interdictions
- Actor profiles; alert rules with local macOS notifications
- INTSUM export using ICD 203 estimative language with record-level citations

**Exit criteria:** a weekly INTSUM is generated where every judgment traces to source records.

### Phase 6 — Polish and expansion (ongoing)
- Public demo mode on synthetic or aggregated data (no raw ACLED)
- README with screenshots, architecture write-up, short case study
- Optional, with an ADR for each: AIS port calls, Sentinel-2 imagery, social media

## 10. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Classification spillage or compilation sensitivity | CLAUDE.md hard rules; unclassified open-source inputs only, never CUI or government-system data; no friendly-force tracking; review the project with the security office and ethics counselor before any public release |
| Noisy or manipulated reporting (narco-propaganda, recycled claims) | Admiralty scoring, corroboration logic, confidence shown on every record |
| ACLED licensing | Private build only uses raw data; public demo uses synthetic or aggregated data |
| Mexican government data opacity on ports | Combine Comtrade aggregates with seizure reporting; state the gaps explicitly in the UI |
| Precursor mislabeling and re-routing | Watch essential chemicals as well as controlled precursors; monitor Atlantic ports and transshipment points; display caveats |
| GDELT noise drives API cost | Local filter first; budget cap; Batch API |
| Misattribution of named people | Person attributes only as an open source reports them, each cited and Admiralty-graded and shown as "reported"; no contact details; U.S. persons not recorded; automatic merges only at moderate or high confidence, each recorded and splittable; owner can dispute or delete (ADR 0008; ADR 0013 amendment 3) |
| Scope creep | Phase gates with exit criteria; ADRs for any expansion |

## 11. Decisions log

| # | Decision | Date |
|---|---|---|
| 1 | Portfolio project; UNCLASSIFIED PAI workspace that complements classified work | 2026-11-11 |
| 2 | Full React + FastAPI build | 2026-11-11 |
| 3 | Hybrid AI: local filter, Haiku 5.5 extraction/translation, Sonnet 5.5 analysis | 2026-11-11 |
| 4 | Phase 1 AOI limited to the U.S.–Mexico border | 2026-11-11 |
| 5 | Fully open-source data; no paid trade data for now | 2026-11-11 |
| 6 | IRs 4 (precursors) and 5 (route shifts) added | 2026-11-11 |
| 7 | Hard rules revised: open-source (not only published) inputs; people linked to criminal activity may be recorded with safeguards; outbound calls by allowlist; paid data by ADR. Supersedes decisions 1 and 5 (ADR 0008) | 2026-11-13 |
| 8 | UxS and electricity theft are top priority; Phase 3 becomes UxS, electricity theft and people; later phases shift by one (ADR 0009) | 2026-11-13 |
| 9 | Phase 3 sources: Guardia Nacional, Defensa and SSPC bulletins; ~40 robots-cleared outlets in vetted batches; Pixtoday.net by owner export (permission covers Claude); Marginalia and GDELT for search; Telegram excluded by its public terms, then allowed under the owner's written agreement pending a collection method (ADR 0010, Amendment 1) | 2026-11-13 |
| 10 | ACLED weekly aggregates (owner download) joined with historical ACLED events into one weekly admin1 series; Chinese, Russian and Iranian sites as a cited Phase 4 context layer, partner security sites dropped (ADR 0011) | 2026-11-16 |
| 11 | Dataminr First Alert by email digest (no API): the owner's Gmail connector drops digests in a local inbox; written permission covers Claude processing and indefinite retention; X protest alerts dropped; criminal or deliberate harm to critical infrastructure (energy, water, communications, transport hubs) kept past the local filter for all sources (ADR 0012) | 2026-11-17 |
| 12 | Person records schema, extraction and safeguards; reversible merges (ADR 0013, amendment 1 on 2026-11-22) | 2026-11-20 |
| 13 | Criminal interaction with the grid in three layers: reported interactions, indicators, municipal assessments (ADR 0014) | 2026-11-22 |
| 14 | Phase 3 labeling gate accepted as passed (UxS 99.7%, energy 99.2%, persons 42/42) | 2026-11-25 |
| 15 | Topic search over GDELT and Marginalia; hits on unregistered sites kept as leads, never fetched (ADR 0010 amendment 5) | 2026-11-28 |
| 16 | Emerging-pattern detection for IR 7: layers 1–2 now for IRs 8 and 9, owner promotes indicators into framework §4 (ADR 0015) | 2026-11-28 |
| 17 | Phase 3b, IR 8 depth, added before Phase 4: coding scheme, diffusion-carrier tags, blind validation, collection matrix; aligned with the owner's INTV 498 capstone; Phase 4 moves about a month | 2026-11-28 |
| 18 | Capstone deadline moved to the end of March 2027: Phase 3b runs to a data freeze on 2027-02-05 with a dated schedule; ADR 0015 layer 3, the collection-matrix UI and Phase 4 wait until after the freeze | 2026-11-29 |
| 19 | Phase 3 gate passed with caveats: IR 9 theft cases a collection gap, IR 8 PIRs 3–5 carried into Phase 3b, news-extraction precision to be measured by Phase 3b's blind validation | 2026-11-29 |
| 20 | Phase 3b slimmed to what the dashboard needs: carrier tags, claim records, a news precision check, a collection-gap table and a CSV export, closing about 2026-12-18; Phase 4 follows. The capstone's paper-grade method (ADR 0016's full scheme, blind validation, agreement statistics, data freeze) leaves the roadmap. Supersedes decision 18's schedule and the blind-validation part of decision 19 | 2026-11-29 |
| 21 | Phase 4 route-shift work uses TCO-side indicators only: share of flow per corridor node and port (CBP, deduplicated seizures), reported smuggling methods, TCO action against security forces as threat activity, and displacement pairs. Checkpoints and other law-enforcement or military infrastructure, and their changes, are not tracked (hard rule 4); the reasons for a shift stay the owner's analysis | 2026-12-04 |
| 22 | Phase 3b closed: news precision check 57/57 news-derived drone records strict-correct (100%, 95% CI 93.7–100%); PIRs 3 and 5 recorded as collection gaps; Phase 4 starts | 2026-12-07 |
| 23 | Phase 4 watchlist adds goods TCOs procure, tied to existing IRs: drone components (IR 8), crypto-mining hardware (IR 9) and southbound firearms and ammunition (IR 5, with ATF trace figures). Framed by IR, not by U.S. export-control status, since most of these goods ship uncontrolled; trade data shows market size, not diversion. TCO cyber activity is not added (no IR) | 2026-12-07 |
| 24 | The dashboard's end state is analysis that answers the IRs, with expert-level recommendations (the owner decides). Automated executive-level visuals of that analysis come next. New sources feed the analysis; they do not each need a panel, and views will be consolidated as needed | 2026-12-09 |
| 25 | No person record for a U.S. person: reported U.S. citizen, resident or U.S.-located, unless only a foreign nationality is reported (EO 12333's presumption kept); derived text describes them by role. Person records that are one person with moderate or high confidence merge automatically, each merge recorded and splittable. Hard rule 3 revised (ADR 0013 amendment 3) | 2026-12-10 |
| 26 | Phase 4 gate passed with caveats: IR 4 and IR 5 answerable, route shifts from TCO-side indicators only. Carried forward: thin port evidence, an incomplete corridor graph (Gulf, Texas, southbound firearms), about 17% method coverage, the Comtrade mirror lag, and missing designation–actor links | 2026-12-11 |
