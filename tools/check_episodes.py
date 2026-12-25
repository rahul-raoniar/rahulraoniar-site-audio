"""Check every episode release, published or draft, without changing any of them.

    python tools/check_episodes.py ~/Developer/sites/rahulraoniar-site/posts /tmp/epcheck [SLUG ...]

Run it from this repo with the kokoro venv. Prints one row per episode and "N episodes checked, M with problems".
A "silence of 2.0 s" right at the limit can be a natural scene break: listen before re-rendering.

Downloads episode.json and the MP3 of each ep-<slug> release with the owner's gh login (drafts stay drafts), then:
the three assets are there; source_sha matches the post's current text; the MP3 length matches the timings;
overall pace is normal; there are no long silences; every non-calc line has one word time per word; the lines
are in order and the read-along keys appear in the post.
"""
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

import numpy as np

REPO = "rahul-raoniar/rahulraoniar-site-audio"
posts_dir, work = Path(sys.argv[1]).expanduser(), Path(sys.argv[2])
only = set(sys.argv[3:])


def gh(*a):
    return subprocess.run(["gh", *a, "-R", REPO], capture_output=True, text=True)


def norm(t):
    return " ".join(re.findall(r"[\w]+", t.lower().replace("'", " ")))


rels = json.loads(gh("release", "list", "-L", "200", "--json", "tagName,isDraft").stdout)
rows, problems = [], 0
for r in sorted(rels, key=lambda r: r["tagName"]):
    slug = r["tagName"][3:]
    if only and slug not in only:
        continue
    d = work / slug
    d.mkdir(parents=True, exist_ok=True)
    issues = []
    assets = {a["name"] for a in json.loads(gh("release", "view", r["tagName"], "--json", "assets").stdout)["assets"]}
    for need in (f"{slug}.mp3", f"{slug}-transcript.md", "episode.json"):
        if need not in assets:
            issues.append("missing " + need)
    if "episode.json" not in assets:
        rows.append((slug, r["isDraft"], "-", "-", issues)); problems += 1
        continue
    gh("release", "download", r["tagName"], "-p", "episode.json", "-p", f"{slug}.mp3", "-D", str(d), "--clobber")
    ep = json.loads((d / "episode.json").read_text())
    post = posts_dir / f"{slug}.md"
    if not post.exists():
        issues.append("post file not found")
    else:
        if hashlib.sha256(post.read_bytes()).hexdigest() != ep["source_sha"]:
            issues.append("post changed since voicing (the workflow will re-voice it)")
        raw = re.sub(r"\[\^[^\]]*\]", "", post.read_text().split("## References")[0])
        body = norm(re.sub(r"\]\([^)]*\)", "]", raw)) + " " + norm(ep["title"]) + " about this story"
        if not ep["lines"] or ep["lines"][0][1] != " ".join(norm(ep["title"]).split()[:8]):
            issues.append("does not open with the title")
        missing = [l[1] for l in ep["lines"] if l[1] != "#calc" and l[1] not in body]
        if missing:
            issues.append(f"{len(missing)} read-along keys not in post, e.g. {missing[0]!r}")
    mp3 = d / f"{slug}.mp3"
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(mp3)],
                               capture_output=True, text=True).stdout or 0)
    if abs(dur - ep["duration"]) > 1.5:
        issues.append(f"MP3 is {dur:.1f} s but timings say {ep['duration']:.1f} s")
    starts = [l[0] for l in ep["lines"]]
    if any(b <= a for a, b in zip(starts, starts[1:])):
        issues.append("line starts out of order")
    if starts and starts[-1] > dur:
        issues.append("last line starts after the audio ends")
    script_words = 0
    for l in ep["lines"]:
        if l[1] == "#calc":
            continue
        n = len(l[2].split(",")) if l[2] else 0
        if not n:
            issues.append("a line has no word timings"); break
        script_words += n
    ends = starts[1:] + [dur]
    calc_secs = sum(e - l[0] for l, e in zip(ep["lines"], ends) if l[1] == "#calc")   # worked sums: spoken, not words
    wpm = script_words / ((dur - calc_secs) / 60) if dur > calc_secs else 0
    if not 120 <= wpm <= 175:
        issues.append(f"pace {wpm:.0f} words/min")
    pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", str(mp3), "-f", "s16le", "-ac", "1", "-ar", "8000", "-"],
                         capture_output=True).stdout
    y = np.frombuffer(pcm, np.int16).astype(np.float32) / 32768
    env = np.sqrt(np.convolve(y ** 2, np.ones(80) / 80, "same")[::80])          # 10 ms frames
    quiet = env < 0.01
    longest, run = 0, 0
    for q in quiet[100:-100]:
        run = run + 1 if q else 0
        longest = max(longest, run)
    if longest > 200:
        issues.append(f"a silence of {longest / 100:.1f} s")
    if np.abs(y).max() > 0.999:
        issues.append("clipping")
    rows.append((slug, r["isDraft"], f"{dur / 60:.1f}", f"{wpm:.0f}", issues))
    problems += bool(issues)

for slug, draft, mins, wpm, issues in rows:
    print(f"{'DRAFT ' if draft else 'LIVE  '} {slug[:46]:46} {mins:>5} min {wpm:>4} wpm  {'OK' if not issues else '; '.join(issues)}")
print(f"\n{len(rows)} episodes checked, {problems} with problems")
