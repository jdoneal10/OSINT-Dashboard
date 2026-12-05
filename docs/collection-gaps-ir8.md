# Collection gaps: IR 8, unmanned systems

**As of 2026-12-03.** Phase 3b deliverable (PLAN.md §9). For each of IR 8's seven PIRs (`docs/framework/uxs-and-electricity-theft.md` §1), this table lists:
- the indicators that would answer it;
- the sources that could report them;
- what the database holds;
- why the gap exists;
- what would close it.

The PIRs and indicators are owner judgment (CLAUDE.md rule 2). The counts are database facts on that date. Counts are reported events, not activity: they rise and fall with coverage and media attention.

**Coverage key:**
- **Usable:** enough cited records to answer the question.
- **Thin:** a few records; enough for a cue, not a trend.
- **None:** no record answers it.

**Record base:**
- **ACLED:** 284 drone events, 2018-01-29 to 2025-11-08. The event-level data runs about a year behind. ACLED-derived counts are © ACLED (acleddata.com), shown under ADR 0006.
- **News-derived:** 40 drone records, 2025-10-01 to 2026-12-03, from 13 sources:
  - PiX: 10
  - Dataminr: 7
  - Infobae: 5
  - official bulletins (SSPC, SEMAR, FGR): 6
  - regional and drone press: the rest
- **Claims:** 4 about how capability spreads (ADR 0016 §4), all "as reported".

## The table

