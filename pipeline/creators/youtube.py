"""YouTube creators who review / play indie games, in English, Japanese and Chinese.

YouTube Data API v3 (key from env GOOGLE_PLACES_API_KEY or YOUTUBE_API_KEY, else the network secret X-Goog-Api-Key for
www.googleapis.com injected by the proxy; free quota 10,000 units/day).
search.list = 100 units, channels.list = 1 unit per 50 channels. Recent uploads come from the public RSS feed (no quota).

  python pipeline/creators/youtube.py search     # yt_search.jsonl (video hits -> channel ids), stops near the daily quota
  python pipeline/creators/youtube.py featured   # yt_featured.jsonl (channels featured by creators with fit >= 40)
  python pipeline/creators/youtube.py channels   # yt_channels.jsonl (stats, country, description, keywords)
  python pipeline/creators/youtube.py descs      # yt_descs.jsonl (contact lines from 6 latest video descriptions)
  python pipeline/creators/youtube.py descs-deep # 25 latest videos for creators still without an email
  python pipeline/creators/youtube.py recent     # yt_recent.jsonl (last 15 upload titles + dates per channel)
"""
import datetime, html, json, os, re, subprocess, sys, time, urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from zoneinfo import ZoneInfo

ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
D = os.path.join(ROOT, "data", "interim", "creators")
SEARCH, CHANNELS, RECENT, QUOTA, VIDEOS, FEATURED, DESCS = (os.path.join(D, f) for f in ("yt_search.jsonl", "yt_channels.jsonl", "yt_recent.jsonl", "yt_quota.json", "yt_videos.jsonl", "yt_featured.jsonl", "yt_descs.jsonl"))
KEY = os.environ.get("YOUTUBE_API_KEY") or os.environ.get("GOOGLE_PLACES_API_KEY", "")
DAILY_CAP = 9900
SINCE = "2025-06-01T00:00:00Z"
MIN_SUBS = 1000
NO_MAIL = None  # optional callable -> channel ids still without an email (descs-deep); default = creators build
TOPIC_OK = "game"  # YouTube topic tag a channel must carry (if it has any) to get video stats; the trainers pipeline sets its own

# (query, language, region, genre hint, pages)
Q = []
for q, g, n in [("indie game review", "Indie general", 3), ("new indie games", "Indie general", 2), ("hidden gem indie games", "Indie general", 2),
                ("best indie games 2026", "Indie general", 2), ("indie games you missed", "Indie general", 1), ("steam next fest demos", "Indie general", 2),
                ("upcoming indie games", "Indie general", 1), ("indie game first impressions", "Indie general", 1), ("steam demo gameplay", "Indie general", 1),
                ("roguelike review", "Roguelike", 2), ("roguelite gameplay new", "Roguelike", 1), ("deckbuilder roguelike", "Roguelike", 1),
                ("bullet heaven survivors like", "Roguelike", 1), ("metroidvania indie review", "Action", 1), ("indie action game review", "Action", 1),
                ("soulslike indie game", "Action", 1), ("indie horror games", "Horror", 2), ("horror game review", "Horror", 1),
                ("psychological horror indie game", "Horror", 1), ("horror game demo", "Horror", 1), ("cozy games", "Cozy & casual", 2),
                ("cozy indie games new", "Cozy & casual", 1), ("farming sim game", "Cozy & casual", 1), ("colony sim", "Simulation & management", 1),
                ("city builder review", "Simulation & management", 1), ("management sim game", "Simulation & management", 1),
                ("automation factory game", "Simulation & management", 1), ("strategy game review", "Strategy", 1), ("indie strategy game", "Strategy", 1),
                ("survival crafting game", "Survival & crafting", 1), ("puzzle game review", "Puzzle", 1), ("narrative indie game", "Story & adventure", 1),
                ("story driven indie game", "Story & adventure", 1), ("visual novel review", "Story & adventure", 1), ("indie rpg review", "RPG", 1)]:
    Q.append((q, "en", "US", g, n))
