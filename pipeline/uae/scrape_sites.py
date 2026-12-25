"""Scan UAE firms' websites (homepage + one About/Services page) for contact and profile facts.

Emails, UAE phone numbers, WhatsApp, services offered, free-zone approvals, accounting network membership,
FTA tax-agent status, languages, founding year and social links. Cached in data/interim/uae/sites.jsonl.
"""
import json, os, re, sys
from concurrent.futures import ThreadPoolExecutor, as_completed, TimeoutError as FutTimeout
from urllib.parse import urljoin, urlparse
from bs4 import BeautifulSoup
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from scrape_firm_sites import get, text_of, about_snippet, SOCIAL, JUNK_EMAIL

ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
D = os.path.join(ROOT, "data", "interim", "uae")
CACHE = os.path.join(D, "sites.jsonl")
EMAIL_OK = re.compile(r"^[\w.+-]+@[\w-]+(\.[\w-]+)*\.[a-z]{2,}$")
NOT_A_SITE = re.compile(r"facebook\.com|instagram\.com|linkedin\.com|wa\.me|whatsapp\.com|linktr\.ee|twitter\.com|x\.com|tiktok\.com|youtube\.com", re.I)
SERVICES = {"Accounting": r"\baccounting\b", "Bookkeeping": r"book-?keeping", "Audit": r"\baudit(ing|ors?)?\b",
    "Internal audit": r"internal audit", "VAT": r"\bVAT\b", "Corporate tax": r"corporate tax", "Excise tax": r"excise",
    "Payroll": r"payroll|WPS", "Liquidation": r"liquidation", "Business setup": r"business set-?up|company formation|company incorporation",
    "AML compliance": r"\bAML\b|anti-money laundering|goAML", "CFO services": r"\bCFO\b", "ESR": r"economic substance|\bESR\b",
    "UBO": r"\bUBO\b|ultimate beneficial", "ICV": r"\bICV\b|in-country value", "Valuation": r"valuation",
    "Due diligence": r"due diligence", "Feasibility study": r"feasibility", "Zakat": r"zakat",
    "Accounting software": r"zoho|tally|quickbooks|xero|odoo|sage\b"}
FREE_ZONES = {"DMCC": r"\bDMCC\b", "JAFZA": r"JAFZA|Jebel Ali Free Zone", "DAFZA": r"DAFZA|Dubai Airport Free Zone", "DIFC": r"\bDIFC\b",
    "ADGM": r"\bADGM\b", "RAKEZ": r"RAKEZ|RAK Economic Zone", "SAIF Zone": r"SAIF", "Hamriyah FZ": r"Hamriyah", "Ajman FZ": r"Ajman Free Zone",
    "IFZA": r"\bIFZA\b", "Meydan FZ": r"Meydan", "DSO": r"Dubai Silicon Oasis|\bDSO\b", "SHAMS": r"\bSHAMS\b", "KEZAD": r"KEZAD",
    "Dubai South": r"Dubai South", "DWTC": r"\bDWTC\b|World Trade Cent", "Masdar": r"Masdar", "twofour54": r"twofour54",
    "Fujairah FZ": r"Fujairah Free Zone", "UAQ FTZ": r"Umm Al Quwain Free", "Sharjah Media City": r"Shams|Sharjah Media City"}
NETWORKS = ["Deloitte", "PwC", "EY", "KPMG", "BDO", "Grant Thornton", "RSM", "Crowe", "Baker Tilly", "Forvis Mazars", "Mazars", "Nexia",
    "PKF", "HLB", "Moore", "Kreston", "MGI", "UHY", "Russell Bedford", "Morison", "AGN", "IAPA", "PrimeGlobal", "Praxity", "TIAG",
    "Allinial", "ShineWing", "Andersen", "ETL Global", "Reanda", "Prime Global", "Geneva Group"]
LANGS = ["Arabic", "English", "Hindi", "Urdu", "Malayalam", "Tamil", "Telugu", "Bengali", "Tagalog", "Filipino", "Russian", "Ukrainian",
    "Chinese", "Mandarin", "French", "German", "Italian", "Spanish", "Persian", "Farsi", "Turkish", "Kazakh", "Uzbek", "Sinhala", "Nepali"]
LANG_NORM = {"Filipino": "Tagalog", "Persian": "Farsi", "Mandarin": "Chinese"}


