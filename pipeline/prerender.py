"""Voice upcoming story posts in advance, as locked draft releases. Run on Rahul's Mac, never on Actions.

    python pipeline/prerender.py ~/Developer/sites/rahulraoniar-site/posts [--slug SLUG] [--force] [--dry-run]

Upcoming posts live only in the private site repo, which this public repo has no key to, so they are voiced
locally. Each episode goes up as a DRAFT release (tag ep-<slug>): a draft, and the files in it, can only be seen by
people with write access to this repo. Nothing is added to manifest.json, so nothing shows on the site.

On the post's date, after 06:00 IST, the daily workflow finds the post live on the site, checks that the draft was
made from exactly that text (source_sha in the draft's episode.json against the live .md), and publishes the draft
as is. If the post was edited after it was voiced, the workflow deletes the draft and voices the post again.

This script skips posts that are already published, posts whose release is already public, and drafts that were
made from the current text (unless --force). Needs: ffmpeg, the model files in models/, and `gh` logged in.
"""
import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from parse_post import is_published, read_post, is_story  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
REPO = "rahul-raoniar/rahulraoniar-site-audio"


def gh(*args, check=True):
    return subprocess.run(["gh", *args, "-R", REPO], capture_output=True, text=True, check=check)


def release_state(tag):
    """None if there is no release, else (is_draft, source_sha of its episode.json or None)."""
    r = gh("release", "view", tag, "--json", "isDraft,assets", check=False)
    if r.returncode:
        return None
    info = json.loads(r.stdout)
    sha = None
    if any(a["name"] == "episode.json" for a in info["assets"]):
        with tempfile.TemporaryDirectory() as d:
            if not gh("release", "download", tag, "-p", "episode.json", "-D", d, check=False).returncode:
                sha = json.loads((Path(d) / "episode.json").read_text()).get("source_sha")
    return info["isDraft"], sha


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("posts_dir")
    ap.add_argument("--slug", default="")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    todo = []
    for f in sorted(Path(a.posts_dir).expanduser().glob("*.md")):
        if a.slug and f.stem != a.slug:
            continue
        post = read_post(f.stem, f.read_bytes())
        if not is_story(post) or is_published(post.date):
            continue                                         # published posts are voiced by the daily workflow
        todo.append((post.date, f))
    todo.sort()
    print(f"{len(todo)} upcoming story posts")
    done, failed = [], []
    for d, f in todo:
        slug, tag = f.stem, "ep-" + f.stem
        sha = hashlib.sha256(f.read_bytes()).hexdigest()
        state = release_state(tag)
        if state and not state[0]:
            print(f"{slug}: already public, skipped")
            continue
        if state and state[1] == sha and not a.force:
            print(f"{slug}: draft is up to date, skipped")
            continue
        print(f"{slug} ({d}): voicing")
        if a.dry_run:
            continue
        out = ROOT / "out" / slug
        r = subprocess.run([sys.executable, str(ROOT / "pipeline" / "run_episode.py"), slug, str(f), str(out)])
        if r.returncode:
            failed.append(slug)
            continue
        if is_published(d):                                  # went live while rendering: leave it to the workflow
            print(f"{slug}: went live meanwhile, not uploaded (the daily workflow voices it)")
            continue
        title = json.loads((out / "episode.json").read_text())["title"]
        if not state:
            gh("release", "create", tag, "--draft", "--title", title,
               "--notes", f"Audio version of https://www.rahulraoniar.com/blog/{slug}/ (locked until the post is published)")
        gh("release", "upload", tag, str(out / f"{slug}.mp3"), str(out / f"{slug}-transcript.md"),
           str(out / "episode.json"), "--clobber")
        done.append(slug)
        print(f"{slug}: uploaded as a locked draft")
    print(f"\n{len(done)} voiced as drafts, {len(failed)} failed" + (f": {', '.join(failed)}" if failed else ""))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
