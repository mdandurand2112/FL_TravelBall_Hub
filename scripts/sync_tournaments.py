#!/usr/bin/env python3
"""
Florida TravelBall Hub — Automated Tournament Schedule Sync

Fetches public Florida travel baseball schedules across the 9 tracked leagues,
normalizes them into `tournaments.json`, preserves last-known-good schedules
whenever a site fails or blocks scraping, and logs additions/updates/removals.

Usage:
  python scripts/sync_tournaments.py
  python scripts/sync_tournaments.py --dry-run
  python scripts/sync_tournaments.py --only usssa gob
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup
from dateutil import parser as date_parser

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_FILE = ROOT_DIR / "tournaments.json"
OVERRIDES_FILE = ROOT_DIR / "tournaments_overrides.json"

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)

# Florida city/complex -> app region mapping
CITY_REGION_MAP: dict[str, str] = {
    # Central
    "orlando": "Central",
    "sanford": "Central",
    "altamonte": "Central",
    "apopka": "Central",
    "ocoee": "Central",
    "kissimmee": "Central",
    "winter haven": "Central",
    "auburndale": "Central",
    "lakeland": "Central",
    "leesburg": "Central",
    "clermont": "Central",
    "inverness": "Central",
    "ocala": "Central",
    "new smyrna": "Central",
    "ormond": "Central",
    "daytona": "Central",
    "deland": "Central",
    "sorrento": "Central",
    "umatilla": "Central",
    "tavares": "Central",
    "eustis": "Central",
    "oviedo": "Central",
    "lake mary": "Central",
    "boombah": "Central",
    "lake myrtle": "Central",
    "whispering pines": "Central",
    # Tampa Bay
    "tampa": "Tampa Bay",
    "st. pete": "Tampa Bay",
    "st pete": "Tampa Bay",
    "saint petersburg": "Tampa Bay",
    "clearwater": "Tampa Bay",
    "pinellas": "Tampa Bay",
    "seminole": "Tampa Bay",
    "largo": "Tampa Bay",
    "dunedin": "Tampa Bay",
    "plant city": "Tampa Bay",
    "bradenton": "Tampa Bay",
    "sarasota": "Tampa Bay",
    "brandon": "Tampa Bay",
    "riverview": "Tampa Bay",
    "wesley chapel": "Tampa Bay",
    "new port richey": "Tampa Bay",
    "palmetto": "Tampa Bay",
    "venice": "Tampa Bay",
    "sprowls": "Tampa Bay",
    "img academy": "Tampa Bay",
    # South FL
    "miami": "South FL",
    "fort lauderdale": "South FL",
    "coral springs": "South FL",
    "boca raton": "South FL",
    "west palm": "South FL",
    "jupiter": "South FL",
    "palm beach": "South FL",
    "homestead": "South FL",
    "pembroke pines": "South FL",
    "miramar": "South FL",
    "davie": "South FL",
    "plantation": "South FL",
    "key west": "South FL",
    "fort myers": "South FL",
    "naples": "South FL",
    "cape coral": "South FL",
    "south florida": "South FL",
    "tamiami": "South FL",
    # Space/Treasure Coast
    "viera": "Space/Treasure Coast",
    "melbourne": "Space/Treasure Coast",
    "palm bay": "Space/Treasure Coast",
    "cocoa": "Space/Treasure Coast",
    "titusville": "Space/Treasure Coast",
    "vero beach": "Space/Treasure Coast",
    "fort pierce": "Space/Treasure Coast",
    "port st. lucie": "Space/Treasure Coast",
    "port st lucie": "Space/Treasure Coast",
    "stuart": "Space/Treasure Coast",
    "space coast": "Space/Treasure Coast",
    # North FL
    "jacksonville": "North FL",
    "st. augustine": "North FL",
    "st augustine": "North FL",
    "nocatee": "North FL",
    "ponte vedra": "North FL",
    "orange park": "North FL",
    "lake city": "North FL",
    "newberry": "North FL",
    "gainesville": "North FL",
    "palatka": "North FL",
    "champions park": "North FL",
    # Panhandle
    "pensacola": "Panhandle",
    "fort walton": "Panhandle",
    "destin": "Panhandle",
    "panama city": "Panhandle",
    "tallahassee": "Panhandle",
    "niceville": "Panhandle",
    "crestview": "Panhandle",
    "milton": "Panhandle",
    "navarre": "Panhandle",
    "gulf breeze": "Panhandle",
}

NON_FL_STATES = re.compile(
    r",\s*(AL|AK|AZ|AR|CA|CO|CT|DE|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|"
    r"MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY)\b"
)

BOT_BLOCK_MARKERS = (
    "just a moment...",
    "cf-browser-verification",
    "attention required! | cloudflare",
    "access denied",
    "verify you are human",
    "enable javascript and cookies to continue",
)


def utc_now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def slugify(text: str, max_len: int = 28) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return s[:max_len].strip("-") or "event"


def norm_key(sort_date: str, name: str) -> str:
    clean = re.sub(r"[^a-z0-9]+", "", (name or "").lower())
    return f"{sort_date}|{clean}"


def is_florida_location(city: str, venue: str = "", default_fl: bool = False) -> bool:
    combined = f"{city} {venue}".strip()
    if not combined:
        return default_fl
    if NON_FL_STATES.search(combined):
        return False
    low = combined.lower()
    if ", fl" in low or " florida" in low or low.endswith(" fl"):
        return True
    for key in CITY_REGION_MAP:
        if key in low:
            return True
    return default_fl


def classify_fl_region(city: str, venue: str = "") -> str:
    low = f"{city} {venue}".lower()
    for key, region in CITY_REGION_MAP.items():
        if key in low:
            return region
    return "Central"


def format_date_range(start: dt.date, end: dt.date | None = None) -> str:
    m_start = start.strftime("%b")
    if end is None or end <= start:
        return f"{m_start} {start.day}, {start.year}"
    if start.year == end.year and start.month == end.month:
        return f"{m_start} {start.day}\u2013{end.day}, {start.year}"
    if start.year == end.year:
        return f"{m_start} {start.day}\u2013{end.strftime('%b')} {end.day}, {start.year}"
    return f"{m_start} {start.day}, {start.year}\u2013{end.strftime('%b')} {end.day}, {end.year}"


def parse_date_text(text: str) -> tuple[str, str] | None:
    """Parse common date strings like 'Jan 16-17, 2027' or ISO dates -> (sortDate, displayDates)."""
    if not text:
        return None
    raw = re.sub(r"\s+", " ", text.strip())

    # Range within same month: Jan 16-17, 2027 or January 16 – 18, 2027
    m = re.search(
        r"([A-Za-z]{3,9})\.?\s+(\d{1,2})\s*[-–—]\s*(\d{1,2})(?:,?\s*(\d{4}))?",
        raw,
    )
    if m:
        mon, d1, d2, yr = m.groups()
        year = int(yr) if yr else dt.date.today().year
        try:
            start = date_parser.parse(f"{mon} {d1} {year}").date()
            end = date_parser.parse(f"{mon} {d2} {year}").date()
            return start.isoformat(), format_date_range(start, end)
        except Exception:
            pass

    # Range across months: Jan 30 - Feb 1, 2027
    m2 = re.search(
        r"([A-Za-z]{3,9})\.?\s+(\d{1,2})\s*[-–—]\s*([A-Za-z]{3,9})\.?\s+(\d{1,2})(?:,?\s*(\d{4}))?",
        raw,
    )
    if m2:
        mon1, d1, mon2, d2, yr = m2.groups()
        year = int(yr) if yr else dt.date.today().year
        try:
            start = date_parser.parse(f"{mon1} {d1} {year}").date()
            end = date_parser.parse(f"{mon2} {d2} {year}").date()
            return start.isoformat(), format_date_range(start, end)
        except Exception:
            pass

    # Slash range: 01/16/2027 - 01/17/2027
    m3 = re.search(
        r"(\d{1,2}/\d{1,2}/\d{2,4})\s*[-–—]\s*(\d{1,2}/\d{1,2}/\d{2,4})",
        raw,
    )
    if m3:
        try:
            start = date_parser.parse(m3.group(1)).date()
            end = date_parser.parse(m3.group(2)).date()
            return start.isoformat(), format_date_range(start, end)
        except Exception:
            pass

    # Single date or ISO timestamp
    try:
        parsed = date_parser.parse(raw, fuzzy=True).date()
        return parsed.isoformat(), format_date_range(parsed)
    except Exception:
        return None


def extract_ages(text: str, default: str = "Youth Travel") -> str:
    m = re.search(r"\b(\d{1,2}U\s*[-–—/]\s*\d{1,2}U(?:\s*(?:&|and)\s*HS)?|\d{1,2}U\+?)\b", text, re.I)
    if m:
        return re.sub(r"\s*[-–—]\s*", "\u2013", m.group(1).upper())
    return default


def extract_fee(text: str) -> str:
    m = re.search(r"\$\d{2,4}(?:\s*[-–—]\s*\$\d{2,4})?", text)
    return re.sub(r"\s*[-–—]\s*", "\u2013", m.group(0)) if m else ""


def fetch_html(session: requests.Session, url: str, timeout: int = 20) -> str:
    resp = session.get(url, timeout=timeout, allow_redirects=True)
    resp.raise_for_status()
    body = resp.text or ""
    low = body[:4000].lower()
    for marker in BOT_BLOCK_MARKERS:
        if marker in low:
            raise RuntimeError(f"Bot/challenge wall detected on {url}")
    return body


def extract_jsonld_events(
    soup: BeautifulSoup,
    base_url: str,
    default_fl: bool = False,
    default_ages: str = "Youth Travel",
) -> list[dict[str, Any]]:
    """Parse Schema.org Event / SportsEvent blocks from <script type='application/ld+json'>."""
    events: list[dict[str, Any]] = []
    for script in soup.find_all("script", type="application/ld+json"):
        raw = (script.string or script.get_text() or "").strip()
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except Exception:
            continue

        nodes: list[Any] = []
        if isinstance(data, list):
            nodes.extend(data)
        elif isinstance(data, dict):
            if isinstance(data.get("@graph"), list):
                nodes.extend(data["@graph"])
            else:
                nodes.append(data)

        for node in nodes:
            if not isinstance(node, dict):
                continue
            ev_type = node.get("@type", "")
            types = ev_type if isinstance(ev_type, list) else [ev_type]
            if not any(isinstance(t, str) and "event" in t.lower() for t in types):
                continue

            name = re.sub(r"\s+", " ", str(node.get("name") or "")).strip()
            start_raw = str(node.get("startDate") or "").strip()
            end_raw = str(node.get("endDate") or "").strip()
            if not name or not start_raw:
                continue

            try:
                start_dt = date_parser.parse(start_raw).date()
                end_dt = date_parser.parse(end_raw).date() if end_raw else None
            except Exception:
                continue

            loc = node.get("location") or {}
            if isinstance(loc, list):
                loc = loc[0] if loc else {}
            venue = ""
            city = ""
            if isinstance(loc, dict):
                venue = str(loc.get("name") or "").strip()
                addr = loc.get("address") or {}
                if isinstance(addr, dict):
                    locality = str(addr.get("addressLocality") or "").strip()
                    region_st = str(addr.get("addressRegion") or "").strip()
                    if locality and region_st:
                        city = f"{locality}, {region_st}"
                    elif locality:
                        city = locality
                elif isinstance(addr, str):
                    city = addr.strip()
            elif isinstance(loc, str):
                city = loc.strip()

            if not is_florida_location(city, venue, default_fl=default_fl):
                continue

            if city and ", FL" not in city and "Florida" not in city:
                city = f"{city}, FL"
            city = city or "Florida, FL"
            venue = venue or f"{city.replace(', FL', '')} Complexes"

            desc = str(node.get("description") or "")
            offers = node.get("offers")
            fee = ""
            if isinstance(offers, dict) and offers.get("price"):
                fee = f"${offers['price']}"
            elif desc:
                fee = extract_fee(desc)

            ev_url = urljoin(base_url, str(node.get("url") or "")) if node.get("url") else base_url
            events.append(
                {
                    "sortDate": start_dt.isoformat(),
                    "name": name,
                    "dates": format_date_range(start_dt, end_dt),
                    "venue": venue,
                    "city": city,
                    "region": classify_fl_region(city, venue),
                    "ages": extract_ages(f"{name} {desc}", default=default_ages),
                    "fee": fee,
                    "sourceUrl": ev_url,
                }
            )
    return events


def extract_html_cards(
    soup: BeautifulSoup,
    base_url: str,
    selectors: list[str],
    default_fl: bool = True,
    default_ages: str = "Youth Travel",
) -> list[dict[str, Any]]:
    """Fallback HTML table/card extractor for league schedule pages."""
    events: list[dict[str, Any]] = []
    containers = []
    for sel in selectors:
        found = soup.select(sel)
        if found:
            containers = found
            break

    for item in containers:
        text = re.sub(r"\s+", " ", item.get_text(" ", strip=True))
        if len(text) < 12:
            continue
        parsed_date = parse_date_text(text)
        if not parsed_date:
            continue
        sort_date, dates_str = parsed_date

        title_el = item.select_one("h1, h2, h3, h4, .event-title, .title, a[href]")
        name = re.sub(r"\s+", " ", title_el.get_text(" ", strip=True)) if title_el else ""
        if not name or len(name) < 3:
            continue

        link_el = item.select_one("a[href]")
        ev_url = urljoin(base_url, link_el["href"]) if link_el and link_el.get("href") else base_url

        city_match = re.search(r"([A-Z][a-zA-Z.\s]{2,28},\s*FL\b)", text)
        city = city_match.group(1).strip() if city_match else ""
        if not is_florida_location(city, text, default_fl=default_fl):
            continue

        if not city:
            for key in CITY_REGION_MAP:
                if key in text.lower():
                    city = f"{key.title()}, FL"
                    break
        city = city or "Florida, FL"

        venue_el = item.select_one(".venue, .location, .complex, .park")
        venue = re.sub(r"\s+", " ", venue_el.get_text(" ", strip=True)) if venue_el else f"{city.replace(', FL', '')} Complexes"

        events.append(
            {
                "sortDate": sort_date,
                "name": name,
                "dates": dates_str,
                "venue": venue,
                "city": city,
                "region": classify_fl_region(city, venue),
                "ages": extract_ages(text, default=default_ages),
                "fee": extract_fee(text),
                "sourceUrl": ev_url,
            }
        )
    return events


LEAGUE_SOURCES: dict[str, dict[str, Any]] = {
    "usssa": {
        "urls": ["https://flbaseball.usssa.com/events/"],
        "default_fl": True,
        "default_ages": "7U\u201314U",
        "selectors": [
            ".tribe-events-calendar-list__event",
            ".event-item",
            "article.type-tribe_events",
            "table tbody tr",
        ],
    },
    "gob": {
        "urls": ["https://play.greaterorlandobaseball.com/season/2027-spring-summer"],
        "default_fl": True,
        "default_ages": "7U\u201314U & HS",
        "selectors": [".event-card", ".tournament-card", ".event-row", "table tbody tr"],
    },
    "gsa": {
        "urls": ["https://play.gsabaseball.org/"],
        "default_fl": True,
        "default_ages": "Youth Travel",
        "selectors": [".event-card", ".tournament-row", ".event-item", "table tbody tr"],
    },
    "pg": {
        "urls": ["https://www.perfectgame.org/Schedule/?Type=Tournaments&State=FL"],
        "default_fl": False,
        "default_ages": "9U\u201314U",
        "selectors": ["table.rgMasterTable tbody tr", ".event-row", "table tbody tr"],
    },
    "ncs": {
        "urls": ["https://playncs.com/baseball/Events?countryState=US-FL"],
        "default_fl": True,
        "default_ages": "6U\u201318U",
        "selectors": [".event-card", ".event-item", ".card", "table tbody tr"],
    },
    "pbr": {
        "urls": ["https://tournaments.prepbaseballreport.com/"],
        "default_fl": False,
        "default_ages": "13U\u201318U",
        "selectors": [".event-card", ".tournament-item", "table tbody tr"],
    },
    "tcs": {
        "urls": ["https://www.triplecrownsports.com/"],
        "default_fl": False,
        "default_ages": "10U\u201314U",
        "selectors": [".event-card", ".event-item", "table tbody tr"],
    },
    "gameday-usa": {
        "urls": ["https://www.gamedayusa.com/"],
        "default_fl": False,
        "default_ages": "Youth Travel",
        "selectors": [".event-card", ".event-item", "table tbody tr"],
    },
    "baseball-city": {
        "urls": ["https://www.stpete.org/"],
        "default_fl": True,
        "default_ages": "8U\u201314U",
        "selectors": [".event-item", ".calendar-item"],
    },
}


def scrape_league(
    session: requests.Session,
    league: dict[str, Any],
    timeout: int,
) -> list[dict[str, Any]]:
    league_id = league["id"]
    cfg = LEAGUE_SOURCES.get(league_id)
    if not cfg:
        return []

    collected: list[dict[str, Any]] = []
    last_err: Exception | None = None

    for url in cfg["urls"]:
        try:
            html = fetch_html(session, url, timeout=timeout)
            soup = BeautifulSoup(html, "html.parser")
            parsed = extract_jsonld_events(
                soup,
                base_url=url,
                default_fl=cfg["default_fl"],
                default_ages=cfg["default_ages"],
            )
            if not parsed:
                parsed = extract_html_cards(
                    soup,
                    base_url=url,
                    selectors=cfg["selectors"],
                    default_fl=cfg["default_fl"],
                    default_ages=cfg["default_ages"],
                )
            collected.extend(parsed)
        except Exception as exc:
            last_err = exc

    if not collected and last_err is not None:
        raise last_err

    # Deduplicate by normalized (sortDate, name)
    seen: set[str] = set()
    unique: list[dict[str, Any]] = []
    for ev in collected:
        k = norm_key(ev["sortDate"], ev["name"])
        if k in seen:
            continue
        seen.add(k)
        unique.append(ev)
    return unique


def reconcile_league_events(
    league: dict[str, Any],
    fresh: list[dict[str, Any]],
    prune_past_days: int | None,
    allow_large_drop: bool,
) -> tuple[list[dict[str, Any]], str, str, dict[str, int]]:
    """
    Reconcile freshly scraped events against existing baseline while protecting
    existing IDs and preventing accidental schedule wipes.
    """
    existing = league.get("tournaments") or []
    stats = {"added": 0, "updated": 0, "removed": 0}

    if not fresh:
        return (
            existing,
            "retained_previous",
            "No parseable events returned; retained last known good schedule.",
            stats,
        )

    if not allow_large_drop and len(existing) >= 6 and len(fresh) < max(2, int(len(existing) * 0.3)):
        return (
            existing,
            "retained_previous",
            f"Suspicious drop ({len(existing)} -> {len(fresh)}); retained previous schedule for safety.",
            stats,
        )

    existing_by_key = {norm_key(e["sortDate"], e["name"]): e for e in existing}
    used_ids: set[str] = set()
    reconciled: list[dict[str, Any]] = []
    cutoff = (
        dt.date.today() - dt.timedelta(days=prune_past_days)
        if prune_past_days is not None
        else None
    )

    for ev in fresh:
        if cutoff is not None:
            try:
                if dt.date.fromisoformat(ev["sortDate"]) < cutoff:
                    continue
            except Exception:
                pass

        k = norm_key(ev["sortDate"], ev["name"])
        prev = existing_by_key.get(k)
        if prev:
            ev_id = prev["id"]
            merged = {
                "id": ev_id,
                "sortDate": ev["sortDate"],
                "name": ev["name"],
                "dates": ev["dates"] or prev.get("dates", ""),
                "venue": ev["venue"] or prev.get("venue", ""),
                "city": ev["city"] or prev.get("city", ""),
                "region": ev["region"] or prev.get("region", "Central"),
                "ages": ev["ages"] or prev.get("ages", "Youth Travel"),
                "fee": ev["fee"] if ev.get("fee") else prev.get("fee", ""),
                "sourceUrl": ev["sourceUrl"] or prev.get("sourceUrl", league.get("officialUrl", "")),
            }
            if merged != prev:
                stats["updated"] += 1
        else:
            base_id = f"{league['id']}-{ev['sortDate']}-{slugify(ev['name'])}"
            ev_id = base_id
            n = 2
            while ev_id in used_ids:
                ev_id = f"{base_id}-{n}"
                n += 1
            merged = {"id": ev_id, **ev}
            stats["added"] += 1

        used_ids.add(ev_id)
        reconciled.append(merged)

    new_keys = {norm_key(e["sortDate"], e["name"]) for e in reconciled}
    stats["removed"] = sum(1 for e in existing if norm_key(e["sortDate"], e["name"]) not in new_keys)

    reconciled.sort(key=lambda e: (e["sortDate"], e["name"].lower()))
    return reconciled, "ok", "", stats


def apply_overrides(leagues: list[dict[str, Any]]) -> bool:
    """Optional manual overrides from tournaments_overrides.json (if present)."""
    if not OVERRIDES_FILE.exists():
        return False
    try:
        overrides = json.loads(OVERRIDES_FILE.read_text(encoding="utf-8"))
    except Exception as exc:
        print(f"[WARN] Could not parse {OVERRIDES_FILE.name}: {exc}", file=sys.stderr)
        return False

    changed = False
    by_id = {lg["id"]: lg for lg in leagues}

    for league_id, remove_ids in (overrides.get("remove") or {}).items():
        lg = by_id.get(league_id)
        if not lg or not isinstance(remove_ids, list):
            continue
        rm_set = set(remove_ids)
        before = len(lg["tournaments"])
        lg["tournaments"] = [e for e in lg["tournaments"] if e["id"] not in rm_set]
        if len(lg["tournaments"]) != before:
            changed = True

    for league_id, upsert_list in (overrides.get("upsert") or {}).items():
        lg = by_id.get(league_id)
        if not lg or not isinstance(upsert_list, list):
            continue
        ev_map = {e["id"]: idx for idx, e in enumerate(lg["tournaments"])}
        for ev in upsert_list:
            if not isinstance(ev, dict) or not ev.get("id"):
                continue
            if ev["id"] in ev_map:
                if lg["tournaments"][ev_map[ev["id"]]] != ev:
                    lg["tournaments"][ev_map[ev["id"]]] = ev
                    changed = True
            else:
                lg["tournaments"].append(ev)
                changed = True
        lg["tournaments"].sort(key=lambda e: (e["sortDate"], e["name"].lower()))

    return changed


def main() -> int:
    ap = argparse.ArgumentParser(description="Sync Florida TravelBall Hub tournament schedules.")
    ap.add_argument("--dry-run", action="store_true", help="Run without writing tournaments.json")
    ap.add_argument("--only", nargs="*", help="Only sync specific league IDs (e.g. usssa gob)")
    ap.add_argument("--timeout", type=int, default=20, help="HTTP request timeout in seconds")
    ap.add_argument(
        "--prune-past-days",
        type=int,
        default=14,
        help="Prune past events older than N days on leagues that sync cleanly (default: 14)",
    )
    ap.add_argument(
        "--allow-large-drop",
        action="store_true",
        help="Allow replacing a league even if event count drops by >70%%",
    )
    args = ap.parse_args()

    if not DATA_FILE.exists():
        print(f"[ERROR] Baseline file not found: {DATA_FILE}", file=sys.stderr)
        return 1

    payload = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    leagues = payload.get("leagues") or []
    now = utc_now_iso()
    only_set = set(args.only) if args.only else None

    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        }
    )

    any_schedule_changed = False
    total_added = 0
    total_updated = 0
    total_removed = 0

    for lg in leagues:
        lid = lg["id"]
        if only_set and lid not in only_set:
            continue

        try:
            fresh = scrape_league(session, lg, timeout=args.timeout)
            new_events, status, msg, stats = reconcile_league_events(
                lg,
                fresh,
                prune_past_days=args.prune_past_days,
                allow_large_drop=args.allow_large_drop,
            )
            if status == "ok":
                if new_events != lg.get("tournaments"):
                    any_schedule_changed = True
                lg["tournaments"] = new_events
                lg["lastSyncedAt"] = now
                total_added += stats["added"]
                total_updated += stats["updated"]
                total_removed += stats["removed"]
            lg["syncStatus"] = status
            if msg:
                lg["syncNote"] = msg
            else:
                lg.pop("syncNote", None)

            print(
                f"[{status.upper():17s}] {lid:14s} | events={len(lg['tournaments']):3d} "
                f"(+{stats['added']} ~{stats['updated']} -{stats['removed']})"
                + (f" — {msg}" if msg else "")
            )
        except Exception as exc:
            lg["syncStatus"] = "retained_previous"
            lg["syncNote"] = f"Fetch error: {type(exc).__name__}"
            print(
                f"[RETAINED_PREVIOUS] {lid:14s} | events={len(lg.get('tournaments', [])):3d} "
                f"— Fetch error: {exc}"
            )

    if apply_overrides(leagues):
        any_schedule_changed = True
        print("[OVERRIDES] Applied manual overrides from tournaments_overrides.json")

    payload["schemaVersion"] = 1
    payload["checkedAt"] = now
    payload["source"] = "github-actions-sync"
    if any_schedule_changed or not payload.get("updatedAt"):
        payload["updatedAt"] = now

    print(
        f"\nSync summary: checkedAt={now}, scheduleChanged={any_schedule_changed}, "
        f"added={total_added}, updated={total_updated}, removed={total_removed}"
    )

    if args.dry_run:
        print("[DRY RUN] Skipped writing tournaments.json")
        return 0

    DATA_FILE.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {DATA_FILE}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
