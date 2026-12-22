#!/usr/bin/env python3
"""Collect Bristol live-music events from public structured event data."""
# Generated event data is committed even when it is a new untracked file.
import datetime as dt
import html
import json
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INDEX = ROOT / "index.html"
OUTPUT = ROOT / "events.json"
TODAY = dt.datetime.now(dt.timezone.utc).date().isoformat()
SOURCES = [
    "https://gigxchange.app/gigs/directory/bristol",
    "https://gigxchange.app/gigs/directory/bristol?page=2",
    "https://gigxchange.app/gigs/directory/bristol?page=3",
    "https://gigxchange.app/gigs/directory/bristol?page=4",
    "https://gigxchange.app/gigs/directory/bristol?page=5",
    "https://www.theklabristol.co.uk/live/",
    "https://www.gigantic.com/venue/bristol/thekla",
    "https://www.gigantic.com/venue/bristol/fleece",
    "https://www.songkick.com/venues/8185-fleece/calendar",
    "https://www.ticketmaster.co.uk/venue/254650",
    "https://www.livenation.co.uk/thekla-tickets-vdp4143",
    "https://www.visitbristol.info/whats-on/",
    "https://bristolbeacon.org/whats-on/",
    "https://thefleece.co.uk/whats-on/gigs/",
]
ALLOWED_HOSTS = ("gigxchange.app", "theklabristol.co.uk", "gigantic.com",
                 "visitbristol.info", "bristolbeacon.org", "thefleece.co.uk",
                 "songkick.com", "ticketmaster.co.uk", "livenation.co.uk")
OUTSIDE = re.compile(r"\b(Bath|Cheltenham|Glastonbury|Weston[- ]super[- ]Mare|Portishead|Keynsham|Yate|Thornbury|Clevedon|Nailsea|Cardiff|Exeter|Gloucester)\b", re.I)
UA = "Mozilla/5.0 (compatible; BristolLiveMusicDashboard/1.0; +https://github.com/M4rty-P/bristol-live-music-dashboard)"

def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,application/ld+json"})
    with urllib.request.urlopen(req, timeout=22) as response:
        if response.status >= 400:
            raise RuntimeError(f"HTTP {response.status}")
        return response.read().decode("utf-8", "replace")

def walk_events(value):
    if isinstance(value, list):
        for item in value:
            yield from walk_events(item)
    elif isinstance(value, dict):
        typ = value.get("@type", [])
        types = typ if isinstance(typ, list) else [typ]
        if any(str(t).lower() in ("event", "music event") for t in types):
            yield value
        for key, child in value.items():
            if key in ("@graph", "mainEntity", "itemListElement", "event"):
                yield from walk_events(child)

def jsonld_events(page):
    found = []
    pattern = r"""<script[^>]+type=["']application/ld\+json["'][^>]*>(.*?)</script>"""
    for raw in re.findall(pattern, page, re.I | re.S):
        try:
            found.extend(walk_events(json.loads(html.unescape(raw.strip()))))
        except Exception:
            continue
    return found

def as_text(value):
    if isinstance(value, dict):
        return str(value.get("name") or value.get("url") or "")
    if isinstance(value, list):
        return ", ".join(as_text(x) for x in value if as_text(x))
    return str(value or "").strip()

