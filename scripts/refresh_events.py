#!/usr/bin/env python3
"""Collect Bristol live-music events from public structured event data."""
# Generated event data is committed even when it is a new untracked file.
import datetime as dt
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Lock
from difflib import SequenceMatcher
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
    "https://gigxchange.app/gigs/venues/bristol/exchange",
    "https://www.headfirstbristol.co.uk/gigs-and-live-music",
    "https://bristolmusicweekly.co.uk/gigs",
    "https://www.thelouisiana.net/events",
    "https://www.skiddle.com/gigs/Bristol-/",
    "https://www.gigantic.com/venue/bristol/thekla",
    "https://www.gigantic.com/venue/bristol/fleece",
    "https://www.songkick.com/venues/8185-fleece/calendar",
    "https://www.livenation.co.uk/thekla-tickets-vdp4143",
    "https://www.visitbristol.info/whats-on/",
    "https://bristolbeacon.org/whats-on/",
]
ALLOWED_HOSTS = ("gigxchange.app", "theklabristol.co.uk", "gigantic.com",
                 "visitbristol.info", "bristolbeacon.org", "thefleece.co.uk",
                 "songkick.com", "ticketmaster.co.uk", "livenation.co.uk",
                 "headfirstbristol.co.uk", "thelouisiana.net", "skiddle.com")
OUTSIDE = re.compile(r"\b(Bath|Cheltenham|Glastonbury|Weston[- ]super[- ]Mare|Portishead|Keynsham|Yate|Thornbury|Clevedon|Nailsea|Cardiff|Exeter|Gloucester)\b", re.I)
UA = "Mozilla/5.0 (compatible; BristolLiveMusicDashboard/1.0; +https://github.com/M4rty-P/bristol-live-music-dashboard)"

# Verified artist-level classifications where general-purpose databases do not
# reliably identify the act. Keys use mb_key(); order is primary genre first.
# Verified unavoidable fees where ticketing checkout makes the minimum payable
# amount higher than the headline ticket price.
TICKET_PRICE_OVERRIDES = {
    ("jungle", "2027-06-19", "queen square"): "£71.18 (incl. £2.25 order processing fee)",
}

ARTIST_GENRE_OVERRIDES = {
    "marcusjames": ["Electronic", "Alternative electronic", "Jazz"],
    # Verified artist classifications used when MusicBrainz is unavailable.
    "obietrice": ["Hip-hop", "Rap"],
    "originalkoffee": ["Reggae", "Dancehall"],
    "lilaike": ["Reggae", "Soul"],
    "fredwesley": ["Funk", "Jazz"],
    "shewantsrevenge": ["Post-punk", "Indie"],
    "riskeeandtheridicule": ["Punk", "Hip-hop"],
    "asleepatthehelm": ["Metal", "Hardcore"],
    "keywest": ["Pop", "Rock", "Folk"],
    "lustforyouth": ["Electronic", "Indie"],
    "love": ["Psychedelic", "Folk", "Rock"],
    "gorerotted": ["Metal", "Hardcore"],
    "mcfly": ["Pop", "Rock"],
    "the1975": ["Pop", "Indie"],
    "dubkasm": ["Dub", "Reggae"],
    "absoluteamy": ["Soul", "R&B"],
    "robertarkinscommitments": ["Soul"],
    "chrishelme": ["Indie", "Rock"],
    "justradiohead": ["Alternative rock"],
    "atributetothestrokes": ["Indie", "Rock"],
    "suicidecommando": ["Electronic", "Industrial"],
    "beheaded": ["Metal", "Hardcore"],
    "outtapocket": ["Hardcore", "Metal"],
    "lightningbug": ["Shoegaze", "Indie"],
    "igluandhartly": ["Indie", "Pop"],
    "blackoutproblems": ["Alternative rock", "Indie"],
}

# Clear genre clues in event titles are useful when no artist metadata exists.
EVENT_TITLE_GENRE_HINTS = [
    (re.compile(r"\b(hardcore|metalcore|deathcore|metalheads|doom metal)\b", re.I), "Metal"),
    (re.compile(r"\b(punk|punks)\b", re.I), "Punk"),
    (re.compile(r"\b(post-punk)\b", re.I), "Post-punk"),
    (re.compile(r"\b(indie|shoegaze)\b", re.I), "Indie"),
    (re.compile(r"\b(jazz|bebop|swing)\b", re.I), "Jazz"),
    (re.compile(r"\b(blues)\b", re.I), "Blues"),
    (re.compile(r"\bska\b", re.I), "Ska"),
    (re.compile(r"\b(reggae|rocksteady|lovers rock)\b", re.I), "Reggae"),
    (re.compile(r"\bdancehall\b", re.I), "Dancehall"),
    (re.compile(r"\b(dub|dubkasm)\b", re.I), "Dub"),
    (re.compile(r"\b(drum ?& ?bass|drum and bass|dnb)\b", re.I), "Drum and bass"),
    (re.compile(r"\bjungle\s+(?:night|rave|party|session|djs?)\b", re.I), "Jungle"),
    (re.compile(r"\bgarage\s+(?:night|party|djs?|music)\b", re.I), "Garage"),
    (re.compile(r"\b(hip-hop|hip hop|rap(?:per|pers|ping)?)\b", re.I), "Hip-hop"),
    (re.compile(r"\b(salsa|samba|cumbia|afrobeat)\b", re.I), "World"),
    (re.compile(r"\b(folk|bluegrass|singer.songwriter|americana)\b", re.I), "Folk"),
    (re.compile(r"\b(techno)\b", re.I), "Techno"),
    (re.compile(r"\b(deep house|house music|house DJ|house night)\b", re.I), "House"),
    (re.compile(r"\b(djembe|afrobeat|afrobeat|afrobeats)\b", re.I), "World"),
    (re.compile(r"\b(shanty|sea shanty|ceilidh)\b", re.I), "Folk"),
    (re.compile(r"\b(nashville|country music)\b", re.I), "Country"),
    (re.compile(r"\b(garage|breakbeat)\b", re.I), "Electronic"),
    (re.compile(r"\b(disco)\b", re.I), "Disco"),
]

# Genre vocabulary is applied globally to descriptions extracted from event pages.
DESCRIPTION_GENRE_HINTS = [
    (re.compile(r"\b(hardcore punk|hardcore|post-hardcore)\b", re.I), "Hardcore"),
    (re.compile(r"\b(punk|punk rock|pop punk|skate punk)\b", re.I), "Punk"),
    (re.compile(r"\b(post-punk)\b", re.I), "Post-punk"),
    (re.compile(r"\b(heavy metal|metalcore|deathcore|alt-metallers?|alt-metal|nu-metal|metalheads?|metal (?:band|act|group|gig|night|music|show))\b", re.I), "Metal"),
    (re.compile(r"\b(alternative rock)\b", re.I), "Alternative rock"),
    (re.compile(r"\b(prog(?:ressive)? rock)\b", re.I), "Rock"),
    (re.compile(r"\b(indie rock|indie pop|indie)\b", re.I), "Indie"),
    (re.compile(r"\b(art pop|pop music|pop band|pop artist|pop act|pop)\b", re.I), "Pop"),
    (re.compile(r"\b(r&b|rhythm and blues|contemporary r&b)\b", re.I), "R&B"),
    (re.compile(r"(?<!lovers )\brock\b", re.I), "Rock"),
    (re.compile(r"\b(electronic|electronica|electro|synth-pop|synthpop)\b", re.I), "Electronic"),
    (re.compile(r"\btechno\b", re.I), "Techno"),
    (re.compile(r"\b(deep house|underground house|house in all its forms|house music|house DJ|house night|house set|house party)\b", re.I), "House"),
    (re.compile(r"\b(drum & bass|drum and bass|dnb)\b", re.I), "Drum and bass"),
    (re.compile(r"\bjungle\b", re.I), "Jungle"),
    (re.compile(r"\bgarage\b", re.I), "Garage"),
    (re.compile(r"\b(hip-hop|hip hop|rap)\b", re.I), "Hip-hop"),
    (re.compile(r"\bska\b", re.I), "Ska"),
    (re.compile(r"\bblues\b", re.I), "Blues"),
    (re.compile(r"\b(folk|singer[- ]songwriter)\b", re.I), "Folk"),
    (re.compile(r"\bjazz\b", re.I), "Jazz"),
    (re.compile(r"\b(reggae|rocksteady|lovers rock)\b", re.I), "Reggae"),
    (re.compile(r"\bdancehall\b", re.I), "Dancehall"),
    (re.compile(r"\bdub\b", re.I), "Dub"),
    (re.compile(r"\bsoul\b", re.I), "Soul"),
    (re.compile(r"\bfunk\b", re.I), "Funk"),
    (re.compile(r"\b(country|bluegrass|americana)\b", re.I), "Country"),
    (re.compile(r"\b(swing|jump jive|jive)\b", re.I), "Swing"),
    (re.compile(r"\b(afrobeat|afrobeats)\b", re.I), "Afrobeat"),
    (re.compile(r"\b(samba|salsa|cumbia|latin)\b", re.I), "Latin"),
    (re.compile(r"\bdisco\b", re.I), "Disco"),
    (re.compile(r"\b(ambient|drone)\b", re.I), "Ambient"),
    (re.compile(r"\bpsychedelic\b", re.I), "Psychedelic"),
    (re.compile(r"\b(electroclash|ghettotech)\b", re.I), "Electronic"),
    (re.compile(r"\bsoukous\b", re.I), "Soukous"),
    (re.compile(r"\bbroken beats?\b", re.I), "Broken beat"),
    (re.compile(r"\b(shoegaze|dream pop)\b", re.I), "Shoegaze"),
    (re.compile(r"\b(emo|emocore)\b", re.I), "Emo"),
    (re.compile(r"\b(math rock|post-rock)\b", re.I), "Post-rock"),
    (re.compile(r"\b(experimental|noise rock)\b", re.I), "Experimental"),
    (re.compile(r"\b(choral|choir|gospel)\b", re.I), "Gospel"),
    (re.compile(r"\b(classical|chamber music|orchestral)\b", re.I), "Classical"),
    (re.compile(r"\b(acoustic|singer-songwriter)\b", re.I), "Acoustic"),
]


