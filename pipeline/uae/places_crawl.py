"""Find every finance-adjacent business in the UAE on Google Places, then fetch details within a budget.

Google returns at most 60 places per search, so each query is run over a map rectangle that is split into
four whenever it comes back full (60). Discovery uses the free "IDs only" field mask. Details are then fetched
by re-running the smallest (leaf) rectangles with the paid Enterprise field mask, greedily picking the leaves
that add the most not-yet-fetched places, and stopping at --budget dollars.

  python pipeline/uae/places_crawl.py discover
  python pipeline/uae/places_crawl.py fetch --budget 95
"""
import argparse, json, os, subprocess, sys, threading, time
from concurrent.futures import ThreadPoolExecutor, as_completed

ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
D = os.path.join(ROOT, "data", "interim", "uae")
NODES = os.environ.get("UAE_NODES") or os.path.join(D, "nodes.jsonl")  # one line per searched rectangle (UAE_NODES = fresh re-run)
PLACES = os.path.join(D, "places_full.jsonl")  # full place records (Enterprise)
SPEND = os.path.join(D, "spend.json")
URL = "https://places.googleapis.com/v1/places:searchText"
UAE = (22.6, 51.0, 26.3, 56.5)                 # south, west, north, east
MIN_SPAN = 0.003                               # ~330 m: stop splitting below this
PRICE_ENTERPRISE = 0.035                       # USD per Text Search Enterprise request
QUERIES = {
    "accounting": {"q": "accounting firm", "type": "accounting"},
    "audit": {"q": "audit firm chartered accountants"},
    "tax": {"q": "tax consultant VAT corporate tax agent"},
    "bookkeeping": {"q": "bookkeeping services"},
    "cfo": {"q": "CFO services financial consultancy"},
    "setup": {"q": "business setup company formation services"},
}
FULL_MASK = ",".join("places." + f for f in ["id", "displayName", "formattedAddress", "addressComponents", "location", "types",
    "primaryType", "primaryTypeDisplayName", "nationalPhoneNumber", "internationalPhoneNumber", "websiteUri", "rating",
    "userRatingCount", "businessStatus", "googleMapsUri", "regularOpeningHours.weekdayDescriptions"]) + ",nextPageToken"
lock = threading.Lock()


def search(qkey, rect, mask):
    """All pages (<=3) of one query in one rectangle. Returns (places, requests_made)."""
    q = QUERIES[qkey]
    s, w, n, e = rect
    out, tok, made = [], None, 0
    while True:
        body = {"textQuery": q["q"], "pageSize": 20, "regionCode": "AE", "languageCode": "en",
                "locationRestriction": {"rectangle": {"low": {"latitude": s, "longitude": w}, "high": {"latitude": n, "longitude": e}}}}
        if q.get("type"):
            body["includedType"] = q["type"]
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


def post(body, mask):
    """POST via curl with a hard wall-clock limit (requests can hang on the proxy tunnel)."""
    try:
        p = subprocess.run(["curl", "-s", "--max-time", "40", "-X", "POST", URL, "-H", "Content-Type: application/json",
                            "-H", "X-Goog-Api-Key: " + os.environ["GOOGLE_PLACES_API_KEY"], "-H", "X-Goog-FieldMask: " + mask,
                            "-d", json.dumps(body), "-w", "\n%{http_code}"], capture_output=True, text=True, timeout=50)
    except subprocess.TimeoutExpired:
        return 0, {}
    text, _, code = p.stdout.rpartition("\n")
    try:
        return int(code or 0), (json.loads(text) if text.strip() else {})
    except ValueError:
        return int(code or 0) if code.isdigit() else 0, {}


def split(rect):
    s, w, n, e = rect
    ms, mw = (s + n) / 2, (w + e) / 2
    return [(s, w, ms, mw), (s, mw, ms, e), (ms, w, n, mw), (ms, mw, n, e)]