| PIR | Indicators | Sources | Records now | Coverage | Why the gap | What would close it |
|---|---|---|---|---|---|---|
| **1. Which cartels use UxS, for what missions?** | Attributed drone attacks, seizures and propaganda; mission per incident | ACLED; national and regional press; official bulletins; PiX; Dataminr | **Attribution:** ACLED names an armed group on 116 of 284 events (CJNG on 47); the rest name only "Unidentified Armed Group" or "Unidentified Gang". Only 15 of 40 news records name an organization. **Missions:** attack dominates (ACLED 217, news 19); coercion or propaganda 18; surveillance 4; surveillance of security forces 6 | **Usable for missions, thin for attribution** | Most reports don't attribute: officials say "armed group", and outlets avoid naming cartels in contested areas. Since 2025-11 the record rests on 40 news records, because ACLED's event-level data hasn't caught up | Time (ACLED's release lag closes on its own); PiX organization profiles (the importer waits on the owner's export); cluster corroboration across outlets |
| **2. Moving from camera drones to FPV or weaponized systems?** | Platform named (FPV, fiber-optic, fixed-wing); payload type; ladder rung per incident; rung trend | Same as PIR 1, plus drone press (DroneLife, sUAS News, Unmanned Airspace, Infodron (added 2026-12-03), Defense News, Small Wars Journal) | **Platform:** unknown in 283 of 284 ACLED events and 37 of 40 news records. **FPV:** 2 news records, both seizures (fiber-optic FPV in Michoacán, 2026-11-18 [269386]; 15 FPV drones with fiber spools on 2026-10-04 [270111]). **Payloads:** explosive or grenade in 232 ACLED and 15 news records. **2026 trend:** ACLED weekly "Air/drone strike" shows 31 events, 2025-11 to 2026-11 | **Usable for payload drops; thin for FPV** | Sources say "drone" without the platform. The weekly ACLED series undercounts: in 2025, "Air/drone strike" covered 39 of the 128 drone events found in the notes. The English drone press (about 320 documents) is mostly global news, with few Mexican incidents | The news precision check (owner, 2026-12-16) to confirm platform calls; PiX re-exports, since its event notes often name FPV; the ACLED event-level catch-up for 2026 |
| **3. Countries, suppliers or marketplaces tied to procurement?** | Component or drone seizures at ports and customs; import-data anomalies (HS 8806 drones; batteries, motors, fiber spools); seller or marketplace named in prosecutions | Customs and prosecution press; FGR; DOJ; UN Comtrade (Phase 4) | **None:** no record with procurement activity or a procurement carrier, and no commercial-procurement claim. Comtrade isn't ingested yet (0 trade rows) | **None** | Procurement is rarely reported as such: seizures say "drones seized", not where they came from. Mexico's customs agency (ANAM) publishes bulletins, but they aren't a registered feed. Trade data is a Phase 4 source | **Phase 4:** Comtrade imports by HS code (drones, lithium batteries, fiber-optic cable), shown as trends, not importers. ANAM bulletins: vet robots and terms, then register (ADR 0010 batch). DOJ and FGR prosecutions naming suppliers |
| **4. Where are training and assembly sites reported?** | Workshops or camps with drone assembly; training reported; foreign training alleged | Official bulletins (raids), regional press, PiX, claims | **Training:** 1 ACLED event. **Assembly or modification:** 1 news record (Tepalcatepec, 2026-11-27 [270228]). **Foreign-training carrier:** 1 ACLED event (MEX104811). **Claims:** foreign training (Atlantic Council, B3) and independent development (an "intelligence document" via the press, C4) | **Thin** | Raids report the seized drones, not what the site was for. Training is usually an allegation, so it's stored as a claim, not an event | Carrier tags on new extractions (extract-v14, running since 2026-11-30); claims from think-tank and press analysis; the owner's PiX organization profiles |
| **5. Who provides technical knowledge, parts or instruction?** | Named facilitators, instructors, suppliers or front businesses in indictments, designations or prosecutions | DOJ; FGR; OFAC and Federal Register; InSight Crime; press | **None:** 8 people are linked to drone records (6 arrested, 2 perpetrators), and none is reported as a supplier or instructor. No designation mentions drones | **None** | Facilitators surface in prosecutions and sanctions, which are slow and rare. Person records need an open source tying the person to the activity (hard rule 3), so this fills only when such reporting appears | DOJ and OFAC actions as they come (already ingested daily); claims that name roles, never people unless a source ties them (ADR 0013) |
| **6. Coordinated attacks, route security or area surveillance?** | Multi-drone attacks; drones escorting shipments or watching routes; persistent overwatch of territory | ACLED notes; regional press; Dataminr (social media) | **Coordinated multi-drone:** 3 ACLED events. **Surveillance:** 4. **Route security:** none. **Surveillance of security forces:** 6, recorded as threat activity only | **Thin** | Route security and area surveillance are routine and rarely news. Social media shows more, but reaches us only through Dataminr, which is missing its 18:00 HST digest (12:00–18:00 HST window) | Fix the Dataminr 18:00 HST delivery (owner side); the Dataminr API if it comes through (ADR 0012 amendment); PiX re-exports |
| **7. Autonomy, networking, relays or multi-system operations?** | Relays or repeaters; pre-programmed or AI-assisted navigation; several systems in one operation; UGV or USV use | Drone and defense press; seizures listing equipment; claims | **Relays and autonomy:** none. **Multi-system:** the 3 events under PIR 6. **UGV and USV:** none | **None** (beyond PIR 6) | These rungs aren't reported in Mexico yet, or are reported only as claims. Absence here is a finding as much as a gap | Keep the capability and carrier requeue paths (`acled_uxs --requeue-capabilities`, `--requeue-carriers`) and the pattern detector's "first reported" flags (ADR 0015) |

## Limits that cut across all seven

- **ACLED's release lag:**
  - Event-level ACLED ends 2025-11-08 for drone events, so the last year rests on news-derived records, PiX and Dataminr.
  - The weekly aggregates cover 2026, but "Air/drone strike" catches only about 30% of drone events.
- **Media silence:** Tamaulipas and Coahuila report almost nothing (ACLED shows 5–15 fatalities a quarter in Tamaulipas). Silence is not calm.
- **Sinaloa weighting:** Sinaloa is over-represented through one local outlet (Línea Directa), while Michoacán leads the drone record. Noroeste (Mazatlán), back since 2026-12-04, adds a second Sinaloa newsroom.
- **Stalled feeds:**
  - The national and regional feeds Proceso, Aristegui, El Imparcial (Sonora), Milenio and OEM keep missing runs; El Imparcial is the main Sonora outlet.
  - GDELT returns rate-limit errors (429), which the lookback partly covers.
- **Dataminr:** the 18:00 HST digest (the 12:00–18:00 HST window) usually doesn't reach the personal Gmail, which is a quarter of each day. Since 2026-11-28 each email carries both lists (ADR 0012, 2026-12-03 section).
- **Central America:** no drone record (Phase 5 AOI). Guatemala appears only through designations.
- **Deliberately out of scope:** counter-UAS capabilities, and security forces' own drones and responses (hard rule 4). These are exclusions, not gaps. Since 2026-12-03, both drone passes drop a security force's drone.
- **Precision is unmeasured for news:** the owner's precision check (up to 50 news drone records, due 2026-12-16) decides how far the news-derived counts above can be trusted.

## Refreshing this table

- Counts come from the database:
  - the `events` UxS fields, `uxs_carriers` and `uxs_capabilities`;
  - `claims`;
  - `person_events`;
  - `trade_flows`;
  - the ACLED weekly sub-event types.
- The Unmanned systems page shows the live totals and the escalation ladder. Its **Export CSV** gives the news-derived records with citations (ACLED excluded, ADR 0006).
- Update the table at each phase gate, or when a PIR's coverage changes level. A UI version belongs next to the Emerging patterns page (ADR 0015) later.