for q, g in [("インディーゲーム 紹介", "Indie general"), ("インディーゲーム 実況", "Indie general"), ("Steam おすすめ インディーゲーム", "Indie general"),
             ("Steam 新作 ゲーム 紹介", "Indie general"), ("体験版 実況 Steam", "Indie general"), ("ホラーゲーム 実況", "Horror"),
             ("ローグライク 実況", "Roguelike"), ("ローグライト ゲーム", "Roguelike"), ("メトロイドヴァニア", "Action"), ("まったりゲーム 実況", "Cozy & casual"),
             ("シミュレーションゲーム 実況", "Simulation & management"), ("経営シミュレーション ゲーム", "Simulation & management"),
             ("ストラテジーゲーム 実況", "Strategy"), ("パズルゲーム 実況", "Puzzle"), ("ノベルゲーム 実況", "Story & adventure"),
             ("サバイバルゲーム 実況 Steam", "Survival & crafting")]:
    Q.append((q, "ja", "JP", g, 2 if g == "Indie general" else 1))
for q, g, region, lang in [("独立游戏 推荐", "Indie general", "TW", "zh-Hans"), ("独立游戏 评测", "Indie general", "TW", "zh-Hans"),
                           ("Steam 新游 推荐", "Indie general", "TW", "zh-Hans"), ("独立遊戲 推薦", "Indie general", "TW", "zh-Hant"),
                           ("Steam 遊戲 推薦", "Indie general", "TW", "zh-Hant"), ("恐怖游戏 实况", "Horror", "TW", "zh-Hans"),
                           ("恐怖遊戲 實況", "Horror", "TW", "zh-Hant"), ("肉鸽 游戏 推荐", "Roguelike", "TW", "zh-Hans"),
                           ("模拟经营 游戏 推荐", "Simulation & management", "TW", "zh-Hans"), ("解谜游戏 推荐", "Puzzle", "TW", "zh-Hans"),
                           ("策略游戏 推荐", "Strategy", "TW", "zh-Hans")]:
    Q.append((q, lang, region, g, 2 if g == "Indie general" else 1))

# round 2: the user's own genres (horror, cozy, 2D platformer, board / deck roguelike), one page each
for q, g in [("indie horror game", "Horror"), ("short horror games", "Horror"), ("analog horror game", "Horror"), ("free horror games steam", "Horror"),
             ("scary indie games", "Horror"), ("horror game demo steam next fest", "Horror"), ("cozy indie game review", "Cozy & casual"),
             ("wholesome games", "Cozy & casual"), ("cozy game recommendations", "Cozy & casual"), ("relaxing indie games", "Cozy & casual"),
             ("upcoming cozy games", "Cozy & casual"), ("2d platformer indie", "2D platformer"), ("pixel art platformer", "2D platformer"),
             ("precision platformer", "2D platformer"), ("new platformer games", "2D platformer"), ("roguelike deckbuilder", "Board & deck roguelike"),
             ("balatro like games", "Board & deck roguelike"), ("dice roguelike", "Board & deck roguelike"), ("board game roguelike", "Board & deck roguelike"),
             ("card roguelike new", "Board & deck roguelike"), ("underrated indie games", "Indie general"), ("indie games worth playing", "Indie general"),
             ("small indie games", "Indie general"), ("indie game showcase", "Indie general")]:
    Q.append((q, "en", "US", g, 1))
for q, g in [("フリーホラーゲーム 実況", "Horror"), ("短編ホラー 実況", "Horror"), ("インディーホラー", "Horror"), ("癒しゲーム 紹介", "Cozy & casual"),
             ("スローライフ ゲーム", "Cozy & casual"), ("2Dアクション 実況", "2D platformer"), ("横スクロール アクション インディー", "2D platformer"),
             ("デッキ構築 ローグライク", "Board & deck roguelike"), ("ボードゲーム ローグライク", "Board & deck roguelike"),
             ("インディーゲーム ゆっくり実況", "Indie general"), ("Steam 神ゲー 紹介", "Indie general")]:
    Q.append((q, "ja", "JP", g, 1))
