"""Clean the free extra-source sweeps (data/interim/creators/extra/<key>.jsonl) with the fixes their verifiers found.

First run copies each sweep to extra/orig/<key>.jsonl; every run reads orig and rewrites extra/<key>.jsonl, so it is
repeatable. build.extra() only reads top-level *.jsonl, so orig/ and *_raw/ are not ingested.

Usage: python pipeline/creators/extra_clean.py
"""
import json, os, re, shutil, sys, urllib.parse
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(__file__))
import build  # noqa: E402

XD = os.path.join(build.D, "extra")
ORIG = os.path.join(XD, "orig")
CUT = "2025-06-28"  # 18 months before the 2026-12-28 rebuild
HAS_CHANNEL = ("youtube", "twitch", "niconico")


def handle(url):
    return re.sub(r"^@", "", url.rstrip("/").rsplit("/", 1)[-1]).lower()


# ---- podcasts ----
FRANCHISE = re.compile(
    r"warcraft|\bwow\b|azeroth|hearthstone|data reaper|pok[eé]|zelda|hyrule|fallout|elder scrolls|skyrim|tamriel|minecraft|fortnite|"
    r"top5gaming|\bgta\b|gta ?(?:6|vi)|final fantasy|ff ?14|ffxiv|football manager|\bfm show|monster hunter|mhncast|witcher|elden|"
    r"resident evil|street ?fighter|スト6|40k|warhammer|grimdark|\bdota\b|destiny|\bhalo\b|call of duty|pinball|atari|zx spectrum|"
    r"commodore|\bc64\b|amiga|trs-80|sega saturn|dreamcast|blizzard|trails through|metroid|mario matter|film & tv|anime|reddit stories|"
    r"mystery quest|comfort zone|^fear&|ssundee|lured up|purified podcast|incensed|bernie and cream", re.I)
POD_AGENCY = re.compile(r"^pickaxe@yogscast\.com$|@(studio71us\.com|qcodemedia\.com|handsomephantom\.com|spokenlayer\.com|"
                        r"wearereach\.co\.uk|stakhanov\.studio|frenchspin\.com|blueprint\.pm|gmnail\.com)$|^thelastpodcastnetwork@", re.I)


def fix_youtube(u):
    u = re.split(r"[\]\u2060►]|twitter:", u)[0]
    u = re.sub(r"/(join|videos|featured)/?$", "", u.strip())
    return u.replace("/channel/@", "/@")


def podcasts(rows):
    out = []
    for r in rows:
        if r.get("market") == "other" or FRANCHISE.search(r.get("name") or ""):
            continue
        em = r.get("email") or ""
        em = [e for e in ([em] if isinstance(em, str) else em) if e and not POD_AGENCY.search(e)]
        r["email"] = em
        L = r.get("links") or {}
        if "x" in L and handle(L["x"]) in ("merch", "en"):
            del L["x"]
        if "youtube" in L:
            L["youtube"] = fix_youtube(L["youtube"])
        out.append(r)
    return out


# ---- bluesky ----
BS_STRONG = re.compile(r"\b(streamer|streaming|streams|youtuber|vtuber|reviewer|critic|curator|journalist|content ?creator|let'?s ?play\w*|"
                       r"podcast\w*|youtube partner|twitch (partner|affiliate)|video essay\w*)\b|ゲーム実況|実況者|配信者|ストリーマー|主播|UP主|up主|"
                       r"實況主|实况主|评测|評測|鉴赏家|鑑賞家", re.I)
BS_ADULT = re.compile(r"onlyfans|fansly|boudoir|fetish|\bhorny|\blewds?\b|\bgfe\b|\bgainer\b|\bgoon\b|centerfold|spicy content|\bvore|\bvorny|"
                      r"18\+ content|\bkink\b|kinkier", re.I)
BS_DEV = re.compile(r"store\.steampowered\.com/(app|publisher|developer)/|\b(game ?dev\w*|gamedev|indie ?dev|solo ?dev|developed|wishlist\w*|"
                    r"narrative design\w*|game design(er)?|level design(er)?|creative (lead|director)|art director|games? collective)\b|"
                    r"ゲーム開発|個人開発|ゲーム制作|ゲーム作|开发|開發", re.I)
