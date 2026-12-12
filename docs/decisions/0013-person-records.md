# ADR 0013: Person records — schema, extraction and safeguards

- **Status:** Accepted (2026-11-20)
- **Date:** 2026-11-20
- **Decision owner:** project owner
- **Implements:** ADR 0008 §4 (hard rule 3); PLAN Phase 3
- **Relates to:** ADR 0005 (superseded), ADR 0009 (PIRs on facilitators, operators and suppliers)

## Context
ADR 0008 allows person records for individuals an open source links to TCO activity, with safeguards: every claim cited, dated and graded; excluded categories never recorded; no contact or personal-life details; U.S. persons hidden by default; owner dispute and delete. ADR 0005's ban on person tables no longer applies. This ADR records how the build meets those conditions.

## Decision
1. **A person is a set of cited claims.** `persons` holds only a display name, a matching key, the `us_person` flag and the owner's dispute state. Everything else is a claim row in one of three tables:
   - `person_attributes`: role, alias, nationality, status, title;
   - `person_organizations`: a link to an actor, with a role;
   - `person_events`: a link to an event, with a role.

   Every claim row carries its source, the document (or designation) it came from, the report date, the source's reliability, a credibility grade and a short evidence quote. The database refuses a claim with no document or designation. A person left with no claim is deleted, so no uncited person exists. Views show each claim "as reported".
2. **No column for forbidden data.** The schema has no field for addresses, phone numbers, emails, ID or account numbers, or health or family details. Values that look like contact or ID details (an @, a URL, a long digit run, CURP/RFC/INE/passport) are dropped before storage.
3. **Extraction (`extract-v8`).** Haiku lists persons with a role from a fixed set:
   - roles: leader, member, facilitator, operator or technician, supplier, front-business owner, financier, complicit official, associate;
   - excluded, and described by role instead: victims, bystanders, witnesses, uninvolved relatives, journalists, minors, and officials not reported as complicit;
   - storage drops anyone the model marks as a reported minor.

   A person is linked to events from the same output by index. Re-extracting a document replaces all of its person claims.