def fetch(url, timeout=22):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,application/ld+json"})
    with urllib.request.urlopen(req, timeout=timeout) as response:
        if response.status >= 400:
            raise RuntimeError(f"HTTP {response.status}")
        return response.read().decode("utf-8", "replace")

def event_page_description(page):
    """Extract descriptions from common metadata and Event JSON-LD."""
    patterns = [
        r"<meta[^>]+(?:name|property)=[\"'](?:description|og:description|twitter:description)[\"'][^>]+content=[\"'](.*?)[\"']",
        r"<meta[^>]+content=[\"'](.*?)[\"'][^>]+(?:name|property)=[\"'](?:description|og:description|twitter:description)[\"']",
        r"\"description\"\s*:\s*\"((?:\\.|[^\"\\])*)\""
    ]
    values = []
    for pattern in patterns:
        values.extend(re.findall(pattern, page, re.I | re.S))
    clean = []
    for value in values:
        value = html.unescape(re.sub(r"<[^>]+>", " ", value))
        value = " ".join(value.replace("\\n", " ").split())
        if value and value not in clean:
            clean.append(value)
    # Headfirst event copy is usually in paragraph elements. Avoid the full
    # page body: menus and related-event links contain unrelated genre words.
    paragraphs = re.findall(r"<p\b[^>]*>(.*?)</p>", page, re.I | re.S)
    for paragraph in paragraphs:
        paragraph = re.sub(r"<(script|style)\b[^>]*>.*?</\1>", " ", paragraph, flags=re.I | re.S)
        paragraph = html.unescape(re.sub(r"<[^>]+>", " ", paragraph))
        paragraph = " ".join(paragraph.split())
        if paragraph and paragraph not in clean:
            clean.append(paragraph)
    return " ".join(clean)[:5000]


def genres_from_description(description):
    """Return recognised genres in the order they are actually mentioned."""
    text = description or ""
    matches = []
    for pattern, genre in DESCRIPTION_GENRE_HINTS:
        for match in pattern.finditer(text):
            matches.append((match.start(), match.end(), genre))
    found = []
    for _, _, genre in sorted(matches):
        if genre not in found:
            found.append(genre)
    return found


def explicit_event_genres(description):
    """Extract genres explicitly describing the event, not incidental influences.

    This is deliberately language-based rather than tied to individual event
    names. Explicit descriptions of what an act is playing take precedence over
    broad or erroneous tags supplied by an event aggregator.
    """
    text = " ".join(str(description or "").split())[:3000]
    candidates = []

    # Direct declarations such as "playing ska music" or "a tribute to the
    # birth of ska music" identify the event's defining genre. Stop at the
    # word "music" so later-mentioned influences cannot displace it.
    direct = re.compile(
        r"\b(?:playing|performing|tribute to(?: the birth of)?|"
        r"dedicated to)\s+(?:the\s+)?(?P<genre>[a-z][a-z -]{1,35}?)\s+music\b",
        re.I,
    )
    for match in direct.finditer(text):
        genres = genres_from_description(match.group("genre"))
        if genres:
            candidates.append((match.start(), [genres[0]]))

    # Coordinated genre bills immediately followed by an event format are
    # explicit event-level evidence too (for example, "DnB and Jungle night").
    # Keep the first named style primary and the remaining styles secondary.
    coordinated = re.compile(
        r"\b(?P<clause>(?:drum\s*(?:&|and)\s*bass|dnb|jungle|garage|house|"
        r"techno|reggae|dancehall|dub|punk|metal|hardcore|ska|jazz|blues|"
        r"folk|soul|funk|disco|hip-hop|country|electronic)"
        r"(?:\s*(?:,|and|&|/)\s*(?:drum\s*(?:&|and)\s*bass|dnb|"
        r"jungle|garage|house|techno|reggae|dancehall|dub|punk|metal|"
        r"hardcore|ska|jazz|blues|folk|soul|funk|disco|hip-hop|country|electronic)){1,3})"
        r"\s+(?:night|event|show|gig|party|session|takeover)\b",
        re.I,
    )
    for match in coordinated.finditer(text):
        genres = genres_from_description(match.group("clause"))
        if genres:
            candidates.append((match.start(), genres))

    # A genre immediately followed by an event format is direct event-level
    # evidence (for example, "a drum and bass night" or "a punk gig").
    for match in re.finditer(
        r"\b(?P<genre>drum\s*(?:&|and)\s*bass|dnb|jungle|garage|house|"
        r"techno|reggae|dancehall|dub|punk|metal|hardcore|ska|jazz|"
        r"blues|folk|soul|funk|disco|hip-hop|country|electronic)"
        r"\s+(?:night|event|show|gig|party|session|takeover)\b",
        text, re.I,
    ):
        genres = genres_from_description(match.group("genre"))
        if genres:
            candidates.append((match.start(), [genres[0]]))

    # Genre-led descriptions such as "contemporary folk and singer-songwriter
    # music" or "a night of reggae, dancehall and dub".
    for match in re.finditer(
        r"\b(?:contemporary\s+)?(?P<genre>folk|punk|ska|reggae|jazz|"
        r"blues|soul|funk|country|classical|gospel|metal|hip-hop|house|"
        r"techno|disco|electronic|ambient)\s+and\s+"
        r"(?:singer[- ]songwriter|[a-z -]{2,25})\s+music\b",
        text, re.I,
    ):
        genres = genres_from_description(match.group(0))
        if genres:
            candidates.append((match.start(), genres))

    # A clear event format followed by a genre list ("a night of reggae,
    # dancehall and dub") is event-level evidence, not a passing influence.
    for match in re.finditer(
        r"\b(?:night|session|party|show|event|festival|set|concert)\s+of\s+(?P<clause>[^.!?]{1,120})",
        text, re.I,
    ):
        clause = match.group("clause")
        if not re.search(r"\binfluences?\b|\binspired by\b", clause, re.I):
            genres = genres_from_description(clause)
            if genres:
                candidates.append((match.start(), genres))

    # Event copy often describes a coherent DJ set or bill as a sequence:
    # "sets going from garage to jungle". Preserve that order.
    for match in re.finditer(
        r"\b(?:sets? going from|moving from)\s+(?P<clause>[^.!?]{1,120})",
        text, re.I,
    ):
        clause = re.split(r"\b(?:will feature|featuring|with live)\b", match.group("clause"), maxsplit=1, flags=re.I)[0]
        genres = genres_from_description(clause)
        if genres:
            # "from X to Y" conventionally identifies Y as the destination and
            # defining style, while retaining X as a secondary influence.
            if len(genres) > 1:
                genres = [genres[-1]] + genres[:-1]
            candidates.append((match.start(), genres))

    # A DJ/record selection described as a list ("with reggae, rocksteady,
    # lovers rock, dancehall and dub — all on vinyl") is also explicit event
    # evidence. Restrict this rule to clear list/selection wording.
    for match in re.finditer(
        r"\bwith\s+(?P<clause>[^.!?]{1,150}?)(?=\s*[-—:]\s*(?:all|on vinyl|the music)|[.!?]|$)",
        text, re.I,
    ):
        clause = match.group("clause")
        if re.search(r",|\band\b", clause, re.I) and not re.search(
            r"\binfluences?\b|\binspired by\b", clause, re.I
        ):
            genres = genres_from_description(clause)
            if genres:
                candidates.append((match.start(), genres))

    if not candidates:
        return []
    # The earliest clear event-defining statement wins. Later influences,
    # support acts and venue copy are not allowed to rewrite it.
    return candidates[0][1]



def bristol_music_weekly_cards(page):
    """Extract event-specific notes from Bristol Music Weekly's gig cards."""
    results = []
    pattern = r"<h2\b[^>]*>(.*?)</h2>(.*?)(?=<h2\b|$)"
    for raw_title, raw_block in re.findall(pattern, page, re.I | re.S):
        title = html.unescape(re.sub(r"<[^>]+>", " ", raw_title))
        title = " ".join(title.split()).strip()
        block = re.sub(r"<(script|style)\b[^>]*>.*?</\1>", " ", raw_block, flags=re.I | re.S)
        block = html.unescape(re.sub(r"<[^>]+>", " ", block))
        block = " ".join(block.split())
        if not title or "BMW NOTE" not in block:
            continue
        note = block.split("BMW NOTE", 1)[1]
        note = re.split(r"(?:Read our live review|gig details|Original listing|Tickets)", note, maxsplit=1, flags=re.I)[0]
        note = " ".join(note.split())
        if note:
            results.append((title, note[:2500]))
    return results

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

