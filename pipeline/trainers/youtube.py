"""Personal trainers / fitness coaches on YouTube (prospects for musclit.com: muscle-map Reels from gym clips).

Reuses pipeline/creators/youtube.py (same API key, same daily quota counter) with its own query list and files.

  python pipeline/trainers/youtube.py search     # data/interim/trainers/yt_search.jsonl
  python pipeline/trainers/youtube.py channels   # yt_channels.jsonl
  python pipeline/trainers/youtube.py videos     # yt_videos.jsonl (last 50 uploads: views, Shorts share, ...; 2 units/channel)
  python pipeline/trainers/youtube.py descs      # yt_descs.jsonl (contact lines of 6 latest video descriptions)
  python pipeline/trainers/youtube.py descs-deep # 25 latest videos for trainers still without an email
"""
import os, sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "creators"))
import youtube as yt  # noqa: E402

D = os.path.join(yt.ROOT, "data", "interim", "trainers")
os.makedirs(D, exist_ok=True)
yt.SEARCH, yt.CHANNELS, yt.VIDEOS, yt.DESCS, yt.FEATURED = (os.path.join(D, f) for f in ("yt_search.jsonl", "yt_channels.jsonl", "yt_videos.jsonl", "yt_descs.jsonl", "yt_featured.jsonl"))
yt.TOPIC_OK = r"fitness|health|sport|lifestyle|bodybuilding|food"

# (query, language, region, niche hint, pages)
Q = []
for q, g, n in [("personal trainer tips", "Coaching", 2), ("personal trainer", "Coaching", 1), ("online fitness coach", "Coaching", 1),
                ("exercise form tips", "Form & technique", 1), ("proper squat form", "Form & technique", 1), ("how to deadlift properly", "Form & technique", 1),
                ("exercise technique cues", "Form & technique", 1), ("muscle activation exercises", "Form & technique", 1),
                ("hypertrophy training tips", "Hypertrophy", 1), ("muscle building workout", "Hypertrophy", 1), ("back workout gym", "Hypertrophy", 1),
                ("shoulder workout gym", "Hypertrophy", 1), ("chest workout tips", "Hypertrophy", 1), ("leg day workout", "Hypertrophy", 1),
                ("glute workout", "Glutes & women's fitness", 1), ("women's fitness coach", "Glutes & women's fitness", 1),
                ("strength coach", "Strength & powerlifting", 1), ("powerlifting coach", "Strength & powerlifting", 1),
                ("physique coach", "Bodybuilding & physique", 1), ("bodybuilding coach", "Bodybuilding & physique", 1),
                ("calisthenics coach", "Calisthenics", 1), ("fat loss coach", "Fat loss", 1), ("mobility exercises coach", "Mobility & rehab", 1),
                ("kettlebell workout", "Functional", 1), ("fitness over 40", "Over 40", 1), ("home workout trainer", "Home workouts", 1),
                ("personal trainer day in the life", "Coaching", 1), ("gym tips for beginners", "Beginners", 1),
                ("exercise form shorts", "Form & technique", 1), ("gym tips shorts", "Beginners", 1), ("personal trainer shorts", "Coaching", 1),
                ("workout tips shorts", "Hypertrophy", 1)]:
    Q.append((q, "en", "US", g, n))
for q, g, region in [("personal trainer uk", "Coaching", "GB"), ("PT tips gym", "Coaching", "GB"), ("online coach fitness uk", "Coaching", "GB"),
                     ("personal trainer australia", "Coaching", "AU"), ("fitness coach australia", "Coaching", "AU"),
                     ("personal trainer canada", "Coaching", "CA")]:
    Q.append((q, "en", region, g, 1))
# round 2: wider net (886 channels from round 1)
for q, g in [("online personal trainer", "Coaching"), ("certified personal trainer", "Coaching"), ("nasm personal trainer", "Coaching"),
             ("fitness coach tips", "Coaching"), ("gym workout routine", "Hypertrophy"), ("full body workout gym", "Hypertrophy"), ("arm workout gym", "Hypertrophy"),
             ("ab workout gym", "Hypertrophy"), ("exercise tutorial gym", "Form & technique"), ("how to build muscle", "Hypertrophy"),
             ("strength training for women", "Glutes & women's fitness"), ("physical therapist exercises", "Mobility & rehab"),
             ("hybrid athlete training", "Functional"), ("hyrox training", "Functional"), ("crossfit coach", "Functional"),
             ("natural bodybuilding", "Bodybuilding & physique"), ("bodybuilding prep coach", "Bodybuilding & physique"), ("powerbuilding program", "Strength & powerlifting"),
             ("gym form check", "Form & technique"), ("glute exercises shorts", "Glutes & women's fitness"), ("muscle anatomy exercises", "Form & technique"),
             ("which muscles does this exercise work", "Form & technique"), ("evidence based training", "Hypertrophy"), ("personal trainer reacts", "Coaching")]:
    Q.append((q, "en", "US", g, 1))
for q, g, region in [("personal trainer london", "Coaching", "GB"), ("gym tips uk", "Beginners", "GB"), ("personal trainer sydney", "Coaching", "AU"),
                     ("online coach canada fitness", "Coaching", "CA")]:
    Q.append((q, "en", region, g, 1))
# round 3: trainer niches and formats not covered yet
for q, g in [("personal trainer tips for clients", "Coaching"), ("coach cues exercise", "Form & technique"), ("exercise swaps", "Form & technique"),
             ("best exercise for each muscle", "Hypertrophy"), ("biceps workout tips", "Hypertrophy"), ("triceps exercises gym", "Hypertrophy"),
             ("hamstring exercises", "Hypertrophy"), ("lat pulldown form", "Form & technique"), ("hip thrust form", "Glutes & women's fitness"),
             ("bench press form tips", "Form & technique"), ("squat mistakes", "Form & technique"), ("deadlift mistakes", "Form & technique"),
             ("female personal trainer", "Glutes & women's fitness"), ("fitness coach for women over 40", "Over 40"), ("postpartum fitness coach", "Glutes & women's fitness"),
             ("strength training over 50", "Over 40"), ("athletic performance coach", "Functional"), ("sports performance training", "Functional"),
             ("gym workout split", "Hypertrophy"), ("progressive overload explained", "Hypertrophy"), ("online coaching client transformation", "Coaching"),
             ("personal trainer vlog", "Coaching"), ("fitness instructor tips", "Coaching"), ("rehab exercises physio", "Mobility & rehab"),
             ("pilates strength workout", "Functional")]:
    Q.append((q, "en", "US", g, 1))
yt.Q = Q


def _no_mail():
    import importlib.util
    spec = importlib.util.spec_from_file_location("trainers_build", os.path.join(os.path.dirname(__file__), "build.py"))
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return {r["id"][3:] for r in m.main(write=False) if not r["emails"]}


yt.NO_MAIL = _no_mail

if __name__ == "__main__":
    {"search": yt.cmd_search, "channels": yt.cmd_channels, "videos": yt.cmd_videos, "descs": yt.cmd_descs,
     "descs-deep": lambda: yt.cmd_descs(deep=True)}[sys.argv[1]]()