def uae_phone(raw):
    """Normalise to +971 format; returns '' if it isn't a UAE number."""
    d = re.sub(r"\D", "", raw)
    if d.startswith("00971"):
        d = d[5:]
    elif d.startswith("971"):
        d = d[3:]
    elif d.startswith("0") and len(d) in (9, 10):
        d = d[1:]
    elif d.startswith("800") and 6 <= len(d) <= 10:
        return f"800 {d[3:]}"
    else:
        return ""
    if len(d) == 9 and d.startswith("5"):
        return f"+971 {d[:2]} {d[2:5]} {d[5:]}"
    if len(d) == 8 and d[0] in "234679":
        return f"+971 {d[0]} {d[1:4]} {d[4:]}"
    return ""


def analyse(item):
    pid, url = item["id"], item["website"]
    if NOT_A_SITE.search(url):
        return {"id": pid, "ok": False, "social_only": url}
    final, html = get(url)
    if not html:
        return {"id": pid, "ok": False}
    soup = BeautifulSoup(html, "lxml")
    m = soup.find("meta", attrs={"name": "description"}) or soup.find("meta", attrs={"property": "og:description"})
    desc = (m.get("content", "") if m else "").strip()[:400]
    title = re.sub(r"\s+", " ", soup.title.get_text()).strip()[:160] if soup.title else ""
    host = urlparse(final).netloc
    links = [urljoin(final, a.get("href", "")) for a in soup.find_all("a", href=True)]
    sub = next((l for l in links if urlparse(l).netloc == host and re.search(r"/(about|who-we-are|our-firm|company|services)", l, re.I)), "")
    raw, text = html, text_of(BeautifulSoup(html, "lxml"))
    about = ""
    if sub:
        _, h2 = get(sub)
        if h2:
            raw += h2
            s2 = BeautifulSoup(h2, "lxml")
            about = about_snippet(s2)
            text += " " + text_of(s2)
    # contact page: linked one, else the usual paths (rescan adds both when the homepage had no email)
    cl = next((l for l in links if urlparse(l).netloc == host and re.search(r"/(contact|get-in-touch|reach-us|enquir)", l, re.I)), "")
    for cu in ([cl] if cl else []) + ([] if cl or not item.get("deep") else [urljoin(final, "/contact-us"), urljoin(final, "/contact")]):
        _, h3 = get(cu)
        if h3:
            raw += h3
            text += " " + text_of(BeautifulSoup(h3, "lxml"))
            break
    about = about or about_snippet(soup)
    raw = re.sub(r"data:[^\"'\s)]+|\S{400,}", " ", raw[:2_000_000])
    text = re.sub(r"\S{200,}", " ", text[:400_000])
    dom = host.lower().removeprefix("www.")
    emails = sorted({e.lower().rstrip(".") for e in re.findall(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", raw)
                     if not JUNK_EMAIL.search(e) and EMAIL_OK.match(e.lower().rstrip("."))},
                    key=lambda e: (not e.endswith("@" + dom) and not e.endswith("." + dom), e))[:8]
    phones = []
    for t in re.findall(r"tel:([+\d\-\s().]{7,})", raw) + re.findall(r"(?:\+|00)\s?971[\s\-()0-9]{8,14}|\b0(?:5\d|[234679])[\s\-]?\d{3}[\s\-]?\d{4}\b|\b800\s?\d{3,7}\b", text):
        p = uae_phone(t)
        if p and p not in phones:
            phones.append(p)
    wa = []
    for n in re.findall(r"(?:wa\.me/|api\.whatsapp\.com/send\?phone=|whatsapp\.com/send\?phone=)\+?(\d{9,15})", raw):
        p = uae_phone(n) or ("+" + n)
        if p not in wa:
            wa.append(p)
    social = {}
    for k, pat in SOCIAL.items():
        mm = re.search(pat, raw, re.I)
        if mm:
            social[k] = "https://" + mm.group(0).rstrip("/\\")
    langs = []
    if re.search(r"speak|language|fluent|bilingual|multilingual", text, re.I):
        langs = sorted({LANG_NORM.get(l, l) for l in LANGS if re.search(rf"\b{l}\b", text)} - {"English"})
    nets = sorted({n for n in NETWORKS if re.search(rf"(member (firm )?of|independent member|member of the|network of)[^.]{{0,60}}\b{re.escape(n)}\b", text, re.I)})
    founded = re.search(r"\b(?:since|founded in|established in|est\.?)\s+((?:19[5-9]|20[0-2])\d)\b", text, re.I)
    return {"id": pid, "ok": True, "url": final, "title": title, "description": desc, "about": about,
            "emails": emails, "phones": phones[:5], "whatsapp": wa[:3], "social": social,
            "services": [k for k, pat in SERVICES.items() if re.search(pat, text, re.I)],
            "freeZones": [k for k, pat in FREE_ZONES.items() if re.search(pat, text)],
            "approvedAuditor": bool(re.search(r"approved auditor|registered auditor|licensed auditor", text, re.I)),
            "ftaAgent": bool(re.search(r"(FTA|Federal Tax Authority)[^.]{0,60}(approved|registered|accredited|certified|listed)[^.]{0,30}tax agen|tax agen(t|cy)[^.]{0,40}(approved|registered|accredited) (by|with) (the )?(FTA|Federal Tax Authority)", text, re.I)),
            "networks": nets, "languages": langs, "founded": founded.group(1) if founded else ""}


def mx():
    """Drop-list for emails whose domain cannot receive mail (DoH MX/A check, cached in data/interim/uae/mx.json)."""
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "creators"))
    from contacts import mx_ok
    mp = os.path.join(D, "mx.json")
    have = json.load(open(mp)) if os.path.exists(mp) else {}
    doms = sorted({e.split("@")[1] for l in open(CACHE) for e in json.loads(l).get("emails", [])} - set(have))
    print(f"{len(doms)} email domains to check", flush=True)
    with ThreadPoolExecutor(8) as ex:
        for d, ok in zip(doms, ex.map(mx_ok, doms)):
            if ok is not None:
                have[d] = ok
    json.dump(have, open(mp, "w"))
    print(f"{sum(not v for v in have.values())} domains cannot receive mail", flush=True)