BS_FAN = re.compile(r"配信者ではない|実況者ではない|配信はしてない|見る専|観る専|ただのゲーム好き")


def bluesky(rows):
    out = []
    for r in rows:
        d, L = r.get("description") or "", r.get("links") or {}
        w, chan = L.get("website", ""), any(k in L for k in HAS_CHANNEL)
        if (r.get("last_active") or "") < CUT and not chan:
            continue
        if BS_ADULT.search(f"{r.get('name', '')} {d} {w}"):
            continue
        if BS_DEV.search(f"{d} {w}") and not BS_STRONG.search(d):
            continue
        if BS_FAN.search(d) and not chan:
            continue
        if w.rstrip("/") == "https://gmail.com":
            del L["website"]
        em = r.get("email") or ""
        em = [e.lower() for e in ([em] if isinstance(em, str) else em) if e] + build.emails_in(d)
        r["email"] = [e for e in dict.fromkeys(em) if e != "buber_info@blueoceanmedia.jp"]
        out.append(r)
    return out


# ---- press ----
PRESS_DROP = {"press:" + d for d in (
    "dreadxp.com howtomarketagame.com indiegameacademy.com indiegamebusiness.com seattleindies.org game-connection.com gamesindustry.biz "
    "gamedeveloper.com gameworldobserver.com pcgamesinsider.biz gamebusiness.jp gamebiz.jp gamelook.com.cn youxituoluo.com gameres.com "
    "donews.com newsletter.gamediscover.co").split()}
PRESS_BAD_LOCAL = re.compile(r"^(bd|hz|joinus|freelance|workwithus|grants|design|watch-license|jubao)@|@(gamurs\.com|fortyseven\.com)$", re.I)


def press(rows):
    out = []
    for r in rows:
        if r["id"] in PRESS_DROP or (r.get("last_active") or "") < CUT:
            continue
        em = r.get("email") or ""
        em = [e for e in ([em] if isinstance(em, str) else em) if e and not PRESS_BAD_LOCAL.search(e)
              and not (r["id"] == "press:techradar.com" and e.endswith("@gmail.com"))]
        r["email"] = em
        if r.get("market") == "other" and (r.get("language") or "").startswith("en"):
            r["market"] = "US"
        # social links must look like the outlet's own (article embeds and writers' bios are not the outlet)
        brand = build.norm(r["id"].split(":", 1)[1].split(".")[0])
        name = build.norm(r.get("name") or "")
        L = r.get("links") or {}
        for k in [k for k in L if k != "website"]:
            h = build.norm(handle(L[k]))
            if not any(b[:4] and b[:4] in h for b in (brand, name)) and not (h[:4] and (h[:4] in brand or h[:4] in name)):
                del L[k]
        out.append(r)
    return out


# ---- niconico ----
NICO_ROCKMAN_NOT = re.compile(r"ロックマン ?エグゼ|流星のロックマン|ロックマン ?dash", re.I)
NICO_HORROR_BARE = re.compile(r"恐怖|心霊|異変(?!探し)")
NICO_BAD_X = re.compile(r"^((sm|so|nm)\d+|twitter|id|x|dm)$", re.I)
NICO_BAD_SITE = re.compile(r"misskey|voskey|iwshkey|x\.gd|onl\.sc|manjubox\.net|utau-synth", re.I)