for q, g, lang in [("恐怖游戏 独立", "Horror", "zh-Hans"), ("恐怖遊戲 推薦", "Horror", "zh-Hant"), ("治愈游戏 推荐", "Cozy & casual", "zh-Hans"),
                   ("療癒遊戲 推薦", "Cozy & casual", "zh-Hant"), ("平台跳跃 游戏 推荐", "2D platformer", "zh-Hans"),
                   ("横版动作 独立游戏", "2D platformer", "zh-Hans"), ("卡牌 肉鸽 推荐", "Board & deck roguelike", "zh-Hans"),
                   ("卡牌構築 遊戲", "Board & deck roguelike", "zh-Hant"), ("小众 独立游戏 推荐", "Indie general", "zh-Hans"),
                   ("Steam 好玩 独立游戏", "Indie general", "zh-Hans")]:
    Q.append((q, lang, "TW", g, 1))

# round 3: more Japanese / Chinese (thinnest markets) and new English phrasings, one page each
for q, g in [("steam next fest horror", "Horror"), ("indie horror demo", "Horror"), ("found footage horror game", "Horror"), ("psx style horror game", "Horror"),
             ("horror game showcase", "Horror"), ("cozy games 2026", "Cozy & casual"), ("cozy game showcase", "Cozy & casual"), ("cute indie games", "Cozy & casual"),
             ("new farming games", "Cozy & casual"), ("metroidvania new releases", "2D platformer"), ("pixel platformer demo", "2D platformer"),
             ("new deckbuilder games", "Board & deck roguelike"), ("roguelite new releases", "Roguelike"), ("balatro inspired games", "Board & deck roguelike")]:
    Q.append((q, "en", "US", g, 1))
for q, g in [("ホラーゲーム 新作", "Horror"), ("ホラゲー 実況", "Horror"), ("Steam ホラー 実況", "Horror"), ("Steam 体験版 ホラー", "Horror"),
             ("インディーゲーム 新作 紹介", "Indie general"), ("Steam 無料ゲーム 実況", "Indie general"), ("癒し系ゲーム 実況", "Cozy & casual"),
             ("スローライフゲーム 実況", "Cozy & casual"), ("牧場ゲーム 実況", "Cozy & casual"), ("2Dアクション インディー", "2D platformer"),
             ("ローグライク デッキ構築 実況", "Board & deck roguelike"), ("ローグライト 新作", "Roguelike"), ("Steam おすすめ ローグライク", "Roguelike")]:
    Q.append((q, "ja", "JP", g, 1))
for q, g, lang in [("恐怖游戏 推荐 steam", "Horror", "zh-Hans"), ("独立恐怖游戏 实况", "Horror", "zh-Hans"), ("恐怖遊戲 新作", "Horror", "zh-Hant"),
                   ("steam 治愈 游戏", "Cozy & casual", "zh-Hans"), ("种田 游戏 推荐", "Cozy & casual", "zh-Hans"), ("模擬經營 遊戲 推薦", "Cozy & casual", "zh-Hant"),
                   ("肉鸽 新游 推荐", "Roguelike", "zh-Hans"), ("卡牌 roguelike 新游", "Board & deck roguelike", "zh-Hans"), ("平台跳跃 独立", "2D platformer", "zh-Hans"),
                   ("steam 新品节 试玩", "Indie general", "zh-Hans"), ("steam 新品節 試玩", "Indie general", "zh-Hant"), ("独立游戏 试玩", "Indie general", "zh-Hans"),
                   ("獨立遊戲 試玩", "Indie general", "zh-Hant")]:
    Q.append((q, lang, "TW", g, 1))

