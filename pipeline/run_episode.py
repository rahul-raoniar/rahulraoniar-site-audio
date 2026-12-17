"""One post, end to end: build the script, verify it, render, mix, write the transcript and the manifest entry.

    python pipeline/run_episode.py <slug> <post.md> <out_dir>

Stops with exit 1 if verification fails: then no audio is made and nothing is published.
Writes to <out_dir>: script.json, episode.wav, timings.json, <slug>.mp3, <slug>-transcript.md and episode.json
(the manifest entry; publish.py adds the release URLs).
"""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import build_script  # noqa: E402
import mix  # noqa: E402
import render  # noqa: E402
from verify import verify, words  # noqa: E402


def transcript(script):
    out = [f"# {script['title']}", "", "Transcript of the audio version. Every word is from the post.", ""]
    for line in script["lines"]:
        if line[2:] == ["title"]:
            continue                                          # already the transcript's heading
        out += [f"**{line[0]}:** {line[1]}", ""]
    return "\n".join(out)


def read_along(script, starts, line_words=None):
    """[[start, key, words]] per line. The site finds the paragraph to highlight by its first words (key), in page
    order; a calc block's key is '#calc' (the n-th worked sum on the page). words: when each written word of the
    line starts, as centisecond steps from the line's start ('12,30,18'); empty for calc lines."""
    out = []
    for k, (line, start) in enumerate(zip(script["lines"], starts)):
        key = "#calc" if len(line) > 2 and line[2] == "calc" else " ".join(words(line[1])[:8])
        steps, prev = [], 0
        for w in (line_words[k] if line_words else []):
            c = round(w * 100)
            steps.append(str(max(0, c - prev)))
            prev = c
        out.append([start, key, ",".join(steps)])
    return out


def main(slug, post_md, out_dir):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    script = build_script.main(post_md, out / "script.json")
    if not verify(post_md, out / "script.json"):
        print(f"{slug}: verification failed, no audio made")
        sys.exit(1)
    render.render(out / "script.json", out / "episode.wav", parts=int(__import__("os").environ.get("RENDER_PARTS", "2")))
    timing = json.loads((out / "timings.json").read_text())
    starts = timing["line_starts"]
    mp3 = out / f"{slug}.mp3"
    duration = mix.mix(out / "episode.wav", mp3, title=script["title"])
    cast = script["cast"]
    line_cast = [cast.index(x[0]) for x in script["lines"]]
    turns = [[s, c] for k, (s, c) in enumerate(zip(starts, line_cast)) if k == 0 or c != line_cast[k - 1]]
    (out / f"{slug}-transcript.md").write_text(transcript(script))
    entry = {"title": script["title"], "post_date": script["date"], "source_sha": script["source_sha"],
             "duration": duration, "cast": cast, "bars": mix.bars(out / "episode.wav", starts, line_cast),
             "turns": turns, "lines": read_along(script, starts, timing.get("line_words"))}
    (out / "episode.json").write_text(json.dumps(entry, ensure_ascii=False))
    size = mp3.stat().st_size / 1e6
    print(f"{slug}: done, {duration / 60:.1f} min, {size:.1f} MB")


if __name__ == "__main__":
    main(*sys.argv[1:4])
