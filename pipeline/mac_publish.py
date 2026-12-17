"""Voice long published posts on Rahul's Mac and publish them. Run on the Mac, never on Actions.

    python pipeline/mac_publish.py [SLUG ...] [--force] [--dry-run]

GitHub Actions skips posts longer than long_post.LONG_WORDS spoken words (they ran close to its time limit) and
leaves a warning naming them. This script voices them here instead, from the text live on the site (so the
source_sha matches what the daily workflow sees), then:
  - uploads the MP3, transcript and episode.json to the post's release ep-<slug> (made public; created if missing),
  - adds the episode to manifest.json and pushes it, so the site shows it on its next build.
With no slugs it picks every published long post that has no episode yet or whose text changed (or all of them,
with --force). Upcoming long posts are voiced as locked drafts by prerender.py, like every upcoming post.
Needs: ffmpeg, the model files in models/, and `gh` logged in as the repo owner. No token is stored anywhere.
"""
import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from discover import SITE, site_index  # noqa: E402
from long_post import LONG_WORDS, spoken_words  # noqa: E402
from parse_post import is_published  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
REPO = "rahul-raoniar/rahulraoniar-site-audio"


def gh(*args, check=True):
    return subprocess.run(["gh", *args, "-R", REPO], capture_output=True, text=True, check=check)


def git(*args):
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, check=True)


def fetch(slug):
    dst = ROOT / "posts" / f"{slug}.md"
    dst.parent.mkdir(exist_ok=True)
    req = urllib.request.Request(f"{SITE}/audio-src/{slug}.md", headers={"user-agent": "rahulraoniar-site-audio"})
    with urllib.request.urlopen(req, timeout=30) as r:
        dst.write_bytes(r.read())
    return dst


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("slugs", nargs="*")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    from datetime import date
    git("pull", "-q", "--rebase", "--autostash")
    manifest = json.loads((ROOT / "manifest.json").read_text())
    live = {p["slug"]: p for p in site_index() if is_published(date.fromisoformat(p["date"]))}
    for s in a.slugs:
        if s not in live:
            sys.exit(f"{s} is not a published story post on the site (upcoming posts: use prerender.py)")
    todo = []
    for slug, p in sorted(live.items()):
        if a.slugs and slug not in a.slugs:
            continue
        if not (a.force or a.slugs) and manifest.get(slug, {}).get("source_sha") == p["sha"]:
            continue                                         # voiced from the current text already
        f = fetch(slug)
        n = spoken_words(f)
        if not a.slugs and n <= LONG_WORDS:
            continue                                         # short: the daily workflow voices it on GitHub
        todo.append((slug, f, n))
    print(f"{len(todo)} post(s) to voice here: " + ", ".join(f"{s} ({n} words)" for s, _, n in todo))
    if a.dry_run or not todo:
        return
    done, failed = [], []
    with tempfile.TemporaryDirectory() as eps:
        for slug, f, _ in todo:
            out = ROOT / "out" / slug
            r = subprocess.run([sys.executable, str(ROOT / "pipeline" / "run_episode.py"), slug, str(f), str(out)])
            if r.returncode:
                failed.append(slug)
                continue
            tag = "ep-" + slug
            title = json.loads((out / "episode.json").read_text())["title"]
            if gh("release", "view", tag, check=False).returncode:
                # gh can report an error even when the release was made, so check again rather than trust it
                gh("release", "create", tag, "--target", "main", "--title", title,
                   "--notes", f"Audio version of https://www.rahulraoniar.com/blog/{slug}/", check=False)
                gh("release", "view", tag)
            gh("release", "upload", tag, str(out / f"{slug}.mp3"), str(out / f"{slug}-transcript.md"),
               str(out / "episode.json"), "--clobber")
            gh("release", "edit", tag, "--draft=false", "--target", "main")   # a stale draft goes public too
            Path(eps, slug).mkdir()
            shutil.copy(out / "episode.json", Path(eps, slug, "episode.json"))
            done.append(slug)
            print(f"{slug}: released")
        if done:
            # manifest.json is one line, so rebasing over a push from the workflow would conflict. Instead, in a
            # throwaway checkout of the latest main: add these episodes, push; if someone pushed first, again.
            import time
            for attempt in range(5):
                wt = Path(tempfile.mkdtemp()) / "wt"
                git("fetch", "-q", "origin", "main")
                git("worktree", "add", "-q", "--detach", str(wt), "origin/main")
                try:
                    subprocess.run([sys.executable, str(wt / "pipeline" / "publish.py"), eps], check=True)
                    w = lambda *a: subprocess.run(["git", "-C", str(wt), *a], capture_output=True, text=True)
                    w("add", "manifest.json")
                    if not w("diff", "--cached", "--name-only").stdout.strip():
                        break
                    w("commit", "-q", "-m", "Manifest: voiced on the Mac: " + ", ".join(done))
                    if not w("push", "-q", "origin", "HEAD:main").returncode:
                        print("manifest.json pushed: the site picks the episodes up on its next build")
                        break
                finally:
                    git("worktree", "remove", "--force", str(wt))
                time.sleep(5 + 5 * attempt)
            else:
                sys.exit("could not push manifest.json after 5 tries")
            git("pull", "-q", "--rebase", "--autostash")
    print(f"\n{len(done)} published, {len(failed)} failed" + (f": {', '.join(failed)}" if failed else ""))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