def url_host(value):
    parsed = urllib.parse.urlparse(str(value or ""))
    return parsed.netloc.lower().removeprefix("www.") if parsed.scheme == "https" else ""


DESCRIPTION_HOSTS = {
    "headfirstbristol.co.uk", "theklabristol.co.uk", "thefleece.co.uk",
    "thelouisiana.net", "bristolbeacon.org", "gigantic.com", "skiddle.com",
    "ticketmaster.co.uk", "visitbristol.co.uk", "visitbristol.info",
}


def description_candidate_urls(event):
    primary = str(event.get("url") or "")
    candidates = [primary] + [
        str(item.get("url") or "") for item in (event.get("eventPages") or [])
        if isinstance(item, dict)
    ]
    urls = list(dict.fromkeys(
        url for url in candidates
        if url and url_host(url) in DESCRIPTION_HOSTS
    ))
    # Thekla detail pages routinely return 403, while their Gigantic ticket
    # pages are accessible and often carry the event copy and ticket details.
    if url_host(primary) == "theklabristol.co.uk":
        urls.sort(key=lambda url: 0 if url_host(url) == "gigantic.com" else 1)
    return urls


def page_type(url, performer_host="", organiser_host=""):
    host = url_host(url)
    path = urllib.parse.urlparse(str(url or "")).path.strip("/")
    if not host:
        return ""
    # Provider and venue domains keep their actual role even when the same
    # platform also hosts an artist profile or organiser account.
    if any(host == h or host.endswith("." + h) for h in (
        "theklabristol.co.uk", "thefleece.co.uk", "thelouisiana.net", "bristolbeacon.org"
    )):
        return "venue"
    if any(host == h or host.endswith("." + h) for h in (
        "gigantic.com", "ticketmaster.co.uk", "livenation.co.uk", "skiddle.com",
        "residentadvisor.net", "ra.co", "dice.fm", "eventbrite.com",
        "eventbrite.co.uk", "ents24.com", "ticketweb.uk", "seetickets.com"
    )):
        return "ticket"
    if performer_host and host == performer_host and path:
        return "artist"
    if organiser_host and host == organiser_host and path:
        return "promoter"
    return "listing"

PAGE_PRIORITY = {"artist": 0, "promoter": 1, "venue": 2, "ticket": 3, "listing": 4}


def normalise_event_page_types(event):
    """Correct legacy artist/promoter labels on known venue and ticket domains."""
    pages = event.get("eventPages") or []
    for item in pages:
        if not isinstance(item, dict) or not item.get("url"):
            continue
        known_kind = page_type(item["url"])
        if known_kind in ("venue", "ticket"):
            item["type"] = known_kind
        elif item.get("type") not in PAGE_PRIORITY:
            item["type"] = known_kind or "listing"
    if pages:
        event["eventPages"] = pages
        event["url"] = sorted(
            pages, key=lambda item: PAGE_PRIORITY.get(item.get("type"), 9)
        )[0]["url"]
    return event


def event_page_candidates(item, event_url, source_url):
    performer = item.get("performer") or {}
    organiser = item.get("organizer") or item.get("organiser") or {}
    if isinstance(performer, list):
        performer = performer[0] if performer else {}
    if isinstance(organiser, list):
        organiser = organiser[0] if organiser else {}
    performer_host = url_host(performer.get("url")) if isinstance(performer, dict) else ""
    organiser_host = url_host(organiser.get("url")) if isinstance(organiser, dict) else ""
    candidates = []
    for candidate in (event_url, source_url):
        if not candidate or not url_host(candidate):
            continue
        # A source/listing page must not be promoted to artist/promoter merely
        # because its host also hosts the performer profile. Only the event URL
        # itself can inherit that relationship.
        kind = page_type(candidate, performer_host, organiser_host) if candidate == event_url and candidate != source_url else page_type(candidate)
        if kind and not any(x["url"] == candidate for x in candidates):
            candidates.append({"url": candidate, "type": kind})
    return candidates



def event_page_matches(event, page, candidate_url=""):
    """Accept a discovered URL only when page content independently confirms the event."""
    raw = html.unescape(str(page or ""))
    title_match = re.search(r"<title\b[^>]*>(.*?)</title>", raw, re.I | re.S)
    page_title = " ".join(re.sub(r"<[^>]+>", " ", title_match.group(1)).split()) if title_match else ""
    text = " ".join(re.sub(r"<[^>]+>", " ", raw).split())
    text = html.unescape(text).casefold()
    name = str(event.get("name") or "").strip()
    date = str(event.get("date") or "").strip()
    venue = canonical_venue(event.get("venue") or "")
    if not name or not date or not venue:
        return False
    try:
        day = dt.date.fromisoformat(date)
    except ValueError:
        return False

    date_forms = {
        day.isoformat(),
        day.strftime("%-d %B %Y").casefold(),
        day.strftime("%d %B %Y").casefold(),
        day.strftime("%B %-d, %Y").casefold(),
        day.strftime("%B %d, %Y").casefold(),
    }
    date_ok = any(value in text for value in date_forms)
    for month_name in (day.strftime("%B"), day.strftime("%b")):
        day_number = str(day.day)
        ordinal = day_number + ("th" if day.day % 10 == 0 or 11 <= day.day % 100 <= 13 else
                               "st" if day.day % 10 == 1 else
                               "nd" if day.day % 10 == 2 else
                               "rd" if day.day % 10 == 3 else "th")
        date_ok = date_ok or bool(re.search(
            r"\b" + day_number + r"(?:st|nd|rd|th)?\s+" + re.escape(month_name) +
            r"\.?\s+" + str(day.year) + r"\b", text, re.I
        ))
        date_ok = date_ok or bool(re.search(
            r"\b" + re.escape(month_name) + r"\s+" + ordinal +
            r",?\s+" + str(day.year) + r"\b", text, re.I
        ))
    date_ok = date_ok or bool(re.search(
        r'"(?:startDate|doorTime|endDate)"\s*:\s*"' + re.escape(date) + r'(?:T|")',
        raw, re.I
    ))
    if not date_ok:
        return False

    venue_key = title_key(venue)
    venue_aliases = {
        "thelouisiana": ("thelouisiana", "louisianabristol"),
        "exchange": ("exchange", "exchangebristol"),
        "strangebrew": ("strangebrew",),
        "thecanteen": ("thecanteen", "canteenbristol"),
        "thejamjar": ("thejamjar",),
        "thefleece": ("thefleece",),
        "thekla": ("thekla",),
        "trinitycentre": ("trinitycentre", "thetrinitycentre"),
        "bristolbeacon": ("bristolbeacon",),
    }
    page_key = title_key(text)
    venue_keys = venue_aliases.get(venue_key, (venue_key,))
    if not any(key and key in page_key for key in venue_keys):
        return False

    event_key = title_key(name)
    page_title_key = title_key(page_title)
    title_ratio = SequenceMatcher(None, event_key, page_title_key).ratio() if page_title_key else 0
    name_in_page = bool(event_key and event_key in page_key)
    words = [w for w in re.findall(r"[a-z0-9]+", name.casefold()) if len(w) > 2]
    words_in_page = sum(1 for word in words if word in text)
    word_coverage = words_in_page / len(words) if words else 0
    return name_in_page or title_ratio >= 0.72 or word_coverage >= 0.82


def event_page_type(url, page, event):
    """Use matching page JSON-LD to distinguish artist/promoter event pages."""
    for item in jsonld_events(page):
        performer = item.get("performer") or {}
        organiser = item.get("organizer") or item.get("organiser") or {}
        if isinstance(performer, list):
            performer = performer[0] if performer else {}
        if isinstance(organiser, list):
            organiser = organiser[0] if organiser else {}
        performer_host = url_host(performer.get("url")) if isinstance(performer, dict) else ""
        organiser_host = url_host(organiser.get("url")) if isinstance(organiser, dict) else ""
        if performer_host or organiser_host:
            kind = page_type(url, performer_host, organiser_host)
            if kind in ("artist", "promoter"):
                return kind
    return page_type(url)


def search_result_urls(page, base_url="https://html.duckduckgo.com"):
    """Extract ordinary HTTPS result URLs from DuckDuckGo's HTML response."""
    parser = ListingParser(base_url)
    parser.feed(page)
    results = []
    for link in parser.links:
        href = html.unescape(str(link.get("href") or ""))
        parsed = urllib.parse.urlparse(href)
        if parsed.netloc.lower().endswith("duckduckgo.com"):
            target = urllib.parse.parse_qs(parsed.query).get("uddg", [""])[0]
            href = urllib.parse.unquote(target)
            parsed = urllib.parse.urlparse(href)
        if parsed.scheme != "https" or not parsed.netloc:
            continue
        host = parsed.netloc.lower().removeprefix("www.")
        if host.endswith("duckduckgo.com") or host in {
            "facebook.com", "instagram.com", "x.com", "twitter.com",
            "youtube.com", "youtu.be", "tiktok.com",
        }:
            continue
        href = urllib.parse.urlunparse(parsed._replace(fragment=""))
        if href not in results:
            results.append(href)
    return results


