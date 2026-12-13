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


def tidy(text):
    """Collapse the messy separators the address data sometimes has ('//', ' / ', double spaces)."""
    text = re.sub(r"\s*/+\s*", "/", text or "")
    text = re.sub(r"\s*,\s*", ", ", text)
    return re.sub(r"\s+", " ", text).strip(" ,/")


def speak_part(text):
    """Make a number or lot reference sound right: 13A -> 13 A, 1-5 -> 1 to 5, & -> and."""
    text = re.sub(r"(?i)\blot-", "Lot ", text)
    text = re.sub(r"(\d)\s*-\s*(\d)", r"\1 to \2", text)
    text = text.replace("&", " and ")
    text = re.sub(r"(\d)([A-Za-z])\b", lambda m: f"{m.group(1)} {m.group(2).upper()}", text)
    text = re.sub(r"(?i)^apt\.?\s*", "Apartment ", text)
    return re.sub(r"\s+", " ", text).strip()


def addresses(unit, number, street):
    """Return (display address, spoken address, street name) from the API's address parts."""
    unit, number, street = tidy(unit), tidy(number), tidy(street)
    # Some records put the street number in the street field ("Lot 3 /" + "3 Libby Lane").
    m = re.match(r"^(\d+[A-Za-z]?)\s+(.+)$", street)
    if m:  # NZ street names don't start with a number, so this is the house number
        number, street = tidy(f"{number}/{m.group(1)}" if number else m.group(1)), m.group(2)
    if unit:
        number = f"{unit}/{number}"
    number = tidy(number)
    # "13/A" means 13A, not unit 13 of house A
    number = re.sub(r"^(\d+)/([A-Za-z])$", r"\1\2", number)
    display = f"{number} {street}".strip()

    pre, _, main = number.rpartition("/") if "/" in number else ("", "", number)
    if not pre and ", " in number:  # "Lot 4, 3"
        pre, main = number.split(", ", 1)
    main_spoken = speak_part(main)
    if pre:
        pre_spoken = speak_part(pre)
        if re.match(r"^[A-Za-z]?\d+[A-Za-z]?$", pre):  # 2, 203, G02 -> Unit 2
            pre_spoken = f"Unit {pre_spoken}"
        elif re.match(r"^[\d,\s&-]+$", pre):  # 1-5, "5, 7, 8 & 9" -> Units ...
            pre_spoken = f"Units {pre_spoken}"
        spoken = f"{pre_spoken}, {main_spoken} {street}"
    else:
        spoken = f"{main_spoken} {street}"
    return display, spoken, street


def convert(item):
    a = item["attributes"]
    ad = a.get("address") or {}
    if a.get("listing-sub-type") in SKIP_TYPES:
        return None
    if not ad.get("latitude") or not ad.get("longitude"):
        return None  # off-plan lots and hidden addresses have no position
    address, spoken, street = addresses(ad.get("unit-number"), ad.get("street-number"), ad.get("street"))
    out = {
        "id": item["id"],
        "address": address,
        "spokenAddress": spoken,
        "street": street,
        "suburb": (ad.get("suburb-slug") or "").replace("-", " ").title(),
        "lat": float(ad["latitude"]),
        "lng": float(ad["longitude"]),
        "propertyType": (a.get("listing-sub-type") or "home").lower(),
        "bedrooms": a.get("bedroom-count") or 0,
        "bathrooms": a.get("bathroom-count") or 0,
        # 0 and 1 are placeholders in the API; apartments don't have a meaningful land area
        "landArea": a.get("land-area") if (a.get("land-area") or 0) >= 50
                    and a.get("listing-sub-type") != "Apartment" else None,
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
    # The same home is sometimes listed twice (e.g. by two agents): keep the newest listing.
    newest = {}
    for row in listings:
        key = row["address"].lower()
        if key not in newest or row.get("listedDate", "") > newest[key].get("listedDate", ""):
            newest[key] = row
    skipped += len(listings) - len(newest)
    listings = list(newest.values())
    out = {
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "suburbs": [SUBURBS.get(i, str(i)) for i in ids],
        "count": len(listings),
        "listings": listings,
    }
    with open("listings.json", "w") as f:
        json.dump(out, f, indent=1)
    print(f"Wrote {len(listings)} listings to listings.json ({skipped} skipped: no position, excluded type or duplicate)")


if __name__ == "__main__":
    main()
