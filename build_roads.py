#!/usr/bin/env python3
"""Build roads.json: the named streets around the listings, from OpenStreetMap.

The app uses this to work out which street the car is on, so it only reads out
homes on that street (not ones on the road behind). Streets rarely change, so run
this once, and again only if you add suburbs to listings.json.

Usage:  python3 build_roads.py
Road data © OpenStreetMap contributors, available under the ODbL.
"""
import json, time, urllib.parse, urllib.request
from datetime import datetime, timezone

MIRRORS = [
    "https://overpass-api.de/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]
ROAD_TYPES = "motorway|trunk|primary|secondary|tertiary|unclassified|residential|living_street|service"
PAD = 0.004  # degrees (~400 m) around the listings


def bbox_from_listings():
    with open("listings.json") as f:
        listings = json.load(f)["listings"]
    lats = [l["lat"] for l in listings]
    lngs = [l["lng"] for l in listings]
    return min(lats) - PAD, min(lngs) - PAD, max(lats) + PAD, max(lngs) + PAD


def overpass(query):
    body = urllib.parse.urlencode({"data": query}).encode()
    last = None
    for url in MIRRORS:
        try:
            req = urllib.request.Request(url, data=body, headers={"User-Agent": "reconz-hackathon-driveby"})
            with urllib.request.urlopen(req, timeout=90) as r:
                return json.load(r)
        except Exception as e:  # try the next mirror
            last = e
            time.sleep(1)
    raise SystemExit(f"All Overpass mirrors failed: {last}")


def main():
    s, w, n, e = bbox_from_listings()
    data = overpass(f'[out:json][timeout:60];way["highway"~"^({ROAD_TYPES})$"]["name"]({s},{w},{n},{e});out tags geom;')
    ways = [{
        "n": el["tags"]["name"],
        "c": [[round(p["lat"], 5), round(p["lon"], 5)] for p in el["geometry"]],
    } for el in data["elements"] if el.get("geometry")]
    out = {
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "attribution": "© OpenStreetMap contributors (ODbL)",
        "ways": ways,
    }
    with open("roads.json", "w") as f:
        json.dump(out, f, separators=(",", ":"))
    print(f"Wrote {len(ways)} named road segments to roads.json")


if __name__ == "__main__":
    main()
