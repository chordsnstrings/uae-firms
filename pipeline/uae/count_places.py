import json, os, re, subprocess, sys
"""Free count of UAE Google Maps listings: Places Aggregate API computeInsights (Pro SKU, 5,000 free requests/month; ~22 used).
Counts operational places per Table A category, plus closed ones. Output data/interim/uae_place_counts.json."""
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
D = ROOT + "/data/interim"
if not os.path.exists(D + "/types.md"):
    subprocess.run(["curl", "-sS", "-m", "60", "-o", D + "/types.md",
                    "https://developers.google.com/maps/documentation/places/web-service/place-types.md.txt"], check=True)
CATS = ["Automotive", "Business", "Culture", "Education", "Entertainment and Recreation", "Facilities", "Finance",
        "Food and Drink", "Geographical Areas", "Government", "Health and Wellness", "Housing", "Lodging",
        "Natural Features", "Places of Worship", "Services", "Shopping", "Sports", "Transportation"]
lines = open(D + "/types.md").read().split("### Table A")[1].split("### Table B")[0].splitlines()
rows = [l for l in lines if l.startswith("| `")]
assert len(rows) == len(CATS), len(rows)
types = {c: re.findall(r"`([a-z0-9_]+)`", r) for c, r in zip(CATS, rows)}
UAE = "places/ChIJvRKrsd9IXj4RpwoIwFYv0zM"
calls = 0
def count(tf, status=None, region=UAE):
    global calls
    f = {"locationFilter": {"region": {"place": region}}, "typeFilter": tf}
    if status: f["operatingStatus"] = status
    calls += 1
    out = subprocess.run(["curl", "-sS", "-m", "120", "https://areainsights.googleapis.com/v1:computeInsights",
                          "-H", "Content-Type: application/json", "-H", "X-Goog-Api-Key: " + os.environ["GOOGLE_PLACES_API_KEY"],
                          "-d", json.dumps({"insights": ["INSIGHT_COUNT"], "filter": f})], capture_output=True, text=True).stdout
    j = json.loads(out)
    if "count" not in j and "error" in j: raise SystemExit(out)
    return int(j.get("count", 0))
# Google has no admin_area_level_1 for Dubai: its locality is used (Dubai row = country minus the other six, as a check)
EMIRATES = {"Abu Dhabi": "ChIJGczaTT5mXj4RBNmakTvGr4s", "Dubai": "ChIJRcbZaklDXz4RYlEphFBu5r0",
            "Sharjah": "ChIJ0Zp9hY5ZXz4RZlq4HHZvx2g", "Ajman": "ChIJHwyp6rZXXz4RerixWbtcrRE",
            "Umm Al Quwain": "ChIJP-14gXD99T4RGDyAmyB_vKE", "Ras Al Khaimah": "ChIJpwnSTA5x9j4RD-KEpgxnnrk",
            "Fujairah": "ChIJX7kokD0y9D4RvDyz2xuxwaY"}
NONBIZ = {"Geographical Areas", "Natural Features", "Places of Worship", "Government", "Housing", "Transportation", "Facilities"}
biz = [t for c in CATS if c not in NONBIZ for t in types[c]]
if sys.argv[1:] == ["emirates"]:
    res = json.load(open(D + "/uae_place_counts.json")); res["emirates"] = {}
    for e, pid in EMIRATES.items():
        r = res["emirates"][e] = {c: count({"includedTypes": types[c]}, region="places/" + pid)
                                  for c in CATS if c not in ("Geographical Areas",)}
        r["business_total"] = count({"includedTypes": biz}, region="places/" + pid)
        r["perm_closed"] = count({"includedTypes": biz}, ["OPERATING_STATUS_PERMANENTLY_CLOSED"], region="places/" + pid)
        print(e, r["business_total"], flush=True)
    res["emirates_calls"] = calls
    json.dump(res, open(D + "/uae_place_counts.json", "w"), indent=1); print("calls", calls); sys.exit()
res = {"categories": {}}
for c in CATS:
    if c == "Geographical Areas": continue
    res["categories"][c] = count({"includedTypes": types[c]})
    print(c, res["categories"][c], flush=True)
allt = [t for c in CATS if c != "Geographical Areas" for t in types[c]]
res["business_total"] = count({"includedTypes": biz}); print("business total", res["business_total"])
res["all_total"] = count({"includedTypes": allt}); print("all total", res["all_total"])
res["business_closed_temp"] = count({"includedTypes": biz}, ["OPERATING_STATUS_TEMPORARILY_CLOSED"])
res["business_closed_perm"] = count({"includedTypes": biz}, ["OPERATING_STATUS_PERMANENTLY_CLOSED"])
print("temp closed", res["business_closed_temp"], "perm closed", res["business_closed_perm"])
res["calls"] = calls
json.dump(res, open(D + "/uae_place_counts.json", "w"), indent=1)
print("calls", calls)