def discover_event_pages(event):
    """Search for and verify a small set of independent event-specific pages."""
    query = " ".join([
        str(event.get("name") or ""),
        str(event.get("date") or ""),
        str(event.get("venue") or ""),
        " ".join((event.get("artists") or [])[:2]),
        "Bristol event tickets",
    ])
    search_url = "https://html.duckduckgo.com/html/?" + urllib.parse.urlencode({"q": query})
    try:
        search_page = fetch(search_url, timeout=10)
    except Exception as exc:
        print(f"Event-page search skipped for {event.get('name')!r}: {exc}")
        return []
    existing = {
        urllib.parse.urlunparse(urllib.parse.urlparse(str(item.get("url") or ""))._replace(fragment=""))
        for item in event.get("eventPages", []) if isinstance(item, dict)
    }
    search_results = search_result_urls(search_page)
    candidates = [
        url for url in search_results
        if url not in existing and url != event.get("url")
    ][:6]
    fetched = 0
    rejected = 0
    def inspect(url):
        nonlocal fetched, rejected
        try:
            page = fetch(url, timeout=10)
        except Exception:
            return None
        fetched += 1
        if event_page_matches(event, page, url):
            return {"url": url, "type": event_page_type(url, page, event)}
        rejected += 1
        return None

    verified = []
    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = [executor.submit(inspect, url) for url in candidates]
        for future in as_completed(futures):
            candidate = future.result()
            if candidate:
                verified.append(candidate)
                if len(verified) >= 2:
                    break
    print(
        f"Event-page discovery for {event.get('name')!r}: "
        f"{len(search_results)} search results, {len(candidates)} new candidates, "
        f"{fetched} pages fetched, {rejected} rejected, {len(verified)} verified."
    )
    return verified


def scheduled_performance_dates(description, primary_date):
    """Return explicit additional performance dates stated in an event description."""
    text = html.unescape(str(description or ""))
    primary = dt.date.fromisoformat(primary_date)
    dates = {primary}
    pattern = re.compile(
        r"\b(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)?\s*"
        r"(\d{1,2})\s+and\s+"
        r"(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)?\s*"
        r"(\d{1,2})\s+"
        r"(January|February|March|April|May|June|July|August|September|October|November|December)"
        r"\s+(20\d{2})\b",
        re.I,
    )
    for match in pattern.finditer(text):
        month = dt.datetime.strptime(match.group(3), "%B").month
        year = int(match.group(4))
        for day in (int(match.group(1)), int(match.group(2))):
            try:
                candidate = dt.date(year, month, day)
            except ValueError:
                continue
            if candidate >= primary:
                dates.add(candidate)
    return sorted(dates)


def ticket_details_from_description(description):
    """Recover explicit ticket prices and free/PWYC status from event copy."""
    text = html.unescape(str(description or ""))
    clean = " ".join(text.split())
    lower = clean.casefold()
    if re.search(r"\b(?:pay what you can|pay what you want|pwyc|pay-what-you-can)\b", lower):
        suggested = re.search(r"(?:suggested donation|suggested price|from)\s*£\s*(\d+(?:\.\d{1,2})?)", clean, re.I)
        return "Pay what you can" + (f" (suggested £{suggested.group(1)})" if suggested else "")
    # Match pound-denominated prices only; avoid interpreting dates, times or
    # incidental numbers as ticket prices.
    range_match = re.search(r"£\s*(\d+(?:\.\d{1,2})?)\s*(?:-|–|to)\s*£\s*(\d+(?:\.\d{1,2})?)", clean, re.I)
    if range_match:
        return f"£{range_match.group(1)}–£{range_match.group(2)}"
    price_match = re.search(r"£\s*(\d+(?:\.\d{1,2})?)", clean, re.I)
    if price_match:
        amount = price_match.group(1)
        if float(amount) == 0:
            return "Free"
        # Include unavoidable booking/order/processing fees in the displayed
        # minimum payable amount. Optional extras are deliberately excluded.
        fee_patterns = [
            (r"(?P<label>order processing|booking|service|transaction|handling|facility|administration|admin)\s+fees?\s*(?:of|:)?\s*£\s*(?P<amount>\d+(?:\.\d{1,2})?)", None),
            (r"£\s*(?P<amount>\d+(?:\.\d{1,2})?)\s+(?P<label>order processing|booking|service|transaction|handling|facility|administration|admin)\s+fees?", None),
            (r"\+\s*(?P<amount>\d+p)\s*(?P<label>booking|service|transaction|handling|facility|order processing)\s+fee", None),
            (r"\+\s*£\s*(?P<amount>\d+(?:\.\d{1,2})?)\s*(?P<label>booking|service|transaction|handling|facility|order processing)\s+fee", None),
            (r"(?:\+|plus)\s*£\s*(?P<amount>\d+(?:\.\d{1,2})?)", "booking"),
        ]
        for pattern, default_label in fee_patterns:
            fee = re.search(pattern, clean, re.I)
            if fee:
                raw_fee = fee.group("amount")
                fee_amount = float(raw_fee[:-1]) / 100 if raw_fee.endswith("p") else float(raw_fee)
                fee_label = (fee.groupdict().get("label") or default_label or "booking").lower()
                total = float(amount) + fee_amount
                return f"£{total:.2f} (incl. £{fee_amount:.2f} {fee_label} fee)"
        # Preserve multi-tier prices such as £2/£5/£10 or £15/18.
        tier = re.search(
            r"£\s*(\d+(?:\.\d{1,2})?)\s*/\s*(?:£\s*)?(\d+(?:\.\d{1,2})?)(?:\s*/\s*(?:£\s*)?(\d+(?:\.\d{1,2})?))?",
            clean, re.I
        )
        if tier:
            values = [float(x) for x in tier.groups() if x]
            return f"£{min(values):g}–£{max(values):g}"
        # Early-bird/advance/door tiers can be separated by descriptive text.
        values = re.findall(r"£\s*(\d+(?:\.\d{1,2})?)", clean, re.I)
        if len(values) >= 2 and re.search(r"early bird|advance|adv\b|on the door|door price", lower):
            amounts = [float(x) for x in values]
            return f"£{min(amounts):g}–£{max(amounts):g}"
        return f"£{amount}"
    if re.search(r"\b(?:free entry|free admission|admission is free|no cover charge)\b", lower):
        return "Free"
    if re.search(r"\b0p\s*\+\s*0p\b", lower):
        return "Free"
    free_before = re.search(
        r"\bfree\s+(?:b4|before)\s+(\d{1,2}:\d{2}|\d{3,4}|\d{1,2}\s*(?:am|pm))",
        clean, re.I
    )
    if free_before:
        time_label = free_before.group(1).strip()
        if re.fullmatch(r"\d{3,4}", time_label):
            time_label = f"{int(time_label[:-2])}:{time_label[-2:]}"
        return f"Free before {time_label}"
    if re.search(r"\bfree (?:gig|event|show)\b", lower):
        return "Free"
    return "Not announced"


def normalise_event_name(name, venue):
    """Remove a redundant venue suffix from an event title before deduplication."""
    value = " ".join(str(name or "").split()).strip()
    venue = " ".join(str(venue or "").split()).strip()
    if venue:
        value = re.sub(
            r"\s+at\s+(?:the\s+)?" + re.escape(venue) + r"\s*$",
            "", value, flags=re.I,
        ).strip()
    return value


def normalise_ticket_label(value):
    """Convert explicit mandatory fees in stored ticket labels to payable totals."""
    label = " ".join(str(value or "").split()).strip()
    if not label:
        return label
    recovered = ticket_details_from_description(label)
    return recovered if "(incl." in recovered else label


def event_from(item, source_url):
    name = as_text(item.get("name"))
    start = as_text(item.get("startDate"))[:10]
    loc = item.get("location") or {}
    venue = as_text(loc.get("name")) if isinstance(loc, dict) else as_text(loc)
    address = loc.get("address", {}) if isinstance(loc, dict) else {}
    locality = as_text(address.get("addressLocality")) if isinstance(address, dict) else ""
    region = as_text(address.get("addressRegion")) if isinstance(address, dict) else ""
    event_url = as_text(item.get("url")) or source_url
    if event_url.startswith("/"):
        event_url = urllib.parse.urljoin(source_url, event_url)
    performer = item.get("performer") or {}
    organiser = item.get("organizer") or item.get("organiser") or {}
    if isinstance(performer, list):
        performer = performer[0] if performer else {}
    if isinstance(organiser, list):
        organiser = organiser[0] if organiser else {}
    performer_host = url_host(performer.get("url")) if isinstance(performer, dict) else ""
    organiser_host = url_host(organiser.get("url")) if isinstance(organiser, dict) else ""
    parsed = urllib.parse.urlparse(event_url)
    host = url_host(event_url)
    allowed = any(host == h or host.endswith("." + h) for h in ALLOWED_HOSTS)
    artist_or_promoter_event_page = bool(
        parsed.scheme == "https" and parsed.path.strip("/") and
        host and host in (performer_host, organiser_host)
    )
    if not allowed and not artist_or_promoter_event_page:
        event_url = source_url
        parsed = urllib.parse.urlparse(event_url)
    try:
        date = dt.date.fromisoformat(start)
    except Exception:
        return None
    if (not name or date.isoformat() < TODAY or not venue or
        not (locality.lower() == "bristol" or "bristol" in (locality + " " + region).lower()) or
        OUTSIDE.search(venue) or parsed.scheme != "https"):
        return None
    offers = item.get("offers") or {}
    if isinstance(offers, list):
        offers = offers[0] if offers else {}
    price = offers.get("price") if isinstance(offers, dict) else None
    tickets = "£" + str(price) if price not in (None, "") else "Not announced"
    genre = item.get("genre") or []
    genres = [as_text(x) for x in genre] if isinstance(genre, list) else [as_text(genre)]
    genres = [x for x in genres if x and x.casefold() not in {"live music", "music", "uncategorised", "various"}][:5]
    performers = item.get("performer") or []
    performers = performers if isinstance(performers, list) else [performers]
    artists = [as_text(x.get("name") if isinstance(x, dict) else x) for x in performers]
    artists = [x for x in artists if x]
    venue = re.sub(r"^Bristol\s+(?!Beacon\b)", "", venue, flags=re.I)
    pages = event_page_candidates(item, event_url, source_url)
    return {"name": name, "artists": artists, "performerNames": artists, "sourceGenres": genres,
            "genreSourceType": page_type(event_url, performer_host, organiser_host) or "listing",
            "genres": genres, "date": date.isoformat(), "venue": venue, "tickets": tickets,
            "url": event_url, "eventPages": pages, "status": ""}

