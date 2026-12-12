# ADR 0019: Phase 4 sources — trade data, customs bulletins and firearms trace figures

- **Status:** Part 2 (UN Comtrade) accepted by the owner on 2026-12-07 ("Accept, build it"); the owner stored the key the same day. Part 4 (ATF) taken up by the owner on 2026-12-09 ("Start with ATF"), with amendment 1 recording what the report holds. Part 3 (ANAM) accepted by the owner on 2026-12-09 ("Register + backfill"), with amendment 1. Part 5 remains proposed. Part 1, the watchlist, is built.
- **Relates to:**
  - PLAN.md Phase 4 and decisions 21 (TCO-side route indicators) and 23 (goods TCOs procure);
  - ADR 0008 (hard rules; outbound allowlist);
  - ADR 0010 (gob.mx press feeds and their terms);
  - ADR 0017 (seizures counted once).

## Context
IR 4 asks which precursor chemicals enter Mexico, through which ports and from which countries. IR 5 asks how drugs, people, precursors and, since decision 23, U.S.-origin firearms move along corridors. The dashboard has seizure reporting from SEMAR, FGR, SSPC, Guardia Nacional and Defensa, but no trade data, no customs-agency feed and no firearms series. Terms and access were checked on 2026-12-07.

## Decision

### 1. Watchlist (built 2026-12-07)
`data/reference/watchlist.yaml`, loaded by `make seed` into `watchlist` (migration 0029 renames the empty Phase 0 `chemical_watchlist`).
- **Contents:** 76 cited entries.
  - **Chemicals (64):** every substance in EU Regulation 273/2004 Annex I and in U.S. Lists I and II (21 CFR 1310.02), merged by substance.
  - **Goods (12, decision 23):** drone components, crypto-mining machines, firearms and ammunition. Codes come from the USITC tariff schedule and CBP ruling H309938.
- **HS codes:** 62 entries carry one. Only 40 of those are subheadings that name the item; the rest are basket codes (for example 2933.39, where 4-AP, 1-boc-4-AP, norfentanyl and the piperidones sit among many other compounds). The UI must say which is which.
- **Not yet done:** grouping by drug (fentanyl, methamphetamine) needs a citable source. INCB's Red List and the DEA National Drug Threat Assessment both refused automated fetches. The owner can supply either as a file.

### 2. UN Comtrade (account-based: the owner's key) — accepted 2026-12-07
- **Terms** (licence agreement; Policy on Comtrade Data Use; re-dissemination guidance):
  - Data are for internal use. Internal use explicitly includes research, analysis, processing, modelling and AI.
  - Copying, automated downloading or redistribution needs written UN permission, except through the official APIs. UI scraping is barred.
  - Publishing limited figures in tables and charts needs no permission, and free not-for-profit visualisation is exempt.
  - Attribution: "Source: UN Comtrade."
- **Access:** a free API key from a UN Comtrade account. The owner registers, then stores the key with `cd backend && uv run python -m app.core.secrets set COMTRADE_KEY`. The free tier allows 500 calls a day, 1 call a second and 100,000 records a call. Bulk files are premium and not used.
- **Pull:**
  - Monthly imports reported by Mexico, by partner, for the 62 watchlist HS codes.
  - Mirror exports reported by China, India and the United States to Mexico, which cross-check Mexico's declarations.
  - A first backfill from 2018 fits in the free tier; the monthly update is a few dozen calls.
  - Rows go to `trade_flows`, keyed by reporter, partner, HS code, period and flow.
- **Handling:** stored locally; no raw rows exported or shown in bulk. Charts carry "Source: UN Comtrade". Host `comtradeapi.un.org` is added to `outbound.yaml` only when the ingester is built; its `data-sources.md` row exists now.
- **Caveats (shown in the UI):**
  - Comtrade is country-level, so it shows no ports and no importers.
  - Basket codes are mostly legitimate trade.
  - Mislabeling is common, so the absence of a controlled chemical in the data proves nothing.
  - Traffickers re-route, so a decline in one origin may be displacement.

**Built 2026-12-07:** `app/ingest/comtrade.py`, `make ingest SOURCE=comtrade`, and a worker job on the 8th of each month.
- **Calls:** one per reporter, flow and year, all watchlist codes at once. Requests use `includeDesc=true`, since without it the API leaves the ISO country codes empty. The backfill took 36 calls, with one HTTP 429 retried.
- **Rows:** 26,561 (Mexico 20,503; U.S. 3,274; China 1,486; India 1,298). Mexico's data runs to August 2026; China's only to December 2024.
- **Mirror gaps:** Mexico reports 34 of the 54 codes. For the other 20, only partners report trade with Mexico. Examples: U.S.-reported exports of NPP (2933.37) to Mexico total about 112 t in 2023–2026; Indian-reported phenylacetic acid about 550 t over 2018–2025; U.S.-reported pistols and revolvers (9302) about USD 48 million over 2018–2026.
  - **Possible explanations:** Mexico may report those goods under other codes, withhold them as confidential, or, for ephedrine and pseudoephedrine, no longer import them: a General Health Council decree (DOF 13 June 2008) restricts their use and import in medicines (cited in `data/reference/trade_events.yaml`).
  - **How to read it:** a gap is a cue for the precursor panel to show beside the caveats, not a finding of diversion.

