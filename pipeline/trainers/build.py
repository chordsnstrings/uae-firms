"""Personal-trainer prospects for musclit.com (muscle-map Instagram Reels from gym clips) from YouTube data.

  python pipeline/trainers/build.py   # dashboard_trainers/trainers.json (gitignored: contacts) + data/out/trainers.csv

Score 0-100 = how likely the creator is to use Musclit: a trainer/coach, already posts short vertical clips, films exercise
demos, mid-size audience, active, reachable, English-speaking market.
"""
import csv, json, math, os, re, statistics, sys, time
from collections import Counter

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "creators"))
import build as cb  # noqa: E402  (socials, emails_in, websites_in, desc_footer)

ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
D = os.path.join(ROOT, "data", "interim", "trainers")
OUT = os.path.join(ROOT, "dashboard_trainers")

TOPIC_OK = re.compile(r"fitness|health|sport|lifestyle|bodybuilding|food", re.I)
FIT_WORDS = re.compile(r"personal trainer|\bPT\b|coach|fitness|workout|\bgym\b|exercise|training|bodybuild|powerlift|calisthenic|hypertroph|strength|"
                       r"mobility|physio|kettlebell|glute|squat|deadlift|muscle", re.I)
BRAND = re.compile(r"supplements?\b|nutrition co|apparel|clothing|magazine|gymshark|myprotein|planet fitness|anytime fitness|"
                   r"equinox|\bpodcast\b|\bnews\b|\bLLC\b|\bInc\b|\bTV\b|\bshow\b", re.I)  # channel title only: bios mention podcasts and LLCs
TYPES = [("Physio / medical", re.compile(r"physio|physical therap|\bDPT\b|chiropract|osteopath|kinesiolog|rehab specialist|^Dr\.? |\bM\.?D\.?\b", re.I)),
         ("Nutrition coach", re.compile(r"dietitian|nutritionist|\bRDN?\b", re.I)),
         ("Personal trainer / coach", re.compile(r"personal trainer|\bPT\b|\bcoach|certified|NASM|ISSA|\bACE\b|CSCS|NSCA|ACSM|CIMSPA|\bREPs\b|level 3|"
                                                 r"online training|1:1|1-on-1|one[- ]on[- ]one|\bclients?\b|trainer", re.I))]
NICHES = {"Hypertrophy & bodybuilding": r"hypertroph|bodybuild|physique|muscle growth|build muscle|\bbulk|aesthetic",
          "Strength & powerlifting": r"powerlift|strength|\b1rm\b|strongman|\bPR\b",
          "Glutes & women's fitness": r"glute|booty|\bwomen|female|postpartum|pregnan|for her\b",
          "Form & technique": r"\bform\b|technique|\bcues?\b|mistakes?|how to|properly|correct",
          "Fat loss & nutrition": r"fat loss|weight loss|lose weight|calorie|\bdiet|nutrition|meal prep|\bcut\b|protein",
          "Calisthenics & home": r"calisthenic|bodyweight|home workout|no equipment|pull-?ups?|handstand",
          "Mobility & rehab": r"mobility|stretch|rehab|\bpain\b|physio|posture|flexib",
          "Over 40": r"over (40|50|60)|\b(40|50|60)s\b|older|senior|menopause",
          "Functional & conditioning": r"kettlebell|crossfit|hyrox|functional|conditioning|\bhiit\b|athlet",
          "Beginners": r"beginner|first time|gym anxiety|newbie|start(ing)? the gym"}
EXERCISE = re.compile(r"squat|deadlift|\bbench|press\b|\brows?\b|curls?\b|lunge|hip thrust|pull-?ups?|push-?ups?|\bdips?\b|lateral raise|\bfly|flyes|"
                      r"extension|pulldown|\bRDL|step-?ups?|kickback|plank|shrug|calf raise|leg press|pullover|face pull", re.I)
COACHING_LINK = re.compile(r"https?://[^\s\"'<>)]*(stan\.store|trainerize|truecoach|everfit|kahunas|pthub|exercise\.com|calendly|typeform|forms\.gle|"
                           r"tally\.so|/apply|/coaching|coaching\.|onlinecoaching)[^\s\"'<>)]*", re.I)
