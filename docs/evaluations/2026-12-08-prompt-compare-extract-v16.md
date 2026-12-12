# extract-v16 against extract-v15 (ADR 0014 prompt procedure), 2026-12-08

**What changed:** `extract-v16` adds rule S7, a conveyance and a concealment value for each
seizure. They record how the traffickers moved and hid the item, never how the authorities
found it (hard rule 4). A detection method has no value to land in: the lists name only
vehicles, routes and hiding places.

**Set:** `data/raw/prompt_compare/extract-v16/set.json`, 409 documents:
- 349 documents carrying the owner's event or seizure labels;
- 60 seizure documents whose text names a conveyance or a hiding place.

**Procedure:** each version ran three times on Haiku with the production system prompt. Run
files are in the same folder (not committed: they derive from source text). Cost was about
$1 per three runs.

## Round 1: v16 as first written

- **Relevance:** majority relevance flipped on 11 documents. v15 and v16 disagreed on
  about 14 documents per run pair, against 6 within v15 and 8 within v16.
- **Owner-labeled losses:** v16 dropped documents the owner had labeled relevant. One
  example is FGR communiqués on arrests for military-exclusive firearms where no group is
  named; v16's summaries gave "no organized-crime link" as the reason. Rule 7 already lists
  weapons seizures linked to the region.
- **Methods:** on the seizure-method documents, the set of stated conveyances was the same in
  all three runs for 47 of 59 documents, and the concealments for 53 of 59.
- **Where the methods varied:** most disagreements were bus vs passenger vehicle (a bus
  luggage hold), other vs other vessel, and luggage counted as hidden vs not hidden.

## Round 2: v16 as kept (tag `v16b` in the run files)

Two wording changes, with the prompt version unchanged because v16 had never been used in
production:

- **Rule 7:** a seizure or arrest in Mexico, Central America or the border region counts even
  when no criminal group is named.
- **Rule S7:**
  - bus includes the luggage hold, whoever carried the item;
  - passenger vehicle includes motorcycles;
  - other is a stated means that fits none of the listed ones;
  - one value per item;
  - ordinary bags, suitcases or a cooler count as not hidden.

| | v15 | v16 round 1 | v16 kept |
|---|---|---|---|
| Valid outputs, mean per run | 406.3 | 406.3 | 408.3 |
| Events, mean per run (docs valid in every run) | 490–496 | 496 | 503 |
| Seizures, mean per run | 424–430 | 431 | 442 |
| Relevance vs owner labels: agreement | 86.2% | 87.8% | 86.7% |
| Relevance recall / precision | 95.3% / 89.7% | 96.3% / 90.3% | 96.7% / 89.1% |
| Conveyance set the same in all runs (method docs) | n/a | 47 / 59 | 53 / 60 |
| Concealment set the same in all runs (method docs) | n/a | 53 / 59 | 53 / 60 |

**How to read the table:**
- **Relevance:** v15's own run-to-run noise is 5 to 7 flips. All three versions agree with the
  owner's labels within that noise, so v16 neither gains nor loses relevance accuracy.
- **Owner-labeled flips:** v16 kept matches the owner on 7 of the 11 flipped documents that
  carry a relevance label; v15 matches on 4.
- **Remaining method disagreements:**
  - mostly a value stated in one run and not stated in another;
  - otherwise a mixed load at a seaport (shipping container vs other vessel);
  - and one historical feature on a Sinaloa trafficking flight route (other, light aircraft,
    other vessel).
- **No contradictory concealments:** no concealment disagreement pairs two contradictory
  stated values except bus-hold luggage (hidden compartment vs not hidden), which the
  definition now settles.
- **Hard rule 4:** in documents whose text describes a checkpoint, scanner or dog, neither
  field recorded it (for example FGR DPE/5389/2026, a dog at a checkpoint: conveyance bus).

## Verdict

Kept. The methods are stable enough for corridor-level counts: share of seizures by stated
conveyance, never single-record claims. Relevance is unchanged within noise.

**Before any methods-by-corridor series:**
- re-extract stored seizure documents (`make reextract SEIZURES=1`, Batch API) with the
  owner's go-ahead, since re-extraction replaces stored records;
- leave out not-stated methods: most seizures (about 70%) state no conveyance, so the share
  is a share of stated methods.