**Amendment 1 (2026-12-08, owner asked for the Comtrade analytics):** three more mirror reporters, Germany (276), Hong Kong (344) and the Netherlands (528), because CLAUDE.md names re-routing through Europe and because Hong Kong is a re-export hub for Chinese chemicals. Same host, key, terms and attribution; the backfill adds 27 calls. The analytics built on these rows are in `app/analytics/trade.py` (PLAN.md Phase 4). Backfill on 2026-12-08: 3,129 rows (Germany 1,958; Hong Kong 584; Netherlands 587). Hong Kong's reported exports are almost all re-exports, while Mexico records imports by country of origin, so Hong Kong shows large expected gaps (drone components in 2025: Hong Kong reports USD 129 million, Mexico records USD 10 million from Hong Kong); the UI says to read them with China's figures. Policy events on the charts come from `data/reference/trade_events.yaml`, each cited; China's September 2026 addition to its export-permit list is left out until a primary source is read.

### 3. ANAM (customs agency) press releases
- **What:** customs seizures at ports and border crossings, including precursor shipments such as the May 2026 Manzanillo seizure of about 55,000 litres reported in the press.
- **Terms:** gob.mx allows personal, non-commercial use, the same basis as the SEMAR, Guardia Nacional, Defensa and SSPC feeds (ADR 0010). gob.mx's robots.txt has no `*` group.
- **Open:** `gob.mx/anam/es/archivo/prensa` returned 404 on 2026-12-07, so the right listing (gob.mx or ANAM's own site) is still to find. If ANAM's own site, its terms and robots.txt are checked first.
- **Then:** a `feeds.yaml` entry (reliability B, like the other agencies), extracted by the normal pipeline.

**Amendment 1 (2026-12-09, owner: "Register + backfill"):** the listing was found, and the feed is registered.
- **Site:** www.anam.gob.mx, ANAM's own WordPress site; `gob.mx/anam` returns 404.
- **Terms and access:**
  - Its footer links the gob.mx terms, so it gets the same personal, non-commercial handling as the other agency feeds.
  - robots.txt disallows only `/wp-admin/`.
  - The RSS feed is empty, because releases are pages rather than posts.
- **Listings:**
  - Releases are listed one page per year (`/comunicados-de-prensa-2026/`; 2025's slug is `/comunicados-prensa-2025/`), from 2022 on. 2026 has 139 releases, about 10–15 a month.
  - The feed starts at the home page, follows the yearly pages it links, and reads the newest two, so late-December releases are not lost when a new year's page appears.
  - `make ingest SOURCE=news FEED=anam ALL=1` reads every year once, as a backfill.
- **Content:** customs seizures at named ports, airports and crossings, often with the origin country and the substance. One example is suspected pseudoephedrine sulfate from the United States at AIFA (release 119/2026, 5 November 2026). The rest (counterfeit goods, customs administration) is dropped by the relevance filter.
- **Joint releases:** most are joint with SEMAR, GN, SSPC or FGR. Identical copies are removed as duplicates before corroboration. A reworded copy from a second agency counts as a second source, because each agency attests to the seizure.
- **Rule 4:** releases describe ANAM's inspection methods (risk analysis, sampling). Extraction records the seizure, the place and the origin, not how customs found it.
- **Backfill (2026-12-09):** 348 releases stored: 71 from 2022, 72 from 2023, 43 from 2024, 23 from 2025 and 139 from 2026.
  - This is nearly all the site holds. Its public WordPress pages index lists 357 release pages among its 1,138 pages.
  - ANAM's own numbering runs higher (up to 519 in 2022), so many releases were never posted there.
  - The thin 2024–2025 years are therefore a gap in the source, not in collection. Port-level trends from ANAM alone should start in 2026, or lean on SEMAR and FGR reporting for the earlier years.
- **Titles (fixed 2026-12-09):** the listing cards link "SEGUIR LEYENDO", which had become every document's title. The listing parser now ignores generic link texts and uses the page's own title. The 347 stored titles were restored from each release's first line, its headline; the body text was never affected.
- **extract-v17 (2026-12-09):** commercial air conveyances and a cash currency were added because of ANAM's airport seizures (`docs/evaluations/2026-12-09-prompt-compare-extract-v17.md`).

### 4. ATF firearms trace figures for Mexico (owner download)
- **What:** ATF's yearly trace report for firearms recovered in Mexico and traced. It gives counts by source category and firearm type (amendment 1 below; the newest edition has no source state or time-to-crime for Mexico).
- **Access:** atf.gov refused automated fetches (HTTP 403, including robots.txt). As with SESNSP, the owner downloads the report, and `make ingest SOURCE=atf FILE=path` imports the aggregates. The importer is built when the first file arrives.
- **Rule 4:** only the published aggregates about recovered firearms are stored: where the guns came from and what they were. Nothing about ATF or partner operations, cases or positions.
- **Use:** a yearly southbound series beside the drug routes, plus prosecutions (IR 6) and seized firearms counted once (ADR 0017).

**Amendment 1 (2026-12-09, owner: "Start with ATF"):** the newest report, read in the app's browser on 2026-12-09, corrects what part 4 assumed.
- **Report:** "Firearms Trace Data: Mexico – 2020–2025".
  - It is an HTML page, not a PDF or a spreadsheet: atf.gov/firearms/report/firearms-trace-data/firearms-trace-data-mexico-2020-2025.
  - It queries the Firearms Tracing System as of 27 March 2026; the page was last updated 25 August 2026.
  - It holds three tables by calendar year of recovery.
- **The three tables:**
  1. Firearms recovered in Mexico and traced, by source: manufactured in the U.S., imported into the U.S., non-U.S. manufacturer, undetermined origin. For example, 21,117 traced in 2020 and 32,144 in 2025; the U.S.-sourced share was 67.4% in 2020 and 71.0% in 2025.
  2. U.S.-sourced firearms by trace outcome: traced to a retail purchaser, traced to a foreign country, unable to determine a purchaser.
  3. Firearm types: pistols, revolvers, rifles, shotguns, other. Rifles rose from 30.4% of traces in 2020 to 39.4% in 2025.
- **What the report does not have:** no U.S. source state and no time-to-crime for Mexico recoveries. Those figures exist only in the U.S. state reports, which cover recoveries inside the United States and are out of scope.
- **Stored:** tables 1 and 3 only.
- **Not stored (rule 4):** table 2. It measures how well ATF's tracing identifies purchasers, which is an enforcement capability, not the flow of guns.
- **Revisions:** ATF files each recovery under its year of recovery, so later editions revise earlier years.
  - Each edition is kept as a snapshot keyed by its "as of" date and is never overwritten (the CBP rule).
  - Charts use the newest edition.
- **Caveats shown in the UI:**
  - The report's own disclaimer: traced firearms are not a random sample of crime guns.
  - Counts depend on how many recoveries Mexican authorities submit for tracing, so the series shows shares (U.S.-sourced share, type mix) rather than reading raw counts as volume.
- **File:** the owner saves the page as HTML in `data/raw/atf/manual/`. The importer parses the tables by their captions and fails a fixture test if ATF changes the layout.

**Built 2026-12-09:**
- **Code:** `app/ingest/atf.py`, run with `make ingest SOURCE=atf FILE=path`, storing into table `firearm_traces` (migration 0031).
- **Checks:** the importer verifies every subtotal and total, and that both tables give the same yearly total; any mismatch stores nothing.
- **First import:** the 2020–2025 edition (as of 27 March 2026), 66 rows.
- **Shown:** `GET /firearms/traces` feeds a Southbound firearms (IR 5) panel on the route view.

### 5. Mexico's trade by 8-digit tariff fraction (candidate)
- **Why:** Mexico's 8-digit TIGIE fractions are finer than HS6, which may narrow some basket codes.
- **Candidates:** INEGI's merchandise trade balance (imports by fraction and country of origin), Banxico's foreign-trade cube, and the Secretaría de Economía's SIAVI 5.0.
- **Open:** dimensions (customs office or not), bulk download and terms were not established on 2026-12-07. INEGI's trade and terms pages returned "not found" pages. INEGI's robots.txt allows `/sistemas` and `/datos` but disallows catalog downloads. This needs a hand check before any decision.

## Consequences
- IR 4 gets origin-country trends per chemical, with basket and mislabeling caveats. Port-level evidence comes from seizure reporting (SEMAR, ANAM, FGR), not trade data.
- IR 5 gains a southbound firearms series. U.S. enforcement activity stays out of it (rule 4; decision 21).
- **Owner actions:**
  - accept or amend this ADR;
  - register for a Comtrade key;
  - download the newest ATF Mexico trace report;
  - optionally, supply INCB's Red List or the DEA threat assessment so precursors can be grouped by drug.
