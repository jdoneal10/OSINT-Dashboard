# ADR 0010: Phase 3 sources — what to add, what to drop

- **Status:** Accepted (2026-11-13); amended the same day for Telegram (see Amendment 1)
- **Date:** 2026-11-13 (revised the same day after owner review)
- **Decision owner:** project owner
- **Relates to:** ADR 0008 §2 and §6 (outbound calls, sources); ADR 0009 §3 (sources to research); ADR 0004 (news pipeline)

## Context
ADR 0009 named four source groups to research for unmanned systems (UxS) and electricity theft. Each was checked on 2026-11-13 against its robots.txt and published terms. The owner then:
- supplied three Pixtoday.net exports and reported explicit permission to use them;
- pointed to a Telegram update of 2026-11-09;
- asked for a free search option that reaches blogs and forums;
- asked for as many outlets as possible.

Nothing has been ingested.

## Findings

### Official bulletins
| Source | Finding |
|---|---|
| gob.mx press listings: Guardia Nacional, Defensa (SEDENA), SSPC | **Usable.** robots.txt has no `*` group. The [gob.mx terms](https://www.gob.mx/terminos) allow personal, non-commercial viewing and downloading, with no public display, redistribution or transfer, which is the same handling as the SEMAR and FGR feeds. FGR's listing returned HTTP 500 on 2026-11-13. |
| CFE bulletins (`app.cfe.mx`) | **Not automated.** The bulletin app sits behind bot protection. The owner accepts GDELT and press coverage of CFE cases instead. |

### Pixtoday.net
`pixtoday.net` disallows every agent in robots.txt, so nothing is fetched automatically. The owner exports files while signed in and imports them, as for SESNSP. The owner reports explicit permission to use this data, including processing with Claude (confirmed 2026-11-13). The three files of 2026-11-13 were profiled locally. A case-sensitive scan for control markings (FOUO, CUI, LES, NOFORN, classification words) found none.

| File | Content | Relevance | Handling |
|---|---|---|---|
| `PiX_MEX_ActiveCartels_Events_<date>.csv` | 295 geocoded events, 2026-11-01 to 11-12. PiX-written summaries of X posts, each with the post URL and cartel attribution | **High for UxS:** 7 drone events in 12 days, including a drone-dropped explosive attack, a CJNG gunman with an anti-drone gun, and 7 seized drone-launched explosive devices. **Electricity theft:** 1 relevant event (130 crypto-mining rigs seized in Culiacán). Also high for violence and territory | Low Admiralty grade: social-media claims compiled by an aggregator, single source unless corroborated. Rule 4: the 16 "Government / Military Operations" rows are dropped, and from "Security Operations" rows only the TCO action is kept. Victims and bystanders named in summaries never become person records |
| `dataset_693_export_<date>.csv` | 167 Mexican criminal-organization profiles: aliases, parent organization, factions, allies, enemies, areas, equipment and `UAV_Use`. Each row has up to 10 cited sources (Infobae, InSight Crime, Milenio and others) | **High** as cited reference data. It extends `actor_aliases.yaml` and alliances, and `UAV_Use` gives 11 cited baselines for UxS PIR 1 | Reference data under rule 2, with each row's citations carried over. Organizations only, so no person issues |
| `PiX_MEX_PrecursorEntities_<date>.xlsx` | 700 organizations (482 Mexico, 151 China, 499 OFAC-designated), 966 locations, 177 events and 1,012 fentanyl supply-chain rows, 2015–2026 | **Phase 4** (precursors). Not used in Phase 3 | Rule 3 applies when imported: phone numbers and email addresses are dropped, affiliated individuals become person records only with the safeguards, U.S. entries are flagged `us_person`, and business addresses are kept only for businesses reported as fronts or designated. Working sheets (form responses with contributor initials, link lists, cover sheets) are skipped |

### Telegram
**Still excluded.** The 2026-11-09 change is Bot API 10.4: HTML widgets, ephemeral replies and gifts. Its "queries" are widget queries, not channel reads. The current terms go the other way:
- [Bot developer terms](https://telegram.org/tos/bot-developers) §4.3 lists "scraping public group or channel contents" among always-prohibited uses.
- The [content-licensing terms](https://telegram.org/tos/content-licensing) still prohibit using platform data for AI. Their only bot exception covers data needed to operate the bot.
- Technically, bots receive posts only from channels they are members of.

Cartel material first posted to Telegram still arrives through press reporting and through PiX's compilations of reposts on X.

### Search for blogs, forums and non-news sites
| Option | Cost | Terms | Finding |
|---|---|---|---|
| [Marginalia Search API](https://about.marginalia-search.com/article/api/) | Free non-commercial key, requested by email; no card | Data under CC BY-NC-SA 4.0; no storage or AI restriction found | **Recommended.** An independent index with a strong lean to blogs and small sites. Its quota and Spanish coverage are unpublished, so a trial query set is run first |
| [Mojeek API](https://www.mojeek.com/about/legal/api-terms.html) | ~£3 per 1,000 queries (about £4.50 a month at our volume); card required | §6.1 explicitly allows AI applications. Storage only on the Business plan | **Best terms, but paid.** Revisit under a paid-data ADR |
| Exa | Free tier, no card | Terms clause (j) bars automated queries "to monitor, extract, copy or collect" data, and grant Exa a perpetual licence to our queries | **Excluded.** Scheduled monitoring is what we would do |
| Tavily | Free tier, no card | Limited to "internal business purposes"; lists surveillance as a prohibited use | **Excluded.** Poor fit for personal use |
| Brave | Paid for storage | ToS §3(b)(i): no storing results | **Deferred.** Paid data |
| Common Crawl | Free | Open; AI use is an indemnity trigger | **Not now.** URL index only, no keyword search |
| Reddit, Stack Exchange | — | Terms could not be read | **Unverified.** Needs the owner to read them before any ADR |
| SearXNG, Google CSE, Bing, DuckDuckGo | — | Scrapes engines, closed, retired, or no API | **Not viable** |

Blogs with their own feeds (Borderland Beat, Small Wars Journal) are registered directly instead of found through search.

### Outlets
robots.txt was checked on 2026-11-13 for our client (`cartel-osint/0.1`) and for Claude agents. Each outlet's terms are read and recorded in `feeds.yaml` when its feed is added, as in Phase 2.

| Group | Pass robots.txt |
|---|---|
| Mexican national and security press | El Financiero, Infobae, La Jornada, OEM (El Sol de México and regional titles), El Sol de México, Aristegui Noticias, Latinus, La Silla Rota, Eje Central, Emeequis, Expansión, El Economista, Contramuro |
| Regional press | **Sinaloa:** Noroeste, Línea Directa. **Sonora:** El Imparcial, Expreso. **Michoacán** (drone hotspot): Quadratín, MiMorelia (`ai-input=yes`), Changoonga |
| Blogs and analysis | Borderland Beat, Small Wars Journal |
| Energy | Energía Estratégica, Energía Hoy, pv magazine México |
| Drone and defense | The War Zone (`ai-input=yes`), DroneDJ, DroneLife, sUAS News, Unmanned Airspace, Infodefensa, Defensa.com, Zona Militar, Defense News, Breaking Defense, Army Recognition |
| U.S. border | Texas Tribune, KGNS (Laredo), KTSM (El Paso) |

**Excluded or pending:**
- **Disallow our client:** El Diario de Chihuahua, Radio Fórmula, Reporte Índigo.
- **Block Claude agents:** El País, Energía a Debate.
- **robots.txt unreadable (403, 504 or connection error):** SinEmbargo, Narco Chronicles, Crisis Group, Oil & Gas Magazine, Animal Político. These are rechecked once and dropped if still unreadable.

## Decision
1. **Official bulletins.** Register the Guardia Nacional, Defensa and SSPC listings with SEMAR and FGR handling. CFE cases come through GDELT and press.
2. **Pixtoday.net by owner export.** Build file importers for the event export (`make ingest SOURCE=pixtoday FILE=path`) and the organization dataset (reference data). The precursor workbook waits for Phase 4.
   - Raw files go to `data/raw/pixtoday/<date>/` and are never committed.
   - Every record cites PiX and the underlying source URL.
   - The owner's permission is recorded here. The owner confirmed on 2026-11-13 that it covers processing with Claude, so PiX records go through the normal LLM stages.
3. **Telegram.** Not collected until a collection method is approved (Amendment 1).
4. **Search.**
   - The owner requests a free non-commercial Marginalia key and stores it in Keychain.
   - The framework taxonomy runs against Marginalia (blogs and small sites) and GDELT (news).
   - Mojeek is the first candidate if a paid-data ADR is ever written.
5. **Outlets.** Add the robots-cleared outlets above in batches, reading and recording each one's terms first. Michoacán, Sinaloa and drone-press feeds go first, because they carry the most UxS reporting.
6. **Outbound allowlist.** The first new host comes with the config allowlist that ADR 0008 §2 requires.

## Consequences
- Phase 3 gains a high-yield UxS stream from PiX. It is social-media-derived, so its Admiralty grades stay low until press or official sources corroborate it.
- About 40 new feeds raise volume, so the local relevance filter carries more load and Haiku spend rises. Each batch is checked against the $75 budget cap before the next is added.
- No Telegram and no paid search. Coverage of the earliest single-source claims depends on PiX and the press.
- The `UAV_Use` and alliance fields bring cited reference data in faster than news extraction would.

## Amendment 1 (2026-11-13): Telegram written agreement
The owner reports a written agreement from Telegram that authorizes incorporating Telegram data into this dashboard, given its private use and unclassified content. The agreement is held by the owner and is not stored in the repo.

- **Effect:** the terms barrier above is lifted for this project, within the agreement's scope. The findings above stay as the record of the public terms.
- **Still open:**
  - **Collection method.** No method is approved. ScrapeAtlas was offered and declined by the owner (paid service). The owner is evaluating an alternative for social media content, which needs its own decision before any code is written.
- **Claude processing:** the owner confirmed on 2026-11-13 that the agreement covers processing with Claude, so Telegram content goes through the normal LLM stages once collected.
- **Handling once collected:** social-media grade (low Admiralty, single source unless corroborated); narco-propaganda stays low; rule 3 person safeguards and rule 4 (no friendly-force data) apply; raw pulls go to `data/raw/telegram/` and are never committed.

## Amendment 2 (2026-11-20): DroneLife written permission
Outlet batch 1 left DroneLife pending. Its robots.txt allows our client and AI agents, but its [Terms of Service](https://dronelife.com/termsofservice/) bar "unauthorized spidering, 'scraping,' or harvesting Content … or … other unauthorized automated means to compile information" and limit use to personal, non-commercial use.

The owner reports explicit written permission from DroneLife for this dashboard, given its non-commercial use. The owner holds the permission.

- **Effect:** automated collection (RSS plus full article text) is authorized for this project. DroneLife is active with `text: full` and reliability C.
- **AI processing:** the terms have no AI clause, so DroneLife content goes through the normal LLM stages.
- **Unchanged:** personal, non-commercial use only; no redistribution. The feed entry in `feeds.yaml` records this.

## Amendment 3 (2026-11-22): FGR feed moved to fgr.org.mx
Owner-approved ("Move it", 2026-11-22).

- **Why.** FGR stopped publishing press releases on gob.mx in January 2023. Even sorted newest first, that archive ends at DPE/0088/2023 (13 January 2023), so the feed kept finding the same nine releases. Current releases are on FGR's own site, `www.fgr.org.mx/es/FGR/Prensa`.
- **Terms.** No robots.txt (404). No terms of use, copyright notice or reuse statement on the home, press or privacy pages (checked 2026-11-22). The feed is handled like the gob.mx feeds: personal, non-commercial use, with no public display, redistribution or transfer. Reliability B, full text. `docs/data-sources.md` has its own row, and the feed host is allowed as a registered feed.
- **Parsing.** Each release is `/es/FGR/Prensa/_rid/61/_mod/story` named by its `suri` query value. A new feed field, `link_query`, keeps only that value, so one release is one entry. Listings are decoded with the charset the server declares (ISO-8859-1 here, although the page's meta tag says UTF-8). A card's `span.fecha` day is stored as a bare date, and titles read "Comunicado FGR 835/26. Headline".
- **TLS.** The server sends only its leaf certificate. The public intermediate (DigiCert Global G2 TLS RSA SHA256 2020 CA1, from the leaf's own CA Issuers URL) is bundled in `data/reference/tls/intermediates.pem` and added to certifi's roots for chain building (`app/ingest/tls.py`). Chains must still end at a certifi root; verification stays on.
- **First pull.** Twenty releases from 20–22 November 2026 were stored with full text. The nine 2023 releases stored from gob.mx were not changed at first.
- **2023 releases removed (owner-approved "Delete with labels", 2026-11-22).** Documents 1254–1262 were deleted, with everything derived from them:
  - events 268120 and 268126 and seizures 124 and 128–130 (all dated 13 January 2023);
  - cluster 202, which held only those two events, and its assessment 16;
  - the owner's 9 labels on them: relevance verdicts on 1257, 1261 and 1262, and verdicts on the 6 records.

  extract-v9 record precision went from 188/210 correct to 185/204; labels now number 864. Raw gob.mx snapshots stay in `data/raw/fgr/` (gitignored). Backup: `data/raw/_backups/osint-before-fgr-2023-removal-20261123T035048Z.dump`.

## Amendment 4 (2026-11-26): PiX event importer
The owner placed `PiX_MEX_ActiveCartels_Events_20261125.csv` in `data/raw/pixtoday/` on 2026-11-26. It has 588 rows (posts from 2 to 25 November 2026) and the same ten columns as the 2026-11-13 export. A case-sensitive scan found no control markings. The importer is `make ingest SOURCE=pixtoday FILE=path` (`app/ingest/pixtoday.py`).

- **One document per X post.** A post mapped to several places appears on several rows; it is stored once, keyed `x:<status ID>`, so a later export that overlaps an earlier one adds only the new posts. A stored post is never rewritten. The file of 2026-11-25 gives 539 posts.
- **Text.** The document holds PiX's summary as written, then a line labeled "PiX record" with PiX's event date, its cartel attribution and its categories, so attribution stays PiX's and is shown as reported. PiX's mapped coordinates stay in the raw file; extraction geocodes from the text as for any other report.
- **Dates.** `published_at` is the post time decoded from the status ID (an X snowflake). Where PiX gives no event date, the post day is used.
- **Dropped at import:** "Government / Military Operations" rows (26 in this file; rule 4) and rows without an X post URL (2), since every record must cite the underlying source. From "Security Operations" rows, extraction keeps only the TCO action (extraction rule 10).
- **Grade D**, as for Dataminr (ADR 0012): an aggregator's summaries of social-media posts. A single PiX report stays low until an independent source corroborates it.
- **Independence.** Clusters now count sources whose documents cite the same original post (the same X status, or the same canonical URL) as one independent source (`app.enrich.dedupe.independent_sources`). A post relayed by both PiX and Dataminr therefore does not corroborate itself. Three posts in this file are already in the database through Dataminr.
- **Still to do.** The organization dataset (`dataset_693_export_<date>.csv`) waits for the owner's export. The precursor workbook waits for Phase 4.

## Amendment 5 (2026-11-28): topic search over GDELT and Marginalia
Owner-approved ("start with rows 1 and 2 … we'll execute row three as well", 2026-11-28), after the IR 8/9 walkthrough found that IR 9's gap is collection: press reports of crypto farms on stolen power (Tlaola and Nuevo Necaxa, Puebla; Culiacán, Sinaloa) never reached the database, because no registered outlet carried them and the framework taxonomy (Decision 4) had not been run.

- **Queries.** `data/reference/search_queries.yaml` holds one topic per IR. The first is `energy` (IR 9): the framework §3 energy, utility and powered-activity terms, plus two *proposed* terms from press usage ("granja de criptomonedas", "huachicol eléctrico") that stay only if the owner adds them to the framework. The terms are owner judgment, not sourced fact.
- **GDELT.** Every term as a quoted phrase, ORed, `sourcecountry:mexico`, incremental from the last success (90 days the first time). It takes the last slot of the 6-hour `news-gdelt` cycle, so GDELT never sees two of our requests at once; a 429 the next window covers defers the run.
- **Marginalia.** The new API (`api2.marginalia-search.com/search`), daily at 14:30 UTC, 25 results per plain-string query (it documents no operators). The free non-commercial key is in Keychain as `MARGINALIA_API_KEY` and is sent in the `API-Key` header, never in a URL. Results are CC BY-NC-SA 4.0; the page states no storage restriction. The deprecated key-in-path API is not used.
- **Only registered sites are fetched.** A hit on a site with an active feed is fetched (robots.txt enforced) and stored under that feed's source, as the feed would have stored it. A hit on any other site is kept in `search_leads` (URL, title, snippet, query, provider) and never fetched, which keeps the outbound allowlist (ADR 0008 §2) intact. The owner reviews sites with `python -m app.ingest.search leads`, then either registers one as a feed after reading its terms (the next run fetches its waiting leads) or declines it with `python -m app.ingest.search dismiss DOMAIN`.
- **Second topic, `uxs` (IR 8), Marginalia only.** Owner-approved the same day. Five English queries aimed at procurement, suppliers and training (IR 8 PIRs 3–5, the thinnest), with no GDELT terms: Spanish UxS news already arrives through the feeds, and GDELT already throttles this client.
- **First runs (2026-11-28).** GDELT: the 13-phrase query was refused as too long, so terms now go out four at a time; the next run was deferred on 429s. Marginalia: the Spanish energy queries returned nothing relevant, so only English ones are kept. The English queries found the Tlaola crypto-farm coverage (4 leads) and, for UxS, analysis of cartel members learning FPV skills in Ukraine and of cartel drone use (Small Wars Journal and Defense News articles stored; GNET, ARES, War on the Rocks and The War Zone as leads). About nine in ten hits are noise, which costs review time, not money.
- **Not changed.** No new destination beyond the Marginalia API host, which has had a `data-sources.md` row since 2026-11-13. Search results are discovery, not evidence: what is stored and graded is the outlet's article.

## Amendment 6 (2026-12-03): news sitemaps for outlets without RSS
GDELT refused about 40% of the 6-hour runs for the outlets it discovered ("429 after retries"), so their feeds kept missing runs. Six of them now read the news sitemap their robots.txt lists:
- Proceso
- Aristegui (served from `editorial.aristeguinoticias.com`)
- El Imparcial
- La Silla Rota
- Eje Central
- Infodefensa

These are the outlets' own published discovery files. robots.txt is enforced on every request, and no host outside a registered feed's domain is contacted, so the outbound allowlist is unchanged.

**How it works:**
- A sitemap lists everything the outlet publishes. Entries are kept only if they fall in the window since the last successful run (two days at most) and carry a topic word in the title or URL slug: the GDELT terms, plus drones and the violence words headlines use. Only those articles are fetched, and the local relevance filter still decides afterwards.
- The topic words were checked against the six live sitemaps on 2026-12-03. About 60 of roughly 540 daily articles pass. "Cartelera", "aseguradoras" and "desaparecer" are excluded.
- Sitemap feeds run in the hourly `news-feeds` cycle. Each fetches the sitemap, at most five recently changed children of an index, and the on-topic articles.
- The XML parser resolves no entities and makes no network calls.

**Still on GDELT:**
- OEM serves no valid sitemap.
- Army Recognition's sitemap is a single 67,886-URL file, too heavy to fetch hourly.

With two feeds plus the topic search left in the GDELT cycle, its spacing widens, which should reduce 429s further.

**Not changed:** Milenio, Noroeste, Latinus and Energía Estratégica stay paused. All four publish sitemaps, so they could return the same way, but that is the owner's call.

## Amendment 7 (2026-12-03): Infodron for IR 8
The owner asked to add Infodron (`www.infodron.es`), Infodefensa's drone-focused sister site. It surfaced when Infodefensa's sitemap linked to it.
- **Vetting:**
  - robots.txt allows our client, ClaudeBot and anthropic-ai. It blocks GPTBot and Google-Extended, the same as Infodefensa, which was admitted on 2026-11-20. ADR 0004's exclusion covers blocks on ClaudeBot or anthropic-ai, because those decline Claude processing.
  - The aviso legal bars unauthorized reproduction, distribution or transformation, which is handled under the ADR 0004 private-research policy. It has no clause on scraping, automated access or AI.
- **Access:** the RSS feed `/feed/all` (titles only, so article pages are fetched) runs in the hourly cycle. Reliability C, as for the other drone trade press.
- **Expected yield:** low, about 50 items a month, mostly global drone and counter-drone news. It adds diffusion context for PIRs 2 and 7 (platforms, tactics and supply moving from other theaters). The local filter drops what isn't about criminal use, and hard rule 4 keeps security-force capability out.
- **Outbound:** a new host, so `data-sources.md` has its row first. The allowlist picks it up from the active feed.

## Amendment 8 (2026-12-04): Milenio and Noroeste back through their sitemaps
The owner asked to bring back Milenio and Noroeste, both paused on 2026-11-24 because GDELT indexes none of their articles.
- **Discovery:** both now read the news sitemap their robots.txt lists. For Milenio that's the Google News index (two current files). For Noroeste it's `sitemapforgoogle.xml`.
- **How it runs:** the same method as amendment 6. Entries since the last success, a topic word in the title or slug, the outlet's own host only, in the hourly cycle.
- **Robots:** rechecked 2026-12-04. Both allow our client, ClaudeBot and anthropic-ai.
- **Terms:** unchanged from the original vetting. Milenio stays under the ADR 0004 accepted-risk policy. Noroeste is personal, non-commercial use, handled like Ríodoce.
- **First runs:** two-day lookback. Milenio stored 85 articles (about 470 published a day, 33 on topic). Noroeste stored 33 (about 117 a day, 21 on topic: Mazatlán violence, an explosive attack on a bar, extortion). Full text came through for both, averaging about 2,900 characters.
- **Coverage:** Noroeste adds a second Sinaloa newsroom alongside Línea Directa.
- **Still paused:** Latinus and Energía Estratégica.

**Revised 2026-12-11 (owner's OK): Noroeste through its security section.** A site redesign removed the news sitemap. It has returned 404 since 2026-12-10 06:05 UTC, and robots.txt lists no sitemap now.
- **Discovery:** the listing page `https://www.noroeste.com.mx/seguridad/`, with article links matching `^/seguridad/<slug>-<two letters><id>$`. It is rendered on the server and shows the nine newest security stories; it has no pagination, so a very busy hour can miss some. No topic filter is needed, because the section is security only.
- **Dates:** the listing gives no time. The ingester now takes the article page's `article:published_time` before the text extractor's date, which read the new pages as 2026-12-01. That fix applies to every listing feed whose listing gives no time; the other 1,150 stored listing documents already matched their pages.
- **Robots:** allows all (rechecked 2026-12-11).
- **Terms:** now at `/terminos-condiciones` (Servicios de Impresiones de Sinaloa) and unchanged in substance: personal, non-commercial use, no reproduction or redistribution without written permission, and nothing on automated access. Handling is unchanged, the same as Ríodoce.
- **Old URLs:** article addresses from before the redesign redirect with a 301 to the new ones, keeping the same slug.
- **First run:** 9 articles stored, publication dates checked against the pages.

## Amendment 9 (2026-12-04): Latinus back; Energía Estratégica stays paused
The owner asked to bring back the last two paused GDELT outlets.

**Latinus:**
- Reactivated through `latinus.us/sitemaps/news.xml`, the news file in the sitemap index its robots.txt lists, using the amendment 6 method.
- Robots rechecked 2026-12-04: our client, ClaudeBot and anthropic-ai are allowed. No terms page.
- The first run stored 26 articles with full text (about 85 published a day, about 13 on topic).

**Energía Estratégica stays paused.** Neither discovery method works:
- **Sitemaps:** five files of about 6 MB each, 30,000 URLs in all. Each article is listed three times (Spanish, English, Portuguese), and the last-modified dates are rewritten in bulk, so thousands of entries look new every day. Fetching about 30 MB an hour would be impolite, and the dates can't bound a window.
- **Other paths:** no RSS (`/feed` redirects to a 404), and no Mexico section page.
- **Coverage:** its front page is renewable-energy and auction news from across Latin America, with little on electricity theft, so IR 9 loses little.

**What would bring it back:** an HTML listing of the Spanish front page, which fetches every new note with no topic filter. That's about 20–40 pages a day for very few relevant items. It's the owner's call.

## Amendment 10 (2026-12-04): topic-search leads reviewed; Defense News paused
The owner reviewed the 188 waiting topic-search leads (amendment 5), from 140 sites.
- **Dismissed:** 128 sites, as noise, one-off documents, unreliable or propaganda outlets, crypto aggregators, and twz.com (excluded 2026-11-20). Future hits on them are filed as dismissed automatically.

**Vetted:** 12 sites, for robots.txt (our client, ClaudeBot, anthropic-ai), terms, feed and volume.
- **Registered (RSS, hourly):**
  - Mexico News Daily: B, about 5 a day, IR 9 coverage.
  - Cronkite News: B, published under CC BY-SA 3.0.
  - GNET: B, occasional cartel drone-warfare analysis.
  - Covert Shores: C, single-analyst naval analysis including narco-submarines.
  - EveryCRSReport: B, public-domain CRS reports. congress.gov itself blocks ClaudeBot and anthropic-ai and stays excluded; the owner chose the mirror knowing that.
- **Not registered, left as leads:** CSIS (no RSS or sitemap, rare Mexico content; read by hand) and Public Safety Canada's listed terrorist entities (a designations source with no feed; it needs its own ADR and importer).
- **Excluded:**
  - War on the Rocks and the LA Times: robots.txt blocks ClaudeBot.
  - ARES: Cloudflare answers 403 to automated requests.
  - DroneXL: its terms bar harvesting content to "train or feed artificial intelligence models" without written permission.
  - C4ISRNET: its terms prohibit "scraping, data mining".
  - The owner is asking DroneXL and C4ISRNET for written permission. Either would be recorded here, as DroneLife's was (amendment 2).

**Defense News paused.** It was registered on 2026-11-20 on the owner's authorization because its terms page rendered only with JavaScript.
- The server-rendered terms (`/m/terms-of-services/`) are Sightline Media Group's, shared with C4ISRNET. They list "scraping, data mining" among prohibited activities.
- Hard rule 5 applies, so the feed is paused until the publisher gives written permission. The 81 stored articles are kept.

## Amendment 11 (2026-12-05): DroneXL and Sightline Media written permission
On 2026-12-05 the owner reported that **DroneXL** and **Sightline Media Group** (publisher of C4ISRNET and Defense News) each replied with explicit permission to scrape and harvest their content for this AI-enabled project. The replies came to the owner directly, as DroneLife's did (amendment 2). Their terms' bars on automated harvesting and on feeding AI, and on "scraping, data mining" (amendment 10), are therefore lifted for this project.

- **DroneXL** (`dronexl.co`) is registered: RSS (`/feed.xml`), about 10 items a day, mostly drone news including cartel FPV and anti-drone coverage. Reliability C, as for the other drone trade press.
- **C4ISRNET** is registered: RSS (`/feed/`), about one item a day. Reliability B, as for Defense News.
- **Defense News** is resumed: back to active after its pause on 2026-12-04. Its 81 earlier articles were kept.

**Unchanged:**
- robots.txt and our rate limits still apply to all three.
- Hard rule 4 still applies to defense press: security-force capability reporting is never recorded (extraction rule 10 and the government-drone check).
- If either publisher's reply set conditions (attribution wording, request limits), they are recorded here when the owner passes them on.