# round 4: creators who play specific indie hits in the user's genres (game-name searches), one page each
for q, g in [("Mouthwashing gameplay", "Horror"), ("Fears to Fathom", "Horror"), ("The Mortuary Assistant", "Horror"), ("The Exit 8 gameplay", "Horror"),
             ("Buckshot Roulette", "Horror"), ("Iron Lung game", "Horror"), ("Dredge game", "Horror"), ("Sorry We're Closed game", "Horror"),
             ("Stardew Valley 1.6", "Cozy & casual"), ("Fields of Mistria", "Cozy & casual"), ("Unpacking game", "Cozy & casual"),
             ("A Little to the Left", "Cozy & casual"), ("Dinkum gameplay", "Cozy & casual"), ("Spiritfarer", "Cozy & casual"), ("Cozy Grove", "Cozy & casual"),
             ("Wylde Flowers", "Cozy & casual"), ("Celeste game", "2D platformer"), ("Hollow Knight Silksong", "2D platformer"), ("Animal Well", "2D platformer"),
             ("Nine Sols", "2D platformer"), ("Blasphemous 2", "2D platformer"), ("Pizza Tower", "2D platformer"), ("Dead Cells", "2D platformer"),
             ("Balatro", "Board & deck roguelike"), ("Slay the Spire 2", "Board & deck roguelike"), ("Inscryption", "Board & deck roguelike"),
             ("Dicey Dungeons", "Board & deck roguelike"), ("Luck be a Landlord", "Board & deck roguelike"), ("Loop Hero", "Board & deck roguelike"),
             ("Monster Train 2", "Board & deck roguelike"), ("Backpack Battles", "Board & deck roguelike")]:
    Q.append((q, "en", "US", g, 1))
for q, g in [("8番出口 実況", "Horror"), ("Mouthwashing 実況", "Horror"), ("Dredge 実況", "Horror"), ("スターデューバレー 実況", "Cozy & casual"),
             ("シルクソング 実況", "2D platformer"), ("Balatro 実況", "Board & deck roguelike"), ("スレイザスパイア 実況", "Board & deck roguelike"),
             ("Inscryption 実況", "Board & deck roguelike")]:
    Q.append((q, "ja", "JP", g, 1))
for q, g, lang in [("8号出口 实况", "Horror", "zh-Hans"), ("星露谷物语 实况", "Cozy & casual", "zh-Hans"), ("丝之歌 实况", "2D platformer", "zh-Hans"),
                   ("小丑牌 实况", "Board & deck roguelike", "zh-Hans"), ("小丑牌 遊戲", "Board & deck roguelike", "zh-Hant"),
                   ("杀戮尖塔2", "Board & deck roguelike", "zh-Hans"), ("邪恶冥刻", "Board & deck roguelike", "zh-Hans")]:
    Q.append((q, lang, "TW", g, 1))


def api(path, params):
    url = f"https://www.googleapis.com/youtube/v3/{path}?" + urllib.parse.urlencode(dict(params, key=KEY) if KEY else params)  # no env key: proxy injects X-Goog-Api-Key
    for a in range(5):
        try:
            p = subprocess.run(["curl", "-s", "--max-time", "30", "-w", "\n%{http_code}", url], capture_output=True, text=True, timeout=40)
            body, _, code = p.stdout.rpartition("\n")
        except subprocess.TimeoutExpired:
            body, code = "", "0"
        if code == "200":
            return json.loads(body)
        if code in ("0", "000", "429", "500", "502", "503"):
            time.sleep(5 * (a + 1)); continue
        raise RuntimeError(f"{code} {body[:300]}")
    raise RuntimeError("YouTube API unreachable")


def quota(add=0):
    today = datetime.datetime.now(ZoneInfo("America/Los_Angeles")).strftime("%Y-%m-%d")  # Google resets the quota at midnight Pacific
    q = json.load(open(QUOTA)) if os.path.exists(QUOTA) else {}
    q[today] = q.get(today, 0) + add
    json.dump(q, open(QUOTA, "w"))
    return q[today]


