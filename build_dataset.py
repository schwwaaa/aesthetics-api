#!/usr/bin/env python3
"""
build_dataset.py
----------------
Turn a raw saved page (HTML or MHTML) into the API-ready dataset.

The output records store the image as a RELATIVE FILENAME only
(e.g. "cottagecore.png") -- never an absolute path or full URL. Where the
images actually live (local folder, S3 bucket, CDN, ...) is decided by a single
config value in the API, so the same JSON works unchanged no matter who hosts
it or where.

    {
      "slug":             "cottagecore",
      "name":             "Cottagecore",
      "aesthetic_url":    "https://aesthetics.fandom.com/wiki/Cottagecore",
      "image":            "cottagecore.png",
      "source_image_url": "https://static.wikia.nocookie.net/.../revision/latest"
    }

USAGE:
    python build_dataset.py --html-file saved_page.mhtml -o aesthetics.json
"""
from __future__ import annotations

import argparse
import json
import re

import scrape_aesthetics as s


def slugify(name: str) -> str:
    # Drop accents/non-ASCII so slugs are URL-safe and match the downloaded
    # filenames (e.g. "Café Aesthetic" -> "caf-aesthetic").
    name = name.encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^\w\s-]", "", name.lower()).strip()
    return re.sub(r"[\s_-]+", "-", slug)


def ext_from_url(url: str | None, default: str = ".png") -> str:
    m = re.search(r"\.(png|jpe?g|gif|webp)(?=/|$)", url or "", re.I)
    return f".{m.group(1).lower()}" if m else default


def build(records) -> list[dict]:
    out, seen = [], set()
    for r in records:
        slug = slugify(r.name)
        if slug in seen:                     # disambiguate rare collisions
            n = 2
            while f"{slug}-{n}" in seen:
                n += 1
            slug = f"{slug}-{n}"
        seen.add(slug)
        out.append({
            "slug": slug,
            "name": r.name,
            "aesthetic_url": r.aesthetic_url,
            "image": slug + ext_from_url(r.image_url),
            "source_image_url": r.image_url,
        })
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--html-file", required=True,
                    help="saved .html or .mhtml page to parse")
    ap.add_argument("-o", "--output", default="aesthetics.json")
    args = ap.parse_args()

    records = s.scrape(html_file=args.html_file)
    data = build(records)
    json.dump(data, open(args.output, "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    print(f"Wrote {args.output}: {len(data)} records")


if __name__ == "__main__":
    main()
