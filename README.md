# rahulraoniar-site-audio

Audio versions of the story posts on [rahulraoniar.com](https://www.rahulraoniar.com/blog/). Each character speaks their own lines in a distinct stock British voice ([Kokoro](https://github.com/thewh1teagle/kokoro-onnx), Apache-2.0), and a narrator reads the rest. The audio says the post word for word.

The site's Listen player reads [`manifest.json`](manifest.json). The MP3s and transcripts are release assets here (tag `ep-<slug>`). No audio is committed to the repo.

## How it runs

The GitHub Action [`audio`](.github/workflows/audio.yml) runs every day at 06:45 IST. Posts go live at 06:00 IST.

1. **discover**: reads the list of published story posts from the live site (`/audio-src/index.json`). It picks posts with no episode yet, or whose source changed since they were voiced.
2. **render**: runs one job per post. Each job fetches the post from the site and runs `run_episode.py`:
   - `build_script.py` turns the post into a script: who says which line.
   - `verify.py` checks the script against the post. If any check fails, the job stops and nothing is published. It checks that:
     - every line of the post is spoken;
     - every character line is spoken by that character;
     - no word is added;
     - every number in a calculation is kept.
   - `render.py` speaks the script sentence by sentence, with pacing and pauses. Long posts render as two halves in parallel.
   - `mix.py` makes the final MP3 (mono, 24 kHz, 96 kbps, no echo), the waveform and the speaker turns.

   The MP3 and the transcript are then uploaded to the release `ep-<slug>`.
3. **publish**: adds the new episodes to `manifest.json` and commits it. The site picks it up on its next build.

### Upcoming posts: voiced early, locked until their day

Upcoming posts are only in the private site repo, so they are voiced on Rahul's Mac with [`prerender.py`](pipeline/prerender.py). Each one goes up as a **draft release**. Only people with write access to this repo can see a draft or download its files, and nothing is added to the manifest.

On the post's date, the daily run finds the post live on the site. If the draft was made from exactly the text now live (same `source_sha`), it publishes the draft as it is, with no rendering. If the post was edited after it was voiced, it deletes the draft and voices the post again.

```bash
python pipeline/prerender.py ~/Desktop/rahulraoniar-site/posts            # every upcoming story post not yet drafted
python pipeline/prerender.py ~/Desktop/rahulraoniar-site/posts --dry-run  # only list what it would voice
```

This needs ffmpeg, the model files in `models/`, and `gh` logged in on the Mac. Nothing secret is stored in this repo.

### Long posts are voiced on the Mac

A post with more than 5,000 spoken words (about 36 minutes of audio; [`long_post.py`](pipeline/long_post.py)) took 50–75 minutes on a GitHub runner, too close to the 90-minute limit. The workflow skips such posts and leaves a **"Voice on the Mac"** warning on the run naming each one. A locked draft that already matches the live post is still published as usual, and a stale draft of a long post stays locked rather than being deleted.

On the Mac, [`mac_publish.py`](pipeline/mac_publish.py) voices them from the text live on the site, uploads them to their public release, and pushes `manifest.json`:

```bash
python pipeline/mac_publish.py --dry-run     # list published long posts that need voicing
python pipeline/mac_publish.py               # voice and publish them
python pipeline/mac_publish.py SLUG --force  # one post, even if unchanged
```

**No secrets are needed.** Posts come from the public website, and releases and commits use the built-in `GITHUB_TOKEN`. Upcoming posts are never voiced: the site only lists posts that are already live, and `discover.py` checks the 06:00 IST rule again.

## Voices

All voices and speeds are in [`voices.yaml`](voices.yaml): a default narrator, voice pools by gender and age, and an entry for each post. A character missing from `voices.yaml` gets an unused British voice, and the job log shows a `WARNING` so the voice can be set.

## Run by hand

**From GitHub:** go to **Actions → audio → Run workflow**. Leave the slug empty to voice every new or changed post. Give a slug to voice one post. Tick **force** to re-render an unchanged post.

**On your own computer**, you need Python 3.12 and ffmpeg, plus two model files:

- `models/v1.1/kokoro-v1.0.onnx` (the full-precision model, setting D since 19 Dec 2026) from the [model-files-v1.1 release](https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.1). This export reports when each sound is spoken, which gives exact word timings.
- `models/voices-v1.0.bin` from [model-files-v1.0](https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.0). Then run:

```bash
pip install -r requirements.txt
curl -sSfLo posts/why-foot-over-bridges-stay-empty.md --create-dirs https://www.rahulraoniar.com/audio-src/why-foot-over-bridges-stay-empty.md
python pipeline/run_episode.py why-foot-over-bridges-stay-empty posts/why-foot-over-bridges-stay-empty.md out/why-foot-over-bridges-stay-empty
```

**On Rahul's Mac** a virtual environment keeps these packages apart (Homebrew ffmpeg; `gh` logged in as the owner):

```bash
python3 -m venv ~/.venvs/kokoro && ~/.venvs/kokoro/bin/pip install -r requirements.txt
mkdir -p models/v1.1
curl -sSfLo models/v1.1/kokoro-v1.0.onnx https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1/kokoro-v1.0.onnx
curl -sSfLo models/voices-v1.0.bin https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin
# long jobs: keep the Mac awake, and -u so the log fills as it goes
caffeinate -i ~/.venvs/kokoro/bin/python -I -u pipeline/prerender.py ~/Desktop/rahulraoniar-site/posts > out/prerender.log 2>&1
```

## Checking episodes

- [`tools/check_episodes.py`](tools/check_episodes.py) downloads each release (drafts too, with the owner's login, without publishing them) and checks the files, the text fingerprint, the length, the pace, silences and the word timings.
- [`tools/sync_probe.py`](tools/sync_probe.py) measures, on a rendered MP3, how far the word highlight is from the voice.

## manifest.json

The site's player reads this file. There is one entry per post slug:

| Field | Meaning |
|---|---|
| `mp3_url`, `transcript_url` | Release asset links |
| `duration` | Length in seconds |
| `source_sha` | SHA-256 of the post's `.md` file. If the post changes, the site hides the player until it is voiced again |
| `cast` | The narrator first, then the characters in the order they first speak |
| `bars` | About 100 `[height 0–1, cast index]` pairs for the waveform |
| `turns` | `[start seconds, cast index]` each time the speaker changes |
| `lines` | `[start seconds, first words, word steps]` for each line, for the site's read-along: the first words find the paragraph (`#calc` marks a worked sum) and the steps (centiseconds between word starts) light each word as it is said |