# round 5: streamers - past live streams (eventType=completed) of games in the user's genres, one page each
H, C, P, B, LIVE = "Horror", "Cozy & casual", "2D platformer", "Board & deck roguelike", {"eventType": "completed"}
for q, g in [("Mouthwashing stream", H), ("Phasmophobia stream", H), ("Lethal Company stream", H), ("REPO game stream", H), ("Buckshot Roulette stream", H),
             ("The Exit 8 stream", H), ("Content Warning stream", H), ("Iron Lung stream", H), ("Signalis stream", H), ("indie horror game stream", H),
             ("Stardew Valley stream", C), ("Fields of Mistria stream", C), ("Palia stream", C), ("Coral Island stream", C), ("cozy games stream", C),
             ("Tiny Glade stream", C), ("Celeste stream", P), ("Hollow Knight Silksong stream", P), ("Animal Well stream", P), ("Nine Sols stream", P),
             ("Pizza Tower stream", P), ("Jump King stream", P), ("Getting Over It stream", P), ("Balatro stream", B), ("Slay the Spire 2 stream", B),
             ("Inscryption stream", B), ("Monster Train 2 stream", B), ("Backpack Battles stream", B), ("Peglin stream", B), ("roguelike deckbuilder stream", B),
             ("indie games live stream", H)]:
    Q.append((q, "en", "US", g, 1, LIVE))
for q, g in [("8番出口 配信", H), ("Phasmophobia 配信", H), ("リーサルカンパニー 配信", H), ("ホラーゲーム 配信", H), ("スターデューバレー 配信", C),
             ("シルクソング 配信", P), ("Balatro 配信", B), ("スレイザスパイア2 配信", B), ("インディーゲーム 配信", C), ("REPO 配信", H)]:
    Q.append((q, "ja", "JP", g, 1, LIVE))
for q, g, lang, region in [("8号出口 直播", H, "zh-Hans", "TW"), ("恐怖游戏 直播", H, "zh-Hans", "TW"), ("星露谷物语 直播", C, "zh-Hans", "TW"),
                           ("丝之歌 直播", P, "zh-Hans", "TW"), ("小丑牌 直播", B, "zh-Hans", "TW"), ("杀戮尖塔2 直播", B, "zh-Hans", "TW"),
                           ("恐怖遊戲 直播", H, "zh-Hant", "TW")]:
    Q.append((q, lang, region, g, 1, LIVE))

# round 6: fresh angles on the user's 4 genres (2026 releases, demos / Next Fest, hidden gems, ゆっくり/VTuber horror, 种田/卡牌构筑), one page each
for q, g in [("indie horror games 2026", H), ("new horror games 2026", H), ("hidden gem horror games", H), ("co-op horror game indie", H),
             ("liminal space horror game", H), ("upcoming cozy games 2027", C), ("cozy game demos steam", C), ("hidden gem cozy games", C),
             ("life sim games new", C), ("indie platformer 2026", P), ("hidden gem platformer games", P), ("2d platformer demo steam next fest", P),
             ("metroidvania 2026", P), ("deckbuilder roguelite 2026", B), ("deckbuilder showcase", B), ("roguelike deckbuilder demo", B),
             ("hidden gem roguelike deckbuilder", B), ("card battler roguelike", B)]:
    Q.append((q, "en", "US", g, 1))
for q, g in [("ゆっくり実況 ホラーゲーム", H), ("VTuber ホラーゲーム", H), ("ホラーゲーム 2026", H), ("短編ホラーゲーム 新作", H),
             ("スローライフ 新作 ゲーム", C), ("癒しゲーム 2026", C), ("ほのぼの ゲーム 実況", C), ("2Dアクション 新作", P), ("死にゲー 2D 実況", P),
             ("メトロイドヴァニア 新作", P), ("デッキ構築 新作", B), ("ローグライト カードゲーム 実況", B), ("Steam Next Fest 体験版", "Indie general"),
             ("インディーゲーム 2026 おすすめ", "Indie general")]:
    Q.append((q, "ja", "JP", g, 1))
for q, g, lang in [("恐怖游戏 实况 2026", H, "zh-Hans"), ("国产恐怖游戏", H, "zh-Hans"), ("恐怖遊戲 2026", H, "zh-Hant"), ("种田 游戏 实况", C, "zh-Hans"),
                   ("种田 新游 2026", C, "zh-Hans"), ("休閒遊戲 推薦", C, "zh-Hant"), ("平台跳跃 新游", P, "zh-Hans"), ("類銀河戰士惡魔城 推薦", P, "zh-Hant"),
                   ("银河恶魔城 新游", P, "zh-Hans"), ("卡牌构筑 肉鸽 新游", B, "zh-Hans"), ("牌組構築 遊戲 推薦", B, "zh-Hant"),
                   ("独立游戏 2026 推荐", "Indie general", "zh-Hans"), ("冷门 独立游戏", "Indie general", "zh-Hans")]:
    Q.append((q, lang, "TW", g, 1))


