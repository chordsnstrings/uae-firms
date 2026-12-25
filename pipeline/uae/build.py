"""Merge Google Places records + website scan into dashboard_uae/uae_firms.json and data/out/uae_firms.csv."""
import csv, json, math, os, re
from collections import defaultdict

ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
D = os.path.join(ROOT, "data", "interim", "uae")
NETWORKS = r"grant thornton|kpmg|deloitte|pwc|pricewaterhouse|ernst|\bey\b|\bbdo\b|mazars|forvis|crowe|\brsm\b|baker tilly|moore|nexia|kreston|\bhlb\b|\bpkf\b|talal abu"
FIN = re.compile(r"account|audit|\btax|\bvat\b|book.?keep|chartered|\bcfo\b|financ|business set-?up|company formation|company registration|"
                 r"incorporat|corporate service|consult|advis|liquidat|zakat|\bpro services\b|management services|businessm[ae]n service|"
                 r"حساب|محاسب|تدقيق|مراجع|ضريب|" + NETWORKS, re.I)
# clear finance/setup wording: overrides Google's frequent mislabels (setup firms tagged travel_agency etc.)
STRONG = re.compile(r"account|audit|\btax|\bvat\b|book.?keep|chartered|\bcfo\b|business set-?up|company (?:formation|setup|registration)|"
                    r"incorporat|corporate service|liquidat|zakat|\bpro services\b|businessm[ae]n service|حساب|محاسب|تدقيق|ضريب|" + NETWORKS, re.I)
EXCLUDE_TYPES = {"bank", "atm", "insurance_agency", "real_estate_agency", "car_dealer", "car_rental", "restaurant", "cafe",
    "lodging", "hotel", "hospital", "doctor", "school", "university", "travel_agency", "store", "clothing_store", "electronics_store",
    "furniture_store", "supermarket", "grocery_store", "beauty_salon", "gym", "lawyer", "embassy", "local_government_office",
    "courier_service", "moving_company", "storage", "gas_station", "car_repair", "pharmacy", "dentist"}
EMIRATES = {"dubai": "Dubai", "abu dhabi": "Abu Dhabi", "sharjah": "Sharjah", "ajman": "Ajman", "umm al quwain": "Umm Al Quwain",
            "umm al-quwain": "Umm Al Quwain", "ras al khaimah": "Ras Al Khaimah", "ras al-khaimah": "Ras Al Khaimah", "fujairah": "Fujairah",
            # Google sometimes answers in Arabic despite languageCode=en
            "دبي": "Dubai", "أبو ظبي": "Abu Dhabi", "ابوظبي": "Abu Dhabi", "الشارقة": "Sharjah", "عجمان": "Ajman",
            "أم القيوين": "Umm Al Quwain", "رأس الخيمة": "Ras Al Khaimah", "الفجيرة": "Fujairah"}
CATS = [("Audit & assurance", r"audit|chartered|assurance|تدقيق|مراجع"), ("Accounting & bookkeeping", r"account|book.?keep|حساب|محاسب"),
        ("Tax & VAT", r"\btax|\bvat\b|zakat|ضريب"), ("CFO & advisory", r"\bcfo\b|financ|advis|consult"),
        ("Business setup", r"business set-?up|company formation|company registration|incorporat|corporate service|\bpro\b|businessm[ae]n service")]
GENERIC = re.compile(r"^(info|contact|admin|office|hello|enquir|inquir|sales|support|mail|accounts?|uae|dubai|team)\b", re.I)


def emirate(p):
    for c in p.get("addressComponents", []):
        if "administrative_area_level_1" in c.get("types", []):
            n = c.get("longText", "").lower()
            for k, v in EMIRATES.items():
                if k in n:
                    return v
    a = p.get("formattedAddress", "").lower()
    return next((v for k, v in EMIRATES.items() if k in a), "")


PLACEHOLDER = re.compile(r"^(you|your|yourname|name|john|johndoe|jane|example|user|test|email|someone)@|@(company|doe|mysite|yoursite|"
                         r"website|domainname|yourcompany|example|sentry)\.|@.*\.(js|css|png|jpe?g|svg|webp|gif)$|\.[a-z]{7,}$", re.I)


def sitedom(url):
    h = re.sub(r"^https?://", "", url or "").split("/")[0].lower()
    return h[4:] if h.startswith("www.") else h


