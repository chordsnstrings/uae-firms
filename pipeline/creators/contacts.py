"""Visit each creator's own website / link-in-bio page (and its contact/about/press page) for emails and socials.

  python pipeline/creators/contacts.py      # data/interim/creators/sites.jsonl, keyed by the URL build.py looks up
  python pipeline/creators/contacts.py rescan   # re-check sites with no email not yet scanned by the current SCAN_V logic
  python pipeline/creators/contacts.py mx       # drop email domains that cannot receive mail
"""
import json, os, re, subprocess, sys, urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
from scrape_firm_sites import get  # noqa: E402  (curl with hard time limit)
import build  # noqa: E402

OUT = os.path.join(build.D, "sites.jsonl")
MX = os.path.join(build.D, "mx.json")
CONTACT_LINK = re.compile(r'href="([^"]+)"[^>]*>[^<]{0,40}(contact|about|press|business|work with|collab|お問い合わせ|お仕事|連絡|联系|聯絡|商务|商務|合作)', re.I)


def urls():
    out = set()
    det = {d["clanID"]: d for d in build.load("curator_detail.jsonl")}
    for d in det.values():
        for l in d["links"]:
            if l["href"].startswith("http") and not build.NOT_SITE.search(l["href"]):
                out.add(l["href"])
    descs = {d["id"]: d for d in build.load("yt_descs.jsonl")}
    for c in build.load("yt_channels.jsonl"):
        if c["subs"] >= 1000:
            soc = build.socials(c["description"] + "\n" + build.desc_footer(descs.get(c["id"]))[0])
            for u in [soc.get("linktree")] + build.websites_in(c["description"])[:3]:
                if u:
                    out.add(u)
    for b in build.load("twitch_bios.jsonl"):  # link-in-bio pages and sites named in Twitch bios
        for u in [b["social"].get("linktree")] + build.websites_in(b["bio"])[:2]:
            if u:
                out.add(u)
    for x in build.extra_rows():  # podcasts / Bluesky / press / Niconico sweeps: own site and link-in-bio page
        L = x.get("links") or {}
        for u in (L.get("website"), L.get("linktree")):
            if isinstance(u, str) and u.startswith("http") and not build.NOT_SITE.search(u):
                out.add(u)
    return sorted(out)


def mx_ok(domain):
    """True if the domain can receive mail (MX record, or an A record as implicit MX); None if the lookup failed."""
    for rtype in ("MX", "A"):
        try:
            p = subprocess.run(["curl", "-s", "--max-time", "15", "-H", "accept: application/dns-json",
                                f"https://cloudflare-dns.com/dns-query?name={domain}&type={rtype}"], capture_output=True, text=True, timeout=20)
            j = json.loads(p.stdout)
        except (subprocess.TimeoutExpired, ValueError):
            return None
        if j.get("Status") == 3:
            return False
        if any(a.get("type") in (15, 1) for a in j.get("Answer", [])):
            return True
    return False


def cmd_mx():
    rows = build.main(write=False)
    doms = sorted({e.split("@")[1].lower() for r in rows for e in r["emails"]})
    have = json.load(open(MX)) if os.path.exists(MX) else {}
    todo = [d for d in doms if d not in have]
    print(f"{len(todo)} email domains to check ({len(have)} cached)", flush=True)
    with ThreadPoolExecutor(8) as ex:
        for d, ok in zip(todo, ex.map(mx_ok, todo)):
            if ok is not None:
                have[d] = ok
    json.dump(have, open(MX, "w"))
    print(f"{sum(not v for v in have.values())} domains cannot receive mail", flush=True)


SCAN_V = 2  # 2 = follows up to 3 contact-type links, then /contact and /contact-us while no email is found
PRIO = re.compile(r"contact|business|work with|collab|お問い合わせ|お仕事|連絡|联系|聯絡|商务|商務|合作", re.I)


def _clean(text):
    text = re.sub(r"data:[^\"')\s]{200,}", "", text)
    return text.replace("&#64;", "@").replace("[at]", "@").replace("(at)", "@").replace("&#46;", ".")


