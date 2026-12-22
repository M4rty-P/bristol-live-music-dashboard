#!/usr/bin/env python3
"""Collect Bristol live-music events from public structured event data."""
# Generated event data is committed even when it is a new untracked file.
import datetime as dt
import html
from html.parser import HTMLParser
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

class ListingParser(HTMLParser):
    """Capture visible text and links so ticket pages without JSON-LD can be read."""
    BLOCKS = {"br", "p", "div", "li", "h1", "h2", "h3", "h4", "section", "article"}

    def __init__(self):
        super().__init__()
        self.parts, self.links, self.active, self.length = [], [], None, 0

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in self.BLOCKS:
            self._append("\n")
        if tag == "a" and attrs.get("href"):
            self.active = {"href": urllib.parse.urljoin("https://www.gigantic.com", attrs["href"]),
                           "start": self.length, "text": ""}

    def handle_endtag(self, tag):
        if tag in self.BLOCKS:
            self._append("\n")
        if tag == "a" and self.active:
            self.active["end"] = self.length
            self.links.append(self.active)
            self.active = None

    def handle_data(self, data):
        self._append(data)

    def _append(self, value):
        self.parts.append(value)
        self.length += len(value)
        if self.active is not None:
            self.active["text"] += value

    def text(self):
        return html.unescape(" ".join("".join(self.parts).split()))


def gigantic_events(page, source_url):
    """Extract dated event cards from Gigantic venue pages without JSON-LD."""
    parser = ListingParser()
    parser.feed(page)
    visible = parser.text()
    if not visible:
        return []
    venue = "Thekla" if "/thekla" in source_url.lower() else "The Fleece"
    dates = re.compile(
        r"\b(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]*\.?\s+"
        r"(\d{1,2})(?:st|nd|rd|th)?\s+"
        r"(January|February|March|April|May|June|July|August|September|October|November|December)\s+(20\d{2})\b",
        re.I)
    months = {name.lower(): number for number, name in enumerate(
        ("January", "February", "March", "April", "May", "June",
         "July", "August", "September", "October", "November", "December"), 1)}
    results = []
    for match in dates.finditer(visible):
        try:
            date = dt.date(int(match.group(3)), months[match.group(2).lower()], int(match.group(1)))
        except ValueError:
            continue
        if date.isoformat() < TODAY:
            continue
        pos = match.start()
        candidates = [link for link in parser.links
                      if abs(((link.get("start", 0) + link.get("end", 0)) // 2) - pos) < 900]
        candidates.sort(key=lambda link: abs(((link.get("start", 0) + link.get("end", 0)) // 2) - pos))
        chosen = None
        for link in candidates:
            href = link.get("href", "")
            label = " ".join(link.get("text", "").split()).strip()
            if ("gigantic.com" not in urllib.parse.urlparse(href).netloc.lower()
                    or "/venue/" in href or not label
                    or label.lower() in {"book tickets", "find more tickets & information",
                                          "contact venue for tickets", "join waiting list"}):
                continue
            if len(label) > 3:
                chosen = (label, href)
                break
        if not chosen:
            continue
        name, url = chosen
        name = re.sub(r"\s+", " ", html.unescape(name)).strip(" -|")
        if not name or name.lower() in {"thekla", "the fleece", "bristol"}:
            continue
        results.append({"name": name, "genres": ["Live music"], "date": date.isoformat(),
                        "venue": venue, "tickets": "Not announced", "url": url, "status": ""})
    return results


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
            if "gigantic.com/venue/bristol/" in source:
                discovered.extend(gigantic_events(page, source))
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