def nico_genres():
    """Per uploader: genres recomputed from the raw Snapshot Search videos with strict rules, plus top-video views."""
    raw = os.path.join(XD, "niconico_raw", "search_raw.jsonl")
    AGG = {  # the sweep's agg.py patterns, horror without bare 恐怖/心霊/異変 and board roguelike = build's deck/board rule
        "horror": re.compile(r"ホラー|ホラゲ|horror|8番出口|8番のりば|異変探し|青鬼|poppy ?playtime|ポピープレイタイム|phasmophobia|ファズモ|"
                             r"lethal company|リーサルカンパニー|r\.e\.p\.o|\brepo\b|チラズアート|chilla'?s art|バイオハザード|resident evil|"
                             r"サイレントヒル|silent ?hill|リトルナイトメア|little nightmares|夜廻|深夜廻|inscryption|fear ?& ?hunger|dead by daylight|"
                             r"\bdbd\b|outlast|amnesia|\bscp\b|backrooms|バックルーム|mouthwashing|buckshot|バックショット|夜勤事件|閉店事件|地獄銭湯|"
                             r"サイコホラー|和風ホラー", re.I),
        "cozy": re.compile(r"スローライフ|stardew|スターデューバレー|スタデュー|牧場物語|どうぶつの森|あつ森|箱庭|農業|unpacking|アンパッキング|"
                           r"a short hike|coral island|コーラルアイランド|\bpalia\b|癒し|ほのぼの|経営シミュ|spiritfarer|fields of mistria|tiny glade|"
                           r"rune ?factory|ルーンファクトリー|\bcozy\b|wylde flowers|ooblets|sun haven|littlewood|potion craft|ポーションクラフト|"
                           r"moonlighter|ムーンライター|dredge", re.I),
        "2D platformer": re.compile(r"メトロイドヴァニア|metroidvania|2dアクション|横スクロール|ホロウナイト|hollow ?knight|シルクソング|silksong|celeste|"
                                    r"セレステ|blasphemous|ブラスフェマス|\bori\b|dead ?cells|デッドセル|cuphead|カップヘッド|shovel ?knight|ショベルナイト|"
                                    r"getting over it|壺おじ|jump ?king|ジャンプキング|animal well|nine sols|ender lilies|エンダーリリーズ|ender magnolia|"
                                    r"エンダーマグノリア|ロックマン|mega ?man|悪魔城|castlevania|キャッスルヴァニア|マリオメーカー|mario maker|プラットフォーマー|"
                                    r"platformer|pizza tower|ピザタワー|rabi-ribi|ラビリビ|la-mulana|ラムラーナ|洞窟物語|cave story|i ?wanna|アイワナ|"
                                    r"spelunky|スペランキー|rogue legacy|ローグレガシー|lost crown|ロストクラウン|鬼畜アクション", re.I),
        "board roguelike": re.compile(r"deck-?build|デッキビルド|(card|dice|board|deck)[ -]?(rogue|battler)|rogue[a-z]* (card|deck|dice|board)|"
                                      r"slay the spire|スレイザスパイア|スレスパ|balatro|バラトロ|デッキ構築|ローグライク.{0,8}(カード|デッキ|ボード|ダイス)|"
                                      r"(カード|デッキ|ボード|ダイス).{0,8}ローグ|inscryption|luck be a landlord|monster train|モンスタートレイン|peglin|"
                                      r"backpack (?:battles|hero)|バックパックバトル|loop hero|ループヒーロー|dicey dungeons|cobalt core|wildfrost|"
                                      r"shogun showdown|ballionaire", re.I),
    }
    JIKKYO = re.compile(r"実況|プレイ|play|rta|攻略|ゆっくり|voiceroid|ボイロ|cevio|ソフトウェアトーク|voicevox|voicepeak|ずんだもん|琴葉|"
                        r"結月ゆかり|きりたん|つむぎ|ずん|配信|生放送|vtuber|新人", re.I)
    vids, top = {}, defaultdict(int)
    for line in open(raw, encoding="utf-8"):
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            continue
        v = r.get("v") or {}
        cid, uid = v.get("contentId"), v.get("userId")
        if not cid or v.get("channelId") or not uid:
            continue
        text = (v.get("title") or "") + " " + (v.get("tags") or "")
        if not (JIKKYO.search(text) or (v.get("lengthSeconds") or 0) >= 300):
            continue
        top[str(uid)] = max(top[str(uid)], v.get("viewCounter") or 0)
        plat_text = NICO_ROCKMAN_NOT.sub(" ", text)
        gs = {g for g, rx in AGG.items() if rx.search(plat_text if g == "2D platformer" else text)}
        bucket = r.get("bucket", "")
        if not gs and bucket not in ("indie", "board roguelike"):  # the sweep's query-words fallback, never for board roguelike
            low = text.lower()
            for alt in (r.get("q") or "").split(" OR "):
                words = [w for w in alt.lower().split() if w not in ("ゲーム", "ゲーム実況", "インディーゲーム")]
                if words and all(w in low for w in words):
                    gs.add(bucket)
                    break
        vids.setdefault(cid, (str(uid), set()))[1].update(gs)
    by_user = defaultdict(list)
    for uid, gs in vids.values():
        if gs:
            by_user[uid].append(gs)
    genres = {}
    for uid, xs in by_user.items():
        cnt, n = Counter(g for gs in xs for g in gs), len(xs)
        genres[uid] = [g for g, c in cnt.most_common() if c >= 2 or c / n >= 0.3] or [cnt.most_common(1)[0][0]]
    return genres, top