# support inboxes of course / coaching / link platforms found on trainers' pages, not the trainer's own address
PLATFORM_MAIL = re.compile(r"(^|\.)(skool|playbookapp|trainerize|truecoach|everfit|kajabi|teachable|thinkific|stan|gumroad|shopify|squarespace|wix|"
                           r"linktr|beacons|patreon|mailchimp|apple|google|youtube|instagram|calendly|typeform|podia|circle|mighty(networks)?|"
                           r"exercise|hubspot|zendesk|klaviyo)\.", re.I)
EN_MARKET = {"US": "US", "GB": "UK", "CA": "Canada", "AU": "Australia / NZ", "NZ": "Australia / NZ"}
EN_OTHER = {"IE", "ZA", "IN", "PH", "SG", "MY", "NG", "KE", "AE", "PK", "JM", "MT"}
EN_WORDS = re.compile(r"\b(the|and|to|how|your|with|for|this|you|workout|exercise|best)\b", re.I)


GENERIC = {"fitness", "coach", "coaching", "training", "trainer", "strength", "health", "official", "channel", "workout", "workouts", "muscle",
           "nutrition", "life", "with", "team", "online", "personal", "academy", "performance", "physio", "therapy", "body", "lifting"}


def own_sites(c, foot, soc):
    """Websites to scan for an email: description links, footer links whose domain carries the creator's own name, coaching page."""
    urls = cb.websites_in(c["description"])[:5]
    toks = {t for t in re.findall(r"[a-z0-9]{4,}", (c["title"] + " " + c["handle"]).lower()) if t not in GENERIC}
    for u in cb.websites_in(foot):
        dom = re.sub(r"^https?://(www\.)?", "", u).split("/")[0].lower().replace("-", "")
        if u not in urls and any(t in dom for t in toks):
            urls.append(u)
    if soc.get("coaching") and soc["coaching"] not in urls:
        urls.append(soc["coaching"])
    return urls[:7]


# training words (not bare "coach"/"fitness": life coaches and diet shows use those); a podcast needs 2+ hits
POD_FIT = re.compile(r"personal train|\btrainers?\b|strength|bodybuild|powerlift|physique|glute|workout|muscle|lifting|\bgym\b|hypertroph|"
                     r"calisthenic|kettlebell|crossfit|hyrox|exercise|\bS&C\b|conditioning|athlet", re.I)
POD_TRAINER = re.compile(r"personal trainer|strength coach|fitness coach|\bPT\b|\btrainer\b|S&C|CSCS|NASM|ISSA|online coaching|coach(ing)? (for|to) (lifters|athletes|women)", re.I)
POD_NETWORK = re.compile(r"iheart|wondery|audacy|podcastone|siriusxm|\bnetwork\b|\bmedia\b|\bradio\b|studios|howstuffworks|\bnpr\b|\bbbc\b|\bcbc\b", re.I)
POD_BRAND = re.compile(r"supplements?\b|nutrition co|apparel|clothing|magazine|gymshark|myprotein|planet fitness|anytime fitness|equinox|\bnews\b", re.I)
POD_LANG = {"en-us": "US", "en-gb": "UK", "en-uk": "UK", "en-au": "Australia / NZ", "en-nz": "Australia / NZ", "en-ca": "Canada"}
POD_HOST_MAIL = re.compile(r"anchor\.fm|spotify|buzzsprout|libsyn|podbean|simplecast|megaphone|acast|omny|transistor|captivate|redcircle|iheart|"
                           r"audioboom|spreaker|podcastics|riverside|pinecast|blubrry|soundcloud|podomatic|feedburner|art19|whooshkaa|podigee|ausha|"
                           r"zencast|rss\.com|fireside|castos|podcastpage|hubhopper|substack|example", re.I)
POD_MARKET = {"US": "US", "GB": "UK", "CA": "Canada", "AU": "Australia / NZ"}
dom_of = lambda u: re.sub(r"^https?://(www\.)?", "", u or "").split("/")[0].lower()
norm = lambda x: re.sub(r"[^a-z0-9]", "", (x or "").lower())