class ListingParser(HTMLParser):
    """Capture visible text and links so ticket pages without JSON-LD can be read."""
    BLOCKS = {"br", "p", "div", "li", "h1", "h2", "h3", "h4", "section", "article"}

    def __init__(self, base_url="https://www.gigantic.com"):
        super().__init__()
        self.base_url = base_url
        self.parts, self.links, self.active, self.length = [], [], None, 0

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in self.BLOCKS:
            self._append("\n")
        if tag == "a" and attrs.get("href"):
            self.active = {"href": urllib.parse.urljoin(self.base_url, attrs["href"]),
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
        return html.unescape("".join(self.parts))


def gigantic_events(page, source_url):
    """Extract only Gigantic ticket URLs with an explicit Bristol venue and event date.

    The previous implementation paired each visible date with the nearest link on
    the page. Gigantic pages contain navigation, address and ticket links, so that
    approach generated false events and incorrect dates. The ticket URL is the
    authoritative source for the event date and venue; the event slug supplies a
    fallback title when the link text is only a date or a generic call to action.
    """
    parser = ListingParser()
    parser.feed(page)
    results = []
    seen = set()
    ticket_path = re.compile(
        r"/([a-z0-9][a-z0-9-]*?)-tickets/bristol-(thekla|the-fleece)/"
        r"(20\d{2})-(\d{2})-(\d{2})(?:-\d{2}-\d{2})?(?:/|$)",
        re.I,
    )
    generic_labels = {
        "book tickets", "find more tickets & information",
        "contact venue for tickets", "join waiting list",
        "tickets", "buy tickets", "more info",
    }
    for link in parser.links:
        href = link.get("href", "")
        parsed = urllib.parse.urlparse(href)
        host = parsed.netloc.lower().removeprefix("www.")
        if host != "gigantic.com" or parsed.scheme != "https":
            continue
        match = ticket_path.search(parsed.path)
        if not match:
            continue
        slug, venue_slug, year, month, day = match.groups()
        try:
            date = dt.date(int(year), int(month), int(day))
        except ValueError:
            continue
        if date.isoformat() < TODAY:
            continue
        venue = "Thekla" if venue_slug.lower() == "thekla" else "The Fleece"
        label = " ".join(html.unescape(link.get("text", "")).split()).strip(" -|")
        # Date-only labels are not artist names. Prefer the event-specific URL slug.
        label_is_date = bool(re.fullmatch(
            r"(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]*\.?\s+"
            r"\d{1,2}(?:st|nd|rd|th)?\s+"
            r"(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+20\d{2}",
            label, re.I))
        if not label or label.lower() in generic_labels or label_is_date:
            name = re.sub(r"-+", " ", slug).title()
        else:
            name = label
        name = re.sub(r"\s+", " ", name).strip(" -|")
        if not name or name.lower() in {"thekla", "the fleece", "bristol"}:
            continue
        key = (name.casefold(), date.isoformat(), venue.casefold())
        if key in seen:
            continue
        seen.add(key)
        results.append({
            "name": name,
            "genres": [],
            "artists": split_event_artists(name), "performerNames": [], "sourceGenres": [],
            "genreSourceType": "ticket", "date": date.isoformat(),
            "venue": venue,
            "tickets": "Not announced",
            "url": href,
            "status": "",
        })
    return results


def headfirst_venue_name(slug):
    names = {
        "exchange": "Exchange", "strange-brew": "Strange Brew",
        "the-louisiana": "The Louisiana", "the-canteen": "The Canteen",
        "jam-jar": "The Jam Jar", "the-trinity-centre": "Trinity Centre",
        "bristol-beacon": "Bristol Beacon", "thekla": "Thekla",
        "the-fleece": "The Fleece", "losthorizon": "Lost Horizon",
        "lost-horizon": "Lost Horizon", "electric-bristol": "Electric Bristol",
        "the-prospect-building": "The Prospect Building",
        "crane-the-prospect-building": "The Prospect Building",
        "the-croft": "The Croft", "the-folk-house": "Bristol Folk House",
        "loco-klub": "Loco Klub", "the-cube": "The Cube",
        "various-venues-bristol": "Various venues",
        "st-anne-s-church-eastville": "St Anne's Church, Eastville",
    }
    return names.get(slug, slug.replace("-", " ").title())

def headfirst_events(page, source_url):
    """Extract dated event cards from Headfirst's visible Bristol gig guide."""
    parser = ListingParser(source_url)
    parser.feed(page)
    body = parser.text()
    results, seen = [], set()
    date_re = re.compile(r"(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)?\s*(\d{1,2})(?:st|nd|rd|th)?\s+(January|February|March|April|May|June|July|August|September|October|November|December)", re.I)
    for link in parser.links:
        href = link.get("href", "")
        parsed = urllib.parse.urlparse(href)
        if parsed.netloc.lower().removeprefix("www.") != "headfirstbristol.co.uk" or not parsed.path.startswith("/whats-on/"):
            continue
        if not re.search(r"-\d{5,}/?$", parsed.path):
            continue
        title = re.sub(r"(?:\s+in Bristol)?\s+Tickets?$", "", " ".join(link.get("text", "").split()), flags=re.I).strip()
        slug_title = re.search(r"/(?:mon|tue|wed|thu|fri|sat|sun)-\d{1,2}-[a-z]{3}-(.+?)-\d{5,}/?$", parsed.path, re.I)
        if slug_title and (not title or title.casefold() in {"bristol", "bristol in bristol", "tickets"}):
            title = slug_title.group(1).replace("-", " ").title()
        if not title:
            continue
        before = body[:link.get("start", 0)]
        date_matches = list(date_re.finditer(before[-900:]))
        venue_matches = list(re.finditer(r"—\s*([^\n]+)", before[-500:]))
        path_parts = parsed.path.strip("/").split("/")
        event_venue_slug = path_parts[1] if len(path_parts) >= 3 else ""
        if date_matches:
            day, month_name = date_matches[-1].groups()
            month = dt.datetime.strptime(month_name, "%B").month
            venue = headfirst_venue_name(event_venue_slug) if event_venue_slug else (venue_matches[-1].group(1).strip(" -—") if venue_matches else "")
        else:
            slug_date = re.search(r"/(mon|tue|wed|thu|fri|sat|sun)-(\d{1,2})-([a-z]{3})-", parsed.path, re.I)
            if not slug_date:
                continue
            day, month_abbr = slug_date.group(2), slug_date.group(3).lower()
            month = dt.datetime.strptime(month_abbr.title(), "%b").month
            today = dt.date.fromisoformat(TODAY)
            if (month == today.month and int(day) < today.day) or (month < today.month and month > 6):
                continue
            venue_slug = event_venue_slug or urllib.parse.urlparse(source_url).path.rstrip("/").split("/")[-1]
            venue = headfirst_venue_name(venue_slug)
        year = dt.datetime.now(dt.timezone.utc).year
        event_date = dt.date(year, month, int(day))
        if event_date.isoformat() < TODAY:
            event_date = dt.date(year + 1, month, int(day))
        if not venue or OUTSIDE.search(venue):
            continue
        after = body[link.get("end", link.get("start", 0)):link.get("end", link.get("start", 0)) + 260]
        tag_match = re.search(r"—\s*[^\n]+\n+([^\n]+)", after)
        tag_line = tag_match.group(1).casefold() if tag_match else ""
        music_tags = re.search(r"\b(rock|indie|pop|folk|jazz|metal|punk|blues|reggae|soul|funk|electronic|techno|house|disco|drum and bass|dnb|hip hop|rap|ska|world|afrobeat|ambient|country|classical|opera|singer-songwriter|r&b|gospel|dub|ska|grime|garage|psych|shoegaze|post-punk|hardcore|latin|salsa|cumbia|brass|bluegrass)\b", tag_line)
        non_music = re.search(r"\b(comedy|theatre|theater|stand-up|poetry|workshops?|classes|yoga|film|talks?|discussion|art fair|visual art|markets?|exhibition)\b", tag_line)
        if non_music and not music_tags:
            continue
        genres = [x for x in re.split(r"\s+", tag_line) if x and x.casefold() not in {"live", "music"}][:6]
        artists = split_event_artists(title)
        key = (artist_key(title), event_date.isoformat(), title_key(venue))
        if key in seen:
            continue
        seen.add(key)
        results.append({"name": title, "artists": artists, "performerNames": [], "sourceGenres": genres,
                        "genreSourceType": "listing", "genres": genres, "date": event_date.isoformat(),
                        "venue": venue, "tickets": "Not announced", "url": href, "status": ""})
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

def valid_event_record(event):
    """Reject navigation labels and malformed legacy Gigantic records."""
    name = " ".join(str(event.get("name") or "").split()).strip()
    if re.search(r"\b(yoga|workshops?|classes|poetry|comedy|stand-up|theatre|theater|film|talks?|art fair|visual art|market|course|retreat|slow fashion)\b", name, re.I):
        return False
    # Reject non-music art sessions, but retain music events by artists whose
    # names contain "Art" when the listing contains clear performance evidence.
    description = str(event.get("eventDescription") or "")
    if re.search(r"\bart\b", name, re.I) and not re.search(
        r"\b(?:live music|live band|concert|musician|performer|live set|support act|dj set)\b",
        description, re.I
    ):
        return False
    if not name or name.casefold() in {
        "on sale soon", "register", "gift cards", "music", "genre", "home",
        "tickets", "book tickets", "last few tickets", "the grove, bristol, bs14rb",
        "12 st. thomas street, bristol, bs16jj",
    }:
        return False
    if re.fullmatch(
        r"(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]*\.?\s+\d{1,2}(?:st|nd|rd|th)?\s+"
        r"(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+20\d{2}",
        name, re.I
    ):
        return False
    url = str(event.get("url") or "")
    parsed = urllib.parse.urlparse(url)
    host = parsed.netloc.lower().removeprefix("www.")
    if host == "gigantic.com":
        match = re.search(
            r"/[a-z0-9][a-z0-9-]*?-tickets/bristol-(?:thekla|the-fleece)/"
            r"(20\d{2})-(\d{2})-(\d{2})(?:-\d{2}-\d{2})?(?:/|$)",
            parsed.path, re.I
        )
        if not match:
            return False
        try:
            url_date = dt.date(int(match.group(1)), int(match.group(2)), int(match.group(3))).isoformat()
        except ValueError:
            return False
        if url_date != str(event.get("date") or ""):
            return False
    return True

def canonical_venue(value):
    venue = " ".join(str(value or "").split()).strip(" ,")
    key = re.sub(r"[^a-z0-9]", "", venue.casefold())
    # BS1 5LL is the postcode for the waterfront amphitheatre site.
    # Treat address-based and name-based variants as the same venue.
    if "bs15ll" in key:
        return "Lloyds Amphitheatre"
    aliases = {
        "louisianabristol": "The Louisiana",
        "thelouisianabristol": "The Louisiana",
        "thelouisiana": "The Louisiana",
        "exchangebristol": "Exchange",
        "strangebrew": "Strange Brew",
        "losthorizonhq": "Lost Horizon",
        "thetrinitycentre": "Trinity Centre",
        "cranetheprospectbuilding": "The Prospect Building",
        "theprospectbuilding": "The Prospect Building",
        "thelantern": "The Lantern Hall",
        "thelanternhall": "The Lantern Hall",
        "variousbristolvenues": "Various venues",
        "variousvenues": "Various venues",
        "thecroft": "The Croft",
        "harboursideamphitheatre": "Lloyds Amphitheatre",
        "bristolharboursideamphitheatre": "Lloyds Amphitheatre",
        "canonsmarsh": "Lloyds Amphitheatre",
        "canonsmarshamphitheatre": "Lloyds Amphitheatre",
        "bristolamphitheatre": "Lloyds Amphitheatre",
        "bristolamphitheatrecanonsmarsh": "Lloyds Amphitheatre",
        "lloydsamphitheatre": "Lloyds Amphitheatre",
    }
    return aliases.get(key, venue)

def title_key(value):
    return re.sub(r"[^a-z0-9]", "", str(value or "").casefold())

def artist_key(value):
    value = str(value or "").casefold()
    value = re.split(r"\s+\+\s+|\s+\(|\s+-\s+", value, maxsplit=1)[0]
    value = re.sub(r"\b(live|in|bristol|tickets?|tour|legacy)\b", " ", value)
    return re.sub(r"[^a-z0-9]", "", value)

def split_event_artists(title):
    """Extract likely act names only where the title clearly identifies a line-up."""
    value = " ".join(str(title or "").split())
    value = re.sub(r"\s+in Bristol\s*$", "", value, flags=re.I)
    value = re.sub(r"\s+(?:tickets?|live)\s*$", "", value, flags=re.I)
    value = re.sub(r"^(?:live presents?:?\s*|presenting:?\s*)", "", value, flags=re.I)
    # Explicit billing separators and clearly formatted comma line-ups identify
    # multi-act events. Keep ampersands inside ordinary band names intact.
    parts = re.split(r"\s+(?:\+|/|with|w/|b2b|vs\.?|versus|\|\|?)\s+", value, flags=re.I)
    if len(parts) == 1 and re.search(r"\s//\s", value):
        parts = re.split(r"\s+//\s+", value)
    if len(parts) == 1 and (value.count(",") >= 2 or re.search(r"[:–—-].*,", value)):
        tail = re.split(r"[:–—]\s*| - ", value, maxsplit=1)[-1]
        candidate_parts = [x.strip() for x in re.split(r",\s*|\s+and\s+", tail, flags=re.I) if x.strip()]
        if len(candidate_parts) >= 2:
            parts = candidate_parts
    if len(parts) == 1 and re.search(r"\s+&\s+(?:friends|more)\b", value, re.I):
        parts = re.split(r"\s+&\s+", value, maxsplit=1)
    parts = [re.sub(r"\s+in Bristol\s*$", "", x, flags=re.I).strip(" -–—") for x in parts]
    # Remove only known venue suffixes. A generic "at The ..." rule corrupted
    # artist names such as "Asleep At The Helm".
    venue_suffix = r"\s+at\s+(?:The\s+)?(?:Exchange|Thekla|The Fleece|The Louisiana|Strange Brew|The Canteen|The Jam Jar|Trinity Centre|Bristol Beacon|Lost Horizon|Lakota|Loco Klub|The Croft)(?:\s+Basement)?(?:,?\s+Bristol)?$"
    parts = [re.sub(venue_suffix, "", x, flags=re.I).strip() for x in parts]
    return [x for x in parts if x]


def mb_key(value):
    return re.sub(r"[^a-z0-9]", "", str(value or "").casefold())


def musicbrainz_json(url):
    """Fetch MusicBrainz JSON with bounded retries for transient service failures."""
    last_error = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=12) as response:
                return json.loads(response.read().decode("utf-8", "replace"))
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError) as exc:
            last_error = exc
            status = getattr(exc, "code", None)
            transient = status in (429, 500, 502, 503, 504) or isinstance(exc, (urllib.error.URLError, TimeoutError))
            if not transient or attempt == 2:
                raise
            delay = 2 ** (attempt + 1)
            print(f"Retrying MusicBrainz after {exc!s} in {delay}s")
            time.sleep(delay)
    raise last_error


