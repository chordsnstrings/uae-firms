"""Twitch streamers of indie games in the user's four genres, via the official Helix API only.

  TWITCH_CLIENT_ID=... python pipeline/creators/twitch.py games     # category ids for GAMES
  TWITCH_CLIENT_ID=... python pipeline/creators/twitch.py videos    # most-watched VODs of the last month + live streams -> streamers
  TWITCH_CLIENT_ID=... python pipeline/creators/twitch.py users     # bios (emails, links), partner/affiliate
  python pipeline/creators/twitch.py bios      # no key: bio from the public channel page of every Twitch link we hold

The app access token is a network secret the proxy adds to requests for api.twitch.tv (Bearer); the Client-Id (public) comes
from env TWITCH_CLIENT_ID. Panels on a channel's About page (where most business emails sit) are not in the official API and are
left for a manual look, like YouTube About pages.
"""
import glob, html, json, os, re, subprocess, sys, time, urllib.parse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor

D = os.path.join(os.path.dirname(__file__), "..", "..", "data", "interim", "creators")
GAMES_F, VODS_F, STREAMERS_F, USERS_F, BIOS_F = (os.path.join(D, f) for f in ("twitch_games.json", "twitch_vods.jsonl", "twitch_streamers.jsonl",
                                                                                "twitch_users.jsonl", "twitch_bios.jsonl"))
H, C, P, B = "Horror", "Cozy & casual", "2D platformer", "Board & deck roguelike"
GAMES = {
    H: ["Phasmophobia", "Lethal Company", "Content Warning", "R.E.P.O.", "Mouthwashing", "The Mortuary Assistant", "The Exit 8", "Platform 8",
        "Buckshot Roulette", "Iron Lung", "DREDGE", "Sorry We're Closed", "SIGNALIS", "Amnesia: The Bunker", "Choo-Choo Charles", "Escape the Backrooms",
        "Poppy Playtime", "Five Nights at Freddy's", "Labyrinthine", "Pacify", "Bigfoot", "Fears to Fathom - Home Alone", "Inside the Backrooms"],
    C: ["Stardew Valley", "Fields of Mistria", "Unpacking", "A Little to the Left", "Dinkum", "Spiritfarer", "Cozy Grove", "Wylde Flowers", "Coral Island",
        "Sun Haven", "Palia", "Slime Rancher 2", "Potion Craft: Alchemist Simulator", "Tiny Glade", "Townscaper", "A Short Hike", "Strange Horticulture",
        "Lil Gator Game", "Ooblets", "Garden Life: A Cozy Simulator"],
    P: ["Celeste", "Hollow Knight", "Hollow Knight: Silksong", "Animal Well", "Nine Sols", "Blasphemous 2", "Pizza Tower", "Dead Cells", "Cuphead",
        "Super Meat Boy", "Ori and the Will of the Wisps", "Shovel Knight: Treasure Trove", "Rain World", "Katana ZERO", "Jump King",
        "Getting Over It with Bennett Foddy", "Pogostuck: Rage With Your Friends", "Prince of Persia: The Lost Crown"],
    B: ["Balatro", "Slay the Spire", "Slay the Spire 2", "Inscryption", "Dicey Dungeons", "Luck be a Landlord", "Loop Hero", "Monster Train",
        "Monster Train 2", "Backpack Battles", "Peglin", "Wildfrost", "Cobalt Core", "Across the Obelisk", "Shogun Showdown", "Ballionaire"],
}
VOD_PAGES = {"": 5, "ja": 2, "zh": 2}  # language filter -> pages of 100 most-watched VODs (last month)


def api(path, params):
    url = "https://api.twitch.tv/helix/" + path + "?" + urllib.parse.urlencode(params, doseq=True)
    for attempt in range(6):
        try:
            p = subprocess.run(["curl", "-s", "--max-time", "30", url, "-H", "Client-Id: " + os.environ["TWITCH_CLIENT_ID"],
                                "-H", "Authorization: Bearer placeholder", "-w", "\n%{http_code}"], capture_output=True, text=True, timeout=40)
            text, _, code = p.stdout.rpartition("\n")
        except subprocess.TimeoutExpired:
            code, text = "0", ""
        if code == "200":
            return json.loads(text)
        if code in ("401", "403", "400"):
            sys.exit(f"Twitch {code}: {text[:200]}")
        time.sleep(min(60, 5 * (attempt + 1)))
    return {"data": []}


def cmd_games():
    names = [g for gs in GAMES.values() for g in gs]
    out = {}
    for i in range(0, len(names), 100):
        for g in api("games", {"name": names[i:i + 100]})["data"]:
            out[g["name"].lower()] = g["id"]
    games = {genre: {n: out[n.lower()] for n in gs if n.lower() in out} for genre, gs in GAMES.items()}
    json.dump(games, open(GAMES_F, "w"), ensure_ascii=False, indent=1)
    missing = [n for n in names if n.lower() not in out]
    print(f"{sum(map(len, games.values()))} of {len(names)} categories found; missing: {missing}")


def pages(path, params, n):
    rows, cur = [], None
    for _ in range(n):
        j = api(path, dict(params, first=100, **({"after": cur} if cur else {})))
        rows += j.get("data", [])
        cur = (j.get("pagination") or {}).get("cursor")
        if not cur:
            break
    return rows


