#!/usr/bin/env python3
"""
download_images.py
------------------
Download every moodboard image referenced in aesthetics.json to ./images/.

Runs purely from the JSON -- no scraping, no wiki access. Only the image CDN
(static.wikia.nocookie.net) is contacted, which serves images without the bot
protection that guards the wiki pages.

Features:
  * Resumable  -- skips files already downloaded (safe to re-run).
  * Retries    -- transient network errors are retried with backoff.
  * Collision-safe filenames -- if two aesthetics slugify to the same name,
    the second gets a numeric suffix so nothing is overwritten.
  * Writes aesthetics_local.json adding "local_path" to each record, ready to
    feed straight into the API.

USAGE:
    python download_images.py                       # reads aesthetics.json -> images/
    python download_images.py -i aesthetics.json -d images --delay 0.3
    python download_images.py --workers 8           # parallel (faster, less polite)
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urlparse

import requests

HEADERS = {
    "User-Agent": "AestheticsDatasetBot/1.0 (personal project; contact: you@example.com)"
}


def slugify(name: str) -> str:
    slug = re.sub(r"[^\w\s-]", "", name.lower()).strip()
    return re.sub(r"[\s_-]+", "-", slug)


def ext_from_url(url: str, default: str = ".png") -> str:
    # On Fandom full-res URLs the extension is mid-path, e.g.
    # ".../Y2K.jpg/revision/latest", so match ext followed by / ? or end.
    path = urlparse(url).path
    m = re.search(r"\.(png|jpe?g|gif|webp)(?=/|$)", path, re.I)
    return f".{m.group(1).lower()}" if m else default


def assign_filenames(records: list[dict]) -> None:
    """Give each record a unique, collision-free 'local_name' in place."""
    used: set[str] = set()
    for rec in records:
        url = rec.get("image_url") or rec.get("thumb_url") or ""
        base = slugify(rec["name"]) or "aesthetic"
        ext = ext_from_url(url)
        candidate = f"{base}{ext}"
        i = 2
        while candidate.lower() in used:
            candidate = f"{base}-{i}{ext}"
            i += 1
        used.add(candidate.lower())
        rec["local_name"] = candidate


def download_one(rec: dict, out_dir: str, session: requests.Session,
                 retries: int = 3, delay: float = 0.4) -> str:
    """Download a single record. Returns one of: 'ok', 'skip', 'fail'."""
    url = rec.get("image_url") or rec.get("thumb_url")
    dest = os.path.join(out_dir, rec["local_name"])
    rec["local_path"] = dest

    if not url:
        return "fail"
    if os.path.exists(dest) and os.path.getsize(dest) > 0:
        return "skip"

    last_err = None
    for attempt in range(1, retries + 1):
        try:
            r = session.get(url, headers=HEADERS, timeout=45)
            r.raise_for_status()
            if not r.content:
                raise ValueError("empty body")
            tmp = dest + ".part"
            with open(tmp, "wb") as fh:
                fh.write(r.content)
            os.replace(tmp, dest)          # atomic; avoids half-written files
            time.sleep(delay)
            return "ok"
        except Exception as e:             # noqa: BLE001
            last_err = e
            time.sleep(delay * attempt)    # linear backoff
    print(f"  FAIL {rec['name']}: {last_err}", file=sys.stderr)
    return "fail"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-i", "--input", default="aesthetics.json")
    ap.add_argument("-d", "--dir", default="images")
    ap.add_argument("-o", "--output", default="aesthetics_local.json")
    ap.add_argument("--delay", type=float, default=0.4,
                    help="seconds between downloads per worker (politeness)")
    ap.add_argument("--retries", type=int, default=3)
    ap.add_argument("--workers", type=int, default=1,
                    help="parallel downloads (default 1 = sequential & polite)")
    args = ap.parse_args()

    with open(args.input, encoding="utf-8") as fh:
        records = json.load(fh)

    os.makedirs(args.dir, exist_ok=True)
    assign_filenames(records)

    counts = {"ok": 0, "skip": 0, "fail": 0}
    total = len(records)
    session = requests.Session()

    def work(rec):
        return download_one(rec, args.dir, session, args.retries, args.delay)

    if args.workers > 1:
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            futs = {pool.submit(work, r): r for r in records}
            for n, fut in enumerate(as_completed(futs), 1):
                counts[fut.result()] += 1
                print(f"\r  {n}/{total}  ok={counts['ok']} "
                      f"skip={counts['skip']} fail={counts['fail']}",
                      end="", file=sys.stderr)
    else:
        for n, rec in enumerate(records, 1):
            counts[work(rec)] += 1
            print(f"\r  {n}/{total}  ok={counts['ok']} "
                  f"skip={counts['skip']} fail={counts['fail']}",
                  end="", file=sys.stderr)
    print(file=sys.stderr)

    with open(args.output, "w", encoding="utf-8") as fh:
        json.dump(records, fh, ensure_ascii=False, indent=2)

    print(f"Done. downloaded={counts['ok']} skipped={counts['skip']} "
          f"failed={counts['fail']}  (of {total})", file=sys.stderr)
    print(f"Images in ./{args.dir}/  |  manifest: {args.output}", file=sys.stderr)


if __name__ == "__main__":
    main()