AREA_EN = {"الخليج التجاري": "Business Bay", "المركز التجاري الأولي": "Trade Centre 1", "المركز التجاري الثانية": "Trade Centre 2",
    "بور سعيد": "Port Saeed", "الثنيه الخامسة": "Al Thanyah 5 (JLT)", "الثنيه الأولى": "Al Thanyah 1", "القرهود": "Al Garhoud",
    "الدانة": "Al Danah", "ند حصه": "Nadd Hessa", "الكرامة": "Al Karama", "عود ميثاء": "Oud Metha", "المنخول": "Al Mankhool",
    "الوصل": "Al Wasl", "برج خليفة": "Burj Khalifa", "هور العنز شرق": "Hor Al Anz East", "هور العنز": "Hor Al Anz",
    "النهدة الأولى": "Al Nahda 1", "مجمع دبي للاستثمار الأول": "Dubai Investments Park 1", "الصفوح 2": "Al Sufouh 2",
    "البرشاء الأولى": "Al Barsha 1", "المطينة": "Al Muteena", "النخيل": "Al Nakheel", "المرقبات": "Al Muraqqabat",
    "الرقعة الحمراء": "Al Riqa Al Hamra", "ورسان الأولى": "Warsan 1", "مصفح": "Musaffah", "تجارية مويلح": "Muwaileh Commercial",
    "مدينة محمد بن زايد": "Mohammed Bin Zayed City", "الحصن": "Al Hosn", "زعبيل الثانية": "Za'abeel 2", "ند الشبا 1": "Nad Al Sheba 1",
    "أم هرير الثانية": "Umm Hurair 2", "الرقة": "Al Rigga", "الخبيصي": "Al Khabisi", "الزاهية": "Al Zahiyah",
    "القوز الصناعية الثالثة": "Al Quoz Industrial 3", "السوق الكبير": "Al Souq Al Kabeer", "نايف": "Naif", "القصيص": "Al Qusais",
    "الغوير": "Al Ghuwair", "مطار دبي الدولي": "Dubai International Airport", "المنطقة الحرة": "Free Zone", "ضاحيةالمجاز": "Al Majaz",
    "آل نهيان": "Al Nahyan", "أبو هيل": "Abu Hail"}


def area(p):
    for want in ("sublocality_level_1", "neighborhood", "sublocality", "locality"):
        for c in p.get("addressComponents", []):
            if want in c.get("types", []):
                t = c.get("longText", "")
                return AREA_EN.get(t, t)
    return ""