def musicbrainz_artist_genres(name):
    """Return community genre tags for an exact MusicBrainz artist match."""
    query = urllib.parse.urlencode({"query": f'artist:"{name}"', "fmt": "json", "limit": 5})
    search_url = "https://musicbrainz.org/ws/2/artist/?" + query
    matches = musicbrainz_json(search_url).get("artists", [])
    exact = [x for x in matches if mb_key(x.get("name")) == mb_key(name)]
    if not exact:
        return []
    chosen = max(exact, key=lambda x: int(x.get("score", 0) or 0))
    mbid = chosen.get("id")
    if not mbid:
        return []
    time.sleep(1.1)
    lookup_url = f"https://musicbrainz.org/ws/2/artist/{mbid}?inc=genres&fmt=json"
    record = musicbrainz_json(lookup_url)
    genres = sorted(record.get("genres", []), key=lambda x: int(x.get("count", 0) or 0), reverse=True)
    return [x.get("name", "").strip() for x in genres if x.get("name")][:8]


def credible_genres(values):
    ignored = {"live music", "music", "uncategorised", "various", "gig", "gigs"}
    result = []
    for value in values or []:
        genre = " ".join(str(value or "").split()).strip(" ,;")
        if genre and genre.casefold() not in ignored and genre.casefold() not in {x.casefold() for x in result}:
            result.append(genre)
    return result


