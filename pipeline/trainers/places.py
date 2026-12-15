"""Local personal trainers on Google Places (UAE, USA, Canada, UK) for musclit.com outreach.

Same method as pipeline/uae/places_crawl.py: "personal trainer" over a map rectangle split in four whenever Google returns
the 60-result maximum, using the free IDs-only field mask; then the leaf rectangles are re-run with the paid Enterprise mask
(website, phone, rating, review count) greedily until the per-country budget.

  python pipeline/trainers/places.py discover --country AE      # free
  python pipeline/trainers/places.py fetch --country AE --budget 5
  Other searches: --project realestate --query "real estate agency" --type real_estate_agency --cap 0 (data/interim/<project>)
"""
import argparse, json, os, sys, threading, time
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "uae"))
from places_crawl import post, split, PRICE_ENTERPRISE  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
BOUNDS = {"AE": (22.6, 51.0, 26.3, 56.5), "US": (24.4, -125.0, 49.5, -66.9), "CA": (41.6, -141.0, 70.0, -52.6), "GB": (49.8, -8.7, 60.9, 1.8)}
QUERY = "personal trainer"
MIN_SPAN = 0.003
TOTAL_CAP = 70.0  # USD across all four countries for this run (--cap per project)
PROJECT, PLACE_TYPE = "trainers", None
MASK = ",".join("places." + f for f in ["id", "displayName", "formattedAddress", "addressComponents", "location", "types", "primaryType",
    "primaryTypeDisplayName", "nationalPhoneNumber", "internationalPhoneNumber", "websiteUri", "rating", "userRatingCount",
    "businessStatus", "googleMapsUri"]) + ",nextPageToken"


def paths(cc):
    d = os.path.join(ROOT, "data", "interim", PROJECT, f"places_{cc}")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "nodes.jsonl"), os.path.join(d, "places_full.jsonl"), os.path.join(d, "spend.json")


def spent_all():
    tot = 0.0
    for cc in BOUNDS:
        sp = paths(cc)[2]
        tot += json.load(open(sp))["usd"] if os.path.exists(sp) else 0.0
    return tot


def search(cc, rect, mask):
    s, w, n, e = rect
    out, tok, made = [], None, 0
    while True:
        body = {"textQuery": QUERY, "pageSize": 20, "regionCode": cc, "languageCode": "en",
                "locationRestriction": {"rectangle": {"low": {"latitude": s, "longitude": w}, "high": {"latitude": n, "longitude": e}}}}
        if PLACE_TYPE:
            body.update(includedType=PLACE_TYPE, strictTypeFiltering=True)
        if tok:
            body["pageToken"] = tok
        for attempt in range(8):
            code, j = post(body, mask)
            if code not in (0, 429, 500, 502, 503):
                break
            time.sleep(min(60, 5 * (attempt + 1)))
        made += 1
        if code != 200:
            raise RuntimeError(f"{code} {str(j)[:200]}")
        out += j.get("places", [])
        tok = j.get("nextPageToken")
        if not tok or made >= 3:
            return out, made


def discover(cc):
    nodes_p = paths(cc)[0]
    rk = lambda r: tuple(round(v, 6) for v in r)
    done = {rk(x["rect"]): x for x in map(json.loads, open(nodes_p))} if os.path.exists(nodes_p) else {}
    frontier, reqs, last = [BOUNDS[cc]], 0, [time.time()]

    def watchdog():
        while True:
            time.sleep(30)
            if time.time() - last[0] > 300:
                print("watchdog: no progress for 5 min, exiting for restart", flush=True)
                os._exit(3)
    threading.Thread(target=watchdog, daemon=True).start()
    with open(nodes_p, "a") as fh, ThreadPoolExecutor(6) as ex:
        while frontier:
            nxt, todo = [], []
            for r in frontier:
                old = done.get(rk(r))
                if old is None:
                    todo.append(r)
                elif old["saturated"] and not old["leaf"]:
                    nxt += split(r)
            futs = {ex.submit(search, cc, r, "places.id,nextPageToken"): r for r in todo}
            for fut in as_completed(futs):
                last[0] = time.time()
                r = futs[fut]
                try:
                    places, made = fut.result()
                except Exception as err:
                    print("search failed:", err, flush=True)
                    continue
                reqs += made
                ids = [p["id"] for p in places]
                full, small = len(ids) >= 60, (r[2] - r[0]) <= MIN_SPAN
                fh.write(json.dumps({"rect": [round(v, 6) for v in r], "ids": ids, "saturated": full, "leaf": (not full) or small}) + "\n"); fh.flush()
                if full and not small:
                    nxt += split(r)
            last[0] = time.time()
            print(f"{cc} level: searched {len(todo)} rects, next {len(nxt)}, requests {reqs}", flush=True)
            frontier = nxt
    nodes = [json.loads(l) for l in open(nodes_p)]
    print(f"{cc} discovery: {len(nodes)} rects, {len({i for x in nodes for i in x['ids']}):,} unique places", flush=True)
    os._exit(0)


def fetch(cc, budget):
    nodes_p, places_p, spend_p = paths(cc)
    leaves = [x for x in map(json.loads, open(nodes_p)) if x["leaf"] and x["ids"]]
    have = {json.loads(l)["id"] for l in open(places_p)} if os.path.exists(places_p) else set()
    spent = json.load(open(spend_p))["usd"] if os.path.exists(spend_p) else 0.0
    want = {i for x in leaves for i in x["ids"]}
    print(f"{cc}: {len(want):,} places in leaves, {len(have):,} fetched, ${spent:.2f} spent here, ${spent_all():.2f} in total", flush=True)
    with open(places_p, "a") as fh:
        while leaves:
            missing = want - have
            if not missing:
                break
            leaves.sort(key=lambda x: -len(set(x["ids"]) & missing))
            batch = [x for x in leaves[:8] if set(x["ids"]) & missing]
            if not batch:
                break
            est = sum(max(1, -(-len(x["ids"]) // 20)) for x in batch) * PRICE_ENTERPRISE
            if spent + est > budget or spent_all() + est > TOTAL_CAP:
                print(f"{cc} budget stop: ${spent:.2f} spent, {len(missing):,} places not fetched", flush=True)
                break
            with ThreadPoolExecutor(4) as ex:
                results = list(ex.map(lambda x: search(cc, tuple(x["rect"]), MASK), batch))
            for x, (places, made) in zip(batch, results):
                spent += made * PRICE_ENTERPRISE
                for p in places:
                    if p["id"] not in have:
                        have.add(p["id"]); fh.write(json.dumps(p, ensure_ascii=False) + "\n")
                x["ids"] = []
            fh.flush()
            json.dump({"usd": round(spent, 3)}, open(spend_p, "w"))
            leaves = [x for x in leaves if x["ids"]]
    print(f"{cc}: fetched {len(have):,} places, ${spent:.2f} spent", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["discover", "fetch"])
    ap.add_argument("--country", required=True, choices=list(BOUNDS))
    ap.add_argument("--budget", type=float, default=5)
    ap.add_argument("--project", default=PROJECT)
    ap.add_argument("--query", default=QUERY)
    ap.add_argument("--type", default=None)
    ap.add_argument("--cap", type=float, default=TOTAL_CAP)
    a = ap.parse_args()
    PROJECT, QUERY, PLACE_TYPE, TOTAL_CAP = a.project, a.query, a.type, a.cap
    discover(a.country) if a.step == "discover" else fetch(a.country, a.budget)
