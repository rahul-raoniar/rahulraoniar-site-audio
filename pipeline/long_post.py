"""Is a post too long to voice on GitHub Actions? Long posts are voiced on Rahul's Mac instead.

    python pipeline/long_post.py posts/<slug>.md

A post whose script has more than LONG_WORDS spoken words (about 36 minutes of audio) took 50-75 minutes on a
GitHub runner, too close to the job's 90-minute limit. Such posts are voiced on the Mac: upcoming ones as locked
drafts (pipeline/prerender.py), published ones straight to their release and the manifest (pipeline/mac_publish.py).
Prints the word count; on Actions also writes `long=true|false` and `words=N` to $GITHUB_OUTPUT.
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from build_script import build  # noqa: E402
from parse_post import read_post  # noqa: E402

LONG_WORDS = 5000


def spoken_words(path):
    path = Path(path)
    lines, _ = build(read_post(path.stem, path.read_bytes()))
    return sum(len(x[1].split()) for x in lines)


def is_long(path):
    return spoken_words(path) > LONG_WORDS


if __name__ == "__main__":
    n = spoken_words(sys.argv[1])
    long = n > LONG_WORDS
    print(f"{Path(sys.argv[1]).stem}: {n} spoken words, " + ("long: voiced on the Mac" if long else "voiced here"))
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            f.write(f"long={'true' if long else 'false'}\nwords={n}\n")