def event_from(item, source_url):
    name = as_text(item.get("name"))
    start = as_text(item.get("startDate"))[:10]
    loc = item.get("location") or {}
    venue = as_text(loc.get("name")) if isinstance(loc, dict) else as_text(loc)
    address = loc.get("address", {}) if isinstance(loc, dict) else {}
    locality = as_text(address.get("addressLocality")) if isinstance(address, dict) else ""
    region = as_text(address.get("addressRegion")) if isinstance(address, dict) else ""
    url = as_text(item.get("url")) or source_url
    if url.startswith("/"):
        url = urllib.parse.urljoin(source_url, url)
    try:
        date = dt.date.fromisoformat(start)
        parsed = urllib.parse.urlparse(url)
    except Exception:
        return None
    host = parsed.netloc.lower().removeprefix("www.")
    if (not name or date.isoformat() < TODAY or not venue or
        not (locality.lower() == "bristol" or "bristol" in (locality + " " + region).lower()) or
        OUTSIDE.search(venue) or parsed.scheme != "https" or
        not any(host == h or host.endswith("." + h) for h in ALLOWED_HOSTS)):
        return None
    offers = item.get("offers") or {}
    if isinstance(offers, list):
        offers = offers[0] if offers else {}
    price = offers.get("price") if isinstance(offers, dict) else None
    tickets = "£" + str(price) if price not in (None, "") else "Not announced"
    genre = item.get("genre") or []
    genres = [as_text(x) for x in genre] if isinstance(genre, list) else [as_text(genre)]
    genres = [x for x in genres if x][:5] or ["Live music"]
    venue = re.sub(r"^Bristol\s+(?!Beacon\b)", "", venue, flags=re.I)
    return {"name": name, "genres": genres, "date": date.isoformat(),
            "venue": venue, "tickets": tickets, "url": url, "status": ""}

def seed_events():
    source = INDEX.read_text(encoding="utf-8")
    match = re.search(r"const initialData = \[(.*?)\n      \];", source, re.S)
    if not match:
        return []
    block = match.group(1)
    rows = []
    pattern = re.compile(
        r"\{\s*name:\s*'((?:\\'|[^'])*)',\s*genres:\s*\[([^\]]*)\],"
        r"\s*date:\s*'([^']+)',\s*venue:\s*'((?:\\'|[^'])*)',"
        r"\s*tickets:\s*'((?:\\'|[^'])*)',\s*url:\s*'((?:\\'|[^'])*)',"
        r"\s*status:\s*'([^']*)',?\s*\}", re.S)
    for m in pattern.finditer(block):
        genres = re.findall(r"'((?:\\'|[^'])*)'", m.group(2))
        unescape = lambda value: value.replace("\\'", "'")
        rows.append({"name": unescape(m.group(1)), "genres": [unescape(x) for x in genres],
                     "date": m.group(3), "venue": unescape(m.group(4)),
                     "tickets": unescape(m.group(5)), "url": unescape(m.group(6)),
                     "status": m.group(7)})
    return rows

def main():
    previous = []
    if OUTPUT.exists():
        try:
            previous = json.loads(OUTPUT.read_text(encoding="utf-8")).get("events", [])
        except Exception:
            previous = []
    if not previous:
        previous = seed_events()
    discovered, checked, failed = [], 0, []
    for source in SOURCES:
        try:
            page = fetch(source)
            checked += 1
            for item in jsonld_events(page):
                event = event_from(item, source)
                if event:
                    discovered.append(event)
        except Exception as exc:
            failed.append(f"{source}: {exc}")
        time.sleep(0.25)
    if checked == 0:
        raise RuntimeError("Every source failed; preserving the previously published event list.")
    merged = {}
    for event in previous + discovered:
        try:
            date = dt.date.fromisoformat(event.get("date", ""))
        except Exception:
            continue
        if date.isoformat() < TODAY or not event.get("name") or not event.get("venue") or not event.get("url"):
            continue
        key = (re.sub(r"[^a-z0-9]", "", event["name"].lower()),
               event["date"], re.sub(r"[^a-z0-9]", "", event["venue"].lower()))
        if key not in merged:
            merged[key] = event
        else:
            old = merged[key]
            old["genres"] = list(dict.fromkeys((old.get("genres") or []) + (event.get("genres") or [])))
            if old.get("tickets") in ("", "Not announced") and event.get("tickets"):
                old["tickets"] = event["tickets"]
    events = sorted(merged.values(), key=lambda x: (x["date"], x["venue"], x["name"]))
    payload = {"events": events, "refreshedAt": dt.datetime.now(dt.timezone.utc).isoformat(),
               "sourcesChecked": checked, "sourcesFailed": len(failed),
               "sourceErrors": failed[:10]}
    OUTPUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Published {len(events)} future events; {checked}/{len(SOURCES)} sources responded.")
    if failed:
        print("Source failures: " + " | ".join(failed[:5]))

if __name__ == "__main__":
    main()