def classify_event_genres(event, artist_genres):
    """Choose an event's primary and secondary genres from strongest evidence."""
    acts = event.get("artists") or []
    source_genres = credible_genres(event.get("sourceGenres"))
    description = event.get("eventDescription", "") or ""
    # Event pages can append venue-wide recommendations and other listings.
    # Only use the opening event-content section as genre evidence; footer genres
    # must never override the event's structured genre metadata.
    genre_evidence_text = description[:3000]
    description_genres = genres_from_description(genre_evidence_text)
    # Do not mistake an artist's name for a genre (e.g. the band Jungle).
    artist_names = {str(name).strip().casefold() for name in acts if str(name).strip()}
    description_genres = [
        genre for genre in description_genres
        if genre.casefold() not in artist_names
    ]
    title = event.get("name", "") or ""

    # Explicit event-copy declarations outrank aggregator tags. Generic
    # language rules handle any act/event; there are no event-name exceptions.
    explicit_genres = explicit_event_genres(genre_evidence_text)
    if explicit_genres:
        # Once event copy explicitly identifies the bill's styles, do not carry
        # conflicting feed tags forward as secondary genres either.
        source_genres = explicit_genres
    variety_signal = bool(re.search(
        r"\b(?:all forms of|multi[- ]genre|genre[- ]spanning|"
        r"variety night|genre[- ]bending|mash[- ]?up style|"
        r"something for everyone|wide range of styles|musical melting pot|"
        r"global grooves|world beats|tropical vibes|from (?:the )?(?:4|four) corners of the world)\b",
        description, re.I
    ))
    dj_or_open_format = bool(re.search(
        r"\b(?:dj(?:s|ing)?|takeover|open mic|live jam|clubnight|club night)\b",
        title + " " + description, re.I
    ))
    open_mic_without_genre = bool(
        re.search(r"\bopen mic\b", title + " " + description, re.I)
        and not explicit_genres and not source_genres
    )
    multi_artist_showcase = bool(re.search(
        r"\b(?:\d+|several|multiple)\s+(?:independent\s+)?(?:artists|acts|bands|musicians)\b",
        description, re.I
    ))
    mixed_dj_event = (
        dj_or_open_format and (variety_signal or open_mic_without_genre)
    ) or (
        multi_artist_showcase and not explicit_genres and not source_genres
    )

    per_act = [credible_genres(artist_genres.get(mb_key(act), [])) for act in acts]
    primary_act_genres = [tags[0] for tags in per_act if tags]
    if mixed_dj_event:
        selected = ["Various"] + [g for g in description_genres if g != "Various"]
    elif len(acts) > 1:
        if source_genres:
            selected = source_genres
        elif len(primary_act_genres) == len(acts) and len({x.casefold() for x in primary_act_genres}) == 1:
            selected = primary_act_genres
        else:
            selected = ["Various"]
    else:
        artist_tags = per_act[0] if per_act else []
        title_genres = [
            genre for pattern, genre in EVENT_TITLE_GENRE_HINTS
            if pattern.search(title)
        ]
        # Verified artist-level classifications outrank conflicting
        # aggregator tags for a single-artist event. Explicit event-copy
        # declarations above remain strongest because they describe this show,
        # rather than the artist's general catalogue.
        artist_override = ARTIST_GENRE_OVERRIDES.get(mb_key(acts[0]), []) if acts else []
        # A bare artist name such as "Jungle" is not a genre clue.
        selected = source_genres if explicit_genres else (
            artist_override or source_genres or artist_tags or title_genres or ["Uncategorised"]
        )

    return {
        "genres": [selected[0]],
        "otherGenres": list(dict.fromkeys(selected[1:])),
        "genreEtAl": bool(selected[1:]),
    }


def ensure_first_seen_at(event, observed_at):
    """Set a stable first-observed timestamp without changing existing history."""
    if not str(event.get("firstSeenAt") or "").strip():
        event["firstSeenAt"] = observed_at
    return event["firstSeenAt"]


