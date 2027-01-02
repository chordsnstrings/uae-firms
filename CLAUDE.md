# usa farm EB-3 prospects (repo: uae-firms)

Decisions (don't re-derive):
- Purpose: list US farms that may recruit EB-3 workers; dashboard with website, email, phone (HR/owner
  preferred), short profile, shared "contacted" tick + notes.
- Evidence tiers: A = DOL PERM filers in ag NAICS (111/112/1151/1152), FY2024-new-form, FY2025, FY2026.
  B = direct H-2A employers FY2025–26, non-labour-contractor, ≥50 workers or ≥10 in year-round sector.
- Contacts = employer POC on DOL filings; drop emails from domains used by ≥5 unrelated employers (agents).
- Places API (New) Text Search, Enterprise fields only (no Atmosphere), lookups only for tier A + tier B
  without a website. Cached in data/interim/places_cache.jsonl; matcher in enrich_places.score/pick.
- Repo is PUBLIC: never commit data/, dashboard/*.json or any API key. Key comes from env
  GOOGLE_PLACES_API_KEY only.
- EB-3 firms tab: build_firms.py groups ALL-industry PERM cases by attorney/law firm; EB-3 worker-level =
  non-degree SOC groups 31/33/35/37/39/41/43/45/47/49/51/53 (title keywords for FY2024 rows without SOC);
  list firms with >=5 such cases; specialist = >=20 cases and >=50% share. Places only for firms with no
  email-domain website (cache data/interim/firms_places_cache.jsonl).
- Dashboard = private claude.ai artifact (plain page + `db` + `user`); tabs #farms / #firms; ticks in
  collections `outreach` and `firm_outreach`. All dashboard/*.json files hold contacts: gitignored.

Verify: run the touched pipeline step only; `python pipeline/export.py` prints coverage counts.

UAE finance firms (separate artifact, page dashboard_uae/index.html, db collection `uae_outreach`):
- Scope = finance-adjacent: accounting, audit, tax/VAT, bookkeeping, CFO, business setup. Google cap $100.
- pipeline/uae/places_crawl.py: discover = free IDs-only Text Search over UAE rectangles split 4-way when a
  query returns 60 (resumable nodes.jsonl, watchdog exit + wrapper loop on hangs); fetch = Enterprise mask
  on leaf rects, greedy, `--budget 95`. scrape_sites.py = websites (emails, phones, WhatsApp, services,
  free zones, approved auditor, FTA agent, networks). build.py = filters/categories/score ->
  dashboard_uae/uae_firms.json (gitignored) + data/out/uae_firms.csv.
- UAE listing totals (2026-12-15): pipeline/uae/count_places.py = Places Aggregate API count, country region, free tier
  (5k req/month). Operational 822,871 business-type places (843,398 all Table A); +9,609 temp / 148,723 perm closed.
  `count_places.py emirates` (140 calls): Dubai has no admin-area place in Google, its locality is used; emirate sum 818,723
  (4,148 short of the country = places outside Dubai locality, e.g. Hatta, or between borders).
- Real estate + spas (2026-12-15): user said "stop paid search" - NO paid Places calls without explicit OK. Free only:
  counts (Aggregate API: real_estate_agency 11,746 / spa 8,442 operational) and IDs-only discovery via
  `pipeline/trainers/places.py discover --project realestate|spa --type real_estate_agency|spa` (10,183 / 6,423 IDs, no names).
  Names need Place Details Pro (5k free/month) - ask first. dubaipulse/dubailand (DLD brokers) block automation; Overpass mirrors down.
- Refresh 2026-12-25 (stopped by user mid-run; all free): scrape_sites.py `rescan` (contact pages) + `mx` (dead domains);
  places_crawl discover into UAE_NODES=nodes_2026-12-25.jsonl (359 new IDs, unnamed - naming needs an OK). Public registers in
  data/interim/uae/registers/*.jsonl merged by build.registers() (match domain > phone > name>=5 chars; FTA agents under their agency,
  `people`): fta_agents (824, tax.gov.ae paged list), auditors (ADGM directory only; MoE needs UAE Pass, DFSA Cloudflare 403).
  freezones.jsonl.unverified = workflow sweep stopped before its check: verify before renaming to .jsonl. `scrape_sites.py registers`
  (websites of register-only firms, id web:<domain>) not yet run. UAE dashboard not yet republished with these.
- Creators 2026-12-25: curators refreshed (608 new, 5,806 total); contacts.py SCAN_V=2 contact-page logic (rescan stopped part-way);
  youtube.py round 6 (45 searches) ran search..recent, `videos` stopped at 200/1640 - resume `videos`, `descs`, `descs-deep`, then
  contacts/mx/build. build.extra() merges data/interim/creators/extra/*.jsonl (podcasts/Bluesky/press sweeps stopped: none written).

- 2026-12-28: new container = ALL data/ caches and the scratchpad .env key were lost (only code + published artifacts survive;
  artifact files >11 MB can't be downloaded back). Rebuild from scratch: steam_curators list..names (free), YouTube needs the key
  as a network secret (www.googleapis.com, header X-Goog-Api-Key - the in-chat credential form can't save that header: user adds
  it in environment settings > Network secrets); youtube.py sends no key param when env has none. Keep keys out of /tmp files.
  Interim (12-28): user pasted the key in chat; kept in scratchpad .yt_env (0600) for yt_day.sh, daily resume via send_later
  00:20 PT. User will rotate it: then the new key goes in Network secrets and .yt_env is deleted.
  Extra sweeps (12-28, workflow + verifiers): podcasts/bluesky/press/niconico -> extra_clean.py applies the verifier fixes (orig kept in
  extra/orig/, rerunnable; niconico genres recomputed from niconico_raw/search_raw.jsonl). Round 2 = twitch_games/wikidata/mastodon/hatena.
  Round 2 kept: twitch_games 2,398 (SullyGnome per-game lists + public twitch.tv JSON-LD), wikidata 269 (QLever/OpenLink mirrors;
  query.wikidata.org disallows /sparql), hatena 148 (verifier keep-list extra/orig/hatena_keep.json). Mastodon DROPPED and deleted:
  instances' robots.txt block ClaudeBot/anthropic-ai and bulk directory crawls ignored discoverable=false - don't re-sweep.
  Run order: extra_clean -> twitch.py bios -> contacts.py -> contacts.py mx -> build.py (wikidata enrichment needs yt_channels).
  Podcast Index needs a free dev key (ask); Huya/Douyu likely blocked. Backup: pipeline/creators/backup.sh <dir> -> part*.bin (4 MB) ->
  private artifact "Creators data backup" slug a7012096-74d2-4b07-a7fa-754a2bf02bbd (restore: read_file paths, cat, tar -xJf).
  Round 3 (2026-12-30, workflow + verifiers, all policy-OK): twitch_games2 2,926 / bluesky2 2,703 / press2 33 / podcasts2 93 /
  openrec 219 (JP; TwitCasting fallback). extra_clean.verified(key, family) = keep-list + per-row fixes (extra/orig/<key>_keep.json,
  <key>_fixes.json), then the round-2 family cleaner. build merges twitch_bios AFTER extra() so extra-only Twitch rows get bio emails;
  twitch.py bios skips logins already read by sweeps (extra/*_raw/twitch_pages.jsonl), 4 threads, 4 s retry.
  2027-01-01: YouTube rebuild done (286/286 searches, 5 days) + featured channels rerun -> live 23,345 creators / 5,474 emails.
  build.py splits any data file over 12 MB into <name>_2/_3.json (page loads the parts that exist, dedupes by id; publish must
  remove stale parts). 2027-01-02 final (day 6): all per-channel steps done; live 23,877 creators / 5,693 emails (YouTube 6,638 rows,
  1,982 with email). No more days scheduled; optional: another `featured` round (1 unit/channel) for newly found fit>=40 channels.
  build.PLATFORM_MAIL drops host/boilerplate inboxes (linktr.ee press@, automattic, furaffinity, privacy/legal@, placeholders).

Indie game creators (separate artifact, page dashboard_creators/index.html, db collection `creator_outreach`,
doc id = creator id with unsafe chars -> "_", field `creator` holds the real id):
- User's games: horror, cozy, 2D platformer, board roguelike (build.MY_GAMES -> fit 0-100); Steam/PC; markets US/JP/CN;
  deliverable = list only (no outreach sending).
- Sources: Steam curators (public ajaxgetcurators per store language english/schinese/tchinese/japanese; detail +
  50 picks for >=100 followers; picks tagged via IStoreBrowseService/GetItems) and YouTube Data API (key must
  have YouTube Data API v3 enabled; 62 searches ~8.1k units/day; RSS for recent uploads). Bilibili blocked
  (signed-request anti-bot; denied by safety classifier) - don't retry without the user's explicit OK.
- Genre = Steam tags of picks (curators) / keywords EN-JA-ZH (YouTube); buckets in build.GENRES.
- contacts.py scans linked websites / link-in-bio pages for emails + socials. All curators reachable via
  Steam Curator Connect.
- Enrichment: youtube.py videos (last 50 uploads: median views, engagement, uploads/month, Shorts/live/paid share;
  2 units/channel; quota day = Pacific), steam_curators.py history (200 reviews: free-key share, rate, EA share)
  + names (JA/ZH store names for title matching), contacts.py mx (DoH MX check drops dead domains).
  build.py: genres from matched games (1-word names only via video tags/brackets), merge = same person across
  Steam/YouTube via links, steam curator id, exact name, or X/email resembling the name.
- Round 2 (youtube.py Q tail): 45 one-page searches on the user's 4 genres EN/JA/ZH; `featured` = channelSections of creators
  with fit>=40 (1 unit each, ~50% list featured channels) -> yt_featured.jsonl, fed into `channels`.
- Dashboard outreach doc fields: stage (""/contacted/replied/key/covered/declined; legacy `contacted` bool kept in sync),
  via, stageAt, at (first contact), note, found{email,instagram,x,other}. "Find a contact first" = no email/X/IG/Discord and
  not a Steam curator; links the YouTube About page (business email needs a signed-in viewer - never scrape it).
- Keyword genres (channels with <4 matched games): a search-query genre hint counts only if the channel's own text matches
  that genre; board/deck roguelike keywords need roguelike context (plain card/board game = gacha/tabletop noise); horror
  drops bare 恐怖/怖い/scary. Titles with 官方/公式/Pokémon -> Publisher / developer.
- youtube.py `descs`: contact lines of 6 latest video descriptions (1 unit/50 videos) -> yt_descs.jsonl; build.desc_footer:
  socials/linktree only from lines repeated in >=half the videos; emails also from one-off business lines unless they mention
  keys/publisher/dev/steam. Social links on 4+ rows dropped (sponsors/editors). Round 3 = 40 more searches, JA/ZH-heavy.
- `descs-deep` = 25 latest videos for creators still without email; emails_in decodes ＠, [at]/(at), ★を@に, "x at y dot com";
  contacts.py `rescan` re-checks sites with no email. YouTube About-page links/business email stay manual (no scraping).

Personal trainers for musclit.com (separate artifact, page dashboard_trainers/index.html, db collection `trainer_outreach`,
field `trainer` = real id; dashboard_trainers/*.json gitignored):
- Musclit = muscle-map Instagram Reels from gym clips, $2/Reel, free check. Targets = trainers/coaches who post short exercise clips.
- Source = YouTube only (Instagram/TikTok have no public discovery API). pipeline/trainers/youtube.py reuses creators/youtube.py
  (same key + quota counter; sets yt.SEARCH/CHANNELS/VIDEOS/DESCS/FEATURED/TOPIC_OK/NO_MAIL to data/interim/trainers).
  Run order shares one quota: trainers steps then creators steps (scratchpad chain), resume after midnight Pacific.
- build.py: type (trainer/coach, physio, nutrition, fitness creator, brand/gym/media), niches, Shorts share, exercise-demo share,
  coaching links; score = trainer + Shorts + demos + 5k-600k subs + active + email/IG + coaching + EN market. Pitch (email + DM)
  generated in the page from facts on musclit.com only, link with utm_source=outreach&utm_medium=email|dm&utm_campaign=trainers.
- More emails: podcasts.py = Apple Podcasts search API (30 terms x US/GB/CA/AU, free, ~20 calls/min) + RSS <itunes:owner> email;
  build.podcasts(): needs 2+ training words (not bare coach/fitness), English feed; attaches to the YouTube trainer by site
  domain / name / Instagram, else a Podcast row (market from feed <language>; networks = media; followers None, episodes,
  active <=18 months, >=10 episodes); host-platform masked emails (anchor.fm etc.) and course-platform inboxes dropped.
  own_sites(): description links + footer links whose domain holds the creator's own name + coaching page; contacts.scan tries
  /contact and /contact-us when the homepage has no email or contact link.
- Google Places (pipeline/trainers/places.py, same split/fetch as uae/places_crawl.py): query "personal trainer" per country
  AE -> US -> CA -> GB; budgets AE 5 / US 40 / CA 10 / GB 15, TOTAL_CAP $70 across all four (spend.json per country).
  build.places(): website domain on 3+ listings = chain (Brand); listing merged into a YouTube row by site domain; id gmaps:<place id>;
  score size from review count, +4 phone; dashboard: UAE tab, platform "Google Maps", phone (+WhatsApp link for UAE).
- Twitch (pipeline/creators/twitch.py, official Helix only): app access token = network secret for api.twitch.tv (Bearer, proxy-injected);
  Client-Id (public) from env TWITCH_CLIENT_ID. games -> most-watched archive VODs last month per game (any/ja/zh) + live streams ->
  users bios. Panels (About page) are not in Helix: manual, like YouTube About pages. Not yet run (token rejected 2026-12-06; user to redo).
- Dashboard data split (16 MB file cap): trainers.json + trainers_us.json (US Google Maps, empty fields dropped); creators.json (YouTube + merged) +
  creators_steam.json (Steam curators) + creators_other.json (extra-sweep platforms), each with optional _2/_3 parts. Rows with followers 0
  (podcasts/press/blogs: size unknown) are never hidden by the Followers filter.
- 2026-12-29: user OK'd republishing the creators dashboard mid-rebuild (and again 12-30: "publish ... and find out more").
- X DMs (researched 2027-01-01, docs.x.com): API pay-per-use $0.015/DM + $0.010/user lookup, 500 DMs/day account cap, but X Developer
  Guidelines ban bulk/unsolicited DMs ("Send DMs: only after user DMs you first") and X Chat message requests to non-followers are
  Enterprise-only -> no automated DM sender. Advised: manual personalised DMs, promoted post to a custom audience of the handles
  (min 100), Keymailer / Curator Connect. Option offered: read-only lookup of which handles accept DMs (~$57 credits, user's token).
- More streamer emails (no Twitch key): twitch.py `bios` reads og:description of twitch.tv/<login> (robots.txt allows) for every Twitch
  link in the build, 2 threads + retries -> twitch_bios.jsonl; build merges bio emails/socials into the row; contacts.urls adds bio
  linktree/sites. youtube.py round 5 = 48 searches with eventType=completed (past live streams) of genre games EN/JA/ZH (Q 6th item = params).