def podcasts(rows, sites, mx):
    """Attach each fitness podcast's owner email to the matching YouTube trainer, else list the podcast as its own prospect."""
    by_dom, by_name, by_ig = {}, {}, {}
    for r in rows:
        for u in r.pop("_sites"):
            if dom_of(u) and not cb.NOT_SITE.search(u):
                by_dom.setdefault(dom_of(u), r)
        if len(norm(r["name"])) >= 5:
            by_name.setdefault(norm(r["name"]), r)
        if r["links"].get("instagram"):
            by_ig.setdefault(r["links"]["instagram"].lower().rstrip("/"), r)
    out, cutoff = [], time.strftime("%Y-%m-%d", time.gmtime(time.time() - 540 * 86400))
    for p in load("podcasts.jsonl"):
        blob = " ".join([p["collectionName"], p["artistName"] or "", p["description"]])
        if not p["ok"] or len(POD_FIT.findall(blob)) < 2 or not (p.get("language") or "en").startswith("en"):
            continue
        site = sites.get(p["link"] or "", {})
        mails = [e for e in p["emails"] + site.get("emails", []) if not POD_HOST_MAIL.search(e) and not PLATFORM_MAIL.search(e.split("@")[1])
                 and mx.get(e.split("@")[1].lower(), True)]
        soc = dict(p["social"])
        for k, v in site.get("social", {}).items():
            soc.setdefault(k, v)
        hit = (by_dom.get(dom_of(p["link"])) or by_name.get(norm(p["artistName"])) or by_name.get(norm(p["ownerName"]))
               or by_ig.get((soc.get("instagram") or "-").lower().rstrip("/")))
        if hit:
            hit["emails"] += [e for e in mails if e not in hit["emails"]]
            hit["links"].setdefault("podcast", p["collectionViewUrl"])
            hit["podcast"] = p["collectionName"]
            continue
        if (p["releaseDate"] or "")[:10] < cutoff or (p["trackCount"] or 0) < 10:
            continue
        if p["link"] and not cb.NOT_SITE.search(p["link"]):
            soc.setdefault("website", p["link"])
        soc["podcast"] = p["collectionViewUrl"]
        kind = ("Brand / gym / media" if POD_NETWORK.search(p["artistName"] or "") or POD_BRAND.search(p["collectionName"])
                else "Physio / medical" if TYPES[0][1].search(p["collectionName"] + " " + p["description"][:300])
                else "Nutrition coach" if TYPES[1][1].search(blob) else "Personal trainer / coach" if POD_TRAINER.search(blob) else "Fitness creator")
        lang = (p.get("language") or "").lower()
        mk = {"US": "US", "UK": "GB", "Canada": "CA", "Australia / NZ": "AU"}.get(POD_LANG.get(lang, ""), "")
        out.append({"id": f"pod:{p['collectionId']}", "platform": "Podcast", "name": p["collectionName"], "handle": p["artistName"] or "",
                    "url": p["collectionViewUrl"], "followers": None, "episodes": p["trackCount"], "totalViews": None, "videos": None,
                    "country": mk, "market": POD_LANG.get(lang, "Other English"), "description": p["description"], "type": kind,
                    "niches": [g for g in NICHES if len(re.findall(NICHES[g], blob, re.I)) >= 2][:3], "stats": {},
                    "lastActive": (p["releaseDate"] or "")[:10], "demoShare": None,
                    "coaching": bool(COACHING_LINK.search(p["description"]) or re.search(r"online coaching|1:1 coaching|coaching program", blob, re.I)),
                    "recent": p["recent"][:8], "emails": mails[:4], "links": soc, "foundBy": []})
    return out


PLACE_MARKET = {"AE": "UAE", "US": "US", "CA": "Canada", "GB": "UK"}
PT_NAME = re.compile(r"personal train|\bPT\b|\bcoach|trainer|training studio|private training|1[:-]?on[:-]?1|one on one", re.I)
STUDIO_TYPES = {"gym", "fitness_center", "sports_club", "sports_complex"}
OTHER_TYPES = {"yoga_studio", "spa", "educational_institution", "sports_school", "school", "dance_school", "massage", "physiotherapist"}


