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
def count(tf, status=None):
    global calls
    f = {"locationFilter": {"region": {"place": UAE}}, "typeFilter": tf}
    if status: f["operatingStatus"] = status
    calls += 1
    out = subprocess.run(["curl", "-sS", "-m", "120", "https://areainsights.googleapis.com/v1:computeInsights",
                          "-H", "Content-Type: application/json", "-H", "X-Goog-Api-Key: " + os.environ["GOOGLE_PLACES_API_KEY"],
                          "-d", json.dumps({"insights": ["INSIGHT_COUNT"], "filter": f})], capture_output=True, text=True).stdout
    j = json.loads(out)
    if "count" not in j and "error" in j: raise SystemExit(out)
    return int(j.get("count", 0))
NONBIZ = {"Geographical Areas", "Natural Features", "Places of Worship", "Government", "Housing", "Transportation", "Facilities"}
res = {"categories": {}}
for c in CATS:
    if c == "Geographical Areas": continue
    res["categories"][c] = count({"includedTypes": types[c]})
    print(c, res["categories"][c], flush=True)
biz = [t for c in CATS if c not in NONBIZ for t in types[c]]
allt = [t for c in CATS if c != "Geographical Areas" for t in types[c]]
res["business_total"] = count({"includedTypes": biz}); print("business total", res["business_total"])
res["all_total"] = count({"includedTypes": allt}); print("all total", res["all_total"])
res["business_closed_temp"] = count({"includedTypes": biz}, ["OPERATING_STATUS_TEMPORARILY_CLOSED"])
res["business_closed_perm"] = count({"includedTypes": biz}, ["OPERATING_STATUS_PERMANENTLY_CLOSED"])
print("temp closed", res["business_closed_temp"], "perm closed", res["business_closed_perm"])
res["calls"] = calls
json.dump(res, open(D + "/uae_place_counts.json", "w"), indent=1)
print("calls", calls)
