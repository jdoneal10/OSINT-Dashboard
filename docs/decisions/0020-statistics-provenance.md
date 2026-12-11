# ADR 0020: Published statistics carry their source's grade, not a per-record confidence

- **Status:** Accepted by the owner on 2026-12-11 (the project check's recommendation: "I accept your 3 recommendations").
- **Relates to:**
  - CLAUDE.md engineering conventions ("Provenance on every record");
  - ADR 0003 (CBP), ADR 0019 parts 2 and 4 (UN Comtrade, ATF);
  - `data/reference/sources.yaml` (Admiralty source-reliability grades).

## Context
CLAUDE.md asks for provenance on every record: `source_id`, `retrieved_at`, the original URL and a confidence score. The owner's project check of 2026-12-11 found three tables without a usable confidence score:
- `border_metrics` (CBP monthly encounters and seizures) has no confidence column;
- `firearm_traces` (ATF trace counts for Mexico) has no confidence column;
- `trade_flows` (UN Comtrade) has one, but every row is NULL.

A confidence score on an extracted record says how far its source text supports it. That makes sense for an event or a seizure read from an article by a model. It adds nothing to a row of an official statistical table: the figure is exactly what the agency published, and its reliability belongs to the agency and the series, not the row.

## Decision
1. **Published statistics are exempt from the per-record confidence score.** Rows copied from an agency's published statistical tables (CBP, UN Comtrade, ATF, and later sources of the same kind) carry no confidence score. `trade_flows.confidence` stays NULL.
2. **They carry their source's grade instead.** Every row keeps `source_id`, `retrieved_at` and the source URL. `source_id` links it to the source's Admiralty reliability grade in `sources` (CBP A, Comtrade B, ATF B). Changing a grade in `sources.yaml` changes it for every row at once.
3. **The caveats travel with the views.** Each statistics view names its source and shows the caveats specific to that series. Examples: CBP figures are revised until the fiscal year closes; Comtrade is country-level and often misdeclared; ATF counts only traced firearms.
4. **Everything else keeps the rule.** Records extracted from text (events, seizures, person claims, classifications) keep their confidence score and the full provenance rule.

## Consequences
- No schema change and no backfill.
- CLAUDE.md's provenance convention points here for the exemption.
- A view that mixes statistics with extracted records must not present the statistics as more certain than their source's grade.
