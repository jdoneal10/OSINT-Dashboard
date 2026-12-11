# ADR 0011: ACLED weekly aggregates and the strategic-competition dataset

- **Status:** Accepted (2026-11-16)
- **Date:** 2026-11-16
- **Decision owner:** project owner
- **Relates to:** ADR 0006 (ACLED consent), ADR 0008 (hard rules), ADR 0009 (UxS focus), ADR 0010 (Pixtoday)

## Context
On 2026-11-16 the owner supplied two files they downloaded by hand while signed in:
1. `Latin-America-the-Caribbean_aggregated_data_up_to_week_of-<date>.xlsx`: ACLED's published weekly aggregates.
2. `StrategicCompetition_<date>.xlsx`: Chinese, Russian and Iranian sites and projects in Mexico and Central America, updated 2026-11-14.

Both were profiled locally. A case-sensitive scan for control markings (FOUO, CUI, LES, NOFORN, classification words) found none. Both carry Microsoft Purview label metadata from the owner's personal Microsoft 365 tenant (confirmed by the owner on 2026-11-16), not from a work or government system. Nothing has been ingested.

## Findings

### ACLED weekly aggregates
- **Content:** 6,451 rows, one per week × admin1 × event sub-type, from 2025-11-01 to 2026-10-31. Columns: event count, fatalities, population exposure, disorder type, and an admin1 centroid. Countries: Mexico (4,737 rows), Honduras, Guatemala, Panama, Costa Rica.
- **Value:** it covers the ~12-month release lag of the owner's event-level access (ADR 0006), as counts per state, not as events.
- **Terms:** ACLED data under the owner's account and ADR 0006's written consent: Claude processing allowed, professional non-profit display with attribution, no raw redistribution. ADR 0006 says "API access only". This ADR records a manual download of ACLED's own published aggregate file as an allowed access path; it is not scraping.

### Strategic competition
- **Content:** 579 site records. China 497, Russia 67, Iran 15. Mexico 293, Panama 105, Nicaragua 91, Costa Rica 51, Honduras 22, Guatemala 17. Categories: commerce, ICT, transportation (30 ports), society and culture, energy, mining, military and security (23), politics, space and others. Each row has coordinates, status, dates, costs, owning companies and up to 11 cited sources (Pixtoday, ASPI, Reuters, the Federal Register, USCC and others).
- **People:** none as records. Actors are governments, state-owned enterprises, proxies and companies. Addresses are of businesses and installations, not people.
- **Relevance to the TCO mission:**
  - **Precursors (Phase 4):** Chinese-operated ports and logistics (Manzanillo, Lázaro Cárdenas, Panama) sit on the precursor routes.
  - **UxS (ADR 0009):** DJI and Autel retail, distribution and manufacturing sites are the commercial drone supply that cartels adapt.
  - **Context:** Chinese overseas police stations and private security firms, and Russian presence in Nicaragua, are state activity, not TCO activity.
- **Scope:** most of the dataset is state-actor activity. CLAUDE.md scopes the project to TCOs, so using it widens scope.
- **Rule 4:** some military and security rows describe partner-nation security facilities, for example a Costa Rican police academy and a Mexico City police unit's office receiving Chinese training or equipment. Those reveal partner capabilities and locations.

## Decision
1. **ACLED aggregates.**
   - Load into a new `acled_weekly_admin1` table with `make ingest SOURCE=acled-weekly FILE=path`. The raw file goes to `data/raw/acled-weekly/<date>/` and is never committed. Re-imports upsert on week, admin1 and sub-event type.
   - **One continuous ACLED series (owner decision, 2026-11-16).** ACLED's historical events are rolled up to the same grain (ACLED week, Saturday to Friday, × admin1 × sub-event type) and joined with the aggregates in one view. Each week takes its counts from one source only: event-level counts up to the last week the event data fully covers, aggregates after that. Each row records which source it came from.
   - Trend charts, state choropleths and share-of-flow measures read that combined series, so ACLED history runs to 2026-10-31 without a gap. Admin1 names in the file are matched to the INEGI and Central American admin1 codes the events already use; an unmatched name fails the import.
   - **What it cannot do:** the aggregates have no individual events. They add nothing to the event map, the event list, clustering or news corroboration, which stay event-level. Where the UI shows the combined series, it notes that recent weeks are ACLED aggregates and keeps ACLED attribution.
   - When ACLED releases event-level data for a week, those events take over that week's counts. History is kept: each aggregate import is stored as a dated snapshot, as for CBP.
