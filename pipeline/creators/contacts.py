"""Visit each creator's own website / link-in-bio page (and its contact/about/press page) for emails and socials.

  python pipeline/creators/contacts.py      # data/interim/creators/sites.jsonl, keyed by the URL build.py looks up
"""
import json, os, re, sys
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
from scrape_firm_sites import get  # noqa: E402  (curl with hard time limit)
import build  # noqa: E402

OUT = os.path.join(build.D, "sites.jsonl")
CONTACT_LINK = re.compile(r'href="([^"]+)"[^>]*>[^<]{0,40}(contact|about|press|business|work with|collab|お問い合わせ|お仕事|連絡|联系|聯絡|商务|商務|合作)', re.I)


def urls():
    out = set()
    det = {d["clanID"]: d for d in build.load("curator_detail.jsonl")}
    for d in det.values():
        for l in d["links"]:
            if l["href"].startswith("http") and not build.NOT_SITE.search(l["href"]):
                out.add(l["href"])
    for c in build.load("yt_channels.jsonl"):
        if c["subs"] >= 1000:
            soc = build.socials(c["description"])
            for u in (soc.get("linktree"), build.website_in(c["description"])):
                if u:
                    out.add(u)
    return sorted(out)


def scan(url):
    final, page = get(url, budget=20)
    if not page:
        return {"url": url, "ok": False, "emails": [], "social": {}}
    text = page
    m = CONTACT_LINK.search(page)
    if m:
        href = m.group(1)
        if href.startswith("/"):
            href = re.match(r"https?://[^/]+", final).group(0) + href
        if href.startswith("http") and not build.NOT_SITE.search(href):
            _, p2 = get(href, budget=15)
            text += " " + (p2 or "")
    text = re.sub(r"data:[^\"')\s]{200,}", "", text)
    text = text.replace("&#64;", "@").replace("[at]", "@").replace("(at)", "@").replace("&#46;", ".")
    mails = build.emails_in(re.sub(r"mailto:", " ", text))
    dom = re.sub(r"^https?://(www\.)?", "", final).split("/")[0].lower()
    mails.sort(key=lambda e: (dom not in e.lower(), not re.search(r"business|press|contact|collab|partner|work|info|hello|pr@", e, re.I)))
    soc = build.socials(text)
    soc.pop("linktree", None)
    return {"url": url, "final": final, "ok": True, "emails": mails[:5], "social": soc}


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


if __name__ == "__main__":
    main()