def cmd_search():
    done = {(json.loads(l)["q"], json.loads(l)["page"]) for l in open(SEARCH)} if os.path.exists(SEARCH) else set()
    with open(SEARCH, "a") as fh:
        for q, lang, region, genre, pages, *extra in Q:
            tok = ""
            for page in range(pages):
                if (q, page) in done:
                    tok = None  # cannot resume mid-pagination without the token; later pages of a done query are skipped
                    break
                if quota() + 100 > DAILY_CAP:
                    print("daily quota reached; run again tomorrow to continue"); return
                params = {"part": "snippet", "type": "video", "q": q, "maxResults": 50, "relevanceLanguage": lang, "regionCode": region,
                          "publishedAfter": SINCE, "order": "relevance"}
                params.update(*extra)  # e.g. {"eventType": "completed"}: past live streams only
                if tok:
                    params["pageToken"] = tok
                j = api("search", params); quota(100)
                hits = [{"channelId": it["snippet"]["channelId"], "channel": it["snippet"]["channelTitle"], "title": it["snippet"]["title"]}
                        for it in j.get("items", [])]
                fh.write(json.dumps({"q": q, "page": page, "lang": lang, "genre": genre, "hits": hits}, ensure_ascii=False) + "\n"); fh.flush()
                tok = j.get("nextPageToken")
                if not tok:
                    break
            print(f"{q}: done (quota used today {quota()})", flush=True)


def cmd_featured(min_fit=40):
    """Channels that well-fitting creators feature on their own channel page (channelSections, 1 unit per channel)."""
    sys.path.insert(0, os.path.dirname(__file__))
    import build
    rows = build.main(write=False)
    have = {json.loads(l)["id"] for l in open(FEATURED)} if os.path.exists(FEATURED) else set()
    todo = [r["id"][3:] for r in sorted(rows, key=lambda r: -max((r.get("fit") or {}).values(), default=0))
            if r["id"].startswith("yt:") and max((r.get("fit") or {}).values(), default=0) >= min_fit and r["id"][3:] not in have]
    print(f"{len(todo)} channels to check for featured channels")
    with open(FEATURED, "a") as fh:
        for cid in todo:
            if quota() + 1 > DAILY_CAP:
                print("daily quota reached"); return
            try:
                j = api("channelSections", {"part": "snippet,contentDetails", "channelId": cid})
            except RuntimeError as e:  # deleted / terminated channel: record it as featuring nobody and go on
                if not str(e).startswith("404"):
                    raise
                j = {}
            quota(1)
            ch = [c for s in j.get("items", []) if s["snippet"]["type"] == "multiplechannels" for c in s.get("contentDetails", {}).get("channels", [])]
            fh.write(json.dumps({"id": cid, "featured": [c for c in dict.fromkeys(ch) if c != cid]}) + "\n"); fh.flush()


def cmd_channels():
    ids = {h["channelId"] for l in open(SEARCH) for h in json.loads(l)["hits"]}
    if os.path.exists(FEATURED):
        ids |= {c for l in open(FEATURED) for c in json.loads(l)["featured"]}
    have = {json.loads(l)["id"] for l in open(CHANNELS)} if os.path.exists(CHANNELS) else set()
    todo = sorted(ids - have)
    print(f"{len(todo)} channels to look up")
    with open(CHANNELS, "a") as fh:
        for i in range(0, len(todo), 50):
            j = api("channels", {"part": "snippet,statistics,brandingSettings,topicDetails", "id": ",".join(todo[i:i + 50]), "maxResults": 50})
            quota(1)
            for it in j.get("items", []):
                sn, st, br = it.get("snippet", {}), it.get("statistics", {}), it.get("brandingSettings", {}).get("channel", {})
                fh.write(json.dumps({"id": it["id"], "title": sn.get("title", ""), "handle": sn.get("customUrl", ""), "description": sn.get("description", ""),
                                     "country": sn.get("country", "") or br.get("country", ""), "lang": sn.get("defaultLanguage", ""),
                                     "keywords": br.get("keywords", ""), "published": sn.get("publishedAt", ""),
                                     "subs": int(st.get("subscriberCount", 0) or 0), "hiddenSubs": st.get("hiddenSubscriberCount", False),
                                     "views": int(st.get("viewCount", 0) or 0), "videos": int(st.get("videoCount", 0) or 0),
                                     "topics": [t.rsplit("/", 1)[-1] for t in it.get("topicDetails", {}).get("topicCategories", [])],
                                     "thumb": sn.get("thumbnails", {}).get("default", {}).get("url", "")}, ensure_ascii=False) + "\n")
            fh.flush()