def register_sites():
    """Websites of firms found only in public registers (data/interim/uae/registers/*.jsonl), cached as id web:<domain>."""
    rdir, out = os.path.join(D, "registers"), {}
    for fn in sorted(os.listdir(rdir)) if os.path.isdir(rdir) else []:
        if fn.endswith(".jsonl"):
            for l in open(os.path.join(rdir, fn)):
                try:
                    w = (json.loads(l).get("website") or "").strip()
                except json.JSONDecodeError:
                    continue
                if w:
                    w = w if w.startswith("http") else "https://" + w
                    dom = urlparse(w).netloc.lower().removeprefix("www.")
                    if dom:
                        out.setdefault("web:" + dom, w)
    return [{"id": k, "website": v} for k, v in out.items()]


def main(rescan=False, registers=False):
    places = [json.loads(l) for l in open(os.path.join(D, "places_full.jsonl"))]
    items = [{"id": p["id"], "website": p["websiteUri"]} for p in places if p.get("websiteUri")]
    if registers:
        items = [dict(i, deep=True) for i in register_sites()]
    last = {}
    if os.path.exists(CACHE):
        for l in open(CACHE):
            x = json.loads(l); last[x["id"]] = x
    if rescan:  # sites read before without an email (or not read): homepage + about + contact page, last line per id wins in build
        todo = [dict(i, deep=True) for i in items if i["id"] in last and not last[i["id"]].get("emails")
                and not last[i["id"]].get("social_only") and not last[i["id"]].get("rescanned")]
    else:
        todo = [i for i in items if i["id"] not in last]
    done = last
    print(f"{len(done)} cached, {len(todo)} sites to visit", flush=True)
    ok = 0
    ex = ThreadPoolExecutor(16)
    futs = {ex.submit(analyse, i): i for i in todo}
    with open(CACHE, "a") as fh:
        try:
            for fut in as_completed(futs, timeout=120 + 3 * len(todo)):
                i = futs.pop(fut)
                try:
                    res = fut.result()
                except Exception:
                    res = {"id": i["id"], "ok": False}
                if rescan:
                    res["rescanned"] = True
                fh.write(json.dumps(res, ensure_ascii=False) + "\n"); fh.flush()
                ok += res["ok"]
        except FutTimeout:
            for i in futs.values():
                fh.write(json.dumps({"id": i["id"], "ok": False, "timeout": True}) + "\n")
    print(f"read {ok} of {len(todo)} sites", flush=True)
    os._exit(0)


if __name__ == "__main__":
    mx() if sys.argv[1:] == ["mx"] else main(rescan=sys.argv[1:] == ["rescan"], registers=sys.argv[1:] == ["registers"])
