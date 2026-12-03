"""Merge Steam curators + YouTube channels (+ site contacts) into dashboard_creators/creators.json and data/out/creators.csv.

Genres: curators by the Steam tags of the games they recommend; YouTube by keywords in recent upload titles,
description and the genre of the searches that found them. Market = US/English, Japan, China (from store list,
country and script).
"""
import csv, html, json, math, os, re, time
from collections import Counter, defaultdict

ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
D = os.path.join(ROOT, "data", "interim", "creators")
OUT = os.path.join(ROOT, "dashboard_creators")

GENRES = ["Roguelike", "Action", "Horror", "Cozy & casual", "Simulation & management", "Strategy", "Survival & crafting",
          "Puzzle", "Story & adventure", "RPG", "Multiplayer & co-op"]
TAG_GENRE = {
    "Roguelike": ["Roguelike", "Roguelite", "Action Roguelike", "Roguelike Deckbuilder", "Roguevania", "Bullet Heaven", "Traditional Roguelike"],
    "Action": ["Action", "Shooter", "Platformer", "Souls-like", "Hack and Slash", "Metroidvania", "Fighting", "Bullet Hell", "Beat 'em up",
               "Shoot 'Em Up", "Precision Platformer", "Character Action Game", "Boomer Shooter", "Twin Stick Shooter", "Arena Shooter"],
    "Horror": ["Horror", "Psychological Horror", "Survival Horror", "Lovecraftian", "Gore", "Thriller", "Supernatural", "Dark"],
    "Cozy & casual": ["Cozy", "Cute", "Relaxing", "Farming Sim", "Life Sim", "Casual", "Wholesome", "Family Friendly", "Idler", "Clicker"],
    "Simulation & management": ["Simulation", "Management", "City Builder", "Automation", "Base Building", "Colony Sim", "Resource Management",
                                "Building", "Economy", "Immersive Sim", "Job Simulator"],
    "Strategy": ["Strategy", "Turn-Based Strategy", "RTS", "4X", "Grand Strategy", "Tower Defense", "Card Game", "Deckbuilding", "Tactical",
                 "Turn-Based Tactics", "Wargame", "Real Time Tactics", "Card Battler", "Auto Battler"],
    "Survival & crafting": ["Survival", "Crafting", "Open World Survival Craft"],
    "Puzzle": ["Puzzle", "Logic", "Puzzle Platformer", "Hidden Object", "Escape Room", "Sokoban"],
    "Story & adventure": ["Story Rich", "Visual Novel", "Point & Click", "Walking Simulator", "Mystery", "Interactive Fiction",
                          "Narrative", "Choices Matter", "Detective", "Choose Your Own Adventure"],
    "RPG": ["RPG", "JRPG", "CRPG", "Action RPG", "Party-Based RPG", "Dungeon Crawler", "Turn-Based Combat", "Tactical RPG"],
    "Multiplayer & co-op": ["Co-op", "Online Co-Op", "Local Co-Op", "PvP", "Multiplayer", "Massively Multiplayer", "Party Game"],
}
TAG2G = {t: g for g, ts in TAG_GENRE.items() for t in ts}
KW_GENRE = {  # YouTube keyword cues (EN / JA / ZH)
    "Roguelike": r"rogue-?li[kt]e|deck-?build|survivors-?like|bullet heaven|ローグ|肉鸽|肉鴿|roguelike",
    "Action": r"metroidvania|soulslike|souls-like|platformer|shooter|hack and slash|boss fight|アクション|メトロイド|动作|動作|射击",
    "Horror": r"horror|scary|creepy|terrifying|ホラー|恐怖|怖い|驚悚|惊悚",
    "Cozy & casual": r"\bcozy|cosy|wholesome|relaxing|farming|life sim|cute game|まったり|癒し|牧場|休闲|治愈|療癒",
    "Simulation & management": r"simulat|management|city.?build|colony|factory|automation|tycoon|シミュレーション|経営|街づくり|模拟|模擬|经营|經營",
    "Strategy": r"strategy|tactics|\brts\b|\b4x\b|tower defen[cs]e|grand strategy|ストラテジー|戦略|タワーディフェンス|策略|戰略",
    "Survival & crafting": r"survival|crafting|サバイバル|クラフト|生存|建造",
    "Puzzle": r"puzzle|パズル|謎解き|解谜|解謎",
    "Story & adventure": r"story|narrative|visual novel|adventure|mystery|detective|walking sim|ノベル|アドベンチャー|物語|剧情|劇情|冒险|冒險|推理",
    "RPG": r"\brpg\b|jrpg|crpg|dungeon|ＲＰＧ|ロールプレイング|角色扮演",
    "Multiplayer & co-op": r"co-?op|multiplayer|with friends|協力|マルチ|联机|聯機|多人",
}
INDIE_KW = r"indie|インディー|独立游戏|獨立遊戲|独立遊戲|next fest|steam demo|体験版|hidden gem|新作"
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,10}")
JUNK = re.compile(r"\.(png|jpe?g|gif|svg|webp)$|example\.|sentry|wixpress|@(company|domain|email|yoursite)\.", re.I)
SOCIAL = {"youtube": r"(?:youtube\.com/(?:@|channel/|c/|user/)[^\s\"'<>?#,)]+|youtu\.be/[^\s\"'<>?#,)]+)", "twitch": r"twitch\.tv/[A-Za-z0-9_]+",
          "x": r"(?:twitter|x)\.com/[A-Za-z0-9_]{2,15}\b", "discord": r"discord(?:\.gg|app\.com/invite|\.com/invite)/[A-Za-z0-9-]+",
          "bilibili": r"(?:space\.)?bilibili\.com/[0-9A-Za-z/]+", "tiktok": r"tiktok\.com/@[A-Za-z0-9_.]+", "instagram": r"instagram\.com/[A-Za-z0-9_.]+",
          "facebook": r"facebook\.com/[A-Za-z0-9_.-]+", "nicovideo": r"nicovideo\.jp/user/\d+", "weibo": r"weibo\.com/[A-Za-z0-9_/]+",
          "linktree": r"(?:linktr\.ee|beacons\.ai|lit\.link|bio\.link|campsite\.bio)/[A-Za-z0-9_.-]+", "patreon": r"patreon\.com/[A-Za-z0-9_]+"}