def rss(cid):
    try:
        p = subprocess.run(["curl", "-s", "--max-time", "20", f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}"],
                           capture_output=True, text=True, timeout=30)
    except subprocess.TimeoutExpired:
        return {"id": cid, "videos": []}
    vids = []
    for e in p.stdout.split("<entry>")[1:]:
        t, d, v = (re.search(r, e) for r in (r"<title>(.*?)</title>", r"<published>(.*?)</published>", r'<media:statistics views="(\d+)"'))
        vids.append({"title": html.unescape(t.group(1)) if t else "", "date": d.group(1)[:10] if d else "", "views": int(v.group(1)) if v else 0})
    return {"id": cid, "videos": vids}


def cmd_recent():
    chans = [json.loads(l) for l in open(CHANNELS)]
    have = {json.loads(l)["id"] for l in open(RECENT)} if os.path.exists(RECENT) else set()
    todo = [c["id"] for c in chans if c["subs"] >= MIN_SUBS and c["id"] not in have]
    print(f"{len(todo)} channels for recent uploads")
    with open(RECENT, "a") as fh, ThreadPoolExecutor(8) as ex:
        for fut in as_completed([ex.submit(rss, c) for c in todo]):
            fh.write(json.dumps(fut.result(), ensure_ascii=False) + "\n"); fh.flush()
    os._exit(0)


def dur_s(iso):
    m = re.match(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso or "")
    d, h, mi, se = (int(x or 0) for x in m.groups()) if m else (0, 0, 0, 0)
    return d * 86400 + h * 3600 + mi * 60 + se


def cmd_videos():
    """Last 50 uploads per channel with views/likes/comments/duration/paid-promotion flag: 2 units per channel."""
    chans = sorted((json.loads(l) for l in open(CHANNELS)), key=lambda c: -c["subs"])
    have = {json.loads(l)["id"] for l in open(VIDEOS)} if os.path.exists(VIDEOS) else set()
    todo = [c for c in chans if c["subs"] >= MIN_SUBS and c["id"] not in have
            and (not c["topics"] or any(re.search(TOPIC_OK, t, re.I) for t in c["topics"]))]  # build drops off-topic channels anyway
    print(f"{len(todo)} channels for video stats ({len(have)} cached), quota used today {quota()}", flush=True)
    with open(VIDEOS, "a") as fh:
        for i, c in enumerate(todo, 1):
            if quota() + 2 > DAILY_CAP:
                print(f"daily quota reached after {i - 1}; run again after midnight Pacific to continue", flush=True); return
            try:
                pl = api("playlistItems", {"part": "contentDetails", "playlistId": "UU" + c["id"][2:], "maxResults": 50}); quota(1)
                ids = [x["contentDetails"]["videoId"] for x in pl.get("items", [])]
                vs = api("videos", {"part": "snippet,statistics,contentDetails,paidProductPlacementDetails", "id": ",".join(ids)}) if ids else {"items": []}
                quota(1 if ids else 0)
            except RuntimeError as e:
                if "quotaExceeded" in str(e):
                    print("quota exceeded; run again after midnight Pacific", flush=True); return
                if '"404"' in str(e) or str(e).startswith("404"):
                    vs = {"items": []}
                else:
                    raise
            rows = []
            for v in vs.get("items", []):
                sn, st = v.get("snippet", {}), v.get("statistics", {})
                rows.append({"id": v["id"], "title": sn.get("title", ""), "tags": sn.get("tags", [])[:25], "date": sn.get("publishedAt", "")[:10],
                             "views": int(st.get("viewCount", 0) or 0), "likes": int(st.get("likeCount", 0) or 0), "comments": int(st.get("commentCount", 0) or 0),
                             "dur": dur_s(v.get("contentDetails", {}).get("duration")), "live": sn.get("liveBroadcastContent", "none") != "none" or "liveStreamingDetails" in v,
                             "paid": bool(v.get("paidProductPlacementDetails", {}).get("hasPaidProductPlacement"))})
            fh.write(json.dumps({"id": c["id"], "videos": rows}, ensure_ascii=False) + "\n"); fh.flush()
            if i % 100 == 0:
                print(f"{i}/{len(todo)} (quota {quota()})", flush=True)