def main():
    places = {}
    for line in open(os.path.join(D, "places_full.jsonl")):
        p = json.loads(line)
        places[p["id"]] = p
    hits = defaultdict(set)
    for line in open(os.path.join(D, "nodes.jsonl")):
        x = json.loads(line)
        for i in x["ids"]:
            hits[i].add(x["q"])
    sites = {}
    sp = os.path.join(D, "sites.jsonl")
    if os.path.exists(sp):
        for line in open(sp):
            try:
                s = json.loads(line)
            except json.JSONDecodeError:
                continue
            sites[s["id"]] = s
    # an address seen on >=3 different websites none of which is its own domain = theme placeholder or agent
    seen = defaultdict(set)
    for pid, s in sites.items():
        for e in s.get("emails", []):
            seen[e.lower()].add(sitedom((places.get(pid) or {}).get("websiteUri", "")))
    shared = {e for e, ds in seen.items() if len(ds) >= 3 and e.split("@")[1] not in ds}
    mxp = os.path.join(D, "mx.json")  # scrape_sites.py mx: domains that cannot receive mail
    mx = json.load(open(mxp)) if os.path.exists(mxp) else {}
    out, dropped = [], defaultdict(int)
    for pid, p in places.items():
        name = (p.get("displayName") or {}).get("text", "").strip()
        types = set(p.get("types", []))
        s = sites.get(pid) or {}
        site_txt = " ".join([s.get("title", ""), s.get("description", "")])
        if p.get("businessStatus") == "CLOSED_PERMANENTLY":
            dropped["closed"] += 1; continue
        em = emirate(p)
        if not em:
            dropped["outside UAE"] += 1; continue
        if types & EXCLUDE_TYPES and "accounting" not in types and not STRONG.search(name):
            dropped["unrelated type"] += 1; continue
        if "accounting" not in types and not FIN.search(name) and not FIN.search(site_txt) and not set(s.get("services", [])) & {"Accounting", "Audit", "VAT", "Bookkeeping", "Corporate tax"}:
            dropped["not finance"] += 1; continue
        blob = " ".join([name, site_txt, " ".join(s.get("services", []))])
        cats = [c for c, pat in CATS if re.search(pat, blob, re.I)]
        if "accounting" in types and "Accounting & bookkeeping" not in cats and "Audit & assurance" not in cats:
            cats.insert(0, "Accounting & bookkeeping")
        cats = cats or ["CFO & advisory"]
        emails = [e for e in s.get("emails", []) if e.lower() not in shared and not PLACEHOLDER.search(e) and mx.get(e.split("@")[1].lower(), True)]
        phones = [x for x in [p.get("internationalPhoneNumber", "")] if x] + [x for x in s.get("phones", []) if x.replace(" ", "") != p.get("internationalPhoneNumber", "").replace(" ", "")]
        named = [e for e in emails if not GENERIC.match(e)]
        rating, reviews = p.get("rating"), p.get("userRatingCount", 0) or 0
        offers_acct = bool(set(s.get("services", [])) & {"Accounting", "Bookkeeping", "Audit", "VAT", "Corporate tax"}) or "accounting" in types
        score = (20 if cats[0] in ("Audit & assurance", "Accounting & bookkeeping") else 8) + min(math.log10(reviews + 1) * 12, 36) \
            + ((rating or 0) - 3.5) * 6 * (reviews >= 5) + (12 if emails else 0) + (6 if p.get("websiteUri") else 0) \
            + (8 if s.get("networks") else 0) + (4 if s.get("approvedAuditor") else 0) + (4 if s.get("ftaAgent") else 0)
        rec = {"id": pid, "name": name, "emirate": em, "area": area(p), "address": p.get("formattedAddress", ""),
               "categories": cats, "offersAccounting": offers_acct, "googleType": (p.get("primaryTypeDisplayName") or {}).get("text", ""),
               "phone": phones[0] if phones else "", "phones": phones[:4], "emails": emails[:6], "namedEmails": named[:4],
               "whatsapp": s.get("whatsapp", []), "website": (p.get("websiteUri") or "").split("?")[0].rstrip("/"),
               "rating": rating, "reviews": reviews, "maps": p.get("googleMapsUri", ""), "status": p.get("businessStatus", ""),
               "hours": (p.get("regularOpeningHours") or {}).get("weekdayDescriptions", []),
               "site": {k: s.get(k) for k in ("title", "description", "about", "services", "freeZones", "approvedAuditor", "ftaAgent",
                                              "networks", "languages", "founded", "social")} if s.get("ok") else None,
               "socialOnly": s.get("social_only", ""), "foundBy": sorted(hits.get(pid, [])), "score": round(score, 1)}
        out.append(rec)
    out.sort(key=lambda r: -r["score"])
    os.makedirs(os.path.join(ROOT, "dashboard_uae"), exist_ok=True)
    with open(os.path.join(ROOT, "dashboard_uae", "uae_firms.json"), "w") as f:
        # U+FFFD (bad page encodings) and control chars break the artifact publish: drop them from every string
        bad = re.compile(r"[\ufffd\x00-\x08\x0b\x0c\x0e-\x1f]")
        f.write("[\n" + ",\n".join(bad.sub("", json.dumps(r, separators=(",", ":"), ensure_ascii=False)) for r in out) + "\n]\n")
    os.makedirs(os.path.join(ROOT, "data", "out"), exist_ok=True)
    with open(os.path.join(ROOT, "data", "out", "uae_firms.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["name", "emirate", "area", "categories", "phone", "other_phones", "emails", "whatsapp", "website", "rating",
                    "reviews", "address", "services", "free_zones", "networks", "fta_tax_agent", "maps"])
        for r in out:
            st = r["site"] or {}
            w.writerow([r["name"], r["emirate"], r["area"], "; ".join(r["categories"]), r["phone"], "; ".join(r["phones"][1:]),
                        "; ".join(r["emails"]), "; ".join(r["whatsapp"]), r["website"], r["rating"], r["reviews"], r["address"],
                        "; ".join(st.get("services") or []), "; ".join(st.get("freeZones") or []), "; ".join(st.get("networks") or []),
                        st.get("ftaAgent", ""), r["maps"]])
    n = len(out)
    by_em = defaultdict(int)
    for r in out:
        by_em[r["emirate"]] += 1
    print(f"{n:,} firms kept | dropped {dict(dropped)}")
    print(f"phone {sum(bool(r['phone']) for r in out):,} | email {sum(bool(r['emails']) for r in out):,} | website {sum(bool(r['website']) for r in out):,} "
          f"| whatsapp {sum(bool(r['whatsapp']) for r in out):,} | site scanned {sum(bool(r['site']) for r in out):,}")
    print("by emirate:", dict(sorted(by_em.items(), key=lambda kv: -kv[1])))


if __name__ == "__main__":
    main()
