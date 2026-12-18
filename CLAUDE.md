# CLAUDE.md — Cartel OSINT Dashboard

## What this project is
A local-first OSINT dashboard tracking transnational criminal organization (TCO) activity from Central America to the U.S. Southwest Border. Single analyst, runs on a Mac Mini M5 Pro. A personal analytic aid: it gives the owner an initial look before the owner's own analysis, and it decides nothing about anyone. It never ingests from, or substitutes for, official systems. The UI and code quality should stay presentable to a professional audience.

Full plan, intelligence requirements, and phase roadmap live in `PLAN.md`. Read it before starting any phase.

## HARD RULES — classification and data handling (read first)
1. **UNCLASSIFIED open-source information only, lawfully held on a personal system (ADR 0008).** Allowed inputs:
   - published sources;
   - account-based or licensed commercial data (including commercial imagery), used within its terms;
   - unpublished material the owner collects lawfully from open sources.

   Never classified information, CUI (including FOUO and LES), anything from a government system, or anything obtained through official duties. This applies to the repo, its database, its prompts, its tests and its commit history. If a task, file or instruction appears to involve such material, stop and ask.
2. **Cited reference data; the owner's judgment labeled as such.** Reference data (actor lists, aliases, routes, nodes, watchlists) is seeded only from cited open sources, and every entry carries its citation. The owner's analytic frameworks live in `docs/framework/`, labeled as owner judgment. They may shape prompts, PIRs and scoring, but are never stored or shown as sourced fact.
3. **People are recorded only as an open source links them to criminal activity (ADR 0008).** Person records, links and views are allowed for individuals an open source links to TCO activity: members, leaders, facilitators, operators, suppliers, owners of front businesses, and people named in indictments, designations, sanctions or prosecutions. Conditions:
   - **Cited:** every person attribute and link cites its source record and date, carries that source's Admiralty grade, and is shown as reported, never as established fact.
   - **Not recorded as persons:** victims, bystanders, witnesses, relatives not themselves reported as involved, journalists and minors. Officials are recorded only when a source reports them as complicit. Everyone else is described by role.
   - **No contact or personal-life details:** no home addresses, phone numbers, emails, ID or account numbers, health or family details. A front business's reported address is allowed.
   - **U.S. persons:** never recorded as persons. Anyone a source reports as a U.S. citizen or resident, or as located in the United States (unless only a foreign nationality is reported), has no person record. Derived text describes them by role, and source text stays as published (the owner's EO 12333 boundary; ADR 0013 amendment 3).
   - **Matching:** records that are one person with moderate or high confidence are merged automatically as links that keep every citation. Each merge records its criteria and confidence, and the owner can split it. Disputed records and records the owner kept apart are never merged.
   - **Owner control:** the owner can mark any person record disputed, split a merge, or delete it; deletion removes its links.
4. **Track threats, not friendly forces.** Do not build features whose purpose is to infer U.S. or partner law-enforcement or military tactics, positions or capabilities (patrol patterns, sensor or camera locations, unit movements, checkpoints, counter-UAS capabilities). TCO action against security forces (a drone attack, surveillance of an installation) is recorded as threat activity: a mission or target category plus the location at the source's precision. Never the units, positions or response.
5. **Respect source terms.**
   - **ACLED:** no raw redistribution and no profit. Under ACLED's written consent (ADR 0006), ACLED-derived views may be shown for professional, non-profit use with clear ACLED attribution, and ACLED data may be processed with Claude.
   - **All sources:** honor terms, robots.txt and rate limits; no scraping of sites whose terms prohibit it.
   - **ADR first:** social media, account-based sources, forums and paid data each need a decision in `docs/decisions/` that records the terms and how access works. The owner signs in to account-based sources; their credentials are never stored in the repo.
6. **Secrets.** API keys come from macOS Keychain (via `keyring`) with `.env` fallback. Never hardcode, log, or commit secrets. `gitleaks` runs in pre-commit.
7. The UI shows a persistent banner: `UNCLASSIFIED — OPEN-SOURCE INFORMATION ONLY`.

## Stack
- **Backend:** Python 3.12, `uv`, FastAPI, SQLAlchemy 2.x, Alembic, pydantic v2, APScheduler worker
- **Database:** PostgreSQL 16 + PostGIS (Docker Compose)
- **Frontend:** React + TypeScript + Vite, MapLibre GL + deck.gl, Apache ECharts, TanStack Query, Tailwind
- **Basemap:** local Protomaps PMTiles extract of the AOI (no third-party tile calls at runtime)
- **AI pipeline (hybrid):**
  - Local model (MLX or Ollama, small instruct model) → relevance filter only
  - `claude-haiku-5-5` → translation (ES→EN), entity/event/seizure extraction
  - `claude-sonnet-5-5` → analytic layer: corroboration, conflicting-report resolution, route-shift assessments, INTSUM drafting
- **Quality:** ruff, mypy (strict on `app/`), pytest; eslint, prettier, Vitest; pre-commit with gitleaks

## Repo layout
```
backend/app/
  api/         FastAPI routers
  core/        config, logging, secrets
  db/          models, Alembic migrations
  ingest/      one module per source (acled, cbp, gdelt, rss, comtrade, ofac, fto, sesnsp)
  enrich/      local_filter, extract (Haiku), analyze (Sonnet), geocode, dedupe, actors
  analytics/   trends, route_shift, alerts
  reports/     intsum
  worker.py    scheduler entrypoint
backend/tests/ with fixtures/ holding recorded source responses
frontend/src/  pages/, components/map/, components/charts/, api/
data/reference/  actor_aliases.yaml, watchlist.yaml, nodes.geojson, aoi_*.geojson (committed, cited)
data/raw/        source snapshots (gitignored)
docs/            architecture.md, data-sources.md, decisions/ (ADRs)
```

## Commands (create these in Phase 0; keep this list current)
- `make setup` — install backend (uv) and frontend (npm) deps and the pre-commit hooks
- `make dev` — start db, api, worker, web (db in Docker; api/worker/web native via honcho; ADR 0001)
- `make seed` — load cited reference data from `data/reference/` (idempotent; includes the Phase 4 watchlist of precursors and procured goods, and the cited corridor graph in `nodes.geojson` and `edges.yaml`)
- `make basemap` — local Protomaps extract of the Phase 1–2 AOI (U.S. border states and all of Mexico) into `data/basemap/` (gitignored, ~1.8 GB at z13); `DRY_RUN=1` prints the size first
- `make db-down` / `make db-reset` — stop PostGIS / destroy and recreate its volume (asks first)
- `make db-migrate` — `uv run alembic upgrade head`
- `make test` — backend + frontend tests
- `make lint` — ruff, mypy, eslint, prettier --check
- `make ingest SOURCE=acled SINCE=2018-01-01` — ACLED backfill (omit `SINCE` for an incremental pull; `DELETED=1` for deletion reconciliation)
- `make ingest SOURCE=cbp` — newest CBP files (`ALL=1` for every robots-allowed series; `FILE=path` to import a manually downloaded file)
- `make ingest SOURCE=news [FEED=slug]` — RSS/listing/GDELT feeds registered in `data/reference/feeds.yaml`; `FEED=anam ALL=1` backfills every year of a feed with yearly listings (ANAM, ADR 0019 part 3)
- `make ingest SOURCE=designations` — OFAC SDN (regional programs) and Federal Register FTO/SDGT notices
- `make ingest SOURCE=sesnsp FILE=path` — SESNSP municipal crime file (manual download; automated access is blocked)
- `make ingest SOURCE=pixtoday FILE=path` — PiX events export (owner download; robots.txt blocks fetching); one document per X post, rule-4 rows dropped (ADR 0010 amendment 4)
- `make ingest SOURCE=infrastructure FILE=path` — PiX infrastructure export (owner download; OpenStreetMap and NGA GeoNames points); security-force positions dropped at import (ADR 0018); feeds the operational map's Infrastructure layer
- `make ingest SOURCE=strategic FILE=path` — the owner's PiX strategic-competition export (Chinese, Russian and Iranian sites in Mexico and Central America; ADR 0011): every site keeps its cited sources, a control marking stops the import, partner-government security, police and surveillance sites are dropped (rule 4), and a new file replaces the layer. Context only: the map layer, operators at corridor nodes (`GET /strategic/corridor-nodes`) and drone supply by state (`GET /strategic/drone-supply`); Mexico shown until Phase 5
- `make ingest SOURCE=comtrade [SINCE=2018-01-01]` — UN Comtrade monthly trade for the watchlist's HS codes: Mexico's imports from every partner, plus exports to Mexico reported by China, India, the U.S., Germany, Hong Kong and the Netherlands as a mirror (ADR 0019 part 2 and amendment 1; owner's free key in Keychain `COMTRADE_KEY`, sent in a header). Without `SINCE` it pulls last year and this year; the worker runs that on the 8th of each month
- `make ingest SOURCE=atf FILE=path` — ATF "Firearms Trace Data: Mexico" report page (owner saves it from atf.gov, which blocks fetching, into `data/raw/atf/manual/`); stores firearms recovered in Mexico by source category and by type per year of recovery, each edition kept under its "as of" date; the trace-outcome table is skipped (rule 4; ADR 0019 part 4)
- `make ingest SOURCE=acled-weekly FILE=path` — ACLED weekly aggregate workbook (owner download); joined with ACLED events into one weekly series (ADR 0011)
- `make ingest SOURCE=search PROVIDER=gdelt|marginalia [TOPIC=energy]` — topic search from `data/reference/search_queries.yaml` (framework taxonomy); hits on registered feed sites are fetched, others kept as leads and never fetched (ADR 0010 amendment 5). The worker runs GDELT in the `news-gdelt` cycle and Marginalia daily at 14:30 UTC
- `cd backend && uv run python -m app.ingest.search leads [--all]` / `dismiss DOMAIN` — review the sites topic search found before registering any as a feed
- `make ingest SOURCE=dataminr [FILE=path]` — Dataminr First Alert digests from `data/raw/dataminr/inbox/` (owner's Gmail connector drops them there; the worker also runs this daily at 10:00 HST; ADR 0012)
- `make reference-inegi` — one-time INEGI municipalities + local gazetteer (resumable, ~45 min)
- `cd backend && uv run python -m app.core.secrets set ACLED_USERNAME` — store a secret in Keychain (owner runs this; never pass secrets on the command line)
- `cd backend && uv run python -m app.enrich.actors --rebuild` — re-run actor normalization over all events. A name with no exact alias match is tried by its loose key (articles dropped, word order ignored), used only when it points to one actor. `--merge KEEP DROP [--why "..."]` is the owner's correction for two records of one group: DROP's events, designations, person links, claims, child actors, aliases and citations move to KEEP, DROP is deleted, and a note on KEEP records it
- `cd backend && uv run python -m app.enrich.llm.check` — verify the stored Anthropic key (free Models API call; never prints the key)
- `make pipeline [STAGE=...]` — enrichment pass: dedupe, local filter, Haiku extract, cluster/Admiralty, seizure groups, Sonnet analyze
- `make pipeline STAGE=seizures` or `cd backend && uv run python -m app.enrich.seizure_groups [--rebuild]` — group seizure records that report the same seizure (ADR 0017); the pipeline regroups every seizure each pass (under a second; `--rebuild` is the same). Totals count only records with `duplicate_of_id IS NULL`. `--same SEIZURE OTHER --why "..."` is the owner's link for a record the rules cannot match (a total reported against an itemized report): SEIZURE always becomes the duplicate, the link is re-applied on every regroup, and both documents are kept from re-extraction
- `cd backend && uv run python -m app.enrich.dedupe --merge KEEP DROP` — owner correction: move a split incident's events from cluster DROP into KEEP (both refreshed, DROP deleted, KEEP's analysis re-runs; the moved reports are kept from re-extraction)
- Incidents that are several events: the Sonnet analyze step (`analyze-v3`) says which reports belong to which incident, and the cluster is split on that, main incident first (ADR 0022). A cluster the owner merged is never split; reports two or more days apart count as a `dates` conflict. `cd backend && uv run python -m app.enrich.dedupe --refresh` recomputes every cluster's conflicts after a rule change
- `cd backend && uv run python -m app.enrich.geocode --repair [--apply]` — geocode again the news events and seizures left without a point, from the location their extraction stored (after a gazetteer or state-alias fix; reports only without `--apply`). Seizures extracted before 2026-12-10 kept no location: `make reextract UNLOCATED=1` queues their documents. A seizure naming a Mexican seaport or airport on the corridor graph (an airport word, a port facility word, or AICM/AIFA) takes that node; `--repair` links stored ones and gives a counted-once record its duplicates' node
- `cd backend && uv run python -m app.enrich.person_repair [--apply]` — re-apply the person safeguards and match keys to stored records (reports only without `--apply`; ADR 0013 amendment 1)
- `make pipeline STAGE=grid` or `cd backend && uv run python -m app.enrich.acled_grid [--sample N]` — ACLED grid pass: classify ACLED notes about the grid or fuel theft into grid-interaction kinds and indicators (ADR 0014); a backlog goes to the Batch API; `--sample` classifies N now and prints the verdicts
- `make pipeline STAGE=uxs` or `cd backend && uv run python -m app.enrich.acled_uxs [--sample N]` — ACLED UxS pass: classify ACLED notes about drones and other unmanned systems into the UxS fields (ADR 0009 amendment 1); a backlog goes to the Batch API; `--sample` classifies N now and prints the verdicts; `--requeue-capabilities [--apply]` lists, or queues, the older verdicts whose notes may report ladder rungs 6–8 (ADR 0009 amendment 2); `--requeue-carriers [--apply]` does the same for diffusion-carrier evidence (ADR 0016 F8)
- `make reextract [DRONES=1]` — queue documents extracted under an older prompt version (except `extract-v9`, the labeled one, and hand-corrected documents; ADR 0004 amendment 2); the next pipeline run submits them as one Batch API job (50% price). `DRONES=1` queues only documents about drones or other unmanned systems (the `extract-v14` carrier and claim backfill); `UNLOCATED=1` documents, under any prompt but v9, with a seizure that has neither a point nor a stored location; `SEIZURES=1` only documents with a stored seizure (the `extract-v16` smuggling-method backfill; `extract-v17` commercial air conveyances and cash currency); `CASH=1` documents with a cash seizure that name cheques or promissory notes (`extract-v18`: monetary instruments are their own substance, never cash)
- `cd backend && uv run python -m app.reports.drone_export [--start YYYY-MM-DD] [--end YYYY-MM-DD]` — news-derived drone records with citations as `data/exports/drone-records-<date>.csv` (gitignored); ACLED events are left out (ADR 0006). The Unmanned systems page has the same export (Export CSV)
- `cd backend && uv run python -m app.reports.analysis_page NAME` — render an analysis page (a snapshot sheet with no map: watch-item scorecard, CBP charts, watch-next and gaps) from `data/snapshots/NAME.page.json` to `NAME.png` (gitignored); the Snapshots page lists it beside the map snapshots and can render it again from current data
- `cd backend && uv run python -m app.reports.briefing NAME` — executive briefing from `data/snapshots/NAME.brief.json` (gitignored): key judgments with ICD 203 likelihood and confidence, evidence with record IDs, recommendations, indicators and gaps, chart data frozen in the spec, and an optional map snapshot PNG. Writes `NAME.html` (self-contained and offline, interactive charts with data tables) and `NAME.pdf` (Letter, light, for print). No ACLED-derived data
- `cd backend && uv run python -m app.reports.charts.demo_charts` — render notional samples of each INTSUM chart type to `data/chart_samples/` (gitignored)
- `cd backend && uv run python -m app.analytics.infrastructure [--since YYYY-MM-DD] [--baseline N]` — share of fuel-theft, grid and drone events near mapped infrastructure against an ACLED baseline (lift; ADR 0018; local, no API calls)
- `cd backend && uv run python -m app.analytics.routes [--family F] [--group G]` — TCO-side route indicators (decision 21): each node's share of CBP seizures and encounters and of ACLED attacks on state forces, with change points and displacement pairs, the mix of stated smuggling methods (conveyance, concealment) in news-reported drug and precursor seizures by corridor state, and seizures at Mexican seaports and airports by port (local, no API calls); the same data at `GET /routes/indicators`
- `cd backend && uv run python -m app.analytics.trade [--hs CODE] [--measure usd|kg]` — Comtrade cues per watchlist code (ADR 0019 amendment 1): origin-share shifts by quarter, mirror gaps against six partners, price-per-kg outliers (local, no API calls); the same data at `GET /precursors/analysis` and, summed over a role, `GET /precursors/roles/{role}`
- `cd backend && uv run python -m app.analytics.patterns [--as-of YYYY-MM-DD]` — emerging-pattern candidates for IRs 8 and 9 (ADR 0015; local, no API calls); the worker runs it daily at 15:00 UTC. `--as-of` backtests: it prints what would have been flagged then and stores nothing
- `cd backend && uv run python -m app.coding.pilot [--n 20] [--seed S] [--name pilot-YYYYMMDD]` — blind pilot packet for the drone coding scheme (ADR 0016): stratified draw registered in `coding_samples` so later draws exclude it; writes `pilot_coding.xlsx`, `pilot_texts.md`, `codebook.md` and `key.json` to `data/raw/coding/<name>/` (holds ACLED text: never commit or share)
- `cd backend && uv run python -m app.enrich.prompt_compare set|run|compare NAME ...` — the ADR 0014 prompt procedure: a fixed document set, three runs per prompt version, compared (run files in `data/raw/prompt_compare/NAME/`; API calls logged as stage `extract-compare`; failures are not quarantined)
- `cd backend && uv run python -m app.enrich.person_automerge [--apply]` — automatic person merges (ADR 0013 amendment 3): records that are one person with moderate or high confidence are linked, each link recording its confidence, criteria and the record it matched; nothing moves, so every claim keeps its citation and grade. Reports only without `--apply`. `log [--all]` lists the automatic merges; `split MERGE_ID` is the owner's correction (undo and keep the two apart; undoing an automatic merge on the person page does the same). Disputed records, "not the same person" decisions, owner-undone merges and two records named in one article are never merged
- `cd backend && uv run python -m app.enrich.us_persons [--apply] [--presume yes|no] [--all-flagged]` — delete stored U.S. persons with their claims, links and labels, keep the reporting, and describe them by role in derived text (summaries, event descriptions, claim summaries, cluster judgments; event quotes naming them are withheld). Records whose only reported nationality is foreign are unflagged and kept; `--presume` overrides the `us_person_presumed_from_location` setting for records with no nationality reported. Reports only without `--apply`, never printing a U.S. person's name. A report that matches a stored record by full name only flags it for review (person page: delete it or dismiss the flag) instead of deleting it. The pipeline's `persons` step (after cluster) runs both on every pass; `OSINT_PERSON_AUTO_PASS=false` turns it off
- `make eval [MODELS=qwen3:4b,gemma3:4b] [PROMPT=extract-v3]` — precision/filter-recall report from the owner's labels into `docs/evaluations/` (model comparison uses local Ollama only); the default prompt is the labeled `extract-v9`

## Engineering conventions
- **Ingesters are idempotent.** Upsert on a stable source key; re-running a pull never duplicates rows. Store every raw pull in `data/raw/<source>/<date>/` before parsing.
- **Living sources.** ACLED edits and deletes events — reconcile via its deleted endpoint. CBP figures are revised until fiscal-year close — store monthly snapshots, never overwrite history silently.
- **Every ingester has fixture-based tests** using recorded responses, so upstream format changes fail a test instead of corrupting data.
- **Provenance on every record:** `source_id`, `retrieved_at`, original URL, and a confidence score. Derived records link back to the documents they came from. Published statistics (CBP, Comtrade, ATF) carry their source's Admiralty grade instead of a per-record confidence (ADR 0020).
- **Geography:** store points as PostGIS `geography(Point, 4326)`; attach admin1/admin2 codes; record geocode precision.
- Small, reviewable commits. Write tests alongside code. Add an ADR in `docs/decisions/` for any decision that changes scope, sources, or data handling.

## LLM pipeline rules
- All LLM outputs are parsed into pydantic schemas; invalid output is retried once, then quarantined — never written to core tables unvalidated.
- Store `model`, `prompt_version`, and token usage with every LLM-derived record.
- Use prompt caching for the shared instruction block (schema, watchlist, alias table). Use the Batch API for backfills and non-urgent nightly jobs.
- Log every call to the `llm_usage` table. Enforce a monthly budget cap (default $75, configurable); pause API stages and alert when 80% is reached.
- Send only source content that hard rule 1 allows and whose terms permit AI processing (ACLED per ADR 0006). Never send analyst annotations.
- Generated analytic text uses ICD 203 estimative language and cites the underlying record IDs for every judgment.

## Analytic standards
- Source reliability uses the Admiralty scale (A–F reliability, 1–6 credibility). Corroboration across independent sources raises confidence; single-source narco-propaganda or social-media claims stay low.
- Route-shift detection measures **share-of-flow per corridor node**, not raw counts (raw counts track enforcement effort and media attention).
- Precursor analysis caveats must be shown in the UI: controlled precursors are frequently mislabeled in customs data; country-level trade aggregates show trends, not importers; traffickers re-route (e.g., via Atlantic ports and Europe), so a decline at one port may be displacement.

## Do not
- Do not add sources, scrapers, or AOI expansions beyond the current phase without asking.
- Do not introduce paid data services without an ADR (current decision: free sources only; the owner may revisit later).
- Do not add telemetry or analytics. Outbound calls go only to destinations listed in `docs/data-sources.md`: source pulls, the Claude API, and any service an ADR approves. The allowlist is enforced in code: `data/reference/outbound.yaml` plus active feed hosts in `feeds.yaml` and loopback (`app/core/outbound.py`, checked on every request and redirect hop); a new destination needs its `data-sources.md` row first (ADR 0008).
- Do not commit data from `data/raw/` or any ACLED-derived export.
