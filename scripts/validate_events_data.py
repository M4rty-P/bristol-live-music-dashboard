#!/usr/bin/env python3
"""Validate refreshed event data before it is published."""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_FILE = ROOT / "events.json"


def validate_events(events):
    errors = []
    if not isinstance(events, list) or len(events) < 300:
        return ["Event database is missing or unexpectedly small."]

    genre_counts = {}
    for event in events:
        primary = (event.get("genres") or ["Uncategorised"])[0]
        genre_counts[primary] = genre_counts.get(primary, 0) + 1
    uncategorised = genre_counts.get("Uncategorised", 0)
    various = genre_counts.get("Various", 0)
    if uncategorised / len(events) > 0.10:
        errors.append(
            f"Uncategorised genre rate is too high: {uncategorised}/{len(events)} "
            f"({uncategorised / len(events):.1%}; maximum 10%)."
        )
    if various / len(events) > 0.15:
        errors.append(
            f"Various genre rate is too high: {various}/{len(events)} "
            f"({various / len(events):.1%}; maximum 15%)."
        )

    seen = set()
    for event in events:
        name = str(event.get("name") or "").strip()
        date = str(event.get("date") or "").strip()
        venue = str(event.get("venue") or "").strip()
        if not name or not date or not venue or not event.get("url"):
            errors.append(f"Missing required event field: {name or '(unnamed)'}")
        key = (name.casefold(), date, venue.casefold())
        if key in seen:
            errors.append(f"Duplicate event: {name} ({date}, {venue})")
        seen.add(key)

        tickets = str(event.get("tickets") or "Not announced").strip()
        description = str(event.get("eventDescription") or "")
        if tickets == "Not announced" and re.search(
            r"£\s*\d|\b(?:free entry|free admission|pay what you can|pay what you want|pwyc)\b|\b0p\s*\+\s*0p\b",
            description,
            re.I,
        ):
            errors.append(f"Explicit ticket information left unparsed: {name}")

    def matches(fragment):
        return [event for event in events if fragment.casefold() in str(event.get("name") or "").casefold()]

    for event in matches("Xmas Gooch DJ Night - Rubba"):
        genres = event.get("genres") or []
        other = event.get("otherGenres") or []
        if not genres or genres[0] != "Reggae" or not {"Dancehall", "Dub"}.issubset(set(other)):
            errors.append("Xmas Gooch should be Reggae with Dancehall and Dub secondary.")
        if event.get("tickets") != "Free":
            errors.append("Xmas Gooch should be marked Free.")

    for event in matches("Slippin"):
        if (event.get("genres") or [None])[0] != "Drum and bass":
            errors.append("Slippin should have Drum and bass as its primary genre.")

    for event in matches("Port-O-Ska"):
        if (event.get("genres") or [None])[0] != "Ska":
            errors.append("Port-O-Ska should have Ska as its primary genre.")

    for event in matches("Singer/Songwriter Sessions"):
        if (event.get("genres") or [None])[0] != "Folk":
            errors.append("Singer/Songwriter Sessions should have Folk as its primary genre.")

    for event in matches("DUBKASM"):
        if not str(event.get("tickets") or "").startswith("Free before"):
            errors.append("DUBKASM should retain its timed free-entry offer.")

    for event in matches("dBs"):
        if not re.fullmatch(r"£4(?:\.00)?", str(event.get("tickets") or "")):
            errors.append("dBs should show £4 public entry, not Free or Not announced.")
        if (event.get("genres") or [None])[0] != "Various":
            errors.append("dBs seven-artist showcase should be classified as Various.")

    for event in matches("LOVE IS NOISE"):
        if (event.get("genres") or [None])[0] != "Metal":
            errors.append("LOVE IS NOISE should be classified as Metal from its alt-metal billing.")

    for event in events:
        if event.get("name") == "Jungle" and event.get("date") == "2027-06-19":
            if (event.get("genres") or [None])[0] == "Drum and bass":
                errors.append("Jungle at Queen Square must not be classified as Drum and bass.")

    return errors


def main():
    try:
        data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    except Exception as exc:
        print(f"Could not read events.json: {exc}")
        return 1

    errors = validate_events(data.get("events"))
    if errors:
        print("Event database validation failed:")
        for error in errors:
            print(f"- {error}")
        return 1

    print(f"Event database validation passed: {len(data['events'])} events checked.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
