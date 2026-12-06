"""Emails and socials from trainers' own websites / link-in-bio pages (reuses pipeline/creators/contacts.py scanner).

  python pipeline/trainers/contacts.py          # data/interim/trainers/sites.jsonl
  python pipeline/trainers/contacts.py rescan   # re-check reachable sites where no email was found
  python pipeline/trainers/contacts.py mx       # mx.json: email domains that cannot receive mail are dropped by build.py
"""
import collections, importlib.util, json, os, re, sys, urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "creators"))
import build as cb  # noqa: E402
import contacts as cc  # noqa: E402

D = os.path.join(os.path.dirname(__file__), "..", "..", "data", "interim", "trainers")
OUT, MX = os.path.join(D, "sites.jsonl"), os.path.join(D, "mx.json")


def trainers_build():
    spec = importlib.util.spec_from_file_location("trainers_build", os.path.join(os.path.dirname(__file__), "build.py"))
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m


def urls():
    tb = trainers_build()
    descs = {d["id"]: d for d in tb.load("yt_descs.jsonl")}
    out = set()
    for l in open(os.path.join(D, "yt_channels.jsonl")):
        c = json.loads(l)
        if c["subs"] >= 1000:
            foot = cb.desc_footer(descs.get(c["id"]))[0]
            soc = cb.socials(c["description"] + "\n" + foot)
            m = tb.COACHING_LINK.search(c["description"] + "\n" + foot)
            if m:
                soc["coaching"] = m.group(0).rstrip(".,")
            out.update(u for u in [soc.get("linktree")] + tb.own_sites(c, foot, soc) if u)
    sites = []
    for cc in ("AE", "US", "CA", "GB"):
        f = os.path.join(D, f"places_{cc}", "places_full.jsonl")
        for l in open(f) if os.path.exists(f) else []:
            u = json.loads(l).get("websiteUri", "")
            if u.startswith("http") and not cb.NOT_SITE.search(u):
                sites.append(u)
    dom = lambda u: re.sub(r"^www\.", "", urllib.parse.urlsplit(u).netloc.lower())
    n = collections.Counter(dom(u) for u in sites)
    out.update(u for u in sites if n[dom(u)] < 3)  # chains (one domain on 3+ listings) are brands: not scanned
    for l in open(os.path.join(D, "podcasts.jsonl")) if os.path.exists(os.path.join(D, "podcasts.jsonl")) else []:
        p = json.loads(l)
        if p.get("link") and not cb.NOT_SITE.search(p["link"]):
            out.add(p["link"])
    return sorted(out)


def run(todo, rows, chunk=400):
    with ThreadPoolExecutor(32) as ex:
        for i in range(0, len(todo), chunk):  # checkpoint after each chunk so a long scan can resume
            for fut in as_completed([ex.submit(cc.scan, u) for u in todo[i:i + chunk]]):
                r = fut.result()
                if r["ok"] or r["url"] not in rows:
                    rows[r["url"]] = r
            with open(OUT + ".tmp", "w") as fh:
                fh.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows.values())
            os.replace(OUT + ".tmp", OUT)
            print(f"{min(i + chunk, len(todo))}/{len(todo)}", flush=True)


def main(rescan=False):
    rows = {}
    if os.path.exists(OUT):
        for l in open(OUT):
            r = json.loads(l); rows[r["url"]] = r
    todo = [u for u, r in rows.items() if r.get("ok") and not r["emails"]] if rescan else [u for u in urls() if u not in rows]
    print(f"{len(todo)} sites to visit ({len(rows)} cached)", flush=True)
    run(todo, rows)
    print(f"{sum(bool(rows[u]['emails']) for u in todo)} of them have an email", flush=True)
    os._exit(0)


def cmd_mx():
    doms = sorted({e.split("@")[1].lower() for r in trainers_build().main(write=False) for e in r["emails"]})
    have = json.load(open(MX)) if os.path.exists(MX) else {}
    todo = [d for d in doms if d not in have]
    print(f"{len(todo)} email domains to check ({len(have)} cached)", flush=True)
    with ThreadPoolExecutor(8) as ex:
        for d, ok in zip(todo, ex.map(cc.mx_ok, todo)):
            if ok is not None:
                have[d] = ok
    json.dump(have, open(MX, "w"))
    print(f"{sum(not v for v in have.values())} domains cannot receive mail", flush=True)


if __name__ == "__main__":
    arg = (sys.argv[1:] or [""])[0]
    cmd_mx() if arg == "mx" else main(rescan=arg == "rescan")
