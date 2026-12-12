# Phase 4 exit review — precursors and routes (2026-12-11)

**Exit criteria (PLAN.md §9, Phase 4):** IR 4 and IR 5 answerable from the dashboard with
documented confidence and caveats; route shifts shown from TCO-side indicators only.

**Recommendation:** pass with caveats. Item A, the one gap against the criteria, was fixed
the same day at the owner's request.

**Decision (owner, 2026-12-11): passed with caveats** (PLAN.md decision 26). The caveats in
section 4 carry forward.

## 1. Criteria

| Criterion | State | Evidence |
|---|---|---|
| IR 4 answerable (which chemicals, from which origins, how patterns change) | **Met** | `/precursors`: 54 watchlist HS codes (76 cited watchlist entries), 29,690 monthly Comtrade rows 2018-01 to 2026-09, Mexico's imports plus six mirror partners; origin-share change points, mirror gaps, price outliers, cited policy events. The 2026-12-11 briefing (`data/snapshots/phase4-ir-brief-2026-12-11`) states three IR 4 judgments with ICD 203 likelihood and confidence and record IDs |
| IR 4 "through which ports" | **Met, thin** | Comtrade has no port detail (the page says so). Port evidence comes from seizures: since item A's fix, 25 counted-once seizures sit on five Mexican airport nodes, shown on `/routes` as "Seizures at Mexican seaports and airports, by port". No seaport seizure has been reported since collection began |
| IR 5 answerable (how flows move, when they shift) | **Met** | `/routes`: CBP seizures and encounters by field office and sector (85 months), armed-group attacks on state forces by state, news seizures counted once (ADR 0017), stated conveyance and concealment, change points with displacement pairs; southbound firearms from ATF traces (2020–2025). Three IR 5 judgments in the briefing |
| Confidence and caveats documented | **Met** | Precursor caveats on the page and in the API (misdeclaration, country-level not importers, re-routing as displacement, mirror gaps, basket codes); CBP, ACLED, ATF and method-coverage notices on the route view; ICD 203 likelihood and confidence on every briefing judgment |
| Route shifts from TCO-side indicators only (decision 21) | **Met** | Audited `app/analytics/routes.py`: the nine families are CBP published seizure and encounter counts, armed-group attacks (threat activity, by state), and news-reported seizures (by state and by Mexican port) and methods. No checkpoint, base, patrol, deployment or counter-UAS series. The route page states it (hard rule 4) |

## 2. Phase 4 work items

| Item | State |
|---|---|
| Watchlist with HS mapping | Done 2026-12-07 |
| Procured goods (decision 23): drone components, mining hardware, firearms | Done; ATF trace importer 2026-12-09 |
| Comtrade ingester | Done; worker pulls monthly on the 8th (last run 2026-12-08) |
| Seizure extraction from SEMAR, FGR, ANAM, Guardia Nacional | Done; all four pulled today. `extract-v16`–`v18`: smuggling method, air conveyances and currency, monetary instruments |
| Strategic-competition context layer (ADR 0011) | Done 2026-12-11; 576 cited sites |
| Corridor graph | Started: 61 nodes, 8 cited edges. Gulf and Texas corridors, southbound firearm edges and South American maritime routes (Phase 5 AOI) not added |
| TCO-side route indicators | Done 2026-12-07/08 |
| Precursor panel and route view with caveats | Done |
| Data-quality fixes found by the briefing | Done 2026-12-11 (ADR 0017 amendment 2, `extract-v18`, 16 actor merges) |

Quality: `make lint` and `make test` pass (903 backend, 84 frontend), 2026-12-11, after item A's fix.

## 3. Findings

**A. Mexican port seizures were not on the corridor graph — fixed 2026-12-11.** Geocoding
linked a seizure to a node only for U.S. land ports of entry. Now a Mexican mention that names
a seaport or airport on the graph takes that node: an airport word and the airport's place or
name (Mariano Escobedo for Monterrey), or AICM or AIFA; a port facility word and the port's
name. "Puerto de Mazatlán" alone is not enough, because the press calls port cities "el
puerto". `geocode --repair --apply` linked 28 stored seizures, and 6 counted-once records took
the node their duplicates name. Result: 25 counted-once seizures at AICM (8), Toluca (9),
Monterrey (5), AIFA (2) and Querétaro (1), 2022 to 2026, mostly from ANAM releases. A new route
family shows them by port, split into drugs and precursors or cash and monetary instruments,
with no change points (too sparse). Every match was checked by hand; none was wrong. Not
covered: airports and ports missing from the graph (Tijuana, Cancún), and two Toluca customs
records that name no airport.

*Corrected 2026-12-11:* this review first gave 27 seizures, 10 at AICM. Two of the AICM records
repeated seizures already counted: one ketamine record under a second spelling, and one of
cannabis derivatives recorded as an unidentified drug (record 9521, now linked to 9101).

**B. Smuggling method is stated for few seizures.** 433 of 2,583 counted-once seizures since
2026-11-01 (17%) state a conveyance. Method series are too short for change points until
history builds. Already shown on the route view as a coverage line.

**C. Data currency.** Mexico's Comtrade data runs to 2026-09; China's mirror ends 2024-12.
CBP runs to 2026-10, and the ATF edition is as of 2026-03-27. News collection starts
2026-11-11, so news-seizure shares have about one month of history.

**D. Outside Phase 4, noted for Phase 5.** The 34 designations recorded since 2026-12-09 have
no actor links (IR 6). Central America and the maritime approaches wait for the Phase 5 AOI.

## 4. Caveats carried forward

1. Port evidence is thin: 25 airport seizures, no seaport seizure yet; Tijuana and Cancún
   airports are not on the graph.
2. Corridor graph incomplete: Gulf and Texas corridors and southbound firearm edges.
3. Method coverage about 17%; news-seizure and method series too short for change points.
4. Comtrade mirror lag (China to 2024-12) and 20 watchlist codes visible only as mirror
   trade.
5. Designation–actor links missing for the 2026-12-09 listings (IR 6).