def places(rows, sites, mx):
    """Local trainers and studios from Google Places: phone + website, email/Instagram from the site; chains (one website
    domain on 3+ listings) are marked as brands. A listing whose website is a YouTube trainer's site is merged into that row."""
    by_dom = {}
    for r in rows:
        for u in r.get("_sites", []):
            if dom_of(u) and not cb.NOT_SITE.search(u):
                by_dom.setdefault(dom_of(u), r)
    allp = []
    for cc in PLACE_MARKET:
        allp += [(cc, p) for p in load(f"places_{cc}/places_full.jsonl")]
    chain = Counter(dom_of(p.get("websiteUri")) for _, p in allp if p.get("websiteUri") and not cb.NOT_SITE.search(p["websiteUri"]))
    out = []
    for cc, p in allp:
        if p.get("businessStatus") not in (None, "OPERATIONAL"):
            continue
        web, name = p.get("websiteUri", ""), (p.get("displayName") or {}).get("text", "")
        phone = p.get("internationalPhoneNumber") or p.get("nationalPhoneNumber") or ""
        site = sites.get(web, {})
        soc = cb.socials(web)  # some listings use their Instagram / Facebook page as the website
        for k, v in site.get("social", {}).items():
            soc.setdefault(k, v)
        if web and not cb.NOT_SITE.search(web):
            soc["website"] = web
        soc["maps"] = p.get("googleMapsUri", "")
        mails = [e for e in site.get("emails", []) if mx.get(e.split("@")[1].lower(), True) and not PLATFORM_MAIL.search(e.split("@")[1])]
        hit = by_dom.get(dom_of(web)) if web and not cb.NOT_SITE.search(web) else None
        if hit:
            hit["emails"] += [e for e in mails if e not in hit["emails"]]
            hit.setdefault("phone", phone)
            continue
        pt = p.get("primaryType")
        kind = ("Brand / gym / media" if web and not cb.NOT_SITE.search(web) and chain[dom_of(web)] >= 3
                else "Personal trainer / coach" if PT_NAME.search(name) or pt in ("sports_coaching", "health", "consultant", None)
                else "Other fitness business" if pt in OTHER_TYPES else "Gym / studio")
        city = next((c["longText"] for c in p.get("addressComponents", []) if "locality" in c.get("types", [])), "") or \
            next((c["longText"] for c in p.get("addressComponents", []) if "administrative_area_level_1" in c.get("types", [])), "")
        out.append({"id": "gmaps:" + p["id"], "platform": "Google Maps", "name": name, "handle": "", "url": p.get("googleMapsUri", ""),
                    "followers": None, "reviews": p.get("userRatingCount") or 0, "rating": p.get("rating"), "phone": phone, "city": city,
                    "address": p.get("formattedAddress", ""), "country": cc, "market": PLACE_MARKET[cc], "description": "",
                    "type": kind, "niches": [], "stats": {}, "lastActive": "", "demoShare": None,
                    "coaching": bool(PT_NAME.search(name)), "recent": [], "emails": mails[:4], "links": soc, "foundBy": []})
    return out


def load(name):
    p = os.path.join(D, name)
    return [json.loads(l) for l in open(p)] if os.path.exists(p) else []


def market_of(c, titles):
    ctry = c["country"]
    if ctry in EN_MARKET:
        return EN_MARKET[ctry]
    lang = (c["lang"] or "").lower()
    if lang and not lang.startswith("en"):
        return "Non-English"
    en = len(EN_WORDS.findall(titles)) / max(1, len(titles.split()))
    if ctry in EN_OTHER or (not ctry and en >= 0.06):
        return "Other English"
    return "Non-English" if en < 0.06 else "Other English"


def video_stats(vids):
    if not vids:
        return {}, ""
    plain = [v for v in vids if not v.get("live")]
    shorts = [v for v in plain if v["dur"] <= 180]
    longs = [v for v in plain if v["dur"] > 180]
    dates = sorted(v["date"] for v in vids if v["date"])
    span = max(7, (time.mktime(time.strptime(dates[-1], "%Y-%m-%d")) - time.mktime(time.strptime(dates[0], "%Y-%m-%d"))) / 86400) if dates else 30
    eng = [(v["likes"] + v["comments"]) / v["views"] for v in plain if v["views"] >= 100]
    pool = longs if len(longs) >= 5 else plain
    st = {"medianViews": int(statistics.median([v["views"] for v in pool])) if pool else None,
          "shortsMedianViews": int(statistics.median([v["views"] for v in shorts])) if len(shorts) >= 3 else None,
          "engagement": round(statistics.median(eng), 4) if eng else None,
          "uploadsPerMonth": round(len(vids) / span * 30, 1), "shortsShare": round(len(shorts) / len(vids), 2),
          "liveShare": round(sum(bool(v.get("live")) for v in vids) / len(vids), 2),
          "paidShare": round(sum(bool(v.get("paid")) for v in vids) / len(vids), 2), "videosChecked": len(vids)}
    return st, (dates[-1] if dates else "")


