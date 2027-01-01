"""Merge Steam curators + YouTube channels (+ site contacts) into dashboard_creators/creators.json and data/out/creators.csv.

Genres: from the Steam tags of the games a creator covers (curator reviews; YouTube video titles/tags matched to
Steam game names in English, Japanese and Chinese), falling back to title/description keywords for YouTube.
A creator "covers" a genre when its share of their games is >= 15% and >= 1.2x the average curator's share.
Fit = how strongly they cover each of the user's four game types (horror, cozy, 2D platformer, board roguelike).
Rows for the same person on Steam and YouTube are merged (shared links, X handle, email or exact name).
"""
import csv, glob, html, json, math, os, re, statistics, time
from collections import Counter, defaultdict

ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
D = os.path.join(ROOT, "data", "interim", "creators")
OUT = os.path.join(ROOT, "dashboard_creators")

MY_GAMES = {"Horror": "Horror", "Cozy": "Cozy & casual", "2D platformer": "2D platformer", "Board roguelike": "Board & deck roguelike"}
GENRES = ["Horror", "Cozy & casual", "2D platformer", "Board & deck roguelike", "Roguelike", "Action", "Simulation & management", "Strategy",
          "Survival & crafting", "Puzzle", "Story & adventure", "RPG", "Multiplayer & co-op"]
