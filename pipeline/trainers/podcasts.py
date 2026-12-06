"""Fitness-coach podcasts (Apple Podcasts search API, free, no key) and the owner email each podcast's RSS feed publishes.

  python pipeline/trainers/podcasts.py   # data/interim/trainers/podcasts.jsonl

Podcast directories show the feed's <itunes:owner><itunes:email> as the contact for the show. build.py attaches it to the
matching YouTube trainer (same website domain or name) or lists the podcast as its own prospect.
"""
import html, json, os, re, subprocess, sys, time, urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "creators"))
import build as cb  # noqa: E402

D = os.path.join(os.path.dirname(__file__), "..", "..", "data", "interim", "trainers")
OUT, SEARCH = os.path.join(D, "podcasts.jsonl"), os.path.join(D, "podcast_search.jsonl")
TERMS = ["personal trainer", "personal training", "fitness coach", "online fitness coach", "strength coach", "strength and conditioning",
         "bodybuilding", "natural bodybuilding", "powerlifting", "hypertrophy", "physique coach", "women's fitness", "glute training",
         "fat loss coach", "nutrition coach", "fitness business", "personal trainer business", "gym owner", "online coaching fitness",
         "workout tips", "crossfit coach", "hyrox", "mobility training", "fitness over 40", "menopause fitness", "calisthenics",
         "kettlebell", "functional training", "muscle building", "evidence based fitness"]
COUNTRIES = ["US", "GB", "CA", "AU"]
GENRES = {"Fitness", "Health & Fitness", "Nutrition", "Sports", "Wilderness", "Medicine", "Alternative Health", "Self-Improvement", "Entrepreneurship"}


def curl(url, t=25):
    try:
        p = subprocess.run(["curl", "-sL", "--max-time", str(t), "-A", "Mozilla/5.0 (podcast directory reader)", url],
                           capture_output=True, text=True, timeout=t + 5, errors="replace")
        return p.stdout
    except subprocess.TimeoutExpired:
        return ""


def search():
    done = {(json.loads(l)["term"], json.loads(l)["country"]) for l in open(SEARCH)} if os.path.exists(SEARCH) else set()
    with open(SEARCH, "a") as fh:
        for term in TERMS:
            for ctry in COUNTRIES:
                if (term, ctry) in done:
                    continue
                q = urllib.parse.urlencode({"media": "podcast", "entity": "podcast", "term": term, "country": ctry, "limit": 200})
                for a in range(3):
                    try:
                        res = json.loads(curl("https://itunes.apple.com/search?" + q))["results"]
                        break
                    except (ValueError, KeyError):
                        time.sleep(20 * (a + 1))  # Apple rate-limits at roughly 20 calls a minute
                else:
                    res = []
                keep = [{k: r.get(k) for k in ("collectionId", "collectionName", "artistName", "feedUrl", "trackCount", "releaseDate",
                                               "primaryGenreName", "collectionViewUrl", "genres")} for r in res if r.get("feedUrl")]
                fh.write(json.dumps({"term": term, "country": ctry, "results": keep}, ensure_ascii=False) + "\n"); fh.flush()
                time.sleep(3.2)
        print(f"searches done ({len(TERMS) * len(COUNTRIES)})", flush=True)


def tag(xml, name):
    m = re.search(rf"<{name}[^>]*>\s*(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?\s*</{name}>", xml, re.S | re.I)
    return html.unescape(re.sub(r"<[^>]+>", " ", m.group(1))).strip() if m else ""


def feed(p):
    xml = curl(p["feedUrl"])[:400000]
    head = xml.split("<item", 1)[0]
    owner = re.search(r"<itunes:owner>(.*?)</itunes:owner>", head, re.S | re.I)
    desc = tag(head, "itunes:summary") or tag(head, "description")
    items = re.findall(r"<item[\s>](.*?)</item>", xml, re.S | re.I)[:8]
    link = tag(head, "link")
    if link and not link.startswith("http"):
        link = "https://" + link
    mails = cb.emails_in(tag(owner.group(1), "itunes:email") if owner else "") + cb.emails_in(desc)
    return dict(p, ok=bool(xml), language=tag(head, "language").lower()[:10], ownerName=tag(owner.group(1), "itunes:name") if owner else "", emails=list(dict.fromkeys(mails))[:4],
                link=link, description=re.sub(r"\s+", " ", desc)[:700], recent=[tag(i, "title") for i in items], social=cb.socials(desc))


def main():
    search()
    pods = {}
    for l in open(SEARCH):
        s = json.loads(l)
        for r in s["results"]:
            if r["primaryGenreName"] in GENRES:
                pods.setdefault(r["collectionId"], dict(r, markets=set()))["markets"].add(s["country"])
    have = {json.loads(l)["collectionId"] for l in open(OUT)} if os.path.exists(OUT) else set()
    todo = [p for k, p in pods.items() if k not in have]
    print(f"{len(pods)} fitness podcasts, {len(todo)} feeds to read", flush=True)
    with open(OUT, "a") as fh, ThreadPoolExecutor(12) as ex:
        for i, fut in enumerate(as_completed([ex.submit(feed, dict(p, markets=sorted(p["markets"]))) for p in todo]), 1):
            fh.write(json.dumps(fut.result(), ensure_ascii=False) + "\n"); fh.flush()
            if i % 300 == 0:
                print(f"{i}/{len(todo)}", flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()
