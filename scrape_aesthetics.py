#!/usr/bin/env python3
"""
scrape_aesthetics.py
--------------------
Scrape the "Find Aesthetic by Image" page on the Aesthetics Wiki (Fandom /
MediaWiki) into a clean, structured JSON dataset.

For every aesthetic on the page we capture the three fields you asked for:

    {
      "name":          "Cottagecore",
      "aesthetic_url": "https://aesthetics.fandom.com/wiki/Cottagecore",
      "image_url":     "https://static.wikia.nocookie.net/.../revision/latest",
      "image_file":    "Cottagecore.png",       # original File: name on the wiki
      "thumb_url":     "https://static.wikia.nocookie.net/.../scale-to-width-down/185"
    }

WHY THE API AND NOT HTML SCRAPING OF THE RENDERED PAGE:
  * Fandom puts aggressive bot protection in front of the *front-end* HTML.
    A plain requests.get() of /wiki/<Page> is frequently blocked outright.
  * The rendered page lazy-loads images: the real URL lives in `data-src`,
    while `src` is a 1x1 placeholder. Naive scrapers grab the placeholder.
  * The MediaWiki `action=parse` API returns server-rendered HTML with the
    associations (image <-> link <-> caption) intact, and is the stable,
    documented way to read the page.

USAGE:
    python scrape_aesthetics.py                    # -> aesthetics.json
    python scrape_aesthetics.py -o data/out.json   # custom output
    python scrape_aesthetics.py --debug-html raw.html   # also dump raw HTML
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from dataclasses import dataclass, asdict
from urllib.parse import urljoin, unquote

import requests
from bs4 import BeautifulSoup

WIKI = "https://aesthetics.fandom.com"
API = f"{WIKI}/api.php"
PAGE = "Find_Aesthetic_by_Image"

# Fandom rejects requests with no/blank User-Agent (that's what blocks bots).
# Send a real, identifiable one. Be a good citizen: identify yourself + contact.
HEADERS = {
    "User-Agent": "AestheticsDatasetBot/1.0 (personal project; contact: you@example.com)"
}

# scale segment MediaWiki/Fandom injects for thumbnails, e.g.
# .../revision/latest/scale-to-width-down/185?cb=...
_SCALE_RE = re.compile(r"/scale-to-width-down/\d+")


@dataclass
class Aesthetic:
    name: str
    aesthetic_url: str | None
    image_url: str | None      # best-effort full-resolution
    thumb_url: str | None      # the scaled thumbnail actually shown on the page
    image_file: str | None     # original "File:Foo.png" name if recoverable


# --------------------------------------------------------------------------- #
# Fetching
# --------------------------------------------------------------------------- #
def fetch_parsed_html(page: str = PAGE, session: requests.Session | None = None) -> str:
    """Return the server-rendered HTML of the page body via the parse API."""
    s = session or requests.Session()
    params = {
        "action": "parse",
        "page": page,
        "prop": "text",
        "format": "json",
        "formatversion": "2",
        "redirects": "1",
    }
    r = s.get(API, params=params, headers=HEADERS, timeout=30)
    r.raise_for_status()
    data = r.json()
    if "error" in data:
        raise RuntimeError(f"MediaWiki API error: {data['error']}")
    return data["parse"]["text"]


# --------------------------------------------------------------------------- #
# Parsing
# --------------------------------------------------------------------------- #
def _real_img_url(img) -> str | None:
    """Fandom lazy-loads: real URL is in data-src, src is a placeholder."""
    for attr in ("data-src", "data-image-src", "src"):
        val = img.get(attr)
        if val and not val.startswith("data:"):
            return val
    return None


def _full_res(url: str | None) -> str | None:
    """Strip the thumbnail scaling segment to get the original image URL."""
    if not url:
        return None
    return _SCALE_RE.sub("", url)


def _file_name_from_url(url: str | None) -> str | None:
    """Recover 'Foo.png' from a static.wikia.nocookie.net image URL."""
    if not url:
        return None
    m = re.search(r"/images/[0-9a-f]/[0-9a-f]{2}/([^/?]+)", url)
    return unquote(m.group(1)) if m else None


def _is_content_link(href: str | None) -> bool:
    """A /wiki/ link to an actual aesthetic page (not File:, Category:, etc.)."""
    if not href or "/wiki/" not in href:
        return False
    slug = href.split("/wiki/", 1)[1]
    bad = ("File:", "Category:", "Special:", "Template:", "Help:",
           "User:", "Aesthetics_Wiki:")
    return not slug.startswith(bad)


def parse_gallery(html: str) -> list[Aesthetic]:
    """
    Extract one Aesthetic per gallery item. Handles Fandom's gallery markup
    (`.wikia-gallery-item`) and falls back to a generic image+link+caption
    scan so it keeps working if the page is rebuilt with a different layout.
    """
    soup = BeautifulSoup(html, "html.parser")
    results: list[Aesthetic] = []
    seen: set[str] = set()

    # --- Primary: Fandom gallery items -----------------------------------
    items = soup.select(".wikia-gallery-item, li.gallerybox")
    for item in items:
        img = item.find("img")
        if not img:
            continue
        thumb = _real_img_url(img)

        # Prefer the caption's wiki-link for name + destination; the image's
        # own <a> is often a File: lightbox link, not the aesthetic page.
        caption = item.select_one(".lightbox-caption, .gallerytext, .caption")
        link_el = None
        if caption:
            link_el = caption.find("a", href=_is_content_link)
        if link_el is None:
            link_el = item.find("a", href=_is_content_link)

        if link_el is not None:
            href = urljoin(WIKI, link_el.get("href"))
            name = link_el.get_text(strip=True) or _slug_to_name(href)
        else:
            href = None
            name = (caption.get_text(strip=True) if caption
                    else img.get("alt", "").strip())

        if not name:
            continue
        key = href or name
        if key in seen:
            continue
        seen.add(key)

        results.append(Aesthetic(
            name=name,
            aesthetic_url=href,
            image_url=_full_res(thumb),
            thumb_url=thumb,
            image_file=_file_name_from_url(thumb),
        ))

    if results:
        return results

    # --- Fallback: generic scan ------------------------------------------
    content = soup.find(class_="mw-parser-output") or soup
    for img in content.find_all("img"):
        thumb = _real_img_url(img)
        if not thumb:
            continue
        anchor = img.find_parent("a")
        href = None
        if anchor and _is_content_link(anchor.get("href")):
            href = urljoin(WIKI, anchor["href"])
        name = (img.get("alt") or (_slug_to_name(href) if href else "")).strip()
        if not name:
            continue
        key = href or name
        if key in seen:
            continue
        seen.add(key)
        results.append(Aesthetic(
            name=name,
            aesthetic_url=href,
            image_url=_full_res(thumb),
            thumb_url=thumb,
            image_file=_file_name_from_url(thumb),
        ))
    return results


def _slug_to_name(url: str | None) -> str:
    if not url:
        return ""
    slug = url.split("/wiki/", 1)[-1]
    return unquote(slug).replace("_", " ")


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def scrape(page: str = PAGE, debug_html: str | None = None,
           html_file: str | None = None) -> list[Aesthetic]:
    if html_file:
        # Offline mode: parse HTML you saved from a real browser. This is the
        # robust path when bot protection blocks automated fetches entirely.
        with open(html_file, encoding="utf-8") as fh:
            html = fh.read()
    else:
        session = requests.Session()
        html = fetch_parsed_html(page, session)
        if debug_html:
            with open(debug_html, "w", encoding="utf-8") as fh:
                fh.write(html)
            print(f"  (raw HTML dumped to {debug_html})", file=sys.stderr)
        time.sleep(0.5)  # be polite
    return parse_gallery(html)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-o", "--output", default="aesthetics.json")
    ap.add_argument("-p", "--page", default=PAGE)
    ap.add_argument("--debug-html", default=None,
                    help="also write the raw parsed HTML here for inspection")
    ap.add_argument("--html-file", default=None,
                    help="parse a locally SAVED html file instead of fetching "
                         "(use this when bot protection blocks the API/page)")
    args = ap.parse_args()

    if args.html_file:
        print(f"Parsing local file {args.html_file} ...", file=sys.stderr)
    else:
        print(f"Fetching {WIKI}/wiki/{args.page} via API ...", file=sys.stderr)
    records = scrape(args.page, args.debug_html, args.html_file)
    print(f"Extracted {len(records)} aesthetics.", file=sys.stderr)

    with_img = sum(1 for r in records if r.image_url)
    with_link = sum(1 for r in records if r.aesthetic_url)
    print(f"  with image_url: {with_img} | with aesthetic_url: {with_link}",
          file=sys.stderr)

    payload = [asdict(r) for r in records]
    with open(args.output, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
    print(f"Wrote {args.output}", file=sys.stderr)


if __name__ == "__main__":
    main()