2. **Strategic competition: a context layer, not a tracked actor set.**
   - Load into a `strategic_sites` reference table, each row keeping its citations (rule 2), with `make ingest SOURCE=strategic FILE=path`.
   - Shown as an optional map layer and joined to Phase 4 precursor-route and UxS views. No alerts, no scoring and no INTSUM sections about state actors.
   - **Rule 4 filter:** rows whose site is a Mexican or Central American partner government's security or police facility are dropped. Foreign-state and company sites (Russian installations, Rosoboronexport, Chinese security firms and overseas police stations) are kept. Nicaragua is not treated as a partner; the owner may override this.
   - Pixtoday-sourced rows follow ADR 0010's permission, which covers Claude processing.
3. **Phasing.** The ACLED aggregates can be built now, as a Phase 2 follow-up. The strategic layer lands with Phase 4 (precursors and routes), since that is where it connects to TCO activity.

## Consequences
- ACLED trends run continuously from the historical events into the last year, at state level. Point-level detail for that year still waits for ACLED's event release.
- The project's map gains a state-actor context layer. It stays secondary to TCO tracking; widening to strategic competition as a mission would need its own ADR.
- Rule 4 costs a few military and security rows.

## Amendment 1 (2026-11-25): short update files

The owner now also downloads short aggregate files (for example `ACLED_data_2026-11-14.xlsx`,
the weeks of 2026-11-07 and 11-14), with the same columns as the regional workbook. The
series used to read only the newest snapshot, so a two-week file would have emptied every
earlier aggregate week. Each week now comes whole from the newest snapshot that covers it:
- a short file extends the series;
- a newer full workbook supersedes older files week by week;
- older snapshots stay in the table as history.

Within a week, a newer file replaces every state's count, so a state missing from it reads
as zero that week, as in ACLED's own file.

## Amendment 2 (2026-12-11): the strategic layer is built
The owner chose to build the context layer before the Phase 4 exit review.
- **Import:** `make ingest SOURCE=strategic FILE=path` loads the owner's file into `strategic_sites` (migration 0035) under the source `pix-strategic`.
  - **Grade C:** an aggregator's compilation; each row's own sources are kept but not verified here.
  - **Citations:** every site keeps every source the compilation cites, up to 11 (hard rule 2).
  - **Replacement:** a new full file replaces the layer; sites it no longer has are deleted. The raw file goes to `data/raw/strategic/` and is never committed.
  - **States:** Mexican sites get the state their point falls in.
- **Hard rule 1:** a cell carrying a control marking stops the import before anything is stored.
- **Rule 4, applied by site name in partner countries:**
  - Dropped: the Costa Rica National Police Academy, as decided above. Also dropped, beyond the original list: the Mexico City police drone unit (Secretariat of Civilian Security) and Huawei "Safe City – Colón", a partner government's city camera network. Rule 4 names camera and sensor locations explicitly.
  - Kept: Nicaraguan sites, including Russian installations and surveillance systems, because Nicaragua is not a partner. Company offices (Hikvision, Nuctech, DJI) and ports run by state-linked operators also stay; they are what the layer is for.
- **First import (StrategicCompetition_20261114.xlsx):** 579 rows, 576 kept, 3 dropped under rule 4, no markings. By country: Mexico 292, Panama 104, Nicaragua 91, Costa Rica 50, Honduras 22, Guatemala 17. 278 of 291 placed Mexican sites fall in a state; the rest are offshore.
- **Where it shows (Mexico only):** Central American sites are stored but not shown until Phase 5 brings that AOI. Every view labels the data as context, not TCO activity, and gives the PiX attribution.
  - **Operational map:** an optional "State-linked sites (context)" layer, coloured by China, Russia and Iran, with each site's first cited source.
  - **Route view (IR 5):** state-linked operators within 10 km of each corridor seaport, airport and crossing. Only the compilation's Transportation category is joined, meaning terminal operators, shipping lines and logistics firms, because chambers of commerce or retailers near a city airport say nothing about a route. First result: the Hutchison, COSCO, China Harbour and ZPMC sites at Veracruz, Manzanillo, Lázaro Cárdenas, Ensenada and Altamira.
  - **Unmanned-systems view (IR 8):** commercial drone supply sites (DJI, Autel and their dealers and training centres; 42 in Mexico) by state, beside the drone events on record there. Retail presence measures the market, not diversion.
- **Still out:** alerts, scoring and INTSUM sections about state actors.
