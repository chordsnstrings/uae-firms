"""Clean the free extra-source sweeps (data/interim/creators/extra/<key>.jsonl) with the fixes their verifiers found.

First run copies each sweep to extra/orig/<key>.jsonl; every run reads orig and rewrites extra/<key>.jsonl, so it is
repeatable. build.extra() only reads top-level *.jsonl, so orig/ and *_raw/ are not ingested.

Usage: python pipeline/creators/extra_clean.py
"""
import json, os, re, shutil, sys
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


CLEAN = {"podcasts": podcasts, "bluesky": bluesky, "press": press, "niconico": niconico}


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
