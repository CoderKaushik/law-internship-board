#!/usr/bin/env python3
"""
Law Internship Scraper
=======================
Pulls current law-internship listings from a handful of the major Indian
law-internship / legal-news sites and writes them to data/data.json.

Designed to be run on a schedule (see .github/workflows/scrape.yml, which
runs this every 30 minutes for free on GitHub Actions).

Each site gets its own small, self-contained scraper function. If a site
changes its HTML (this WILL happen eventually - that's the nature of
scraping), that one function will start returning [] and log a warning,
but it will NOT crash the whole run. Fix that one function; nothing else
needs to change.

Sources covered out of the box:
    - Lawctopus       (lawctopus.com)            - WordPress category archive
    - LiveLaw         (livelaw.in)                - news-site tag archive
    - Legally India    (legallyindia.com)          - listings page
    - Internshala      (internshala.com)           - "legal" category listing

Add a new source by writing a function with the same signature
(-> list[dict]) and appending it to SCRAPERS at the bottom.
"""

import json
import logging
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger("law-internship-scraper")

HEADERS = {
    # A normal desktop-browser User-Agent. Please keep this honest -
    # don't spoof it to look like something it isn't.
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    )
}

REQUEST_TIMEOUT = 15
REQUEST_DELAY_SECONDS = 2  # be polite between requests to the same site

OUTPUT_PATH = Path(__file__).parent / "data" / "data.json"


def _get(url, **kwargs):
    """A single place to make requests, so throttling/retries live in one spot."""
    try:
        resp = requests.get(url, headers=HEADERS, timeout=REQUEST_TIMEOUT, **kwargs)
        resp.raise_for_status()
        return resp
    except requests.RequestException as exc:
        log.warning("Request failed for %s: %s", url, exc)
        return None


def _clean(text):
    if not text:
        return ""
    return re.sub(r"\s+", " ", text).strip()


def _guess_stipend(text):
    """Pull a stipend-looking substring out of a title/blurb, else 'Not specified'."""
    if not text:
        return "Not specified"
    text_l = text.lower()
    if "unpaid" in text_l or "no stipend" in text_l:
        return "Unpaid"
    match = re.search(r"(rs\.?\s?\d[\d,]*\s?(?:/-|k|per month)?)", text_l)
    if match:
        return match.group(1).upper()
    return "Not specified"


def _guess_location(text):
    if not text:
        return "Not specified"
    # crude: things in square brackets or after "at" are often where location hides,
    # but real location extraction is done per-source where the HTML structure
    # gives us a dedicated field. This is just a last-resort fallback.
    match = re.search(r"\[(.*?)\]", text)
    return _clean(match.group(1)) if match else "Not specified"


# Paths that are almost never a real, individual listing - if a resolved
# link's path matches one of these (after stripping trailing slashes), we
# throw the whole item away rather than show a misleading "just the
# homepage" link. This is what was causing links to look like bare
# "lawctopus.com" - a stray anchor (logo, breadcrumb, "read more" pointing
# at a category page, etc.) was being picked up instead of the actual post.
_BAD_PATH_PATTERNS = (
    "", "/", "/internships", "/tags/internship", "/law-schools/internships",
    "/internships/legal-internship", "/category/opportunities-events",
    "/category/opportunities-events/internships-small-projects",
)


def _resolve_link(page_url, href):
    """
    Turn a possibly-relative href into a safe absolute URL, or return None
    if it doesn't actually look like a distinct listing page.
    """
    if not href:
        return None
    href = href.strip()
    if not href or href.startswith("#") or href.lower().startswith("javascript:"):
        return None

    absolute = urljoin(page_url, href)
    parsed = urlparse(absolute)
    path = parsed.path.rstrip("/")

    if path in _BAD_PATH_PATTERNS:
        return None
    # Reject anything that's just "/page/2" style pagination too.
    if re.fullmatch(r"/page/\d+", path):
        return None

    return absolute


