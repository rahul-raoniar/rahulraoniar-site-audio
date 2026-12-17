"""Merge freshly rendered episodes into manifest.json (the file the site reads at build time).

    python pipeline/publish.py <dir with one sub-folder per episode, each holding episode.json>

Adds the release URLs (tag ep-<slug>). Drops an episode whose post is no longer a published story post on the
site, so its player disappears too.
"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from discover import site_index  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
REPO = os.environ.get("GITHUB_REPOSITORY", "rahul-raoniar/rahulraoniar-site-audio")


def main(episodes_dir):
    path = ROOT / "manifest.json"
    manifest = json.loads(path.read_text()) if path.exists() else {}
    for f in sorted(Path(episodes_dir).glob("*/episode.json")):
        slug = f.parent.name
        entry = json.loads(f.read_text())
        base = f"https://github.com/{REPO}/releases/download/ep-{slug}/"
        entry["mp3_url"] = base + f"{slug}.mp3"
        entry["transcript_url"] = base + f"{slug}-transcript.md"
        manifest[slug] = entry
        print(f"manifest: {slug} ({entry['duration'] / 60:.1f} min)")
    try:
        live = {p["slug"] for p in site_index()}
        for slug in [s for s in manifest if s not in live]:
            print(f"manifest: dropped {slug}, no longer a published story post on the site")
            del manifest[slug]
    except Exception as e:   # the site could not be reached: keep everything rather than drop by mistake
        print(f"manifest: site index not reachable ({type(e).__name__}), nothing dropped")
    path.write_text(json.dumps(dict(sorted(manifest.items())), ensure_ascii=False, separators=(",", ":")) + "\n")


if __name__ == "__main__":
    main(sys.argv[1])