TAG_GENRE = {
    "Roguelike": ["Roguelike", "Roguelite", "Action Roguelike", "Roguelike Deckbuilder", "Roguevania", "Bullet Heaven", "Traditional Roguelike"],
    "Action": ["Action", "Shooter", "Souls-like", "Hack and Slash", "Fighting", "Bullet Hell", "Beat 'em up", "Shoot 'Em Up",
               "Character Action Game", "Boomer Shooter", "Twin Stick Shooter", "Arena Shooter"],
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
PLATFORMER = {"Platformer", "2D Platformer", "Precision Platformer", "Puzzle Platformer", "Metroidvania"}
TWO_D = {"2D", "2D Platformer", "Pixel Graphics", "Side Scroller", "Metroidvania", "Precision Platformer", "Hand-drawn"}
ROGUE = {"Roguelike", "Roguelite", "Roguelike Deckbuilder", "Traditional Roguelike", "Action Roguelike"}
BOARDY = {"Board Game", "Tabletop", "Dice", "Card Game", "Deckbuilding", "Roguelike Deckbuilder", "Card Battler", "Chess"}
KW_GENRE = {  # YouTube keyword cues (EN / JA / ZH), used when too few videos match a Steam game
    "Roguelike": r"rogue-?li[kt]e|survivors-?like|bullet heaven|ローグ|肉鸽|肉鴿",
    "Action": r"soulslike|souls-like|shooter|hack and slash|boss fight|アクション|动作|動作|射击",
    "Horror": r"horror|scary game|creepy|ホラー|怖い(ゲーム|話)|恐怖(游戏|遊戲|ゲーム|游|遊|解谜|解謎|实况|實況)|驚悚|惊悚",
    "Cozy & casual": r"\bcozy|cosy|wholesome|relaxing|farming|life sim|cute game|まったり|癒し|牧場|休闲|治愈|療癒",
    "2D platformer": r"platformer|metroidvania|side-?scroll|2d action|プラットフォーマー|横スクロール|2Dアクション|メトロイド|平台跳跃|平台跳躍|横版|橫版",
    # roguelike context required: plain "card game" / "board game" / 卡牌 also match gacha card games and tabletop skits
    "Board & deck roguelike": r"deck-?build|(card|dice|board|deck)[ -]?(rogue|battler)|rogue[a-z]* (card|deck|dice|board)|slay the spire|balatro|デッキ構築|ローグライク.{0,8}(カード|デッキ|ボード|ダイス)|(カード|デッキ|ボード|ダイス).{0,8}ローグ|卡牌构筑|卡牌構築|(卡牌|骰子|桌游|桌遊).{0,6}(肉鸽|肉鴿|roguelike)|(肉鸽|肉鴿).{0,6}(卡牌|骰子|桌游|桌遊)",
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
PLATFORM_MAIL = re.compile(r"@(linktr\.ee|automattic\.com|wordpress\.com|furaffinity\.net|muckrack\.com|firstory\.me|xxxxxx\.com|"
                           r"mysite\.com|studio\.com)$|^(privacy\w*|legal|appeals|abuse|dmca|copyright|support-fanclub|no-?reply|sample|example)@", re.I)
JUNK = re.compile(r"\.(png|jpe?g|gif|svg|webp)$|example\.|sentry|wixpress|@(company|domain|email|yoursite)\.", re.I)
SOCIAL = {"youtube": r"(?:youtube\.com/(?:@|channel/|c/|user/)[^\s\"'<>?#,)]+|youtu\.be/[^\s\"'<>?#,)]+)", "twitch": r"twitch\.tv/[A-Za-z0-9_]+",
          "x": r"(?:twitter|x)\.com/[A-Za-z0-9_]{2,15}\b", "discord": r"discord(?:\.gg|app\.com/invite|\.com/invite)/[A-Za-z0-9-]+",
          "bilibili": r"(?:space\.)?bilibili\.com/[0-9A-Za-z/]+", "tiktok": r"tiktok\.com/@[A-Za-z0-9_.]+", "instagram": r"instagram\.com/[A-Za-z0-9_.]+",
          "facebook": r"facebook\.com/[A-Za-z0-9_.-]+", "nicovideo": r"nicovideo\.jp/user/\d+", "weibo": r"weibo\.com/[A-Za-z0-9_/]+",
          "linktree": r"(?:linktr\.ee|beacons\.ai|lit\.link|bio\.link|campsite\.bio|potofu\.me|profcard\.info|linkfly\.to|solo\.to|lnk\.bio|"
                       r"allmylinks\.com|linkin\.bio|taplink\.cc|bio\.site|msha\.ke|hoo\.be|komi\.io|linkr\.bio|tap\.bio|carrd\.co|"
                       r"[A-Za-z0-9-]+\.carrd\.co(?=/|\s|$))/?[A-Za-z0-9_.-]*", "patreon": r"patreon\.com/[A-Za-z0-9_]+"}
X_NOT_HANDLE = {"intent", "share", "home", "search", "i", "hashtag", "steam", "youtube", "twitch", "login", "signup", "users"}
NOT_SITE = re.compile(r"youtube|youtu\.be|twitch|twitter|x\.com|instagram|tiktok|facebook|discord|patreon|amzn|amazon|bit\.ly|steampowered|"
                      r"steamcommunity|reddit|bilibili|nicovideo|ko-fi|streamlabs|streamelements|spotify|apple\.com|google|gofundme|"
                      r"throne|merch|teespring|spreadshirt|fourthwall|humblebundle|g2a|instant-gaming|nordvpn|gamesplanet|fanatical|epicgames|"
                      r"linktr\.ee|beacons\.ai|lit\.link|bio\.link|campsite\.bio|t\.co/|goo\.gl|forms\.gle", re.I)
URL = re.compile(r"https?://[^\s\"'<>)\]]+")
EN_COUNTRIES = {"US", "GB", "CA", "AU", "NZ", "IE"}
# single words too common in video titles to count as a game name on their own (multi-word names are fine)
COMMON = set("""new game games play played playing review reviews part episode live update best top indie horror demo free steam gameplay walkthrough
ending boss final first last home inside journey limbo control prey escape survive survivor survivors hello world alone together friends night
day dark light dead alive death life love war space ocean island house school hospital forest city town village farm road train car zombie zombies
monster monsters ghost ghosts witch dungeon dungeons castle tower shadow shadows dream dreams echo echoes rain storm fire ice stone gold blood soul
souls hell heaven paradise eden origin origins legacy legend legends rise fall return reborn rebirth awakening exodus genesis odyssey quest hero
heroes king kings queen knight knights warrior warriors hunter hunters rogue roguelike roguelite cozy puzzle platformer simulator tycoon manager
builder craft crafting factory colony kingdom empire empires civilization frontier outpost haven refuge sanctuary silence silent quiet still stay
run jump fly drive fish fishing cook cooking chef cafe shop store market merchant trader pirate pirates ninja samurai robot robots alien aliens
planet planets star stars galaxy universe void abyss depths below beyond above under over trailer gaming gamer shorts short reaction challenge
minutes hours days years secret secrets mystery stream streams news tips guide build builds tier list early access release launch
action adventure survival sandbox simulation strategy rpg platform visual novel online offline remix pulse change status insane remedy
purgatory downfall standard procedures fantasy final deadlock anime music collection edition remastered definitive deluxe chapter season""".split())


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
        for m in re.finditer(rx, text, re.I):
            if k == "x" and m.group(0).split("/")[-1].lower() in X_NOT_HANDLE:
                continue
            out[k] = "https://" + re.sub(r"^https?://(www\.)?", "", m.group(0))
            break
    return out


def websites_in(text):
    return list(dict.fromkeys(u.rstrip(".,") for u in URL.findall(text or "") if not NOT_SITE.search(u)))


def website_in(text):
    return (websites_in(text) or [""])[0]


DESC_BIZ = re.compile(r"business|inquir|enquir|contact|sponsor|collab|partnership|お仕事|依頼|問い合わせ|連絡|商务|商務|合作|联系|聯絡|聯繫|邮箱|郵箱", re.I)
DESC_NOT_MINE = re.compile(r"provided|\bkeys?\b|publisher|developer|\bdevs?\b|press ?kit|wishlist|steam|提供|発売|開発|开发|发行|發行", re.I)


def desc_footer(d):
    """(lines repeated across most of a channel's latest video descriptions, business-contact lines) from yt_descs.jsonl:
    a creator's own email/socials sit in a footer they paste under every video; one-off lines are often the featured game's."""
    if not d:
        return "", ""
    need = max(2, (d["n"] + 1) // 2)
    foot = "\n".join(l for l, n in d["lines"] if n >= need)
    biz = "\n".join(l for l, n in d["lines"] if n < need and DESC_BIZ.search(l) and not DESC_NOT_MINE.search(l))
    return foot, biz


OBFUSCATED = [(re.compile(r"\\u0040|\\x40", re.I), "@"), (re.compile(r"\\u00[0-9a-f]{2}|\\[nrt]", re.I), " "),  # JSON-escaped page text
              (re.compile(r"＠|\s*[\[(（【<]\s*(?:at|アット|@|＠)\s*[\])）】>]\s*", re.I), "@"),
              (re.compile(r"\s*[\[(（【<]\s*(?:dot|ドット)\s*[\])）】>]\s*", re.I), "."),
              (re.compile(r"(?<=[A-Za-z0-9._%+-])\s?[★☆◆◇●○■□]\s?(?=[A-Za-z0-9-]+\.[A-Za-z]{2,})"), "@"),  # "name★gmail.com (★を@に)"
              (re.compile(r"\b([A-Za-z0-9._%+-]{3,}) at ([A-Za-z0-9-]+) dot (com|net|org|jp|co|tv|gg|io|me)\b", re.I), r"\1@\2.\3"),
              # "name @ gmail . com", "name at gmail.com", "nameあっと（@）yahoo.co.jp": only before a known free-mail host
              (re.compile(r"あっと\s*(?=@)"), ""),
              (re.compile(r"(?<=[A-Za-z0-9._%+-])(?:\s+at\s+|\s*あっと\s*|\s*@\s*)(?=(?:g?mail|yahoo|outlook|hotmail|icloud|proton(?:mail)?|qq|163|live)\b)", re.I), "@"),
              (re.compile(r"(@(?:gmail|yahoo|outlook|hotmail|icloud|protonmail|proton))\s*(?:\.|\bdot\b)\s*(?=(?:com|me|co|jp|ne)\b)", re.I), r"\1.")]


def emails_in(text):
    text = text or ""
    for rx, rep in OBFUSCATED:
        text = rx.sub(rep, text)
    return list(dict.fromkeys(e.rstrip(".") for e in EMAIL.findall(text) if not JUNK.search(e)))


def load(name):
    p = os.path.join(D, name)
    return [json.loads(l) for l in open(p)] if os.path.exists(p) else []


def norm(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())


def tag_genres(tags):
    """Genre buckets for one game from its Steam tag names (most-voted first)."""
    top = tags[:12]
    gs = {TAG2G[t] for t in top[:10] if t in TAG2G}
    st = set(top)
    if st & PLATFORMER and st & TWO_D:
        gs.add("2D platformer")
    if st & ROGUE and st & BOARDY:
        gs.add("Board & deck roguelike")
    return gs


def genre_profile(games):
    """games: list of tag-name lists. Returns fraction of games per genre."""
    if not games:
        return {}
    gc = Counter(g for t in games for g in tag_genres(t))
    return {g: round(n / len(games), 3) for g, n in gc.most_common()}


def lift_genres(frac, base, n=3):
    ranked = sorted(((g, v, v / max(base.get(g, 0.01), 0.01)) for g, v in frac.items()), key=lambda x: -(x[1] * x[2]))
    picked = [g for g, v, l in ranked if v >= 0.15 and l >= 1.2][:n]
    return picked or [g for g, v, l in ranked if v >= 0.25][:1]


def fit_scores(frac, base, keyword=False, n=10):
    """0-100 per user game: 100 = that genre is >= 30% of their games and >= 3x the average curator's share
    (keyword profiles: 40% of genre cues). Fewer than 10 games scales the score down."""
    out, shrink = {}, min(1, n / 10)
    for label, g in MY_GAMES.items():
        v = frac.get(g, 0)
        out[label] = min(100, round(100 * v / 0.4 * shrink)) if keyword else min(100, round(100 * v / max(3 * base.get(g, 0.05), 0.30) * shrink))
    return out


# ---------- game-name matching for YouTube titles ----------
def name_index():
    idx = {}
    apps = {a["appid"]: a for a in load("apps.jsonl")}
    loc = {r["appid"]: r for r in load("app_names.jsonl")}

    def key(s):
        s = html.unescape(s).lower()
        s = re.sub(r"[™®©《》「」『』【】]", " ", s)
        return re.sub(r"\s+", " ", re.sub(r"[^\w぀-ヿ一-鿿]+", " ", s)).strip()

    for aid, a in apps.items():
        names = [a["name"]] + [loc.get(aid, {}).get(k) for k in ("ja", "zh", "zht")]
        for n in filter(None, names):
            pre = re.split(r"\s*[:\-–—]\s+", n)[0]
            for variant in {n, pre if len([w for w in key(pre).split() if w not in COMMON]) >= 2 else n}:
                k = key(variant)
                cjk = len(re.findall(r"[぀-ヿ一-鿿]", k))
                words = k.split()
                ok = (cjk >= 3) or (len(words) >= 2 and len(k) >= 6) or (len(words) == 1 and len(k) >= 5 and k not in COMMON)
                if ok and not all(w in COMMON or w in ("the", "a", "of", "and") for w in words):
                    idx.setdefault(k, (aid, len(words) == 1 and not cjk))
    return idx, apps, key


def match_games(videos, idx, key):
    """Steam app ids mentioned in each video's title or tags (n-gram lookup; CJK by bracketed/split segments)."""
    found = []
    for v in videos:
        hits = set()
        for t in v.get("tags", []):  # a whole video tag equal to a game name is strong evidence, even for one-word names
            k = key(t)
            if k in idx:
                hits.add(idx[k][0])
        title = v["title"]
        bracketed = re.findall(r"[【「『\[《]([^】」』\]》]{2,40})[】」』\]》]", title)
        for seg in bracketed + re.split(r"[|｜/／:：\-–—!！?？#＃()（）【】「」『』\[\]]+", title):
            k = key(seg)
            if k in idx and (not idx[k][1] or seg in bracketed):
                hits.add(idx[k][0])
            w = k.split()
            for n in range(min(6, len(w)), 1, -1):  # 2+ word names anywhere in the title
                for i in range(len(w) - n + 1):
                    g = " ".join(w[i:i + n])
                    if g in idx:
                        hits.add(idx[g][0])
        found.append(hits)
    return found


# ---------- sources ----------
def curators(sites, base_out):
    apps = {a["appid"]: a for a in load("apps.jsonl")}
    tagname = {int(k): v for k, v in json.load(open(os.path.join(D, "tags.json"))).items()} if os.path.exists(os.path.join(D, "tags.json")) else {}
    det = {d["clanID"]: d for d in load("curator_detail.jsonl")}
    hist = {h["clanID"]: h["reviews"] for h in load("curator_history.jsonl")}
    games_of = {}
    for c in load("curators.jsonl"):
        cid = c["clanID"]
        if hist.get(cid):
            games_of[cid] = [[tagname.get(t, "") for t in r["tags"]] for r in hist[cid]]
        else:
            picks = det.get(cid, {}).get("apps") or [r["appid"] for r in c.get("m_rgAppRecommendations", [])]
            games_of[cid] = [apps[i]["tags"] for i in picks if i in apps]
    profs = [genre_profile(g) for g in games_of.values() if len(g) >= 10]
    base = {g: sum(p.get(g, 0) for p in profs) / max(1, len(profs)) for g in GENRES}
    base_out.update(base)
    today = time.strftime("%Y-%m-%d")
    year_ago = time.strftime("%Y-%m-%d", time.gmtime(time.time() - 365 * 86400))
    out = []
    for c in load("curators.jsonl"):
        cid, d, rv = c["clanID"], det.get(c["clanID"], {}), hist.get(c["clanID"], [])
        games = games_of[cid]
        picks = [r["app"] for r in rv] or d.get("apps") or [r["appid"] for r in c.get("m_rgAppRecommendations", [])]
        indie = sum("Indie" in t for t in games)
        own = sum(1 for i in picks[:50] if i in apps and norm(c["name"])[:6] and any(norm(c["name"])[:6] in norm(p) for p in apps[i]["publishers"] + apps[i]["developers"]))
        known_pub = sum(1 for i in picks[:50] if i in apps)
        desc = html.unescape(c.get("curator_description") or "")
        lists = c.get("lists", ["english"])
        sc = script(c["name"] + " " + desc)
        market = ("China" if {"schinese", "tchinese"} & set(lists) or sc == "zh" else "Japan" if "japanese" in lists or sc == "ja"
                  else "US / English" if sc == "latin" else "Other")
        lang = {"China": "zh-Hant" if "tchinese" in lists and "schinese" not in lists else "zh", "Japan": "ja", "US / English": "en"}.get(market, sc)
        link_text = " ".join(l["href"] + " " + l["text"] for l in d.get("links", []))
        soc = socials(desc + " " + link_text)
        site = next((l["href"] for l in d.get("links", []) if l["href"].startswith("http") and not NOT_SITE.search(l["href"])), "")
        mails = emails_in(desc + " " + link_text)
        s = sites.get(site, {})
        mails += [e for e in s.get("emails", []) if e not in mails]
        for k, v in s.get("social", {}).items():
            soc.setdefault(k, v)
        kind = ("Publisher / developer" if known_pub >= 4 and own / known_pub >= 0.5 else
                "Press / outlet" if site and re.search(r"news|magazine|\.net$|gamer|press|4gamer|famitsu|spark|kotaku|ign|gamespot|polygon|eurogamer", site + " " + c["name"], re.I) and c["total_followers"] >= 5000
                else "Curator group")
        frac = genre_profile(games)
        habits = {}
        if rv:
            yr = [r for r in rv if r["date"] >= year_ago]
            habits = {"reviewsPerMonth": round(len(yr) / 12, 1) if len(rv) < 200 or (rv[-1]["date"] or today) <= year_ago else
                      round(len(rv) / max(1, (time.mktime(time.strptime(today, "%Y-%m-%d")) - time.mktime(time.strptime(rv[-1]["date"] or today, "%Y-%m-%d"))) / (30.4 * 86400)), 1),
                      "freeShare": round(sum(r["free"] for r in rv) / len(rv), 2),
                      "recommendRate": round(sum(r["state"] == "recommended" for r in rv) / len(rv), 2),
                      "earlyAccessShare": round(sum("Early Access" in t for t in games) / len(games), 2) if games else 0,
                      "reviewsChecked": len(rv), "lastReview": max((r["date"] for r in rv), default="")}
        last = habits.get("lastReview") or (time.strftime("%Y-%m-%d", time.gmtime(c["last_curation_date"])) if c.get("last_curation_date") else "")
        names = [apps[i]["name"] for i in picks if i in apps]
        out.append({"id": "steam:" + cid, "platform": "Steam curator", "name": html.unescape(c["name"]), "url": c["link"],
                    "followers": c["total_followers"], "market": market, "lang": lang, "country": "", "type": kind,
                    "genres": lift_genres(frac, base) if len(games) >= 3 else [], "genreShares": frac,
                    "fit": fit_scores(frac, base, n=len(games)) if len(games) >= 3 else {}, "indieShare": round(indie / len(games), 2) if games else None,
                    "reviews": c.get("total_reviews", 0), "lastActive": last, "habits": habits,
                    "sampleReviews": [{"game": apps[r["app"]]["name"] if r["app"] in apps else "", "text": r["text"]} for r in rv[:3] if r["text"]],
                    "description": desc[:700], "emails": mails[:5], "links": dict(soc, website=site) if site else soc,
                    "recent": list(dict.fromkeys(names))[:10], "curatorConnect": True,
                    "contactNote": "Steam Curator Connect (send a key from Steamworks)" + ("; email" if mails else "")})
    return out


def youtube(sites, base):
    hits = defaultdict(Counter)
    for s in load("yt_search.jsonl"):
        for h in s["hits"]:
            hits[h["channelId"]][s["genre"]] += 1
    recent = {r["id"]: r["videos"] for r in load("yt_recent.jsonl")}
    vstats = {r["id"]: r["videos"] for r in load("yt_videos.jsonl")}
    descs = {r["id"]: r for r in load("yt_descs.jsonl")}
    idx, apps, key = name_index()
    out = []
    for c in load("yt_channels.jsonl"):
        if c["subs"] < 1000 or (c["id"] not in recent and c["id"] not in vstats):
            continue
        if c["topics"] and not any("game" in t.lower() for t in c["topics"]):  # YouTube's own topic tags: not a gaming channel
            continue
        vids = vstats.get(c["id"]) or recent.get(c["id"], [])
        titles = " | ".join(v["title"] for v in vids)
        # games covered: Steam names in titles/tags
        per_video = match_games(vids, idx, key)
        game_ids = list(dict.fromkeys(a for h in per_video for a in sorted(h)))
        matched = [apps[a]["tags"] for a in game_ids if a in apps]
        if len(matched) >= 4:
            frac, from_games = genre_profile(matched), True
            indie_share = round(sum("Indie" in t for t in matched) / len(matched), 2)
        else:
            gc = Counter()
            for g, rx in KW_GENRE.items():
                gc[g] += len(re.findall(rx, titles, re.I)) * 2 + len(re.findall(rx, c["description"] + " " + c["keywords"], re.I))
            for g, n in hits[c["id"]].items():
                if gc.get(g):  # a search hit only counts when the channel's own text also mentions the genre
                    gc[g] += 2 * n
            tot = sum(gc.values())
            frac, from_games = ({g: round(n / tot, 3) for g, n in gc.most_common() if n} if tot else {}), False
            blob = " ".join([c["title"], c["description"], c["keywords"], titles])
            indie_share = round(min(1, (len(re.findall(INDIE_KW, blob, re.I)) + 2 * hits[c["id"]]["Indie general"]) / max(1, len(vids))), 2)
        sc = script(c["title"] + " " + c["description"] + " " + titles)
        ctry = c["country"]
        market = ("Japan" if ctry == "JP" or sc == "ja" else "China" if ctry in ("CN", "TW", "HK", "MO") or sc == "zh"
                  else "US / English" if ctry in EN_COUNTRIES or (sc == "latin" and not ctry) else "Other")
        lang = {"Japan": "ja", "China": "zh", "US / English": "en"}.get(market, c["lang"] or sc)
        foot, biz = desc_footer(descs.get(c["id"]))
        soc = socials(c["description"])
        for k, v in socials(foot).items():
            soc.setdefault(k, v)
        sites_here = websites_in(c["description"])[:3]
        if sites_here:
            soc["website"] = sites_here[0]
        soc["youtube"] = "https://youtube.com/" + (c["handle"] if c["handle"].startswith("@") else "channel/" + c["id"])
        mails = emails_in(c["description"])
        mails += [e for e in emails_in(foot + "\n" + biz) if e not in mails]
        for u in [soc.get("linktree")] + sites_here:
            s = sites.get(u or "", {})
            mails += [e for e in s.get("emails", []) if e not in mails]
            for k, v in s.get("social", {}).items():
                soc.setdefault(k, v)
        stats = {}
        if c["id"] in vstats and vids:
            longs = [v for v in vids if not v.get("live") and v["dur"] > 180]
            pool = longs or vids
            views = [v["views"] for v in pool]
            eng = [(v["likes"] + v["comments"]) / v["views"] for v in pool if v["views"] >= 100]
            dates = sorted(v["date"] for v in vids if v["date"])
            span = max(7, (time.mktime(time.strptime(dates[-1], "%Y-%m-%d")) - time.mktime(time.strptime(dates[0], "%Y-%m-%d"))) / 86400) if dates else 30
            stats = {"medianViews": int(statistics.median(views)) if views else 0, "engagement": round(statistics.median(eng), 4) if eng else None,
                     "uploadsPerMonth": round(len(dates) / (span / 30.4), 1), "shortsShare": round(sum(0 < v["dur"] <= 180 for v in vids) / len(vids), 2),
                     "liveShare": round(sum(bool(v.get("live")) or v["dur"] > 3 * 3600 for v in vids) / len(vids), 2),
                     "paidShare": round(sum(v.get("paid", False) for v in vids) / len(vids), 2), "videosChecked": len(vids)}
        last = max((v["date"] for v in vids), default="")
        corp = re.search(r"\b(official|nintendo|playstation|xbox|ubisoft|bethesda|bandai namco|square enix|capcom|sega|devolver|annapurna|"
                         r"raw fury|team17|thq|paradox|epic games|steam|ign|gamespot|pok[eé]mon|pokemon)\b|官方|公式|オフィシャル", c["title"], re.I)
        streamy = soc.get("twitch") or stats.get("liveShare", 0) >= 0.2 or re.search(r"\blive\b|stream|配信|直播", titles, re.I)
        kind = ("Publisher / developer" if corp and not re.search(r"\bign\b|gamespot", c["title"], re.I) else "Press / outlet" if corp
                else "Streamer" if streamy else "YouTuber / reviewer")
        out.append({"id": "yt:" + c["id"], "platform": "YouTube", "name": c["title"], "url": soc["youtube"], "followers": c["subs"],
                    "market": market, "lang": lang, "country": ctry, "type": kind,
                    "genres": (lift_genres(frac, base) if from_games else [g for g, v in sorted(frac.items(), key=lambda x: -x[1]) if v >= 0.12][:3]),
                    "genreShares": frac, "genresFrom": "games covered" if from_games else "keywords", "fit": fit_scores(frac, base, keyword=not from_games, n=len(matched) if from_games else 10),
                    "indieShare": indie_share, "reviews": c["videos"], "lastActive": last, "stats": stats,
                    "avgViews": stats.get("medianViews") or (int(sum(v.get("views", 0) for v in vids) / len(vids)) if vids else 0),
                    "description": c["description"][:700], "emails": mails[:5], "links": soc,
                    "recent": [v["title"] for v in vids[:8]], "gamesCovered": [apps[a]["name"] for a in game_ids[:12] if a in apps],
                    "curatorConnect": False,
                    "contactNote": "email in channel description or website" if mails else "YouTube About page has a 'business email' button (sign-in + captcha)"})
    return out


# ---------- one row per person ----------
def merge(rows):
    parent = list(range(len(rows)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]; i = parent[i]
        return i

    def union(i, j):
        a, b = find(i), find(j)
        if a != b:
            parent[b] = a

    by_key = defaultdict(list)
    for i, r in enumerate(rows):
        L = r["links"]
        if r["platform"] == "YouTube":
            by_key["yt:" + r["id"][3:]].append(i)
            by_key["yth:" + r["url"].rsplit("/", 1)[-1].lower()].append(i)
        elif L.get("youtube"):
            tail = L["youtube"].rstrip("/").rsplit("/", 1)[-1]
            by_key[("yt:" if tail.startswith("UC") else "yth:") + (tail if tail.startswith("UC") else tail.lower())].append(i)
        n_name = norm(r["name"])
        like = lambda h: len(norm(h)) >= 4 and (norm(h) in n_name or (len(n_name) >= 4 and n_name in norm(h)))
        if L.get("x") and like(L["x"].rsplit("/", 1)[-1]):
            by_key["x:" + L["x"].rsplit("/", 1)[-1].lower()].append(i)
        for e in r["emails"]:
            if like(e.split("@")[0]):
                by_key["e:" + e.lower()].append(i)
        n = norm(r["name"])
        if len(n) >= 6:
            by_key["n:" + n].append(i)
        tw = re.search(r"twitch\.tv/([A-Za-z0-9_]{3,})", r["url"] if r["platform"] == "Twitch" else L.get("twitch", ""))
        if tw:
            by_key["tw:" + tw.group(1).lower()].append(i)
        m = re.search(r"store\.steampowered\.com/curator/(\d+)", r.get("description", ""))
        if m and r["platform"] == "YouTube":
            by_key["steam:" + m.group(1)].append(i)
        if r["platform"] == "Steam curator":
            by_key["steam:" + r["id"][6:]].append(i)
    for k, ids in by_key.items():
        if k.startswith("n:") and len({rows[i]["platform"] for i in ids}) < 2:
            continue  # exact-name links only across platforms
        if len(ids) > 4:
            continue  # shared agency email/handle: not one person
        for j in ids[1:]:
            union(ids[0], j)
    groups = defaultdict(list)
    for i in range(len(rows)):
        groups[find(i)].append(rows[i])
    out = []
    for g in groups.values():
        if len(g) == 1:
            r = g[0]
            r["profiles"] = [{"platform": r["platform"], "name": r["name"], "url": r["url"], "followers": r["followers"]}]
            out.append(r); continue
        g.sort(key=lambda r: (r["platform"] != "YouTube", -r["followers"]))
        p = dict(g[0])
        p["profiles"] = [{"platform": r["platform"], "name": r["name"], "url": r["url"], "followers": r["followers"]} for r in g]
        p["platform"] = " + ".join(sorted({r["platform"] for r in g}, key=lambda x: (x != "YouTube", x)))
        p["emails"] = list(dict.fromkeys(e for r in g for e in r["emails"]))[:6]
        p["links"] = {k: v for r in reversed(g) for k, v in r["links"].items()}
        p["curatorConnect"] = any(r.get("curatorConnect") for r in g)
        p["mergedIds"] = [r["id"] for r in g]
        cur = next((r for r in g if r["platform"] == "Steam curator"), None)
        if cur:
            p["habits"] = cur.get("habits", {})
            p["sampleReviews"] = cur.get("sampleReviews", [])
            p["curatorFollowers"] = cur["followers"]
            if not p.get("genres"):
                p["genres"], p["genreShares"], p["fit"] = cur["genres"], cur["genreShares"], cur["fit"]
            p["fit"] = {k: max(v, cur.get("fit", {}).get(k, 0)) for k, v in (p.get("fit") or {}).items()} or cur.get("fit", {})
        p["fit"] = {k: max((r.get("fit") or {}).get(k, 0) for r in g) for k in MY_GAMES}  # best evidence from any profile
        if not p.get("genres"):
            p["genres"] = next((r["genres"] for r in g if r.get("genres")), [])
        p["followers"] = max(r["followers"] for r in g)
        p["lastActive"] = max(r["lastActive"] or "" for r in g)
        if p["type"] in ("YouTuber / reviewer", "Streamer", "Curator group") and cur:
            p["type"] = p["type"] + " + curator" if p["type"] != "Curator group" else p["type"]
        out.append(p)
    return out


def score(r):
    reach = math.log10(max(r["followers"], 1)) * 10                       # 1k -> 30, 100k -> 50, 1M -> 60
    indie = (r["indieShare"] or 0) * 20
    contact = 15 if r["emails"] else 6 if (r["links"].get("x") or r["links"].get("discord") or r.get("curatorConnect")) else 0
    market = 10 if r["market"] in ("US / English", "Japan", "China") else 0
    active = 10 if (r["lastActive"] or "") >= "2026-06-01" else 4 if (r["lastActive"] or "") >= "2025-12-01" else -10
    kind = -40 if r["type"] == "Publisher / developer" else 0
    sweet = 6 if 5_000 <= r["followers"] <= 500_000 else 0                # big enough to matter, small enough to answer
    fit = max((r.get("fit") or {}).values(), default=0) * 0.2               # up to +20 for covering one of the user's genres
    keys = 4 if (r.get("habits") or {}).get("freeShare", 0) >= 0.3 else 0  # curator often reviews keys they were sent
    return round(reach + indie + contact + market + active + kind + sweet + fit + keys, 1)


EXTRA_GENRE = {"horror": "Horror", "cozy": "Cozy", "2d platformer": "2D platformer", "board roguelike": "Board roguelike"}
EXTRA_MARKET = {"US": "US / English", "JP": "Japan", "CN": "China"}
EXTRA_TYPE = {"Podcast": "Podcast", "Press": "Press / outlet", "Blog": "Blog / writer", "Twitch": "Streamer", "Wikidata": "Press / outlet",
              "OPENREC": "Streamer", "TwitCasting": "Streamer"}


def extra_rows():
    xd = os.path.join(D, "extra")
    for fn in sorted(os.listdir(xd)) if os.path.isdir(xd) else []:
        if fn.endswith(".jsonl"):
            for line in open(os.path.join(xd, fn)):
                try:
                    x = json.loads(line)
                except json.JSONDecodeError:
                    continue
                x["_file"] = fn
                yield x


def extra(rows, mx, sites=None):
    """Rows from free extra sources (data/interim/creators/extra/*.jsonl: podcasts, Bluesky, indie press), one JSON per line.

    A row marked existing / matches=<id> only adds its email and links to that creator; the rest become new rows, which
    merge() then joins to known people by YouTube/X/email/name like any other row."""
    by_id = {r["id"]: r for r in rows}
    by_url = {r["url"].lower().rstrip("/"): r for r in rows if r.get("url")}
    new, seen = [], set()
    for x in extra_rows():
        fn = x["_file"]
        emails = [e.lower() for e in ([x.get("email")] if isinstance(x.get("email"), str) else x.get("email") or []) if e and "@" in e
                  and mx.get(e.split("@")[1].lower(), True)]
        links = {("nicovideo" if k == "niconico" else k): v for k, v in (x.get("links") or {}).items()
                 if isinstance(v, str) and v.startswith("http") and k != "mastodon"}  # mastodon dropped (robots.txt)
        for u in (links.get("website"), links.get("linktree")):  # contacts.py scan of the row's own site / link-in-bio
            s = (sites or {}).get(u or "", {})
            emails += [e for e in s.get("emails", []) if e not in emails and mx.get(e.split("@")[1].lower(), True)]
            for k, v in s.get("social", {}).items():
                links.setdefault(k, v)
        hit = by_id.get(x.get("matches") or "") or by_url.get((x.get("url") or "").lower().rstrip("/"))
        if hit:
            hit["emails"] = list(dict.fromkeys(hit["emails"] + emails))
            for k, v in links.items():
                hit["links"].setdefault(k, v)
            continue
        if x.get("existing") or not x.get("name") or not x.get("id") or x["id"] in seen:
            continue
        seen.add(x["id"])
        plat = x.get("platform") or fn[:-6].title()
        genres = [EXTRA_GENRE[g.lower()] for g in x.get("genres") or [] if g.lower() in EXTRA_GENRE]
        desc = (x.get("description") or "")[:300]
        kind = EXTRA_TYPE.get(plat) or ("Streamer" if re.search(r"stream|twitch|live|配信|直播", desc, re.I) else "YouTuber / reviewer")
        new.append({"id": x["id"], "platform": plat, "name": x["name"], "url": x.get("url") or "", "followers": x.get("followers") or 0,
                    "market": EXTRA_MARKET.get(x.get("market"), "Other"), "lang": x.get("language") or "", "country": "",
                    "type": kind, "genres": [MY_GAMES[g] for g in genres], "genreShares": {}, "genresFrom": "keywords",
                    "fit": {k: (60 if k in genres else 0) for k in MY_GAMES}, "indieShare": None, "reviews": 0,
                    "lastActive": x.get("last_active") or "", "stats": {}, "avgViews": None, "description": desc, "emails": emails[:6],
                    "links": links, "recent": [], "gamesCovered": [], "curatorConnect": False,
                    "contactNote": "email from " + plat.lower() if emails else "", "source": x.get("source", ""), "mergedIds": [x["id"]]})
    print(f"extra sources: {len(new):,} new rows ({sum(bool(r['emails']) for r in new):,} with email)", flush=True)
    return new


def main(write=True):
    sites = {s["url"]: s for s in load("sites.jsonl")}
    mx = json.load(open(os.path.join(D, "mx.json"))) if os.path.exists(os.path.join(D, "mx.json")) else {}
    base = {}
    rows = curators(sites, base)
    rows += youtube(sites, base)
    # a social link on 4+ unrelated rows is a sponsor, editor or network (often from video-description footers), not the creator
    lk = lambda k, v: (k, v.lower().rstrip("/").replace("twitter.com", "x.com"))
    shared = Counter(lk(k, v) for r in rows for k, v in r["links"].items() if k in ("x", "instagram", "tiktok", "twitch", "discord"))
    for r in rows:
        r["emails"] = [e for e in r["emails"] if mx.get(e.split("@")[1].lower(), True)]
        r["links"] = {k: v for k, v in r["links"].items() if shared.get(lk(k, v), 0) < 4}
    rows += extra(rows, mx, sites)
    # twitch.py bios: public channel-page bio of every linked streamer (extra-source rows included)
    bios = {b["login"]: b for b in load("twitch_bios.jsonl")}
    for r in rows:
        m = re.search(r"twitch\.tv/([A-Za-z0-9_]+)", r["links"].get("twitch", ""))
        b = bios.get(m.group(1).lower()) if m else None
        if b:
            r["emails"] = list(dict.fromkeys(r["emails"] + [e for e in b["emails"] if mx.get(e.split("@")[1].lower(), True)]))
            for k, v in b["social"].items():
                r["links"].setdefault(k, v)
            if not r.get("description") and b.get("bio"):
                r["description"] = b["bio"][:300]
    rows = merge(rows)
    for r in rows:  # platform / boilerplate inboxes picked up from link-in-bio pages, site footers and host pages
        r["emails"] = [e for e in r["emails"] if not PLATFORM_MAIL.search(e)]
    if not write:
        return rows
    bad = re.compile(r"[�\x00-\x08\x0b\x0c\x0e-\x1f]")
    for r in rows:
        r["score"] = score(r)
    rows.sort(key=lambda r: -r["score"])
    os.makedirs(OUT, exist_ok=True)
    # three files: artifact files are capped at 16 MB (Steam curators / YouTube + merged / other platforms from extra sweeps)
    part_of = lambda r: ("creators_steam.json" if r["platform"] == "Steam curator" else
                         "creators.json" if r["platform"].startswith("YouTube") or len(r.get("profiles") or []) > 1 else "creators_other.json")
    # a file over 12 MB is split into <name>.json, <name>_2.json, <name>_3.json (the page loads the parts that exist)
    for old_part in glob.glob(os.path.join(OUT, "creators*_[0-9].json")):
        os.remove(old_part)
    for name in ("creators.json", "creators_steam.json", "creators_other.json"):
        lines = [bad.sub("", json.dumps(r, ensure_ascii=False, separators=(",", ":"))) for r in rows if part_of(r) == name]
        n = min(3, 1 + sum(len(l.encode()) + 2 for l in lines) // 12_000_000)
        for i in range(n):
            part = name if i == 0 else name.replace(".json", f"_{i + 1}.json")
            with open(os.path.join(OUT, part), "w") as f:
                f.write("[\n" + ",\n".join(lines[i::n]) + "\n]\n")
            print(f"{part}: {os.path.getsize(os.path.join(OUT, part)) / 1e6:.1f} MB", flush=True)
    os.makedirs(os.path.join(ROOT, "data", "out"), exist_ok=True)
    with open(os.path.join(ROOT, "data", "out", "creators.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["name", "platform", "type", "market", "lang", "followers", "genres", "fit_horror", "fit_cozy", "fit_2d_platformer",
                    "fit_board_roguelike", "indie_share", "median_views", "engagement", "uploads_per_month", "takes_keys_share", "emails", "x",
                    "twitch", "youtube", "discord", "website", "url", "last_active", "score"])
        for r in rows:
            L, F, S, H = r["links"], r.get("fit") or {}, r.get("stats") or {}, r.get("habits") or {}
            w.writerow([r["name"], r["platform"], r["type"], r["market"], r["lang"], r["followers"], "; ".join(r["genres"]),
                        F.get("Horror", ""), F.get("Cozy", ""), F.get("2D platformer", ""), F.get("Board roguelike", ""), r["indieShare"],
                        S.get("medianViews", ""), S.get("engagement", ""), S.get("uploadsPerMonth", "") or H.get("reviewsPerMonth", ""), H.get("freeShare", ""),
                        "; ".join(r["emails"]), L.get("x", ""), L.get("twitch", ""), L.get("youtube", ""), L.get("discord", ""), L.get("website", ""),
                        r["url"], r["lastActive"], r["score"]])
    print(f"{len(rows):,} creators | email {sum(bool(r['emails']) for r in rows):,} | X {sum('x' in r['links'] for r in rows):,} | "
          f"discord {sum('discord' in r['links'] for r in rows):,} | merged people {sum(len(r['profiles']) > 1 for r in rows)} | "
          f"publishers flagged {sum(r['type'] == 'Publisher / developer' for r in rows)}")
    print(dict(Counter((r["platform"], r["market"]) for r in rows)))
    print("by genre:", Counter(g for r in rows for g in r["genres"]).most_common())
    print("strong fit (>=60):", {k: sum((r.get("fit") or {}).get(k, 0) >= 60 for r in rows) for k in MY_GAMES})
    return rows


if __name__ == "__main__":
    main()
