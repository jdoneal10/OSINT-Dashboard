# extract-v17 against extract-v16 (ADR 0014 prompt procedure), 2026-12-09

**Why:** ANAM's customs releases (ADR 0019 part 3) report many seizures at airports (AICM, AIFA, Cancún). v16's conveyance list had no value for a commercial flight, so these landed in `light_aircraft`, `parcel_or_courier`, `other` or `other_vessel`. One example is suspected pseudoephedrine at the AIFA customs post, stored as `other_vessel`. Cash amounts also had no currency, so 750,000 could be dollars or pesos.

**What changed:**
- **Rule S7, conveyance:**
  - `air_cargo`: commercial air freight (an airline's cargo hold, an air cargo terminal, carga aérea).
  - `air_passenger`: carried by a passenger on a commercial flight, in checked or carry-on baggage or on the body.
  - `light_aircraft` is now private or small aircraft only, never a commercial flight.
  - `parcel_or_courier` covers an individual parcel or envío postal even when it travels by air.
- **Rule S5, cash:** a new `currency` field holds the ISO 4217 code (dólares = USD, pesos = MXN). There is one record per currency, and the field is null when the text names no currency. Only codes of the right shape are stored, and only on cash records.
- **Rule S1:** counterfeit goods now name the Spanish terms (apócrifo, pirata, falsificado) and say the rule holds at a port or customs post. ANAM calls counterfeit cigarettes "apócrifos", and v16 stored them as contraband.
- **Schema:** migration 0032 widens the conveyance check and adds `seizures.currency`.

**Set:** `data/raw/prompt_compare/extract-v17/set.json`, 470 documents:
- 360 documents carrying the owner's labels;
- 60 seizure documents whose text names a conveyance or hiding place;
- 50 new seizure documents about airports, flights, baggage or cash (`--air-cash 50`).

**Procedure:** each version ran three times on Haiku with the production system prompt. 460 documents were valid in all six runs. Cost was $1.19 for v16 and $1.18 for v17. Run files are gitignored, since they derive from source text.

## Results

| | v16 | v17 |
|---|---|---|
| Valid outputs per run | 468–469 | 466–468 |
| Events, mean per run | 582.0 | 573.3 |
| Seizures, mean per run | 572.7 | 547.3 |
| Relevance vs owner labels (351 docs): agreement | 86.0% | 85.8% |
| Relevance recall / precision | 96.1% / 88.8% | 96.4% / 88.3% |
| Relevance flips between run pairs, within the version | 2.0 | 7.3 |
| Conveyance set the same in all runs (method docs) | 65 / 104 | 63 / 94 |
| Cash seizures with a currency (run 1) | 0 / 44 | 36 / 45 |

**Airport and cash documents, conveyance in run 1:**
- **v16:** `light_aircraft` 6, `other` 7, `on_foot` 2, `parcel_or_courier` 7.
- **v17:** `air_passenger` 5, `air_cargo` 4, `parcel_or_courier` 6. No `light_aircraft`, `other` or `on_foot`.

Across the whole set, v17 stored 16 `air_passenger` and 5 `air_cargo` records in run 1.

**How to read it:**
- **Relevance:** unchanged within noise. The two versions differ on 12.3 documents per run pair. The majority vote flips on 13 documents; on the 9 of them the owner labeled, v16 matches the owner on 5 and v17 on 4.
- **Fewer seizures (−25 per run):** mostly by design.
  - Counterfeit "contraband cigarettes" fell by 10.4 records per run (rule S1).
  - Cash rose by 3, from one record per currency.
  - Firearms fell by 5.6 records per run. Most of that is FGR sentencing and charging communiqués about earlier arrests (DPE/5519, DPE/5276, DPE/5583, the "El Chapo Isidro" charges). Rule S1 already said those create no new seizure, and v17 follows it more often. The rest is run-to-run variation present in both versions.
- **Stability:** the share of method documents with the same conveyances in every run rose from 62.5% to 67.0%.
- **Rule 4:** the new values describe how traffickers moved an item. Customs' inspection methods still have no value to land in.

**Decision:** keep v17. Re-extract the documents with stored seizures (`make reextract SEIZURES=1`, one Batch API job) so stored records carry the new conveyances and currencies.
