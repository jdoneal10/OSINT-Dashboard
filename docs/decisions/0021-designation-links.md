# ADR 0021: OFAC's own links between listings

- **Status:** Accepted by the owner on 2026-12-11, first for companies and other entities ("Yes, start it"), then for individuals' own listings ("Yes, link them").
- **Relates to:**
  - CLAUDE.md hard rules 2 (cited data) and 3 (people);
  - ADR 0004 (OFAC as a source), ADR 0008 and ADR 0013 (person records, U.S. persons);
  - PLAN.md decision 26, caveat on designation–actor links (IR 6).

## Context
IR 6 asks about legal action against TCO networks. Of 1,440 stored designations, 36 were linked to a group, because the importer linked a listing only when the listed organization's own name matched a known group. A front company almost never matches.

OFAC states the tie itself. An SDN entry's remarks read "(Linked To: A; Linked To: B)". In the list of 2026-12-11, 227 of the 676 stored entities and 323 of the 725 stored individuals carry at least one. Most companies are linked to a person, and that person to a cartel.

## Decision
1. **Store the links as OFAC states them.** `designations.linked_to` holds, for each listing, the parties OFAC links it to, each with its OFAC record as the citation.
2. **Two steps at most.** A listing's party is followed once, to the parties it is linked to. A known group is never followed further.
3. **The basis is always shown.** `designation_actors.basis` is `named` (the action names the group), `linked` (OFAC links the listing to the group) or `linked_via` (through one other listed party). Counts of a group's own designations use `named` only.
4. **People:**
   - An individual's own listing carries OFAC's links like a company's, unless OFAC reports them as a U.S. person: then it gets no links and no group.
   - A linked person OFAC reports as a U.S. person (U.S. nationality or citizenship, or a U.S. address with no nationality reported) is stored without a name and without the OFAC page that names them.
   - A party that matches no single SDN entry is stored without a name, because the U.S.-person rule cannot be checked.
   - Nationality and address are read to apply that rule and are not stored.
   - Other linked people are named only when the owner switches on individual listings. Otherwise the page says "a listed individual".
   - Individuals' listings stay hidden, and out of the group counts, unless that switch is on.
   - No person record is created. Turning SDN individuals into person records stays out of scope (ADR 0013).
5. **Links follow the list.** Every import replaces them, so a link OFAC drops disappears. A removed listing keeps the links it had.

## Meaning and limits
"Linked To" means OFAC listed a party for a tie to another: owned or controlled by it, acting for it, or supporting it. The list does not say which, and it is not membership. A two-step link is weaker than a direct one and is an inference from two separate OFAC statements. A listing without a link may still have a tie that OFAC states only in a press release.