def scan(url):
    if "@" in urllib.parse.urlsplit(url).netloc:  # an email parsed as a URL: fetching it lands on the mail provider's page
        return {"url": url, "ok": False, "emails": [], "social": {}, "scan": SCAN_V}
    final, page = get(url, budget=20)
    if not page:
        return {"url": url, "ok": False, "emails": [], "social": {}, "scan": SCAN_V}
    text, seen = page, {final}
    has_mail = lambda: build.emails_in(re.sub(r"mailto:", " ", _clean(text)))
    links = []
    for m in CONTACT_LINK.finditer(page):
        href = m.group(1).strip()
        if href.startswith(("#", "mailto:", "javascript:", "tel:")):
            continue
        href = urllib.parse.urljoin(final, href).split("#")[0]
        if href.startswith("http") and not build.NOT_SITE.search(href) and href not in links:
            links.append(href)
    links.sort(key=lambda h: not PRIO.search(h))  # contact/business pages before about/press
    for i, href in enumerate(links[:3]):
        if i and has_mail():
            break
        _, p2 = get(href, budget=15)
        seen.add(href)
        text += " " + (p2 or "")
    root = re.match(r"https?://[^/]+", final)
    if root and not has_mail():
        for path in ("/contact", "/contact-us"):
            if root.group(0) + path in seen:
                continue
            _, p2 = get(root.group(0) + path, budget=12)
            if p2 and len(p2) > 500:
                text += " " + p2
                break
    text = _clean(text)
    mails = build.emails_in(re.sub(r"mailto:", " ", text))
    dom = re.sub(r"^https?://(www\.)?", "", final).split("/")[0].lower()
    mails.sort(key=lambda e: (dom not in e.lower(), not re.search(r"business|press|contact|collab|partner|work|info|hello|pr@", e, re.I)))
    soc = build.socials(text)
    soc.pop("linktree", None)
    return {"url": url, "final": final, "ok": True, "emails": mails[:5], "social": soc, "scan": SCAN_V}


def main():
    have = {json.loads(l)["url"] for l in open(OUT)} if os.path.exists(OUT) else set()
    todo = [u for u in urls() if u not in have]
    print(f"{len(todo)} sites to visit ({len(have)} cached)", flush=True)
    with open(OUT, "a") as fh, ThreadPoolExecutor(12) as ex:
        for i, fut in enumerate(as_completed([ex.submit(scan, u) for u in todo]), 1):
            fh.write(json.dumps(fut.result(), ensure_ascii=False) + "\n"); fh.flush()
            if i % 200 == 0:
                print(f"{i}/{len(todo)}", flush=True)
    os._exit(0)


def rescan(chunk=300):
    """Visit again the sites with no email (reachable or not) not yet scanned with the current SCAN_V logic.
    Every visited row gets scan=SCAN_V (kept even when the retry fails), so a re-run only picks up what is left."""
    rows = {}
    for l in open(OUT):
        r = json.loads(l); rows[r["url"]] = r
    mail_url = lambda u: "@" in urllib.parse.urlsplit(u).netloc
    todo = [u for u, r in rows.items() if r.get("scan", 1) < SCAN_V and (not r["emails"] or mail_url(u))]
    print(f"{len(todo)} sites to re-check", flush=True)
    with ThreadPoolExecutor(16) as ex:
        for i in range(0, len(todo), chunk):  # checkpoint after each chunk so a long rescan can resume
            for fut in as_completed([ex.submit(scan, u) for u in todo[i:i + chunk]]):
                r = fut.result()
                if r["ok"] or mail_url(r["url"]):  # email-as-URL rows lose the provider's junk addresses
                    rows[r["url"]] = r
                else:
                    rows[r["url"]]["scan"] = SCAN_V
            with open(OUT + ".tmp", "w") as fh:
                fh.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows.values())
            os.replace(OUT + ".tmp", OUT)
            print(f"{min(i + chunk, len(todo))}/{len(todo)}", flush=True)
    print(f"{sum(bool(rows[u]['emails']) for u in todo)} now have an email", flush=True)
    os._exit(0)


if __name__ == "__main__":
    {"mx": cmd_mx, "rescan": rescan}.get((sys.argv[1:] or [""])[0], main)()
