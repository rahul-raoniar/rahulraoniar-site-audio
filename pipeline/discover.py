"""Which posts need (re-)voicing? Prints a JSON list of slugs, and writes `slugs=` to $GITHUB_OUTPUT on Actions.

    python pipeline/discover.py [--slug SLUG] [--force]

The list of published story posts comes from the live site (SITE/audio-src/index.json), which only lists posts
already published there (06:00 IST on their date). As a second guard, anything whose date has not reached 06:00
IST is dropped here too. A post is picked when it has no episode yet, or its source changed since it was voiced
(the sha differs), or --force is given.
"""
import argparse
import json
import os
import sys
import urllib.request
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from parse_post import is_published  # noqa: E402

SITE = os.environ.get("SITE_URL", "https://www.rahulraoniar.com")
ROOT = Path(__file__).resolve().parent.parent


def site_index():
    req = urllib.request.Request(SITE + "/audio-src/index.json", headers={"user-agent": "rahulraoniar-site-audio"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)["posts"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--slug", default="")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    manifest = json.loads((ROOT / "manifest.json").read_text()) if (ROOT / "manifest.json").exists() else {}
    posts = [p for p in site_index() if is_published(date.fromisoformat(p["date"]))]
    if a.slug:
        posts = [p for p in posts if p["slug"] == a.slug]
        if not posts:
            sys.exit(f"{a.slug} is not a published story post on the site")
    todo = [p["slug"] for p in posts
            if a.force or a.slug or p["slug"] not in manifest or manifest[p["slug"]].get("source_sha") != p["sha"]]
    print(json.dumps(todo))
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            f.write("slugs=" + json.dumps(todo) + "\n")
            f.write("any=" + ("true" if todo else "false") + "\n")


if __name__ == "__main__":
    main()