# --------------------------------------------------------------------------
# Source: Lawctopus
# --------------------------------------------------------------------------
def scrape_lawctopus(max_pages=2):
    """
    Lawctopus is WordPress-based. Internship posts live under the
    'internships-small-projects' category archive. Each post title
    doubles as the announcement (e.g. "Internship Opportunity @ XYZ
    [Location; Stipend]: Apply by <date>").
    """
    base = "https://www.lawctopus.com/category/opportunities-events/internships-small-projects/"
    results = []
    for page in range(1, max_pages + 1):
        url = base if page == 1 else f"{base}page/{page}/"
        resp = _get(url)
        if resp is None:
            break
        soup = BeautifulSoup(resp.text, "lxml")
        articles = soup.select("article") or soup.select(".post")
        if not articles:
            log.warning("Lawctopus: no articles found on %s (selectors may be stale)", url)
            break
        for art in articles:
            link_tag = art.select_one("h2 a, h3 a, .entry-title a")
            if not link_tag:
                continue
            title = _clean(link_tag.get_text())
            link = _resolve_link(url, link_tag.get("href", ""))
            if not title or not link:
                continue
            results.append({
                "title": title,
                "organization": title.split("@")[-1].split("[")[0].strip(" :") if "@" in title else "",
                "location": _guess_location(title),
                "stipend": _guess_stipend(title),
                "deadline": (re.search(r"apply by[:\s]*([^\]]+)", title, re.I) or [None, ""])[1].strip() or "See listing",
                "duration": "See listing",
                "link": link,
                "source": "Lawctopus",
                "posted_date": "",
            })
        time.sleep(REQUEST_DELAY_SECONDS)
    log.info("Lawctopus: %d listings", len(results))
    return results


# --------------------------------------------------------------------------
# Source: LiveLaw
# --------------------------------------------------------------------------
def scrape_livelaw():
    """LiveLaw tags internship-related news/announcements."""
    url = "https://www.livelaw.in/tags/internship"
    resp = _get(url)
    if resp is None:
        return []
    soup = BeautifulSoup(resp.text, "lxml")
    results = []
    cards = soup.select("h3 a, h2 a, .card-title a")
    seen = set()
    dropped = 0
    for a in cards:
        title = _clean(a.get_text())
        link = _resolve_link(url, a.get("href", ""))
        if not title or not link:
            dropped += 1
            continue
        if link in seen:
            continue
        seen.add(link)
        results.append({
            "title": title,
            "organization": "",
            "location": _guess_location(title),
            "stipend": _guess_stipend(title),
            "deadline": "See listing",
            "duration": "See listing",
            "link": link,
            "source": "LiveLaw",
            "posted_date": "",
        })
    if dropped:
        log.info("LiveLaw: dropped %d entries with invalid/home links", dropped)
    log.info("LiveLaw: %d listings", len(results))
    return results


# --------------------------------------------------------------------------
# Source: Legally India
# --------------------------------------------------------------------------
def scrape_legally_india():
    url = "https://www.legallyindia.com/law-schools/internships"
    resp = _get(url)
    if resp is None:
        return []
    soup = BeautifulSoup(resp.text, "lxml")
    results = []
    dropped = 0
    items = soup.select("article, .views-row, .node")
    for item in items:
        # Prefer a heading-level link first - the plain "first <a> in this
        # block" approach was the actual bug: it often grabbed a logo or
        # wrapper link pointing at the homepage instead of the listing.
        link_tag = (
            item.select_one("h2 a, h3 a, .title a, .node-title a")
            or item.select_one("a")
        )
        if not link_tag:
            continue
        title = _clean(link_tag.get_text())
        link = _resolve_link(url, link_tag.get("href", ""))
        if not title or not link:
            dropped += 1
            continue
        results.append({
            "title": title,
            "organization": "",
            "location": _guess_location(title),
            "stipend": _guess_stipend(title),
            "deadline": "See listing",
            "duration": "See listing",
            "link": link,
            "source": "Legally India",
            "posted_date": "",
        })
    if dropped:
        log.info("Legally India: dropped %d entries with invalid/home links", dropped)
    log.info("Legally India: %d listings", len(results))
    return results