def score(r):
    t = {"Personal trainer / coach": 30, "Physio / medical": 18, "Fitness creator": 12, "Nutrition coach": 5}.get(r["type"], 0)
    st = r["stats"]
    f = r["followers"]
    if r["platform"] == "Google Maps":  # local listing: review count as the popularity proxy
        n = r.get("reviews") or 0
        size = 12 if n >= 200 else 9 if n >= 50 else 5 if n >= 10 else 1
    elif f is None:  # podcast: no audience size published; episodes as a proxy for an established show
        size = 10 if (r.get("episodes") or 0) >= 50 else 6 if (r.get("episodes") or 0) >= 20 else 3
    else:
        size = 4 if f < 5000 else 10 if f < 30000 else 15 if f <= 600000 else 10 if f <= 2000000 else 6
    active = 8 if r["lastActive"] >= time.strftime("%Y-%m-%d", time.gmtime(time.time() - 60 * 86400)) else \
        4 if r["lastActive"] >= time.strftime("%Y-%m-%d", time.gmtime(time.time() - 182 * 86400)) else 0
    s = (t + 20 * min(1, (st.get("shortsShare") or 0) / 0.5) + 15 * min(1, (r["demoShare"] or 0) / 0.5) + size + active
         + (8 if r["emails"] else 0) + (4 if r["links"].get("instagram") else 0) + (5 if r["coaching"] else 0)
         + (5 if r["market"] in ("US", "UK", "Canada", "Australia / NZ", "UAE") else 2 if r["market"] == "Other English" else 0)
         + (4 if r.get("phone") else 0))
    return min(100, round(s))


