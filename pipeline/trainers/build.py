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
    size = 4 if f < 5000 else 10 if f < 30000 else 15 if f <= 600000 else 10 if f <= 2000000 else 6
    active = 8 if r["lastActive"] >= time.strftime("%Y-%m-%d", time.gmtime(time.time() - 60 * 86400)) else \
        4 if r["lastActive"] >= time.strftime("%Y-%m-%d", time.gmtime(time.time() - 182 * 86400)) else 0
    s = (t + 20 * min(1, (st.get("shortsShare") or 0) / 0.5) + 15 * min(1, (r["demoShare"] or 0) / 0.5) + size + active
         + (8 if r["emails"] else 0) + (4 if r["links"].get("instagram") else 0) + (5 if r["coaching"] else 0)
         + (5 if r["market"] in ("US", "UK", "Canada", "Australia / NZ") else 2 if r["market"] == "Other English" else 0))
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
        soc["youtube"] = "https://youtube.com/" + (c["handle"] if c["handle"].startswith("@") else "channel/" + c["id"])
        mails = cb.emails_in(c["description"])
        mails += [e for e in cb.emails_in(foot + "\n" + biz) if e not in mails]
        for u in [soc.get("linktree")] + sites_here:
            s = sites.get(u or "", {})
            mails += [e for e in s.get("emails", []) if e not in mails]
            for k, v in s.get("social", {}).items():
                soc.setdefault(k, v)
        mails = [e for e in mails if mx.get(e.split("@")[1].lower(), True) and not PLATFORM_MAIL.search(e.split("@")[1])]
        rows.append({"id": "yt:" + c["id"], "name": c["title"], "handle": c["handle"], "url": soc["youtube"], "followers": c["subs"],
                     "totalViews": c["views"], "videos": c["videos"], "country": c["country"], "market": market_of(c, titles),
                     "description": c["description"][:700], "type": kind, "niches": niches, "stats": stats, "lastActive": last,
                     "demoShare": round(sum(bool(EXERCISE.search(v["title"])) for v in vids) / len(vids), 2) if vids else None,
                     "coaching": bool(coach or re.search(r"online coaching|1:1 coaching|apply (for|to) coaching|coaching program", own, re.I)),
                     "recent": [v["title"] for v in vids[:8]], "emails": mails[:4], "links": soc,
                     "foundBy": [g for g, _ in hints.get(c["id"], Counter()).most_common(3)]})
    shared = Counter((k, v.lower().rstrip("/")) for r in rows for k, v in r["links"].items() if k in ("x", "instagram", "tiktok", "discord", "coaching"))
    for r in rows:
        r["links"] = {k: v for k, v in r["links"].items() if shared.get((k, v.lower().rstrip("/")), 0) < 4}
        r["score"] = score(r)
    rows.sort(key=lambda r: -r["score"])
    if not write:
        return rows
    os.makedirs(OUT, exist_ok=True)
    bad = re.compile(r"[�\x00-\x08\x0b\x0c\x0e-\x1f]")
    with open(os.path.join(OUT, "trainers.json"), "w") as f:
        f.write("[\n" + ",\n".join(bad.sub("", json.dumps(r, ensure_ascii=False, separators=(",", ":"))) for r in rows) + "\n]\n")
    os.makedirs(os.path.join(ROOT, "data", "out"), exist_ok=True)
    with open(os.path.join(ROOT, "data", "out", "trainers.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["name", "score", "type", "market", "country", "followers", "median_views", "shorts_share", "demo_share", "uploads_per_month",
                    "last_upload", "niches", "coaching", "emails", "instagram", "tiktok", "x", "website", "linktree", "coaching_link", "youtube"])
        for r in rows:
            L, S = r["links"], r["stats"]
            w.writerow([r["name"], r["score"], r["type"], r["market"], r["country"], r["followers"], S.get("medianViews"), S.get("shortsShare"),
                        r["demoShare"], S.get("uploadsPerMonth"), r["lastActive"], "; ".join(r["niches"]), r["coaching"], "; ".join(r["emails"]),
                        L.get("instagram", ""), L.get("tiktok", ""), L.get("x", ""), L.get("website", ""), L.get("linktree", ""), L.get("coaching", ""), r["url"]])
    k = [r for r in rows if r["type"] != "Brand / gym / media"]
    print(f"{len(rows):,} trainers/fitness creators | email {sum(bool(r['emails']) for r in k):,} | instagram {sum(bool(r['links'].get('instagram')) for r in k):,} | "
          f"tiktok {sum(bool(r['links'].get('tiktok')) for r in k):,}")
    print("by type:", Counter(r["type"] for r in rows).most_common())
    print("by market:", Counter(r["market"] for r in rows).most_common())
    print("score >= 70:", sum(r["score"] >= 70 for r in rows), "| with email:", sum(r["score"] >= 70 and bool(r["emails"]) for r in rows))
    return rows


if __name__ == "__main__":
    main()