def discover():
    rkey = lambda k, r: (k, tuple(round(v, 6) for v in r))
    done = {}
    if os.path.exists(NODES):
        done = {rkey(x["q"], x["rect"]): x for x in map(json.loads, open(NODES))}
    frontier = [(k, UAE) for k in QUERIES]
    reqs = 0
    last = [time.time()]

    def watchdog():  # a stuck thread blocks as_completed forever: exit so the wrapper loop resumes
        while True:
            time.sleep(30)
            if time.time() - last[0] > 300:
                print("watchdog: no progress for 5 min, exiting for restart", flush=True)
                os._exit(3)
    threading.Thread(target=watchdog, daemon=True).start()

    def work(item):
        k, r = item
        places, made = search(k, r, "places.id,nextPageToken")
        return k, r, [p["id"] for p in places], made

    with open(NODES, "a") as fh, ThreadPoolExecutor(4) as ex:
        while frontier:
            nxt, todo = [], []
            for k, r in frontier:
                old = done.get(rkey(k, r))
                if old is None:
                    todo.append((k, r))
                elif old["saturated"] and not old["leaf"]:  # resumed: expand without re-searching
                    nxt += [(k, c) for c in split(r)]
            futs = [ex.submit(work, t) for t in todo]
            for fut in as_completed(futs):
                last[0] = time.time()
                try:
                    k, r, ids, made = fut.result()
                except Exception as err:  # skipped now, retried on the next resume
                    print("search failed:", err, flush=True)
                    continue
                reqs += made
                full, small = len(ids) >= 60, (r[2] - r[0]) <= MIN_SPAN
                rec = {"q": k, "rect": [round(v, 6) for v in r], "ids": ids, "saturated": full, "leaf": (not full) or small}
                fh.write(json.dumps(rec) + "\n"); fh.flush()
                if full and not small:
                    nxt += [(k, c) for c in split(r)]
            last[0] = time.time()
            print(f"level: searched {len(todo)} rects, next {len(nxt)}, requests {reqs}", flush=True)
            frontier = nxt
    nodes = [json.loads(l) for l in open(NODES)]
    ids = {i for x in nodes for i in x["ids"]}
    print(f"discovery: {len(nodes)} rects, {len(ids):,} unique places, "
          f"{sum(x['leaf'] and x['saturated'] for x in nodes)} dense leaves at min size")


def fetch(budget):
    nodes = [json.loads(l) for l in open(NODES)]
    leaves = [x for x in nodes if x["leaf"] and x["ids"]]
    have = {json.loads(l)["id"] for l in open(PLACES)} if os.path.exists(PLACES) else set()
    spent = json.load(open(SPEND))["usd"] if os.path.exists(SPEND) else 0.0
    want = {i for x in leaves for i in x["ids"]}
    print(f"{len(want):,} places in leaves, {len(have):,} already fetched, ${spent:.2f} spent so far")
    with open(PLACES, "a") as fh:
        while True:
            missing = want - have
            if not missing:
                break
            leaves.sort(key=lambda x: -len(set(x["ids"]) & missing))
            batch = [x for x in leaves[:8] if set(x["ids"]) & missing]
            if not batch:  # the rest were not returned again by Google; no unused leaf holds them
                print(f"{len(missing):,} places not returned on re-query")
                break
            est = sum(max(1, -(-len(x["ids"]) // 20)) for x in batch) * PRICE_ENTERPRISE
            if spent + est > budget:
                print(f"budget stop: ${spent:.2f} spent, {len(missing):,} places not fetched")
                break
            with ThreadPoolExecutor(4) as ex:
                results = list(ex.map(lambda x: search(x["q"], tuple(x["rect"]), FULL_MASK), batch))  # curl caps each call
            for x, (places, made) in zip(batch, results):
                spent += made * PRICE_ENTERPRISE
                for p in places:
                    if p["id"] not in have:
                        have.add(p["id"]); fh.write(json.dumps(p, ensure_ascii=False) + "\n")
                x["ids"] = []  # leaf used
            fh.flush()
            json.dump({"usd": round(spent, 3)}, open(SPEND, "w"))
            leaves = [x for x in leaves if x["ids"]]
            if not leaves:
                break
    print(f"fetched {len(have):,} places, ${spent:.2f} spent")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["discover", "fetch"])
    ap.add_argument("--budget", type=float, default=95)
    a = ap.parse_args()
    discover() if a.step == "discover" else fetch(a.budget)