def niconico(rows):
    genres, top = nico_genres()
    out = []
    for r in rows:
        uid = r["id"].split(":", 1)[1]
        g = genres.get(uid)
        if not g or ((r.get("followers") or 0) < 10 and top.get(uid, 0) < 100):  # no genre left, or no reach at all
            continue
        r["genres"] = g
        L = r.get("links") or {}
        if "x" in L and NICO_BAD_X.match(handle(L["x"])):
            del L["x"]
        if NICO_BAD_SITE.search(L.get("website", "")):
            del L["website"]
        out.append(r)
    return out


# ---- twitch_games (SullyGnome per-game channel lists + public Twitch page JSON-LD) ----
TW_AGENCY = re.compile(r"@(ggtalentgroup\.com|mythictalent\.com|nani\.gg|vico\.gg|clovertalent\.gg|wmeagency\.com|rodmgmt\.com|notmanagement\.no|"
                       r"yogscast\.com|fixated\.com|loaflive\.com|3secdelay\.com|sanwa-d\.co\.jp|xpinfluence\.com|volos-agency\.com)$", re.I)
TW_DROP = re.compile(r"lewdtuber|\bI stream the creation of\b", re.I)
SITE_NOT_OWN = re.compile(r"myanimelist\.net|balatromp\.com|canva\.link|creator-spring\.com|myspreadshop\.com|acggoods\.com|designstore\.jp", re.I)


def alike(h, *names):
    h = build.norm(h)
    for o in map(build.norm, names):
        if h and o:
            a, b = (h, o) if len(h) <= len(o) else (o, h)
            if a in b or any(a[i:i + 4] in b for i in range(len(a) - 3)):
                return True
    return False


def own_site(url, *names):
    """The site's own label (or a carrd/wix-style subdomain) must look like the creator: tip, merch and game sites are not theirs."""
    host = re.sub(r"^https?://(www\.)?", "", url).split("/")[0].lower()
    p = host.split(".")
    label = p[0] if len(p) > 2 and p[-2] not in ("co", "com") else p[-2] if len(p) >= 2 else host
    if len(p) > 2 and p[-2] in ("co", "com") and len(p[-1]) == 2:
        label = p[-3]
    return alike(label, *names)


def twitch_games(rows):
    out = []
    for r in rows:
        if TW_DROP.search(r.get("description") or ""):
            continue
        em = r.get("email") or []
        r["email"] = [e for e in ([em] if isinstance(em, str) else em) if e and not TW_AGENCY.search(e)]
        L = r.get("links") or {}
        w = L.get("website", "")
        m = re.match(r"^https?://([a-z0-9-]+\.bsky\.social)/?$", w, re.I)
        if m:
            L.setdefault("bluesky", "https://bsky.app/profile/" + m.group(1).lower())
        if w and (m or SITE_NOT_OWN.search(w) or not own_site(w, r["id"].split(":", 1)[1], r.get("name") or "")):
            del L["website"]
        if r.get("followers") == 0:
            r["followers"] = None
        out.append(r)
    return out


