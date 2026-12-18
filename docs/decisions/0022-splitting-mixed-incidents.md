# ADR 0022: Splitting clusters that report several incidents

- **Status:** Accepted by the owner on 2026-12-17 ("Yes, fix clustering").
- **Relates to:**
  - ADR 0003 and ADR 0004 (event clustering, the Sonnet analytic layer);
  - ADR 0006 (ACLED events as corroboration);
  - `docs/evaluations/2026-12-17-cog-exercise.md` (where the problem was found).

## Context

News events join a cluster when they fall within one day of its date range, within 25 km of its centroid, and have a compatible event type. The rule has no content test, and a cluster's date range grows as events join. Two kinds of over-merging follow:
- arrests, seizures and court steps in one city, days apart, chain into one cluster;
- separate shootings in one city on consecutive days do the same.

The analysis step already reads clusters whose reports conflict and records whether they describe one incident (`same_incident`). On 2026-12-17, 119 of the 173 clusters it had assessed (69%) were judged **not** one incident. Cluster statistics drive Admiralty scoring and every "independent sources" count, so corroboration was overstated where coverage was heaviest.

An offline test of rule changes against those verdicts showed the problem:
- **Anchoring the date window (no chaining)** split 58% of the mixed clusters, but also 23% of the clusters judged single.
- **Description similarity** did worse.

No rule separated mixed from single clusters without splitting many genuine incidents.

## Decision

1. **The analysis step says which reports belong together (`analyze-v3`).**
   - Each report line in the prompt carries its news event id.
   - When the reports describe several incidents, the model lists them, main incident first. Each incident gives its news event ids, its ACLED event ids, and a label of under 15 words with no names.
   - The judgment and resolved fields describe the first incident.
2. **The cluster is split on that answer.**
   - The first incident keeps the cluster and its new assessment. Each other incident gets a new cluster.
   - A news event the model left out stays with the first incident.
   - An ACLED event grouped with no news report is detached, and `attach_acled` may match it again.
   - A note on the cluster (`annotations`, `event_clusters`) records the new cluster ids and the incident labels.
   - Parts that still conflict are analyzed in later passes.
3. **Invalid answers are quarantined, not applied.** This covers ids not in the input, an id in two incidents, and news and ACLED ids swapped. The cluster is retried, as for invalid citations.
4. **The owner's merges stand.** A cluster that received events through `dedupe --merge` is never split automatically.
5. **Reports two or more days apart are a conflict (`dates`),** so long chained clusters reach the analysis step even when nothing else disagrees.
6. **Existing data.**
   - `python -m app.enrich.dedupe --refresh` recomputes every cluster's conflicts once.
   - The prompt version change re-runs the analysis on every conflicted cluster: 20 a pass in the pipeline, or more at once by hand.
   - The cost was estimated at about $6–8 from a five-cluster dry run (average $0.039 a call; larger clusters cost more).

## Consequences

- Cluster counts rise, and many incidents that showed several independent sources now show one or two. That is the intended correction.
- Cluster ids cited in earlier notes and briefs still resolve to the first incident. Reports moved to a new cluster are listed in the note on the old one.
- Only conflicted clusters are checked. A mixed cluster whose reports agree on type, place, fatalities and dates stays mixed until a later report adds a conflict. Clustering itself is unchanged: it still groups by place and date first.
- A split costs one Sonnet call, which is already made for conflicted clusters. The re-analysis of parts adds calls in proportion to the mixing found.
- Re-extracting a document deletes its events. They are clustered again by the rule and, if mixed again, split again.