NOT_SITE = re.compile(r"youtube|youtu\.be|twitch|twitter|x\.com|instagram|tiktok|facebook|discord|patreon|amzn|amazon|bit\.ly|steampowered|"
                      r"steamcommunity|reddit|bilibili|nicovideo|ko-fi|streamlabs|streamelements|spotify|apple\.com|google|gofundme|"
                      r"throne|merch|teespring|spreadshirt|fourthwall|humblebundle|g2a|instant-gaming|nordvpn|gamesplanet|fanatical|epicgames|"
                      r"linktr\.ee|beacons\.ai|lit\.link|bio\.link|campsite\.bio|t\.co/|goo\.gl|forms\.gle", re.I)
URL = re.compile(r"https?://[^\s\"'<>)\]]+")
EN_COUNTRIES = {"US", "GB", "CA", "AU", "NZ", "IE"}


def script(text):
    if re.search(r"[぀-ヿ]", text):
        return "ja"
    if len(re.findall(r"[一-鿿]", text)) >= 4:
        return "zh"
    if len(re.findall(r"[가-힯]", text)) >= 4:
        return "ko"
    return "latin"


def socials(text):
    out = {}
    for k, rx in SOCIAL.items():
        m = re.search(rx, text, re.I)
        if m:
            out[k] = "https://" + re.sub(r"^https?://(www\.)?", "", m.group(0))
    return out