KEEP_LINE = re.compile(r"@|＠|[★☆◆●■]|\(at\)|\[at\]| at .+ dot |アット|https?://|e-?mail|メール|business|inquir|enquir|contact|sponsor|collab|お仕事|依頼|"
                       r"問い合わせ|連絡|商务|商務|合作|联系|聯絡|聯繫|邮箱|郵箱|信箱", re.I)


def cmd_descs(deep=False):
    """Contact-looking lines from each channel's 6 latest video descriptions (business email / socials footers): 1 unit per 50 videos.
    deep: 25 latest videos for 1k+ creators the current build still has no email for (a later line replaces the earlier one)."""
    n_vid = 25 if deep else 6
    vids = {}
    for l in open(VIDEOS):
        r = json.loads(l)
        if r["videos"]:
            vids[r["id"]] = [v["id"] for v in sorted(r["videos"], key=lambda v: v["date"], reverse=True)[:n_vid]]
    prev = {json.loads(l)["id"]: json.loads(l)["n"] for l in open(DESCS)} if os.path.exists(DESCS) else {}
    if deep:
        if NO_MAIL:
            no_mail = NO_MAIL()
        else:
            sys.path.insert(0, os.path.dirname(__file__))
            import build
            no_mail = {r["id"][3:] for r in build.main(write=False) if r["id"].startswith("yt:") and not r["emails"]}
        todo = [(c, v) for c, v in vids.items() if c in no_mail and prev.get(c, 0) < len(v) and len(v) > 6]
    else:
        todo = [(c, v) for c, v in vids.items() if c not in prev]
    print(f"{len(todo)} channels for description footers", flush=True)
    groups, cur = [], []
    for c, v in todo:
        if sum(len(x) for _, x in cur) + len(v) > 50:
            groups.append(cur); cur = []
        cur.append((c, v))
    groups += [cur] if cur else []
    with open(DESCS, "a") as fh:
        for i, g in enumerate(groups, 1):
            if quota() + 1 > DAILY_CAP:
                print("daily quota reached"); return
            j = api("videos", {"part": "snippet", "id": ",".join(x for _, v in g for x in v)}); quota(1)
            desc = {it["id"]: it["snippet"].get("description", "") for it in j.get("items", [])}
            for c, v in g:
                texts = [desc[x] for x in v if x in desc]
                cnt = {}
                for t in texts:
                    for line in dict.fromkeys(x.strip()[:300] for x in t.splitlines() if KEEP_LINE.search(x)):
                        cnt[line] = cnt.get(line, 0) + 1
                fh.write(json.dumps({"id": c, "n": len(texts), "lines": sorted(cnt.items(), key=lambda kv: -kv[1])[:60]}, ensure_ascii=False) + "\n")
            fh.flush()
            if i % 20 == 0:
                print(f"{i}/{len(groups)} (quota {quota()})", flush=True)


if __name__ == "__main__":
    os.makedirs(D, exist_ok=True)
    {"search": cmd_search, "featured": cmd_featured, "channels": cmd_channels, "recent": cmd_recent, "videos": cmd_videos, "descs": cmd_descs, "descs-deep": lambda: cmd_descs(deep=True)}[sys.argv[1]]()