# --------------------------------------------------------------------------
# Source: Internshala (legal internships category)
# --------------------------------------------------------------------------
def scrape_internshala():
    url = "https://internshala.com/internships/legal-internship"
    resp = _get(url)
    if resp is None:
        return []
    soup = BeautifulSoup(resp.text, "lxml")
    results = []

    # Internshala frequently embeds structured internship data as JSON
    # inside a script tag for SEO. Try that first - it's far more
    # reliable than scraping rendered class names, which change often.
    for script in soup.find_all("script", {"type": "application/ld+json"}):
        try:
            payload = json.loads(script.string or "{}")
        except (ValueError, TypeError):
            continue
        items = payload if isinstance(payload, list) else [payload]
        for item in items:
            if not isinstance(item, dict) or item.get("@type") != "JobPosting":
                continue
            title = _clean(item.get("title", ""))
            org = _clean((item.get("hiringOrganization") or {}).get("name", ""))
            loc = item.get("jobLocation") or {}
            addr = (loc.get("address") or {}) if isinstance(loc, dict) else {}
            location = _clean(addr.get("addressLocality", "")) or "Not specified"
            # Important: do NOT fall back to the listing page's own URL here.
            # If a posting has no "url" field, skip it - showing the category
            # page as if it were the posting is the exact bug we're fixing.
            link = _resolve_link(url, item.get("url", ""))
            if title and link:
                results.append({
                    "title": title,
                    "organization": org,
                    "location": location,
                    "stipend": "Not specified",
                    "deadline": _clean(item.get("validThrough", "")) or "See listing",
                    "duration": "See listing",
                    "link": link,
                    "source": "Internshala",
                    "posted_date": _clean(item.get("datePosted", "")),
                })

    # Fallback: try the common card class names if JSON-LD wasn't present.
    if not results:
        cards = soup.select(".individual_internship, .internship_meta")
        for card in cards:
            link_tag = card.select_one("a")
            title_tag = card.select_one(".profile, .heading_4_5")
            if not link_tag or not title_tag:
                continue
            title = _clean(title_tag.get_text())
            link = _resolve_link(url, link_tag.get("href", ""))
            if not title or not link:
                continue
            results.append({
                "title": title,
                "organization": "",
                "location": "Not specified",
                "stipend": "Not specified",
                "deadline": "See listing",
                "duration": "See listing",
                "link": link,
                "source": "Internshala",
                "posted_date": "",
            })

    log.info("Internshala: %d listings", len(results))
    return results


SCRAPERS = [
    scrape_lawctopus,
    scrape_livelaw,
    scrape_legally_india,
    scrape_internshala,
]


def dedupe(listings):
    seen = set()
    unique = []
    for item in listings:
        key = item.get("link") or item.get("title")
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
    return unique


def _drop_homepage_links(listings):
    """
    Final safety net: even after per-source fixes, make sure nothing with
    a bare homepage/category-root link (i.e. not an actual individual
    listing) ever makes it into data.json.
    """
    kept = []
    dropped = 0
    for item in listings:
        link = item.get("link", "")
        path = urlparse(link).path.rstrip("/")
        if path in _BAD_PATH_PATTERNS:
            dropped += 1
            continue
        kept.append(item)
    if dropped:
        log.warning("Dropped %d listing(s) with a homepage/root-only link at the final check", dropped)
    return kept


def main():
    all_listings = []
    source_status = {}

    for scraper_fn in SCRAPERS:
        name = scraper_fn.__name__.replace("scrape_", "")
        try:
            listings = scraper_fn()
        except Exception as exc:  # noqa: BLE001 - one bad source shouldn't kill the run
            log.error("%s crashed: %s", name, exc)
            listings = []
        source_status[name] = len(listings)
        all_listings.extend(listings)
        time.sleep(REQUEST_DELAY_SECONDS)

    all_listings = dedupe(all_listings)
    all_listings = _drop_homepage_links(all_listings)

    output = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "total_count": len(all_listings),
        "source_status": source_status,
        "internships": all_listings,
    }

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(output, indent=2, ensure_ascii=False), encoding="utf-8")
    log.info("Wrote %d listings to %s", len(all_listings), OUTPUT_PATH)

    if len(all_listings) == 0:
        log.error("Zero listings scraped across all sources - check selectors.")
        sys.exit(1)


if __name__ == "__main__":
    main()
