# ADR 0018: Mexico infrastructure layer (PiX compilation of OpenStreetMap and NGA GeoNames)

- **Status:** Accepted, 2026-12-04 (the owner asked for the layer and for correlation).
- **Relates to:**
  - ADR 0008 (hard rules);
  - ADR 0010 (the PiX permission, file import only);
  - ADR 0014 (IR 9 grid interactions);
  - ADR 0009 (IR 8);
  - PLAN.md Phase 4 (corridor graph).

## Context
The owner exported `MEX_Infrastructure.csv` from PiX while signed in (2026-12-04). It is 268 MB, 978,851 rows and 19 columns (`PIX_ID … MARKING … NOTES`). The download link was a signed URL on PiX's file store (`ckm-prod`, AWS GovCloud).

The content is open data:
- every row cites OpenStreetMap (965,599 rows) or NGA GeoNames (13,252 rows, U.S. government, public domain);
- the `MARKING` column is empty on every row.

PiX exports are already an approved source under the owner's permission, which covers Claude processing (ADR 0010). The owner wants the points as a map layer and for correlation with events.

## Decision
**Source and handling:**
- Stored in a new `infrastructure` table (migration 0028), with the source `pix-infrastructure`, reliability C.
- Each row keeps its origin, its link and the origin's update date.
- The file is copied to `data/raw/infrastructure/` (gitignored) before parsing.
- Import: `make ingest SOURCE=infrastructure FILE=path`.
- Nothing is committed or redistributed.
- The map credits OpenStreetMap (ODbL), NGA GeoNames and PiX.

**Hard rule 1:** a row with any control marking would be dropped. None had one.

**Hard rule 4: security-force positions are never stored.**
- **Dropped:** the whole "Military and Security" category except prisons, which covers police stations, military bases and barracks, airbases, naval bases, military schools and checkpoints. Also the whole "Border" category: border posts and inland customs checkpoints. Ports of entry already come from BTS/CBP.
- **Total dropped:** 3,871 rows.
- **Prisons stay (167):** TCO action against them, such as jailbreaks and riots, is threat activity, and their locations are public.
- **Government offices and consulates stay:** they are not law-enforcement or military positions.

**Duplicates:** the export repeats about 284,000 rows exactly and gives some objects two classifications at one point. So the record key is the PiX ID plus category, subtype and feature: copies collapse and each classification is kept. "Name Unknown" is stored as no name. The table holds 685,458 sites.

**Map layer:**
- The operational map has an "Infrastructure (OSM, NGA)" toggle, off by default, with a category filter.
- The default categories are grid, oil and gas, water, transport, maritime, communications and prisons.
- The API sends only the points in view (`GET /reference/infrastructure?bbox=&zoom=&category=`).
- Below zoom 10 it sends only **major** sites (14,480): substations, power plants, refineries, pipelines, wells, ports, dams, airports, prisons, rail stations and the like. Above zoom 10 it sends every site, including about 300,000 power towers and poles.

**Correlation** (`python -m app.analytics.infrastructure`, local, no API calls):
- **Method:** for each topic (fuel theft, ADR 0014 grid interactions, drone events), it takes the share of events with a target within 5 and 10 km, then compares it with a pseudo-random baseline of ACLED events from the same period. The ratio is the lift.
- **Location:** only events located to a town or better are used.
- **Drill-down:** `nearby()` lists the major sites near a point.

## Results (2026-12-04, events since 2024-01-01)
- **No topic sits near mapped infrastructure more than violence in general.** Fuel theft (48 events) shows a lift of 0.7–1.0 against oil and gas sites. Grid interactions (24) show 0.1–0.9, and drone events (189) 0.3–1.0, across every target.
- **Low lifts mostly measure urbanization.** The baseline is urban: 82% of baseline events have a substation within 5 km. Drone and fuel-theft events are rural, so they sit near less of everything.
- **Linear infrastructure is reduced to points.** The 593 pipeline records are single points, so distance to a pipeline route can't be measured from this file. Transmission towers are dense enough to stand in for power lines.

## Consequences
- **Map:** the operational map can show the grid, fuel, water and transport network under the event layers.
- **Phase 4:** the corridor graph can use ports, airports, rail and bridges.
- **Next steps for correlation:** a baseline matched on settlement density (rural events against rural events), and line geometries for pipelines and power lines. These come from OpenStreetMap directly, which would be a new source decision. Until then, results are cues, not findings.
- **Currency:** OpenStreetMap is volunteer-mapped and NGA GeoNames entries are often decades old. A missing or misplaced site says nothing about the ground.