def website_in(text):
    return next((u.rstrip(".,") for u in URL.findall(text or "") if not NOT_SITE.search(u)), "")


def emails_in(text):
    return list(dict.fromkeys(e.rstrip(".") for e in EMAIL.findall(text or "") if not JUNK.search(e)))


def shares(counter):
    tot = sum(counter.values())
    return {g: round(n / tot, 3) for g, n in counter.most_common() if n} if tot else {}


def top_genres(sh, n=3, floor=0.12):
    return [g for g, v in sorted(sh.items(), key=lambda x: -x[1]) if v >= floor][:n]


def load(name):
    p = os.path.join(D, name)
    return [json.loads(l) for l in open(p)] if os.path.exists(p) else []


def norm(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())


def app_genres(a):
    return {TAG2G[t] for t in a["tags"][:10] if t in TAG2G}


def lift_genres(frac, base, n=3):
    """Genres a curator over-indexes on: share of their picks >= 15% and >= 1.2x the average curator's share."""
    ranked = sorted(((g, v, v / base.get(g, 1)) for g, v in frac.items()), key=lambda x: -(x[1] * x[2]))
    picked = [g for g, v, l in ranked if v >= 0.15 and l >= 1.2][:n]
    return picked or [g for g, v, l in ranked if v >= 0.25][:1]


def curators(sites):
    apps = {a["appid"]: a for a in load("apps.jsonl")}
    det = {d["clanID"]: d for d in load("curator_detail.jsonl")}
    # baseline: average share of picks per genre over curators with >= 10 known picks
    fr_all = []
    for c in load("curators.jsonl"):
        picks = [apps[i] for i in (det.get(c["clanID"], {}).get("apps") or []) if i in apps]
        if len(picks) >= 10:
            gc = Counter(g for a in picks for g in app_genres(a))
            fr_all.append({g: n / len(picks) for g, n in gc.items()})
    base = {g: sum(f.get(g, 0) for f in fr_all) / max(1, len(fr_all)) for g in GENRES}
    out = []
    for c in load("curators.jsonl"):
        d = det.get(c["clanID"], {})
        picks = d.get("apps") or [r["appid"] for r in c.get("m_rgAppRecommendations", [])]
        gc, indie, own = Counter(), 0, 0
        for a in (apps.get(i) for i in picks):
            if not a:
                continue
            for g in app_genres(a):
                gc[g] += 1
            indie += "Indie" in a["tags"]
            if any(norm(c["name"])[:6] and norm(c["name"])[:6] in norm(p) for p in a["publishers"] + a["developers"]):
                own += 1
        known = sum(1 for i in picks if i in apps)
        desc = html.unescape(c.get("curator_description") or "")
        lists = c.get("lists", ["english"])
        sc = script(c["name"] + " " + desc)
        market = ("China" if {"schinese", "tchinese"} & set(lists) or sc == "zh" else "Japan" if "japanese" in lists or sc == "ja"
                  else "US / English" if sc == "latin" else "Other")
        lang = {"China": "zh-Hant" if "tchinese" in lists and "schinese" not in lists else "zh", "Japan": "ja", "US / English": "en"}.get(market, sc)
        link_text = " ".join(l["href"] + " " + l["text"] for l in d.get("links", []))
        soc = socials(desc + " " + link_text)
        site = next((l["href"] for l in d.get("links", []) if l["href"].startswith("http") and not re.search(
            r"steampowered|steamcommunity|youtube|youtu\.be|twitch|twitter|x\.com|discord|facebook|bilibili|instagram|tiktok|reddit", l["href"])), "")
        mails = emails_in(desc + " " + link_text)
        s = sites.get(site, {})
        mails += [e for e in s.get("emails", []) if e not in mails]
        for k, v in s.get("social", {}).items():
            soc.setdefault(k, v)
        kind = ("Publisher / developer" if known >= 4 and own / known >= 0.5 else
                "Press / outlet" if site and re.search(r"news|magazine|\.net$|gamer|press|4gamer|famitsu|spark|kotaku|ign|gamespot|polygon|eurogamer", site + " " + c["name"], re.I) and c["total_followers"] >= 5000
                else "Curator group")
        if soc.get("youtube") or soc.get("twitch") or soc.get("bilibili"):
            kind = "Creator (curator + channel)" if kind == "Curator group" else kind
        sh = {g: round(n / known, 3) for g, n in gc.most_common()} if known else {}
        out.append({"id": "steam:" + c["clanID"], "platform": "Steam curator", "name": html.unescape(c["name"]), "url": c["link"],
                    "followers": c["total_followers"], "market": market, "lang": lang, "country": "", "type": kind,
                    "genres": lift_genres(sh, base) if known >= 3 else [], "genreShares": sh, "indieShare": round(indie / known, 2) if known else None,
                    "reviews": c.get("total_reviews", 0), "lastActive": time.strftime("%Y-%m-%d", time.gmtime(c["last_curation_date"])) if c.get("last_curation_date") else "",
                    "description": desc[:700], "emails": mails[:5], "links": dict(soc, website=site) if site else soc,
                    "recent": [apps[i]["name"] for i in picks[:8] if i in apps], "curatorConnect": True,
                    "contactNote": "Steam Curator Connect (send a key from Steamworks)" + ("; email" if mails else "")})
    return out


