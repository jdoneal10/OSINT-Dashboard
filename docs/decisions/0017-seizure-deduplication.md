# ADR 0017: Grouping seizure reports of the same seizure

- **Status:** Accepted, 2026-12-04 (the owner asked for seizure deduplication on 2026-12-04).
- **Relates to:**
  - ADR 0003 (event clustering, the corroboration groups this reuses);
  - ADR 0004 (extraction);
  - PLAN.md Phase 4 (precursors and routes need clean seizure counts);
  - `docs/framework/seizure-priority.md` (low-priority seizures).

## Context
Seizures are extracted per document. A seizure that four outlets report becomes four records: the 2026-12-02 Lázaro Cárdenas cocaine appeared as 2,942 kg three times and 2,976 kg once. Events have had corroboration clusters since Phase 2, but seizures had no grouping, so any seizure total counted press attention as well as seizures. Phase 4's precursor and route work needs one count per seizure.

## Decision
Records stay as extracted, each with its document, citation and model provenance. A duplicate points at its group's first record (`seizures.duplicate_of_id`, migration 0027). Totals and analytics count only records where that field is NULL.

**Matching** (`app.enrich.seizure_groups`). Two documents report the same seizure when both conditions hold:
- they are in the same state (when both name one) and within two days;
- their items agree one to one: same substance family (so "contraband fuel" and "contraband <hydrocarbon mixture>" match), same unit, and quantities within 5%.

On top of that, one of:
- **one distinctive item:** a quantity few seizures share, and the documents are a day apart or their events share a corroboration cluster. The thresholds:
  - 10 kg;
  - 1,000 L, g or pills;
  - 200 doses;
  - 20 packages;
  - 20 firearms;
  - 1,000 rounds;
  - 50 magazines;
  - 100,000 in cash;
  - 20 explosive devices;
  - 5 drones.
- **two or more matching items,** and the documents' events share a corroboration cluster.

**Exclusions:**
- Small common lots ("1 rifle, 2 magazines") never link two documents on their own. Arrests in Culiacán report those every day.
- Two items of the same document are never grouped together.

**Why not simpler rules:**
- A single matching item with no other condition produced about 1,800 candidate pairs, mostly unrelated small seizures on the same day and in the same state.
- Event clusters alone are too loose: some span states and four days.

**Running it:**
- The pipeline's `seizures` stage, after clustering, regroups the last 30 days on every pass, so later reports join earlier groups.
- `python -m app.enrich.seizure_groups --rebuild` regroups everything.
- If a group's first record is deleted (re-extraction), its duplicates are released (`ON DELETE SET NULL`) and regrouped on the next pass.

**Display:** an article page shows "reported in N documents · counted once" on a seizure that other documents also report.

## Results (2026-12-04)
The first rebuild grouped 2,105 records into 181 multi-report seizures, marking 347 as duplicates. In a random sample of 16 matched document pairs, 15 were plainly the same seizure: the "Chapo Isidro" operation, the Pacific cocaine, 400 kg in bananas at Ciudad Hidalgo, 60 kg of meth in Guanajuato, a Tijuana bus. The sixteenth was plausibly the same (a Jalisco clash and a profile of a man killed in it).

## Consequences
- **Counts:** seizure counts now measure seizures, not coverage. Analytics and Phase 4 views must filter on `duplicate_of_id IS NULL`.
- **Precision first:** the rules favor precision. A seizure two outlets describe with different quantities (rounded, or a partial count) stays as two records. Recall is unmeasured.
- **Labels unaffected:** the owner's seizure labels judge each record as extracted.
- **Thresholds:** they are analyst judgment and live in the module. Change them here first.

## Amendment 1 (2026-12-11): date ranges, item states, full regroup
Found in the owner's project check, with a regroup compared against the old rules before applying:
- **Date ranges.** A document was dated by its earliest seizure, so a court story that also recalled a seizure from months before was never compared with reports of its new one (the 2026-11-25 Mexicali ammunition, in a story that also named a September seizure). Documents are now compared by the range of their items' dates; each matched pair of items must still fall within `DAY_WINDOW`.
- **States per item.** The state check was made per document, and a government roundup covers many states, so a roundup shares a state with almost any report. Once one item matched, same-size small lots from other states were joined too, such as one rifle in Veracruz with one in Sinaloa: the old rules held 97 links between records in two different known states. Matched items must now share a state when both have one. One exception: two local reports (each on at most two states) whose events already share an incident cluster may match across a state line, items in the same state first. That keeps an arrest on the Michoacán–Jalisco line that outlets placed in different states. Roundups never cross a state line, because they share clusters with many incidents and with one another.
- **Full regroup.** The pipeline regrouped the last 30 days, which loaded documents only in part, so its groups drifted from a rebuild's. It now regroups every seizure on each pass, which takes under a second for 3,892 records.
- **Effect on 2026-12-11.** 810 duplicates in 402 groups, against 851 under the old rules. The date fix adds same-state matches, and the state rule removes about 90 false cross-state links. Seven cross-state links remain, all Michoacán–Jalisco border incidents. The owner's link (5555 to 5449) is re-applied.

## Amendment 2 (2026-12-11): follow-up reports, named chemicals, aircraft
Found while preparing the Phase 4 briefing. The regroup was compared against the rules in force, in a rolled-back transaction, before it was applied:
- **Follow-up reports.** An official communiqué often comes out days after the press reports a seizure: the FGR's report on the Eldorado warehouse (document 18783) came three days after the press (15504), so none of its eight chemicals was grouped. Two documents up to `FOLLOWUP_DAYS` (7) apart now match when at least `FOLLOWUP_MATCHES` (2) of their items are distinctive and in the same state. A single item still needs the two-day window.
- **Named chemicals.** Precursor records matched on family, unit and quantity alone, so 13,200 L of toluene could pair with 13,400 L of methanol. Named chemicals must now agree after accent folding and a short Spanish–English table (`CHEMICAL_NAMES`); a record with no named chemical matches any.
- **Aircraft.** "Contraband aircraft", "avionetas" and "Cessna" are one family, so the seven aircraft seized at El Salado (6–7 Dec) count once rather than nine times. Five records that read them as drones were corrected by hand (documents marked corrected).
- **Monetary instruments.** Cheques and promissory notes are their own family (`extract-v18`), never cash.
- **Effect.** 870 duplicates in 412 groups, against 842 under Amendment 1. All 26 new links were checked: the Eldorado follow-up (eight chemicals, ammunition, magazines), seven aircraft reports, and a Zacatecas arsenal reported on 4 and 7 December.