def cmd_videos():
    games = json.load(open(GAMES_F))
    jobs = [(genre, name, gid, lang, n) for genre, gs in games.items() for name, gid in gs.items() for lang, n in VOD_PAGES.items()]
    jobs += [(genre, name, gid, "live", 3) for genre, gs in games.items() for name, gid in gs.items()]

    def run(job):
        genre, name, gid, lang, n = job
        if lang == "live":
            rows = pages("streams", {"game_id": gid}, n)
        else:
            rows = pages("videos", dict({"game_id": gid, "period": "month", "sort": "views", "type": "archive"}, **({"language": lang} if lang else {})), n)
        return genre, name, lang, rows

    with open(VODS_F, "w") as fh, ThreadPoolExecutor(4) as ex:
        for genre, name, lang, rows in ex.map(run, jobs):
            for r in rows:
                fh.write(json.dumps({"genre": genre, "game": name, "src": "live" if lang == "live" else "vod", "user_id": r["user_id"],
                                     "login": r["user_login"], "name": r["user_name"], "language": r.get("language", ""),
                                     "views": r.get("view_count", r.get("viewer_count", 0)), "title": r.get("title", ""),
                                     "date": (r.get("created_at") or r.get("started_at") or "")[:10]}, ensure_ascii=False) + "\n")
    agg = defaultdict(lambda: {"games": Counter(), "genres": Counter(), "vod_views": [], "live_viewers": 0, "langs": Counter(), "titles": [], "last": ""})
    for l in open(VODS_F):
        v = json.loads(l)
        a = agg[v["user_id"]]
        a.update(user_id=v["user_id"], login=v["login"], name=v["name"])
        a["games"][v["game"]] += 1; a["genres"][v["genre"]] += 1; a["langs"][v["language"]] += 1
        a["last"] = max(a["last"], v["date"])
        if v["src"] == "vod":
            a["vod_views"].append(v["views"])
        else:
            a["live_viewers"] = max(a["live_viewers"], v["views"])
        if len(a["titles"]) < 6 and v["title"] not in a["titles"]:
            a["titles"].append(v["title"])
    with open(STREAMERS_F, "w") as fh:
        for a in agg.values():
            fh.write(json.dumps(dict(a, games=dict(a["games"]), genres=dict(a["genres"]), langs=dict(a["langs"])), ensure_ascii=False) + "\n")
    print(f"{sum(1 for _ in open(VODS_F)):,} VODs/streams -> {len(agg):,} streamers")


def cmd_users():
    ids = [json.loads(l)["user_id"] for l in open(STREAMERS_F)]
    with open(USERS_F, "w") as fh:
        for i in range(0, len(ids), 100):
            for u in api("users", {"id": ids[i:i + 100]})["data"]:
                fh.write(json.dumps({k: u.get(k) for k in ("id", "login", "display_name", "description", "broadcaster_type", "created_at",
                                                           "profile_image_url")}, ensure_ascii=False) + "\n")
    print(f"{sum(1 for _ in open(USERS_F)):,} profiles")


def bio(login):
    """The channel page (allowed by twitch.tv/robots.txt) carries the streamer's bio as its meta description."""
    for attempt in range(4):
        try:
            page = subprocess.run(["curl", "-sL", "--max-time", "40", "-A", "Mozilla/5.0 (creator contact finder)", "https://www.twitch.tv/" + login],
                                  capture_output=True, text=True, timeout=50, errors="replace").stdout
        except subprocess.TimeoutExpired:
            page = ""
        m = re.search(r'<meta property="og:description" content="([^"]*)"', page)
        if m:
            break
        time.sleep(4 * (attempt + 1))  # an uncached page usually serves in full ~4 s later
    text = html.unescape(m.group(1)) if m else ""
    text = re.sub(r"\s*[—-]?\s*[^—]*?\s*streams live on Twitch! Check out their videos, sign up to chat, and join their community\.\s*$", "", text).strip()
    return {"login": login, "ok": bool(m), "bio": text}


def cmd_bios():
    sys.path.insert(0, os.path.dirname(__file__))
    import build
    logins = sorted({m.group(1).lower() for r in build.main(write=False)
                     for m in [re.search(r"twitch\.tv/([A-Za-z0-9_]{3,25})", r["links"].get("twitch", ""))] if m} - {"videos", "directory", "settings"}
                    - {x["id"].split(":", 1)[1] for x in build.extra_rows() if x["_file"] == "twitch_games.jsonl"}  # page already read by that sweep
                    - {p["login"] for f in glob.glob(os.path.join(build.D, "extra", "*_raw", "twitch_pages.jsonl"))
                       for p in map(json.loads, open(f)) if p.get("ok")})  # pages read by later Twitch sweeps
    old = {b["login"]: b for b in map(json.loads, open(BIOS_F))} if os.path.exists(BIOS_F) else {}
    have = {k for k, b in old.items() if b["ok"]}  # failed reads are retried
    todo = [x for x in logins if x not in have]
    print(f"{len(logins)} Twitch channels linked, {len(todo)} to read", flush=True)
    with open(BIOS_F, "a") as fh, ThreadPoolExecutor(4) as ex:  # ~1 request/s overall
        for b in ex.map(bio, todo):
            b.update(emails=build.emails_in(b["bio"]), social=build.socials(b["bio"]))
            fh.write(json.dumps(b, ensure_ascii=False) + "\n"); fh.flush()
    last = {}
    for b in map(json.loads, open(BIOS_F)):
        if b["ok"] or b["login"] not in last:
            last[b["login"]] = b
    with open(BIOS_F, "w") as fh:
        fh.writelines(json.dumps(b, ensure_ascii=False) + "\n" for b in last.values())
    rows = list(last.values())
    print(f"{sum(r['ok'] for r in rows)} pages read, {sum(bool(r['bio']) for r in rows)} bios, {sum(bool(r['emails']) for r in rows)} with an email")


if __name__ == "__main__":
    {"games": cmd_games, "videos": cmd_videos, "users": cmd_users, "bios": cmd_bios}[sys.argv[1]]()
