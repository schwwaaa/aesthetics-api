#!/usr/bin/env python3
"""
api.py -- modular read-only API for the Aesthetics dataset.

Serves each aesthetic's global info (name, aesthetic_url, image) plus the image
itself. The dataset stores only a RELATIVE image filename; this API decides
where those files actually live, via ONE setting -- so hosting the images
somewhere else means changing a single env var, not editing 219 JSON entries.

IMAGE HOSTING  (env var IMAGE_BASE_URL):
    unset / ""      -> serve the local ./images folder   (default)
    "source"        -> use the original Fandom CDN urls  (no hosting needed)
    "<any url>"     -> your own host, e.g.
                       IMAGE_BASE_URL="https://cdn.example.com/aesthetics/"
                       resolves images to  <that>/<filename>

OTHER ENV:
    DATA_FILE   (default aesthetics.json)
    IMAGES_DIR  (default images)   -- only used in local mode

RUN:
    pip install "fastapi[standard]" uvicorn
    uvicorn api:app --reload
    # remote images instead:
    IMAGE_BASE_URL="https://cdn.example.com/aesthetics/" uvicorn api:app

ENDPOINTS:
    GET /aesthetics                -> list all (image_url resolved per host)
    GET /aesthetics/{slug}         -> one record
    GET /aesthetics/{slug}/image   -> the image (redirect or local file)
    GET /random                    -> a random aesthetic
    GET /search?q=core             -> name substring search
    GET /healthz                   -> {"status": "ok", "count": N}
"""
from __future__ import annotations

import json
import os
import random
import re
from urllib.parse import unquote

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

DATA_FILE = os.environ.get("DATA_FILE", "aesthetics.json")
IMAGES_DIR = os.environ.get("IMAGES_DIR", "images")
IMAGE_BASE_URL = os.environ.get("IMAGE_BASE_URL", "").strip()


def _slugify(name: str) -> str:
    name = name.encode("ascii", "ignore").decode("ascii")   # drop accents
    slug = re.sub(r"[^\w\s-]", "", name.lower()).strip()
    return re.sub(r"[\s_-]+", "-", slug)


def _ext_from_url(url: str | None, default: str = ".png") -> str:
    m = re.search(r"\.(png|jpe?g|gif|webp)(?=/|$)", url or "", re.I)
    return f".{m.group(1).lower()}" if m else default


def _normalize(r: dict) -> dict:
    """
    Accept either the enriched schema (slug/name/aesthetic_url/image/
    source_image_url) or the older raw scrape schema (name/aesthetic_url/
    image_url/thumb_url/image_file) and return the enriched shape. Missing
    fields are derived, so the API runs regardless of which JSON you have.
    """
    name = r.get("name", "")
    aesthetic_url = r.get("aesthetic_url")
    # Repair mojibake names (e.g. "Caf<?><?>") from the page's URL slug.
    if "\ufffd" in name and aesthetic_url and "/wiki/" in aesthetic_url:
        name = unquote(aesthetic_url.split("/wiki/", 1)[-1]).replace("_", " ")
    slug = r.get("slug") or _slugify(name)
    source = r.get("source_image_url") or r.get("image_url") or ""
    image = r.get("image") or (slug + _ext_from_url(source))
    return {
        "slug": slug,
        "name": name,
        "aesthetic_url": aesthetic_url,
        "image": image,
        "source_image_url": source,
    }


with open(DATA_FILE, encoding="utf-8") as fh:
    RECORDS: list[dict] = [_normalize(r) for r in json.load(fh)]
INDEX: dict[str, dict] = {r["slug"]: r for r in RECORDS}

app = FastAPI(title="Aesthetics API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], allow_methods=["*"], allow_headers=["*"],
)

# In local mode, serve the images folder as static files.
LOCAL_MODE = IMAGE_BASE_URL in ("", "local")
if LOCAL_MODE and os.path.isdir(IMAGES_DIR):
    app.mount("/images", StaticFiles(directory=IMAGES_DIR), name="images")


def resolve_image_url(rec: dict, request: Request) -> str:
    """Build the full image URL for a record based on the configured host."""
    if IMAGE_BASE_URL == "source":
        return rec.get("source_image_url", "")
    if LOCAL_MODE:
        # absolute url back to our own /images mount
        return str(request.base_url).rstrip("/") + "/images/" + rec["image"]
    return IMAGE_BASE_URL.rstrip("/") + "/" + rec["image"]


def present(rec: dict, request: Request) -> dict:
    """Public shape of a record: adds a resolved, ready-to-use image_url."""
    return {**rec, "image_url": resolve_image_url(rec, request)}


@app.get("/aesthetics")
def list_aesthetics(request: Request):
    return [present(r, request) for r in RECORDS]


@app.get("/aesthetics/{slug}")
def get_aesthetic(slug: str, request: Request):
    rec = INDEX.get(slug)
    if not rec:
        raise HTTPException(404, f"No aesthetic '{slug}'")
    return present(rec, request)


@app.get("/aesthetics/{slug}/image")
def get_image(slug: str, request: Request):
    rec = INDEX.get(slug)
    if not rec:
        raise HTTPException(404, f"No aesthetic '{slug}'")
    if LOCAL_MODE:
        path = os.path.join(IMAGES_DIR, rec["image"])
        if os.path.exists(path):
            return FileResponse(path)
        # fall back to the source CDN if the local file is missing
        if rec.get("source_image_url"):
            return RedirectResponse(rec["source_image_url"])
        raise HTTPException(404, "Image file not found")
    return RedirectResponse(resolve_image_url(rec, request))


@app.get("/random")
def random_aesthetic(request: Request):
    return present(random.choice(RECORDS), request)


@app.get("/search")
def search(q: str, request: Request):
    ql = q.lower()
    return [present(r, request) for r in RECORDS if ql in r["name"].lower()]


@app.get("/healthz")
def healthz():
    mode = ("source" if IMAGE_BASE_URL == "source"
            else "local" if LOCAL_MODE else "remote")
    return {"status": "ok", "count": len(RECORDS), "image_mode": mode}