def youtube(sites):
    hits = defaultdict(Counter)
    for s in load("yt_search.jsonl"):
        for h in s["hits"]:
            hits[h["channelId"]][s["genre"]] += 1
    recent = {r["id"]: r["videos"] for r in load("yt_recent.jsonl")}
    out = []
    for c in load("yt_channels.jsonl"):
        if c["subs"] < 1000 or c["id"] not in recent:
            continue
        if c["topics"] and not any("game" in t.lower() for t in c["topics"]):  # YouTube's own topic tags: not a gaming channel
            continue
        vids = recent[c["id"]]
        titles = " | ".join(v["title"] for v in vids)
        blob = " ".join([c["title"], c["description"], c["keywords"], titles])
        gc = Counter()
        for g, rx in KW_GENRE.items():
            gc[g] += len(re.findall(rx, titles, re.I)) * 2 + len(re.findall(rx, c["description"] + " " + c["keywords"], re.I))
        for g, n in hits[c["id"]].items():
            if g in KW_GENRE:
                gc[g] += 2 * n
        indie_hits = len(re.findall(INDIE_KW, blob, re.I)) + 2 * hits[c["id"]]["Indie general"]
        sc = script(c["title"] + " " + c["description"] + " " + titles)
        ctry = c["country"]
        market = ("Japan" if ctry == "JP" or sc == "ja" else "China" if ctry in ("CN", "TW", "HK", "MO") or sc == "zh"
                  else "US / English" if ctry in EN_COUNTRIES or (sc == "latin" and not ctry) else "Other")
        lang = {"Japan": "ja", "China": "zh", "US / English": "en"}.get(market, c["lang"] or sc)
        soc = socials(c["description"])
        if website_in(c["description"]):
            soc["website"] = website_in(c["description"])
        soc["youtube"] = "https://youtube.com/" + (c["handle"] if c["handle"].startswith("@") else "channel/" + c["id"])
        mails = emails_in(c["description"])
        for u in [soc.get("linktree"), soc.get("website")]:
            s = sites.get(u or "", {})
            mails += [e for e in s.get("emails", []) if e not in mails]
            for k, v in s.get("social", {}).items():
                soc.setdefault(k, v)
        last = max((v["date"] for v in vids), default="")
        avg_views = int(sum(v["views"] for v in vids) / len(vids)) if vids else 0
        sh = shares(gc)
        corp = re.search(r"\b(official|nintendo|playstation|xbox|ubisoft|bethesda|bandai namco|square enix|capcom|sega|devolver|annapurna|"
                         r"raw fury|team17|thq|paradox|epic games|steam|ign|gamespot)\b", c["title"], re.I)
        kind = "Publisher / developer" if corp and not re.search(r"\bign\b|gamespot", c["title"], re.I) else "Press / outlet" if corp else \
            "Streamer" if soc.get("twitch") or re.search(r"\blive\b|stream|配信|直播|実況", titles, re.I) else "YouTuber / reviewer"
        out.append({"id": "yt:" + c["id"], "platform": "YouTube", "name": c["title"], "url": soc["youtube"], "followers": c["subs"],
                    "market": market, "lang": lang, "country": ctry, "type": kind, "genres": top_genres(sh), "genreShares": sh,
                    "indieShare": round(min(1, indie_hits / max(1, len(vids))), 2), "reviews": c["videos"], "lastActive": last,
                    "avgViews": avg_views, "description": c["description"][:700], "emails": mails[:5], "links": soc,
                    "recent": [v["title"] for v in vids[:8]], "curatorConnect": False,
                    "contactNote": "email in channel description" if mails else "YouTube About page has a 'business email' button (sign-in + captcha)"})
    return out