def main():
    observation_time = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()
    previous = []
    artist_genres = {}
    first_seen_tracking_started_at = observation_time
    if OUTPUT.exists():
        try:
            previous_payload = json.loads(OUTPUT.read_text(encoding="utf-8"))
            previous = previous_payload.get("events", [])
            artist_genres = previous_payload.get("artistGenres", {}) or {}
            first_seen_tracking_started_at = (
                previous_payload.get("firstSeenTrackingStartedAt") or observation_time
            )
        except Exception:
            previous = []
    if not previous:
        previous = seed_events()
    discovered, checked, failed = [], 0, []
    bmw_page = ""
    for source in SOURCES:
        try:
            page = fetch(source)
            checked += 1
            if "bristolmusicweekly.co.uk/gigs" in source:
                bmw_page = page
            for item in jsonld_events(page):
                event = event_from(item, source)
                if event:
                    discovered.append(event)
            if "gigantic.com/venue/bristol/" in source:
                discovered.extend(gigantic_events(page, source))
            if "headfirstbristol.co.uk/" in source:
                discovered.extend(headfirst_events(page, source))
        except Exception as exc:
            failed.append(f"{source}: {exc}")
        time.sleep(0.25)
    if checked == 0:
        raise RuntimeError("Every source failed; preserving the previously published event list.")
    # Expand event pages that explicitly advertise multiple performance dates.
    # Each date becomes its own event record; different dates are never duplicates.
    expanded = []
    for event in previous + discovered:
        if not isinstance(event, dict):
            continue
        try:
            dates = scheduled_performance_dates(
                event.get("eventDescription", ""), event.get("date", "")
            )
        except (TypeError, ValueError):
            dates = []
        for performance_date in dates or []:
            item = dict(event)
            item["date"] = performance_date.isoformat()
            expanded.append(item)
    merged = {}
    for event in expanded:
        if not isinstance(event, dict) or not valid_event_record(event):
            continue
        try:
            date = dt.date.fromisoformat(event.get("date", ""))
        except Exception:
            continue
        if date.isoformat() < TODAY or not event.get("name") or not event.get("venue") or not event.get("url"):
            continue
        ensure_first_seen_at(event, observation_time)
        event["venue"] = canonical_venue(event["venue"])
        event["name"] = re.sub(r"\s+in Bristol\s*$", "", str(event.get("name") or ""), flags=re.I).strip()
        event["name"] = normalise_event_name(event["name"], event["venue"])
        event["tickets"] = normalise_ticket_label(event.get("tickets"))
        event["sourceGenres"] = credible_genres(event.get("sourceGenres") or event.get("genres"))
        event["genreSourceType"] = event.get("genreSourceType") or "legacy"
        event["tickets"] = re.sub(r"\s*\(previously published\)", "", str(event.get("tickets") or ""), flags=re.I).strip()
        event["performerNames"] = list(dict.fromkeys(event.get("performerNames") or []))
        parsed_url = urllib.parse.urlparse(str(event.get("url") or ""))
        if parsed_url.netloc.lower().removeprefix("www.") == "headfirstbristol.co.uk":
            parts = parsed_url.path.strip("/").split("/")
            if len(parts) >= 3 and parts[0] == "whats-on":
                event["venue"] = headfirst_venue_name(parts[1])
                event["name"] = re.sub(r"(?:\s+in Bristol)?\s+Tickets?$", "", str(event.get("name") or ""), flags=re.I).strip()
                if event["name"].casefold() in {"bristol", "bristol in bristol", "tickets"}:
                    slug_title = re.search(r"/(?:mon|tue|wed|thu|fri|sat|sun)-\d{1,2}-[a-z]{3}-(.+?)-\d{5,}/?$", parsed_url.path, re.I)
                    if slug_title:
                        event["name"] = slug_title.group(1).replace("-", " ").title()
        key = (artist_key(event["name"]), event["date"], title_key(event["venue"]))
        similar_key = next((k for k in merged
            if k[1] == key[1] and k[2] == key[2]
            and SequenceMatcher(None, artist_key(merged[k]["name"]), artist_key(event["name"])).ratio() >= 0.94), None)
        incoming_pages = event.get("eventPages") or []
        if not incoming_pages:
            incoming_pages = [{"url": event["url"], "type": page_type(event["url"])}]
        if key not in merged and similar_key is None:
            event["eventPages"] = incoming_pages
            event["url"] = sorted(incoming_pages, key=lambda x: PAGE_PRIORITY.get(x.get("type"), 9))[0]["url"]
            merged[key] = event
        else:
            old = merged.get(key) or merged[similar_key]
            # Do not blend unrelated aggregator tags. Keep the genre evidence
            # from the strongest available event source; event-copy evidence is
            # evaluated separately by classify_event_genres().
            old_genres = credible_genres(old.get("sourceGenres"))
            incoming_genres = credible_genres(event.get("sourceGenres"))
            old_rank = PAGE_PRIORITY.get(old.get("genreSourceType"), 9)
            incoming_rank = PAGE_PRIORITY.get(event.get("genreSourceType"), 9)
            if incoming_genres and (not old_genres or incoming_rank < old_rank):
                old["sourceGenres"] = incoming_genres
                old["genreSourceType"] = event.get("genreSourceType") or "legacy"
            old["performerNames"] = list(dict.fromkeys(
                (old.get("performerNames") or []) + (event.get("performerNames") or [])
            ))
            old["tickets"] = normalise_ticket_label(old.get("tickets"))
            incoming_ticket = normalise_ticket_label(event.get("tickets"))
            if old.get("tickets") in ("", "Not announced") and incoming_ticket:
                old["tickets"] = incoming_ticket
            combined = list(old.get("eventPages") or [])
            if not combined:
                combined.append({"url": old["url"], "type": page_type(old["url"])})
            for candidate in incoming_pages:
                if candidate.get("url") and not any(x.get("url") == candidate["url"] for x in combined):
                    combined.append(candidate)
            old["eventPages"] = combined
            old["url"] = sorted(combined, key=lambda x: PAGE_PRIORITY.get(x.get("type"), 9))[0]["url"]
    for event in merged.values():
        normalise_event_page_types(event)

    # Discover independent event pages in a bounded, rotating batch. A candidate
    # is stored only after its own page confirms the exact date, venue and event
    # title; search snippets and artist homepages are never treated as evidence.
    discovery_now = dt.datetime.now(dt.timezone.utc)
    discovery_queue = []
    for event in merged.values():
        pages = event.get("eventPages") or [{"url": event.get("url", ""), "type": page_type(event.get("url", ""))}]
        has_independent = any(
            url_host(item.get("url")) != "headfirstbristol.co.uk"
            for item in pages if isinstance(item, dict)
        )
        checked_at = str(event.get("pageDiscoveryCheckedAt") or "")
        try:
            age = (discovery_now - dt.datetime.fromisoformat(checked_at)).total_seconds()
        except ValueError:
            age = float("inf")
        if not has_independent and age >= 14 * 86400:
            discovery_queue.append(event)
    discovery_queue.sort(key=lambda item: str(item.get("pageDiscoveryCheckedAt") or ""))
    discovery_checked = 0
    discovery_added = 0
    for event in discovery_queue[:12]:
        event["pageDiscoveryCheckedAt"] = discovery_now.isoformat()
        candidates = discover_event_pages(event)
        discovery_checked += 1
        for candidate in candidates:
            if not any(x.get("url") == candidate["url"] for x in event.get("eventPages", [])):
                event.setdefault("eventPages", []).append(candidate)
                discovery_added += 1
        if candidates:
            event["url"] = sorted(
                event["eventPages"],
                key=lambda item: PAGE_PRIORITY.get(item.get("type"), 9)
            )[0]["url"]
    print(
        f"Independent event-page discovery: checked {discovery_checked}; "
        f"verified and added {discovery_added}."
    )

    # Fetch missing event-page descriptions in batches; cached descriptions are
    # retained in events.json so future refreshes continue through the backlog.
    description_queue = []
    for event in merged.values():
        version = event.get("eventDescriptionVersion")
        if version == 6 or (version == 5 and event.get("eventDescription")):
            continue
        urls = description_candidate_urls(event)
        has_ticket_fallback = any(url_host(url) == "gigantic.com" for url in urls)
        attempts = int(event.get("eventDescriptionAttempts", 0) or 0)
        if urls and (attempts < 6 or has_ticket_fallback):
            description_queue.append(event)

    # Avoid repeatedly hitting a host that has started rate-limiting this run.
    blocked_description_hosts = set()
    blocked_description_hosts_lock = Lock()

    # Try alternate event-page candidates when the primary page is blocked or
    # lacks a useful description. This recovers details from accessible ticket pages.
    def fetch_description(event):
        urls = description_candidate_urls(event)
        used_fallback = False
        for url in urls:
            used_fallback = used_fallback or url != event.get("url")
            host = url_host(url)
            with blocked_description_hosts_lock:
                if host in blocked_description_hosts:
                    continue
            for retry in range(3):
                try:
                    page = fetch(url)
                    description = event_page_description(page)
                    if description:
                        return event, description, True, url, used_fallback
                    break
                except urllib.error.HTTPError as exc:
                    if exc.code == 429:
                        with blocked_description_hosts_lock:
                            blocked_description_hosts.add(host)
                        print(f"Pausing event-page requests to {host} after HTTP 429")
                        break
                    if exc.code not in (500, 502, 503, 504) or retry == 2:
                        print(f"Event description skipped for {event.get('name')!r} at {url}: {exc}")
                        break
                    delay = min(15, 3 * (2 ** retry))
                    print(f"Retrying event page for {event.get('name')!r} after HTTP {exc.code} in {delay}s")
                    time.sleep(delay)
                except Exception as exc:
                    print(f"Event description skipped for {event.get('name')!r} at {url}: {exc}")
                    break
        return event, "", False, "", used_fallback

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(fetch_description, event) for event in description_queue]
        for future in as_completed(futures):
            event, description, fetched, source_url, used_fallback = future.result()
            event["eventDescriptionAttempts"] = int(event.get("eventDescriptionAttempts", 0) or 0) + 1
            if fetched:
                event["eventDescription"] = description
                event["eventDescriptionFetched"] = True
                event["eventDescriptionVersion"] = 6
                event["eventDescriptionSourceUrl"] = source_url
            elif used_fallback:
                # Mark inaccessible fallback candidates as checked to avoid
                # hammering the same blocked pages on every scheduled refresh.
                event["eventDescriptionVersion"] = 5
                event["eventDescriptionFetched"] = False

    # Enrich matching events with Bristol Music Weekly's event-specific notes.
    if bmw_page:
        cards = bristol_music_weekly_cards(bmw_page)
        for event in merged.values():
            event_key = title_key(event.get("name", ""))
            def card_score(item):
                card_key = title_key(item[0])
                ratio = SequenceMatcher(None, card_key, event_key).ratio()
                if len(event_key) >= 5 and (event_key in card_key or card_key in event_key):
                    ratio = max(ratio, 0.93)
                return ratio
            best = max(cards, key=card_score, default=None)
            if best and card_score(best) >= 0.90:
                note = best[1]
                existing = event.get("eventDescription", "")
                if note not in existing:
                    event["eventDescription"] = " ".join(filter(None, [note, existing]))[:5000]



    # Recover ticket details from event-specific copy. Preserve provider data,
    # but do not let a generic "Free" marker hide an explicit public price.
    for event in merged.values():
        current = str(event.get("tickets") or "").strip()
        description = event.get("eventDescription", "")
        recovered = ticket_details_from_description(description)
        if recovered != "Not announced":
            if current in ("", "Not announced"):
                event["tickets"] = recovered
            elif current == "Free" and re.search(
                r"£\s*\d+(?:\.\d{1,2})?\s+(?:for the )?public\b",
                description, re.I
            ):
                event["tickets"] = recovered
            elif "(incl." in recovered:
                event["tickets"] = recovered

    # Apply verified checkout totals after description recovery so routine refreshes
    # cannot silently revert a known mandatory fee to the face value.
    for event in merged.values():
        key = (
            re.sub(r"[^a-z0-9]", "", str(event.get("name", "")).casefold()),
            str(event.get("date", "")),
            re.sub(r"[^a-z0-9]", "", str(event.get("venue", "")).casefold()),
        )
        if key in TICKET_PRICE_OVERRIDES:
            event["tickets"] = TICKET_PRICE_OVERRIDES[key]

    # Rebuild artist names from trustworthy performer metadata or the cleaned event title.
    # Do not reuse legacy split results: those caused solo acts to become multi-act events.
    # Discard legacy empty lookups: they were failed/no-match results, not genre evidence.
    artist_genres = {k: v for k, v in artist_genres.items() if v}
    unresolved = []
    for event in merged.values():
        artists = event.get("performerNames") or split_event_artists(event.get("name"))
        event["artists"] = artists
        for artist in artists:
            key = mb_key(artist)
            if key in ARTIST_GENRE_OVERRIDES:
                artist_genres[key] = ARTIST_GENRE_OVERRIDES[key]
            elif key and key not in artist_genres and artist not in unresolved:
                unresolved.append(artist)
    # Work through the backlog promptly while staying within MusicBrainz's
    # conservative request rate. Failed/no-match lookups are not cached, so
    # they can be retried after artist-name cleanup or a later source refresh.
    consecutive_mb_failures = 0
    for artist in unresolved[:20]:
        try:
            found_genres = musicbrainz_artist_genres(artist)
            consecutive_mb_failures = 0
            if found_genres:
                artist_genres[mb_key(artist)] = found_genres
        except Exception as exc:
            consecutive_mb_failures += 1
            print(f"MusicBrainz lookup skipped for {artist!r}: {exc}")
            # If the metadata service is down, stop rather than retrying the
            # same failing endpoint for every remaining artist in this run.
            if consecutive_mb_failures >= 3:
                print("MusicBrainz appears unavailable; pausing artist enrichment until the next refresh.")
                break
        time.sleep(1.1)

    for event in merged.values():
        event.update(classify_event_genres(event, artist_genres))

    events = sorted(merged.values(), key=lambda x: (x["date"], x["venue"], x["name"]))
    payload = {"events": events, "artistGenres": artist_genres,
               "refreshedAt": dt.datetime.now(dt.timezone.utc).isoformat(),
               "firstSeenTrackingStartedAt": first_seen_tracking_started_at,
               "sourcesChecked": checked, "sourcesFailed": len(failed),
               "sourceErrors": failed[:10],
               "pageDiscoveryChecked": discovery_checked,
               "pageDiscoveryAdded": discovery_added,
               "eventsWithMultipleEventPages": sum(1 for event in events if len(event.get("eventPages") or []) > 1)}
    OUTPUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Published {len(events)} future events; {checked}/{len(SOURCES)} sources responded.")
    if failed:
        print("Source failures: " + " | ".join(failed[:5]))

if __name__ == "__main__":
    main()
