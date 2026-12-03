"""Steam curators: every listed curator, their links/contacts, last 50 picks, and the Steam tags of those picks.

All endpoints are public store pages/APIs (no key). Gentle: 4 threads, backoff on 429/5xx, resumable caches.

  python pipeline/creators/steam_curators.py list      # curators.jsonl (followers, description, 8 recent picks)
  python pipeline/creators/steam_curators.py detail    # curator_detail.jsonl (links + up to 50 picks)
  python pipeline/creators/steam_curators.py apps      # apps.jsonl (name, tags, publisher) for every picked app
"""
import html, json, os, re, subprocess, sys, time, urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed

ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
D = os.path.join(ROOT, "data", "interim", "creators")
CUR, DET, APPS, TAGS = (os.path.join(D, f) for f in ("curators.jsonl", "curator_detail.jsonl", "apps.jsonl", "tags.json"))
MIN_FOLLOWERS = 100  # smaller curators move few sales; they stay listed from the free list data only
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"


def fetch(url, tries=6):
    """GET with curl (hard time limit). Returns text or None; backs off on 429/5xx/timeouts."""
    for a in range(tries):
        try:
            p = subprocess.run(["curl", "-s", "--compressed", "--max-time", "30", "-A", UA, "-H", "Accept-Language: en-US,en;q=0.9",
                                "-w", "\n@@%{http_code}", url], capture_output=True, timeout=40)
            body, _, code = p.stdout.decode("utf-8", "replace").rpartition("\n@@")
        except subprocess.TimeoutExpired:
            code, body = "0", ""
        if code == "200":
            return body
        if code not in ("0", "429", "500", "502", "503", "504"):
            return None
        time.sleep(min(60, 4 * (a + 1) ** 2))
    return None


def cmd_list():
    """Steam lists curators per store language; take the English, Chinese and Japanese lists."""
    out = {}
    for lang in ("english", "schinese", "tchinese", "japanese"):
        start, total = 0, None
        while total is None or start < total:
            j = json.loads(fetch(f"https://store.steampowered.com/curators/ajaxgetcurators/?query=&start={start}&count=50&l={lang}") or "{}")
            total = j.get("total_count", 0)
            m = re.search(r"g_rgTopCurators = (\[.*?\]);\s*\n", j.get("results_html", ""), re.S)
            for c in json.loads(m.group(1)) if m else []:
                c["lists"] = sorted(set(out.get(c["clanID"], {}).get("lists", [])) | {lang})
                out[c["clanID"]] = c
            start += 50
        print(f"{lang}: {total} listed, {len(out)} unique so far", flush=True)
    with open(CUR, "w") as f:
        for c in out.values():
            f.write(json.dumps(c, ensure_ascii=False) + "\n")


def unwrap(href):
    href = html.unescape(href)
    if "linkfilter" in href:
        q = urllib.parse.parse_qs(urllib.parse.urlparse(href).query)
        href = (q.get("u") or q.get("url") or [href])[0]
    return href


def detail(c):
    cid = c["clanID"]
    page = fetch(f"https://store.steampowered.com/curator/{cid}/") or ""
    links = []
    m = re.search(r'class="socialmedia_accounts">(.*?)</div>', page, re.S)
    for a in re.finditer(r'<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', m.group(1) if m else "", re.S):
        text = re.sub(r"<[^>]+>|\s+", " ", a.group(2)).strip()
        links.append({"href": unwrap(a.group(1)), "text": html.unescape(text)})
    recs = fetch(f"https://store.steampowered.com/curator/{cid}/ajaxgetfilteredrecommendations/?query=&start=0&count=50")
    apps, total = [], 0
    if recs:
        try:
            j = json.loads(recs)
            total = j.get("total_count", 0)
            apps = list(dict.fromkeys(int(x) for x in re.findall(r'data-ds-appid="(\d+)"', j.get("results_html", ""))))
        except ValueError:
            pass
    return {"clanID": cid, "links": links, "apps": apps, "totalRecs": total, "ok": bool(page)}


def cmd_detail():
    curators = [json.loads(l) for l in open(CUR)]
    done = {json.loads(l)["clanID"] for l in open(DET)} if os.path.exists(DET) else set()
    todo = [c for c in curators if c["clanID"] not in done and c["total_followers"] >= MIN_FOLLOWERS]
    print(f"{len(todo)} curators to visit ({len(done)} cached)", flush=True)
    with open(DET, "a") as fh, ThreadPoolExecutor(4) as ex:
        for i, fut in enumerate(as_completed([ex.submit(detail, c) for c in todo]), 1):
            fh.write(json.dumps(fut.result(), ensure_ascii=False) + "\n"); fh.flush()
            if i % 200 == 0:
                print(f"{i}/{len(todo)}", flush=True)
    os._exit(0)


def cmd_apps():
    tags = {t["tagid"]: t["name"] for t in json.loads(fetch("https://api.steampowered.com/IStoreService/GetTagList/v1/?language=english"))["response"]["tags"]}
    json.dump(tags, open(TAGS, "w"))
    want = set()
    for l in open(CUR):
        want |= {r["appid"] for r in json.loads(l).get("m_rgAppRecommendations", [])}
    for l in open(DET):
        want |= set(json.loads(l)["apps"])
    have = {json.loads(l)["appid"] for l in open(APPS)} if os.path.exists(APPS) else set()
    todo = sorted(want - have)
    print(f"{len(todo)} apps to tag ({len(have)} cached)", flush=True)

    def batch(ids):
        inp = {"ids": [{"appid": i} for i in ids], "context": {"language": "english", "country_code": "US"},
               "data_request": {"include_tag_count": 20, "include_basic_info": True}}
        j = json.loads(fetch("https://api.steampowered.com/IStoreBrowseService/GetItems/v1/?input_json=" + urllib.parse.quote(json.dumps(inp))) or "{}")
        rows = []
        for it in j.get("response", {}).get("store_items", []):
            if it.get("appid"):
                bi = it.get("basic_info", {})
                rows.append({"appid": it["appid"], "name": it.get("name", ""), "tags": [tags.get(t["tagid"], "") for t in it.get("tags", [])],
                             "publishers": [p["name"] for p in bi.get("publishers", [])], "developers": [p["name"] for p in bi.get("developers", [])]})
        return rows

    with open(APPS, "a") as fh, ThreadPoolExecutor(3) as ex:
        chunks = [todo[i:i + 100] for i in range(0, len(todo), 100)]
        for i, fut in enumerate(as_completed([ex.submit(batch, c) for c in chunks]), 1):
            for r in fut.result():
                fh.write(json.dumps(r, ensure_ascii=False) + "\n")
            fh.flush()
            if i % 20 == 0:
                print(f"{i}/{len(chunks)} batches", flush=True)
    os._exit(0)


if __name__ == "__main__":
    os.makedirs(D, exist_ok=True)
    {"list": cmd_list, "detail": cmd_detail, "apps": cmd_apps}[sys.argv[1]]()