def score(r):
    reach = math.log10(max(r["followers"], 1)) * 10                       # 1k -> 30, 100k -> 50, 1M -> 60
    indie = (r["indieShare"] or 0) * 25
    contact = 15 if r["emails"] else 6 if (r["links"].get("x") or r["links"].get("discord") or r.get("curatorConnect")) else 0
    market = 10 if r["market"] in ("US / English", "Japan", "China") else 0
    active = 10 if (r["lastActive"] or "") >= "2026-06-01" else 4 if (r["lastActive"] or "") >= "2025-12-01" else -10
    kind = -40 if r["type"] == "Publisher / developer" else 0
    sweet = 6 if 5_000 <= r["followers"] <= 500_000 else 0                # big enough to matter, small enough to answer
    return round(reach + indie + contact + market + active + kind + sweet, 1)


def main():
    sites = {s["url"]: s for s in load("sites.jsonl")}
    rows = curators(sites) + youtube(sites)
    bad = re.compile(r"[�\x00-\x08\x0b\x0c\x0e-\x1f]")
    for r in rows:
        r["score"] = score(r)
    rows.sort(key=lambda r: -r["score"])
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "creators.json"), "w") as f:
        f.write("[\n" + ",\n".join(bad.sub("", json.dumps(r, ensure_ascii=False, separators=(",", ":"))) for r in rows) + "\n]\n")
    os.makedirs(os.path.join(ROOT, "data", "out"), exist_ok=True)
    with open(os.path.join(ROOT, "data", "out", "creators.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["name", "platform", "type", "market", "lang", "followers", "genres", "indie_share", "emails", "x", "twitch", "youtube", "discord", "website", "url", "last_active", "score"])
        for r in rows:
            L = r["links"]
            w.writerow([r["name"], r["platform"], r["type"], r["market"], r["lang"], r["followers"], "; ".join(r["genres"]), r["indieShare"],
                        "; ".join(r["emails"]), L.get("x", ""), L.get("twitch", ""), L.get("youtube", ""), L.get("discord", ""), L.get("website", ""),
                        r["url"], r["lastActive"], r["score"]])
    c = Counter((r["platform"], r["market"]) for r in rows)
    print(f"{len(rows):,} creators | email {sum(bool(r['emails']) for r in rows):,} | X {sum('x' in r['links'] for r in rows):,} | "
          f"discord {sum('discord' in r['links'] for r in rows):,} | publishers flagged {sum(r['type'] == 'Publisher / developer' for r in rows)}")
    print(dict(c))
    print("by genre:", Counter(g for r in rows for g in r["genres"]).most_common())


if __name__ == "__main__":
    main()