def main(write=True):
    sites = {s["url"]: s for s in load("sites.jsonl")}
    mx = json.load(open(os.path.join(D, "mx.json"))) if os.path.exists(os.path.join(D, "mx.json")) else {}
    vstats = {r["id"]: r["videos"] for r in load("yt_videos.jsonl")}
    descs = {r["id"]: r for r in load("yt_descs.jsonl")}
    hints = {}
    for s in load("yt_search.jsonl"):
        for h in s["hits"]:
            hints.setdefault(h["channelId"], Counter())[s["genre"]] += 1
    rows = []
    for c in load("yt_channels.jsonl"):
        if c["subs"] < 1000 or c["id"] not in vstats:
            continue
        if c["topics"] and not any(TOPIC_OK.search(t) for t in c["topics"]):
            continue
        vids = sorted(vstats[c["id"]], key=lambda v: v["date"], reverse=True)
        titles = " | ".join(v["title"] for v in vids)
        own = " ".join([c["title"], c["description"], c["keywords"]])
        if len(FIT_WORDS.findall(own + " " + titles)) < 4:
            continue
        head = c["title"] + " " + c["description"][:300]  # physio/medical only when it leads the bio; trainers often mention a kinesiology degree later
        kind = ("Brand / gym / media" if BRAND.search(c["title"]) else "Physio / medical" if TYPES[0][1].search(head)
                else next((k for k, rx in TYPES[1:] if rx.search(own)), "Fitness creator"))
        blob = own + " " + titles + " " + " ".join(t for v in vids for t in v.get("tags", []))
        niches = sorted(NICHES, key=lambda g: -len(re.findall(NICHES[g], blob, re.I)))
        niches = [g for g in niches if len(re.findall(NICHES[g], blob, re.I)) >= 3][:3]
        stats, last = video_stats(vids)
        foot, biz = cb.desc_footer(descs.get(c["id"]))
        soc = cb.socials(c["description"])
        for k, v in cb.socials(foot).items():
            soc.setdefault(k, v)
        sites_here = cb.websites_in(c["description"])[:3]
        if sites_here:
            soc["website"] = sites_here[0]
        coach = COACHING_LINK.search(c["description"] + "\n" + foot)
        if coach:
            soc["coaching"] = coach.group(0).rstrip(".,")
        scan_urls = [soc.get("linktree")] + own_sites(c, foot, soc)
        soc["youtube"] = "https://youtube.com/" + (c["handle"] if c["handle"].startswith("@") else "channel/" + c["id"])
        mails = cb.emails_in(c["description"])
        mails += [e for e in cb.emails_in(foot + "\n" + biz) if e not in mails]
        for u in scan_urls:
            s = sites.get(u or "", {})
            mails += [e for e in s.get("emails", []) if e not in mails]
            for k, v in s.get("social", {}).items():
                soc.setdefault(k, v)
        mails = [e for e in mails if mx.get(e.split("@")[1].lower(), True) and not PLATFORM_MAIL.search(e.split("@")[1])]
        rows.append({"id": "yt:" + c["id"], "platform": "YouTube", "_sites": [u for u in scan_urls if u], "name": c["title"], "handle": c["handle"], "url": soc["youtube"], "followers": c["subs"],
                     "totalViews": c["views"], "videos": c["videos"], "country": c["country"], "market": market_of(c, titles),
                     "description": c["description"][:700], "type": kind, "niches": niches, "stats": stats, "lastActive": last,
                     "demoShare": round(sum(bool(EXERCISE.search(v["title"])) for v in vids) / len(vids), 2) if vids else None,
                     "coaching": bool(coach or re.search(r"online coaching|1:1 coaching|apply (for|to) coaching|coaching program", own, re.I)),
                     "recent": [v["title"] for v in vids[:8]], "emails": mails[:4], "links": soc,
                     "foundBy": [g for g, _ in hints.get(c["id"], Counter()).most_common(3)]})
    yt_rows = list(rows)
    rows += places(yt_rows, sites, mx)
    rows += podcasts(yt_rows, sites, mx)
    shared = Counter((k, v.lower().rstrip("/")) for r in rows for k, v in r["links"].items() if k in ("x", "instagram", "tiktok", "discord", "coaching"))
    for r in rows:
        r["links"] = {k: v for k, v in r["links"].items() if shared.get((k, v.lower().rstrip("/")), 0) < 4}
        r["score"] = score(r)
    rows.sort(key=lambda r: -r["score"])
    if not write:
        return rows
    os.makedirs(OUT, exist_ok=True)
    bad = re.compile(r"[�\x00-\x08\x0b\x0c\x0e-\x1f]")
    def slim(r):  # artifact files are capped at 16 MB: drop empty fields (the page fills defaults) and Maps tracking params
        r = dict(r, url=re.sub(r"&g_mp=.*", "", r["url"])) if r["platform"] == "Google Maps" else r
        return {k: v for k, v in r.items() if v is not False and v not in ("", None, [], {})}
    us = lambda r: r["platform"] == "Google Maps" and r["market"] == "US"
    for name, part in (("trainers.json", [r for r in rows if not us(r)]), ("trainers_us.json", [r for r in rows if us(r)])):
        with open(os.path.join(OUT, name), "w") as f:
            f.write("[\n" + ",\n".join(bad.sub("", json.dumps(slim(r), ensure_ascii=False, separators=(",", ":"))) for r in part) + "\n]\n")
    os.makedirs(os.path.join(ROOT, "data", "out"), exist_ok=True)
    with open(os.path.join(ROOT, "data", "out", "trainers.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["name", "platform", "score", "type", "market", "country", "followers", "median_views", "shorts_share", "demo_share", "uploads_per_month",
                    "last_upload", "niches", "coaching", "emails", "instagram", "tiktok", "x", "website", "linktree", "coaching_link", "youtube"])
        for r in rows:
            L, S = r["links"], r["stats"]
            w.writerow([r["name"], r["platform"], r["score"], r["type"], r["market"], r["country"], r["followers"], S.get("medianViews"), S.get("shortsShare"),
                        r["demoShare"], S.get("uploadsPerMonth"), r["lastActive"], "; ".join(r["niches"]), r["coaching"], "; ".join(r["emails"]),
                        L.get("instagram", ""), L.get("tiktok", ""), L.get("x", ""), L.get("website", ""), L.get("linktree", ""), L.get("coaching", ""), r["url"]])
    k = [r for r in rows if r["type"] != "Brand / gym / media"]
    print(f"{len(rows):,} trainers/fitness creators | email {sum(bool(r['emails']) for r in k):,} | instagram {sum(bool(r['links'].get('instagram')) for r in k):,} | "
          f"tiktok {sum(bool(r['links'].get('tiktok')) for r in k):,}")
    print("by platform:", Counter(r["platform"] for r in rows).most_common(), "| podcasts matched to YouTube:", sum(bool(r.get("podcast")) for r in rows))
    print("by type:", Counter(r["type"] for r in rows).most_common())
    print("by market:", Counter(r["market"] for r in rows).most_common())
    print("score >= 70:", sum(r["score"] >= 70 for r in rows), "| with email:", sum(r["score"] >= 70 and bool(r["emails"]) for r in rows))
    return rows


if __name__ == "__main__":
    main()