# ---- wikidata (public SPARQL mirrors of Wikidata) ----
KANA = re.compile(r"[\u3040-\u30ff]")
WD_POS = re.compile(r"let'?s ?play\w*|ゲーム実況|実況者|実況|配信者|video ?game (critic|journalist|reviewer|youtuber|streamer|commentator)|"
                    r"game (critic|journalist|reviewer)|gaming (youtuber|channel|streamer|content|creator|personality)|video ?games?|\bgaming\b|"
                    r"speedrun\w*|vtuber|variety|horror|indie|ホラー|游戏|遊戲|ゲーム|ストリーマー|主播", re.I)
WD_CREATOR = re.compile(r"let'?s ?play|ゲーム実況|実況者|vtuber|speedrun|video game (critic|journalist)|variety|horror|indie", re.I)
WD_ESPORTS = re.compile(r"professional gamer|pro ?gamer|e-?sports?|caster\b|(?<!sports )commentator|プロゲーマー|ゲームキャスター|职业选手|電競|电竞|"
                        r"\b(League of Legends|Fortnite|Counter-Strike|CS:?GO|Valorant|Overwatch|StarCraft|Dota|Call of Duty|Warzone|Apex|PUBG|"
                        r"Rainbow Six|Rocket League|FIFA|Smash|Hearthstone|Tekken|Street Fighter|fighting game) (player|pro|caster)", re.I)
WD_NONGAME = re.compile(r"\b(musician|singer|rapper|actor|actress|boxer|football|footballer|soccer|basketball|MMA|mixed martial|wrestler|dancer|"
                        r"model|idol|chess|poker|politic\w*|Breadtuber|left-leaning|comedian|cosplayer|fashion|beauty|fitness|chef|athlete|"
                        r"entrepreneur|businessperson|film director|television (producer|presenter)|software engineer|aerial)\b|"
                        r"アイドル|歌手|格闘家|お笑い|俳優|女優|モデル|ミュージシャン|政治", re.I)


def wikidata(rows):
    yt_known = {"yt:" + c["id"] for c in build.load("yt_channels.jsonl")}
    tw_other = set()
    for x in build.extra_rows():
        if x["_file"] != "wikidata.jsonl":
            for u in (x.get("url") or "", (x.get("links") or {}).get("twitch") or ""):
                m = re.search(r"twitch\.tv/([A-Za-z0-9_]+)", u)
                if m:
                    tw_other.add(m.group(1).lower())
    out = []
    for r in rows:
        L, d = r.get("links") or {}, r.get("description") or ""
        h = re.sub(r"\s*\([^()]*\)\s*$", "", d)  # description without the '(occupations; field)' tail
        if r["market"] == "other" and (r.get("language") or "").startswith("en"):
            r["market"] = "US"
        if r["market"] == "other" and KANA.search(r["name"] + d):
            r["market"], r["language"] = "JP", "ja"
        if re.search(r"twitch\.tv/\d+$", L.get("twitch", "")):
            L.pop("twitch")  # numeric user id, not a channel URL
        uc = L.get("youtube", "").rstrip("/").rsplit("/", 1)[-1]
        if "yt:" + uc in yt_known:
            r["matches"] = "yt:" + uc  # enrichment only: email + X/IG onto the known channel
            out.append(r)
            continue
        tw = L.get("twitch", "").rstrip("/").rsplit("/", 1)[-1].lower()
        if tw and tw in tw_other:
            out.append(r)  # also seen streaming one of the genre games
            continue
        if r["market"] not in ("US", "JP", "CN"):
            continue
        if not (r.get("email") or any(k in L for k in ("x", "instagram", "discord", "bluesky"))):
            continue
        if WD_NONGAME.search(h or d) and not WD_CREATOR.search(h):
            continue
        if WD_ESPORTS.search(d) and not WD_CREATOR.search(d):
            continue
        if re.search(r"minecraft", d, re.I) and not re.search(r"let'?s ?play|vtuber|variety|horror|indie|speedrun|ゲーム実況", d, re.I):
            continue
        if not (WD_POS.search(h) or WD_CREATOR.search(d) or r.get("email")):
            continue
        if r["platform"] == "YouTube" and r.get("followers") is not None and r["followers"] < 100 and not r.get("email"):
            continue
        if r["platform"] == "Wikidata" and not r.get("email") and (r.get("followers") or 0) < 2000:
            continue
        out.append(r)
    return out