4. **U.S. persons.** A claim that reports U.S. citizenship, residence or presence in the United States sets `us_person`. The API leaves those records out of lists, search and detail unless `include_us_persons=true` is passed. This supports the owner's EO 12333 boundary; it is a safeguard, not a determination.
5. **Matching is conservative.** Reports join an existing person only on an exact normalized full name of two or more words with no placeholder (such as Mexico's "N" surname). Thinner names start a new record. A wrong merge would attach one person's claims to another; a missed merge only splits a record, which the owner can see and later fix.
6. **Owner control.** `PUT /persons/{id}/dispute` marks a record disputed with a note, or clears it. `DELETE /persons/{id}` removes the record and all of its claims and links. Disputed records stay visible and labeled, and they can be filtered out.
7. **Credibility.** A single report gets the Admiralty credibility that the source's reliability implies (A→2, B→3, C→4, otherwise 6). Corroboration across sources is shown by the number of independent sources on the record. Re-grading by corroboration is left for later.

## Not in this step
- **SDN individuals.** About 700 OFAC SDN individuals are already stored only as names inside designation records. Turning them into person records needs their published citizenship and address country, which the SDN ingester does not keep yet, so U.S. persons can be flagged. That waits for a follow-up step.
- **The person view and labeling fields** (Phase 3 step 5). The exit criterion "zero labeled person-safeguard violations" is measured there.

## Consequences
- IR 8 and 9 questions about facilitators, operators and suppliers become answerable with citations.
- Person data comes only from source text Haiku has read. Its quality depends on the prompt and is measured by the owner's labels.
- Conservative matching will split some people across records until a reviewed merge tool exists.

## Amendment 1 (2026-11-22): enforced safeguards and reviewed merges

- **Status:** the owner approved the scope on 2026-11-22 ("Fix, then merge"); wording to be reviewed before commit.
- **Why:** in the first stored records, up to 87 of 122 looked like duplicates of about 10 people. The review also found surnames the cited articles do not contain, family details in titles and quotes, a third party named in a quote, names with "de la" that never matched, nicknames that did, article counts shown as source counts, and owner decisions that re-extraction could clear.

### Safeguards enforced at storage (`app/enrich/person_guard.py`)
- **Names.** A name or alias is stored only if the title or text the model was shown contains it. Otherwise the text's own "given name + N" is used, then an alias the text has. Failing both, the person is not stored.
- **Family details.** Kinship is cut from titles. A quote carrying it is withheld; the claim stays cited to its document.
- **Third parties.** A quote naming someone by a non-criminal role (official, journalist, victim and similar) who is not a listed person is withheld.
- **Limit.** These are word lists and patterns. They do not catch a bare third-party name with no role word beside it, so the owner's labels remain the measure. They cover person records only, not event descriptions or document summaries.

### Matching (replaces decision 5's rule)
- **Automatic.** A report joins a record only on an exact normalized name of at least three name words, not counting particles ("de la"), that has no "N" and does not start as a nickname ("El ..."). Two-word names no longer join, because they can be two given names or a nickname.
- **Re-extraction.** A document reuses its own records, so ids, disputes, merges and labels survive.

### Reviewed merges (`person_merges`, `person_distinctions`; migration 0016)
- **Only the owner merges.** `/persons/review` suggests groups with reasons. A masked name with no shared alias is never pre-ticked, nor are two records named separately in one article.
- **Nothing moves.** A merge is a link. Every claim, citation and label stays on its record, every claim shows the name its source published, and the heading says which source published the name shown.
- **Reversible.** Each link can be undone. "Not the same person" is remembered, blocks merging and suggestion, and can be undone.
- **U.S. persons.** An identity is hidden by default if any of its records is flagged, and so is any suggestion containing one.
- **Dispute and delete** act on the whole identity.

### Source count (corrects decision 7)
The list shows distinct outlets and, separately, articles. Outlets reprint one another, so neither number is a count of independent confirmations.

### Stored records
`python -m app.enrich.person_repair` (report only; `--apply` writes) applies these rules to existing records. It is idempotent, makes no model call, never deletes, merges or splits a person, and never changes a label. Labels saved before the repair judge the record as it then read.

## Amendment 2 (2026-11-22): family details in summaries and event text

- **Status:** the owner approved the scope on 2026-11-22 ("Yes, fix those"); wording to be reviewed before commit.
- **Why:** amendment 1 covered person records only. Model-written summaries, event descriptions and event quotes still tied people to relatives.
- **Definition.** A family detail is kinship tied to an identifiable person: named, aliased, or given as "the leader" or "the target". Relatives described only by role (mothers of the disappeared, families stranded, a man walking with his wife) are ordinary reporting and stay.
- **At storage (`app/enrich/text_guard.py`).** Kinship is cut only directly before a listed person's name or as an aside after one. Otherwise the sentence is withheld, because "the brother of X was sentenced" must never become "X was sentenced". Quotes are withheld whole. A person name the text lacks is corrected in free text the same way as in the person record, when that person is listed.
- **Stored text (one-time, reviewed replacements).** No labels changed; changed events carry `attributes.corrected`.
  - Summaries: documents 59, 90, 108, 126, 130, 424, 459, 695, 1174, 1184, 1345, 1566, 1922, 1945, 2007, 2060, 2079, 2090, 2123.
  - Events: 267824, 267826, 267828, 267902, 268194, 268204, 268273, 268359, and 268378 (a surname its article does not contain).
  - Quotes withheld: events 267902, 268273.
- **Unchanged:** source titles, article text and URLs, which are the sources' own words; ACLED notes; raw model output in quarantine, which the API does not serve.
- **Limit.** Patterns reduce the risk and do not prove absence.

## Amendment 3 (2026-12-10): automatic merges; no records for U.S. persons

- **Status:** the owner asked for both changes on 2026-12-10. On the same day they chose to keep the presumption ("Delete them"), and the U.S.-person deletion was applied to live data. The owner then approved the automatic merges, and 66 links were applied (11 at high confidence, 55 at moderate). The owner turned the pipeline step on the same day. The owner approved the hard rule 3 wording, and CLAUDE.md and PLAN.md (decision 25) were updated on the same day.
- **Why:** reviewed merges (amendment 1) left most duplicates for the owner to tick one by one. The owner also wants no person record at all for a U.S. person, rather than a record hidden by default.

### Automatic merges (`app/enrich/person_automerge.py`)
- **Still a link.** A merge stays a link between records (amendment 1): nothing moves. Every claim keeps its record, citation, Admiralty grade and label, and every claim still shows the name its source published.
- **Criteria.** Each pair of identities is compared on what all of their records report:
  - names:
    - the same full name (the match key);
    - names that agree, where the shorter name includes a word past the fuller name's first two, so "José Antonio" is not taken for "José Antonio García Rodríguez";
    - a partial name: a masked "José N", a single given name, or leading words only;
    - a name that is the other record's nickname;
  - context: the same alias, the same organization, the same incident (one event cluster), the same place within 3 days, or reports within 14 days;
  - conflicts: different organizations, different nationalities, or different full names.
- **Confidence.**
  - High: the same full name with a shared alias, organization, incident or place; or names that agree with a shared alias and the same organization, incident or place.
  - Moderate: the same full name alone; names that agree with a shared alias, or with the same organization and the same incident or place; a partial name or a nickname with a shared alias, the same organization, and the same incident, place or fortnight.
  - Low: everything else, and any pair with a conflict.
- **What merges.** Only moderate and high matches merge, and the rest stay on the review page. Groups form strongest match first. A record joins a group only if it is compatible with every member, so a chain A~B~C never joins two different people.
- **Never merged:**
  - disputed records;
  - U.S. persons;
  - records the owner marked "not the same person";
  - records whose merge the owner undid;
  - two records named separately in one article.
- **Provenance (migration 0034).** `person_merges` records who decided (`owner`, `auto` or `relink`). An automatic merge also records its confidence, the criteria met, the record it matched and the rules version (`automerge-v1`). `undone_by` tells the owner's undo from a relink's. The person page shows this for each merged record.
- **Undo.** Undoing an automatic merge, from the person page ("Split") or with `person_automerge split MERGE_ID`, also records "not the same person", so no later pass redoes it. `split` does the same for an owner merge.
- **When it runs.** The pipeline's `persons` step runs after cluster on every pass: it deletes any stored U.S. person, then merges. `OSINT_PERSON_AUTO_PASS=false` turns it off.

### U.S. persons (`app/enrich/us_persons.py`, `app/enrich/persons.py`)
- **Who counts.** Extraction's `us_nexus` marks a person the text reports as a U.S. citizen or resident, or as in the United States. That person is a U.S. person unless a foreign nationality is reported and no U.S. one, in this report or on the stored record it would join. This follows EO 12333's presumption: someone in the United States is presumed a U.S. person unless known to be a foreign national. A Mexican national reported in U.S. custody is therefore not a U.S. person.
- **Owner's choice: no nationality reported.** `us_person_presumed_from_location` decides what happens to a person reported in the United States with no nationality reported anywhere:
  - on (default; the owner's choice on 2026-12-10): presumed a U.S. person and deleted;
  - off: stored hidden as before (`us_person`), until a source reports a nationality.

  The flag cannot tell citizenship or residence from mere location, and the stored data shows the cost. The 44 such records include well-known foreign nationals in U.S. custody, such as a cartel leader sentenced to life in the United States whose records carry no nationality.
- **At extraction.** A U.S. person is not stored, and a stored identity that the report matches is deleted with its claims, links and the owner's labels on it. Their name never appears in the derived text: the summary, event descriptions and claim summaries describe them by role ("a U.S. citizen supplier", then "the U.S. citizen supplier"). A quote naming them is withheld whole, because a quote is never edited. Names are never logged.
- **Stored records.** `python -m app.enrich.us_persons` (report only; `--apply` writes) does the following:
  - deletes flagged identities with their claims, merges, "not the same" decisions and labels;
  - unflags and keeps records whose only reported nationality is foreign;
  - rewrites the model-written text derived from the documents that cite them. That covers summaries, event descriptions, claim summaries and cluster judgments. Event quotes are withheld, and changed events carry `attributes.us_person_described_by_role`.

  The report never prints a U.S. person's name. It marks rewritten text that still holds a word of the name for the owner's review.
- **What stays.** Documents, events, seizures and claims stay. Source titles and article text are unchanged, as published. Raw model output in quarantine is also unchanged, and the API does not serve it.
- **Limits:**
  - The rewriting is pattern-based. It replaces full names, aliases and later bare surnames. It leaves surnames inside place names, hyphenated names and group names ("Los ...").
  - A deleted person reported again later without a U.S. nexus is stored again, because nothing about them is kept to recognize them.
  - A bare surname that another person cited by the same text shares is left alone, since it may be theirs.
  - The Sonnet analysis reads a document's title when it has no summary. A title naming a U.S. person can therefore reach a new cluster judgment.
  - The 15 database dumps of 2026-11-22 in `data/raw/_backups/` held the U.S. person records of that date. On the owner's decision they were deleted on 2026-12-11, after a fresh dump of the current database, which holds no U.S. persons, was taken and checked.
- **Applied 2026-12-10 before the review fixes.** The first purge withheld event quotes but not claim quotes or the quotes on other people's claims in the same articles, and the names are now gone. 33 of the 54 affected documents are known from their rewritten text, and they carry 120 quotes on the remaining people. Re-extracting those documents under the current code rebuilds every derived record without the names. This needs the worker restarted first, because the running worker still has the old code.

### Review fixes (2026-12-11, the owner's project check)
- **Namesakes are flagged, not deleted.** At extraction, a U.S.-person report deletes only the record this same document gave the person before (re-extraction). A stored record it matches by full name alone may be another person with the same name, such as a cartel member sharing a three-word name with a U.S. citizen in a DOJ release. That record stays and is flagged for the owner (the owner's choice, 2026-12-11). The flag is an annotation holding the report's document ID, never the name. The person page shows it with a link to the document, and the list marks the record "review". The owner either deletes the record, if it is the same person, or dismisses the flag (`DELETE /persons/{id}/namesake-review`). Flagged records are never merged automatically.
- **Any stated nationality counts.** A nationality missing from the module's table ("Peruvian", "Italian") used to read as none, so a foreign national reported in the United States was deleted under the presumption. Now any stated nationality other than U.S. is foreign. U.S. wording anywhere in the value reads as U.S., including "Estados Unidos", "EE. UU.", "Mexican-American", "U.S. permanent resident" and Puerto Rican, so doubtful wording errs toward not storing a U.S. person. "Unknown", "N/A" and similar values still read as none, and then the stored record's own nationality decides.
- **A reported U.S. nationality is enough.** A person reported as a U.S. citizen is a U.S. person even when extraction did not set `us_nexus`. That holds at extraction and in the deletion pass, which now also selects unflagged records that report a U.S. nationality, including dual nationals. One such record (1292) was deleted on 2026-12-11.

### Dry run on live data (2026-12-10, nothing written)
- **Merges:** 37 identities would absorb 66 records: 11 links at high confidence and 55 at moderate. 685 low matches with shared context stay for review. Not merged:
  - 6 involving U.S. persons;
  - 1 pair named in the same article;
  - 4 that would join different full names.
- **U.S. persons, presumption on:** 58 identities and 59 records deleted, with 297 attribute, 54 organization and 88 event claims and 4 owner labels. 29 foreign nationals are unflagged and kept. Text in 54 cited documents is rewritten: 28 summaries and 33 event descriptions, plus 20 event quotes withheld. 14 rewrites are marked for review.
- **U.S. persons, presumption off:** 15 identities deleted (those with a reported U.S. nationality). 44 records stay hidden and 29 are unflagged. 5 summaries and 2 event descriptions are rewritten, and 4 quotes are withheld.

### Follow-ups
- **Prompt.** The next extraction prompt version should split `us_nexus` into citizenship or residence and location, so a reported location alone no longer stands in for U.S. person status. That belongs after `extract-v17` lands.
