#!/usr/bin/env python3
"""Build listings.json for the drive-by briefings demo.

Pulls current residential-for-sale listings from the same public search API the
realestate.co.nz website uses, and converts them into the small format the app reads.

Usage:  python3 build_listings.py            (Cockle Bay + Howick)
        python3 build_listings.py 722 470 11 (any suburb IDs)

Run it the night before filming so sold or withdrawn homes drop out.
"""
import json, re, sys, time, urllib.parse, urllib.request
from datetime import datetime, timezone

API = "https://platform.realestate.co.nz/search/v1/listings"
MEDIA = "https://mediaserver.realestate.co.nz"
SUBURBS = {722: "Cockle Bay", 470: "Howick"}  # suburb IDs used by the website's search
SKIP_TYPES = {"Retirement Living", "Multiple Properties"}


def fetch(suburb_id, offset):
    q = urllib.parse.urlencode({
        "filter[category][]": "res_sale", "filter[suburb][]": suburb_id,
        "page[limit]": 100, "page[offset]": offset,
    })
    req = urllib.request.Request(f"{API}?{q}", headers={
        "User-Agent": "reconz-hackathon-driveby", "Accept": "application/vnd.api+json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def money(text):
    m = re.search(r"\$\s?([\d,]+)", text or "")
    return int(m.group(1).replace(",", "")) if m else None


def sale_method(a):
    code, display = a.get("price-code"), a.get("price-display") or ""
    low = display.lower()
    if code == 5 or "auction" in low:
        return {"type": "auction", "date": a.get("auction-date")}
    if code == 7 or "deadline" in low:
        return {"type": "deadline", "date": a.get("deadline-date")}
    if "tender" in low:
        return {"type": "tender", "date": a.get("tender-date")}
    if code == 3 or "negotiation" in low:
        return {"type": "negotiation"}
    if code == 2 or low == "poa":
        return {"type": "poa"}
    if "enquir" in low and money(display):
        return {"type": "enquiriesOver", "price": money(display)}
    if money(display):
        return {"type": "asking", "price": money(display)}
    return {"type": "display", "text": display}


def price_reduced(history):
    """True if the latest price change went from one dollar figure to a lower one."""
    if not history:
        return False
    last = max(history, key=lambda h: h.get("created-date", ""))
    before, after = money(last.get("from-value")), money(last.get("to-value"))
    return bool(before and after and after < before)


def first_photo(photos):
    """URL of the listing's lead photo at a size that suits a phone card."""
    if not photos:
        return None
    p = min(photos, key=lambda x: x.get("order", 99))
    return f"{MEDIA}{p['base-url']}.crop.658x493.jpg?options=compress" if p.get("base-url") else None


def convert(item):
    a = item["attributes"]
    ad = a.get("address") or {}
    if a.get("listing-sub-type") in SKIP_TYPES:
        return None
    if not ad.get("latitude") or not ad.get("longitude"):
        return None  # off-plan lots and hidden addresses have no position
    unit, number, street = ad.get("unit-number") or "", ad.get("street-number") or "", ad.get("street") or ""
    address = f"{unit + '/' if unit else ''}{number} {street}".strip()
    spoken = f"{'Unit ' + unit + ', ' if unit else ''}{number} {street}".strip()
    out = {
        "id": item["id"],
        "address": address,
        "spokenAddress": spoken,
        "suburb": (ad.get("suburb-slug") or "").replace("-", " ").title(),
        "lat": float(ad["latitude"]),
        "lng": float(ad["longitude"]),
        "propertyType": (a.get("listing-sub-type") or "home").lower(),
        "bedrooms": a.get("bedroom-count") or 0,
        "bathrooms": a.get("bathroom-count") or 0,
        "landArea": a.get("land-area") or None,
        "saleMethod": sale_method(a),
        "listedDate": a.get("published-date"),
        "priceReduced": price_reduced(a.get("price-history")),
        "openHomes": [{"start": o["start"], "end": o["end"]} for o in a.get("open-homes") or []],
        "headline": a.get("header"),
        "priceDisplay": a.get("price-display"),
        "photo": first_photo(a.get("photos")),
        "url": a.get("website-full-url"),
    }
    return {k: v for k, v in out.items() if v not in (None, [], "")}


def main():
    ids = [int(x) for x in sys.argv[1:]] or list(SUBURBS)
    listings, skipped = [], 0
    for sid in ids:
        offset = 0
        while True:
            page = fetch(sid, offset)
            for item in page["data"]:
                row = convert(item)
                if row:
                    listings.append(row)
                else:
                    skipped += 1
            offset += 100
            if offset >= page["meta"]["totalResults"] or not page["data"]:
                break
            time.sleep(0.5)
    out = {
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "suburbs": [SUBURBS.get(i, str(i)) for i in ids],
        "count": len(listings),
        "listings": listings,
    }
    with open("listings.json", "w") as f:
        json.dump(out, f, indent=1)
    print(f"Wrote {len(listings)} listings to listings.json ({skipped} skipped: no position or excluded type)")


if __name__ == "__main__":
    main()