# ---- hatena (Hatena Bookmark search -> Hatena / note.com game blogs) ----
def hatena(rows):
    """The verifier's title-based relevance rules (franchise/gacha diaries, tabletop, general or AI blogs, tiny blogs) were run on the
    raw archive pages once; the kept ids are in extra/orig/hatena_keep.json."""
    keep = set(json.load(open(os.path.join(ORIG, "hatena_keep.json"))))
    return [r for r in rows if r["id"] in keep]


# ---- round 3 (2026-12-30): verifier keep-lists + per-row fixes in extra/orig/<key>_keep.json / <key>_fixes.json,
# then the same family cleaner as round 2 ----
MAIL_TYPO = {"gmial.com": "gmail.com", "gmai.com": "gmail.com", "gamil.com": "gmail.com"}
NO_EMAIL = {"rumimaru@seigura.com", "noixstaff@st-noix.jp"}  # openrec: programme fan-mail / agency inboxes
POD_DROP = re.compile(r"\besports?\b|\bCDL\b|\bCS2\b|counter-?strike|\bOpTic\b|\bLCK\b|\bLEC\b|\bLCS\b|\bigaming\b|casino|"
                      r"\bslots?\b|gambl|betting|NotebookLM|Gemini Notebook|AI[- ]generated|horror movies", re.I)


def verified(key, family=None):
    def fn(rows):
        keep = set(json.load(open(os.path.join(ORIG, key + "_keep.json"))))
        fp = os.path.join(ORIG, key + "_fixes.json")
        fixes = json.load(open(fp)) if os.path.exists(fp) else {}
        out = []
        for r in rows:
            if r["id"] not in keep:
                continue
            fx = dict(fixes.get(r["id"], {}))
            yt = fx.pop("_yt", None)  # verifier's better YouTube link (handle resembling the login)
            r.update(fx)
            if yt:
                r.setdefault("links", {})["youtube"] = yt
            em = r.get("email") or []
            em = [e.strip() for e in ([em] if isinstance(em, str) else em) if e]
            em = [e.split("@")[0] + "@" + MAIL_TYPO.get(e.split("@")[-1].lower(), e.split("@")[-1]) for e in em]
            r["email"] = [e for e in em if e.lower() not in NO_EMAIL]
            L = r.get("links") or {}
            if "%" in L.get("youtube", ""):
                L["youtube"] = urllib.parse.unquote(L["youtube"])
            if key == "podcasts2" and POD_DROP.search(f"{r.get('name', '')} {r.get('description', '')}"):
                continue
            out.append(r)
        return family(out) if family else out
    return fn


CLEAN = {"podcasts": podcasts, "bluesky": bluesky, "press": press, "niconico": niconico, "twitch_games": twitch_games,
         "wikidata": wikidata, "hatena": hatena,
         "twitch_games2": verified("twitch_games2", twitch_games), "bluesky2": verified("bluesky2", bluesky),
         "press2": verified("press2", press), "podcasts2": verified("podcasts2", podcasts), "openrec": verified("openrec")}


def main():
    os.makedirs(ORIG, exist_ok=True)
    for key, fn in CLEAN.items():
        src, dst = os.path.join(ORIG, key + ".jsonl"), os.path.join(XD, key + ".jsonl")
        if not os.path.exists(src):
            if not os.path.exists(dst):
                continue
            shutil.copy(dst, src)
        rows = [json.loads(l) for l in open(src, encoding="utf-8") if l.strip()]
        out = fn(rows)
        with open(dst, "w", encoding="utf-8") as f:
            for r in out:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        em = sum(bool(r.get("email")) for r in out)
        print(f"{key}: {len(rows):,} -> {len(out):,} rows, {em:,} with email, markets {dict(Counter(r.get('market') for r in out))}")


if __name__ == "__main__":
    main()
