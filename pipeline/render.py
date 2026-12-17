"""Speak a verified script with Kokoro, sentence by sentence, with natural pacing. Never changes a word.

    python pipeline/render.py out/<slug>/script.json out/<slug>/episode.wav

Writes episode.wav (mono, 24 kHz) and timings.json next to it: when each script line starts, and when each written
word of it starts (seconds from the line's start; estimated within each sentence, see word_times()).
Voices and speeds come from voices.yaml (default + per-post); pacing follows the approved 2 min 22 s test:
- Synthesis per sentence, split on (?<=[.!?])\\s+(?=[A-Z"“(]) (not after Mr./Mrs./Dr. and the like).
- Quicker voices (base speed >= 1.0): '!' +0.07 (excited), '?' +0.04 (quick question).
  Slower voices (base speed < 1.0): 3 words or fewer -0.05 ("Sit down." lands with weight).
- Pauses: a breath between sentences, a snap-back when a reply answers a question, snappy gaps around short
  reactions, a longer beat before long lines and at a new section. Jitter uses a fixed seed (7), so renders repeat.
- Each clip's leading and trailing silence is trimmed. Long scripts render as two halves in parallel.
"""
import json
import os
import random
import re
import sys
import wave
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import yaml

ROOT = Path(__file__).resolve().parent.parent
# kokoro-v1.0.int8.onnx from release model-files-v1.1: the same voices as v1.0, plus a duration output, which gives
# the time each sound is spoken (exact word timings for the site's read-along). An older export still works: word
# times are then estimated by word_times()
MODEL = Path(os.environ.get("KOKORO_MODEL", ROOT / "models" / "v1.1" / "kokoro-v1.0.int8.onnx"))
VOICES = Path(os.environ.get("KOKORO_VOICES", ROOT / "models" / "voices-v1.0.bin"))
SR = 24000
SEED = 7
MAX_WPM = 172                  # no sentence faster than this, in spoken words a minute (see the synthesis loop)

PAUSE = {                      # seconds, before a clip; +/- jitter
    "sentence": (0.22, 0.06),  # next sentence, same speaker
    "para": (0.45, 0.08),      # next line, same speaker
    "turn": (0.38, 0.08),      # a different character replies
    "snap": (0.20, 0.04),      # a reply right after a question
    "react": (0.24, 0.05),     # around short reactions ("Did it fall down?")
    "long": (0.65, 0.08),      # before a long or important line (40+ words)
    "narr": (0.55, 0.08),      # between the narrator and a character
    "section": (0.95, 0.10),   # a new section (a heading in the post, not read aloud)
    "halves": (0.60, 0.0),     # where two halves rendered in parallel meet
}
SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z\"“(])")
ABBREV = re.compile(r"(?:\b(?:Mr|Mrs|Ms|Dr|Prof|St|Mt|No|vs|etc|Fig|Jr|Sr|Inc|Ltd|Co|approx|e\.g|i\.e)\.|\b[A-Z]\.)$")
GREEK = {"α": "alpha", "β": "beta", "γ": "gamma", "δ": "delta", "Δ": "delta", "ε": "epsilon", "θ": "theta",
         "λ": "lambda", "μ": "mu", "π": "pi", "ρ": "rho", "σ": "sigma", "τ": "tau", "φ": "phi", "χ": "chi", "ω": "omega"}
CURRENCY = {"₹": "rupees", "€": "euros", "£": "pounds", "¥": "yen", "₦": "naira", "R$": "reais"}


def sentences(text):
    parts, out = SPLIT.split(text), []
    for p in parts:
        if out and ABBREV.search(out[-1]):
            out[-1] += " " + p
        else:
            out.append(p)
    return [p for p in out if p.strip()]


ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()


def two_digits(n):
    return ONES[n] if n < 20 else TENS[n // 10] + ("-" + ONES[n % 10] if n % 10 else "")


def year_words(m):
    """'1892' -> 'eighteen ninety-two', '1905' -> 'nineteen oh five', '1900' -> 'nineteen hundred', '1990s' ->
    'nineteen-nineties'. The voice otherwise reads a year as a quantity ('one thousand eight hundred and ...')."""
    y, plural = int(m.group(1)), bool(m.group(2))
    hi, lo = divmod(y, 100)
    if plural and lo % 10 == 0 and lo:
        tail = two_digits(lo)
        return two_digits(hi) + "-" + (tail[:-1] + "ies" if tail.endswith("y") else tail + "s")
    if lo == 0:
        return two_digits(hi) + (" hundreds" if plural else " hundred")
    return two_digits(hi) + " " + ("oh " + ONES[lo] if lo < 10 else two_digits(lo)) + ("s" if plural else "")


def speakable(text):
    """The same words, written so the voice can say them: dashes, symbols, units, currency. Words are not changed."""
    sys.path.insert(0, str(Path(__file__).parent))
    from build_script import calc_line
    t = text.replace("“", '"').replace("”", '"').replace("‘", "'").replace("’", "'").replace("…", "...")
    t = re.sub(r"(?<=[A-Za-z]):(?=\d)", " ", t)                    # code names: 'IRC:103' -> 'IRC 103', no pause
    # years 1100-1999 ('in 1892', 'the 1990s'); not inside codes or decimals, and not before a unit or %
    t = re.sub(r"(?<![\w.,:/-])(1[1-9]\d\d)(s?)(?![\w.,]\d|\s*%|\(|[-/:]\d|\s?(?:m|km|kg|mm|cm|s|ms|h|kWh|Hz|dB)\b)", year_words, t)
    if re.search(r"[×÷=^√≈±]", t):                           # a formula inside a line: read the symbols out
        t = calc_line(t)
    t = re.sub(r"(?<=\d)\s*[–—]\s*(?=\d)", " to ", t)        # 2–3 -> 2 to 3 (a hyphen, as in IEC 61672-1, stays)
    t = re.sub(r"\s*—\s*", ", ", t)
    t = re.sub(r"\s+–\s+", ", ", t)
    for sym, word in sorted(CURRENCY.items(), key=lambda x: -len(x[0])):
        t = re.sub(re.escape(sym) + r"\s?([\d][\d,.]*(?:\s(?:million|billion|crore|lakh|thousand))?)", r"\1 " + word, t)
    t = re.sub(r"(?<=\d)\s?km/h\b", " kilometres per hour", t)
    t = re.sub(r"(?<=\d)\s?m/s\b", " metres per second", t)
    t = re.sub(r"(?<=\d)\s?°C\b", " degrees Celsius", t)
    t = re.sub(r"(?<=\d)\s?°F\b", " degrees Fahrenheit", t)
    for unit, word in (("dBA", "decibels A"), ("dB", "decibels"), ("km", "kilometres"), ("kg", "kilograms"),
                       ("m", "metres"), ("cm", "centimetres"), ("mm", "millimetres"), ("s", "seconds"), ("ms", "milliseconds"),
                       ("min", "minutes"), ("h", "hours"), ("kWh", "kilowatt hours"), ("Hz", "hertz")):
        t = re.sub(r"(?<=\d) " + unit + r"\b(?![-/])", " " + word, t)        # '17.5 m' -> '17.5 metres'
    t = t.replace("²", " squared").replace("³", " cubed").replace("&", " and ")
    for g, w in GREEK.items():
        t = t.replace(g, " " + w + " ")
    return re.sub(r"\s+", " ", t).strip()


def load_cast(slug, cast):
    cfg = yaml.safe_load((ROOT / "voices.yaml").read_text())
    default, post = cfg["default"], (cfg.get("posts") or {}).get(slug) or {}
    voices = {"Narrator": post.get("narrator") or default["narrator"]}
    chars = post.get("characters") or {}
    used = {v["voice"] for v in chars.values()}
    fallback = [v for band in ("mid", "young", "old") for g in ("F", "M") for v in default["pools"][g][band]]
    for name in cast[1:]:
        if name in chars:
            voices[name] = chars[name]
        else:   # not cast yet: a British voice nobody else in this post uses, and a note so it can be tuned
            pick = next((v for v in fallback if v not in used and v != voices["Narrator"]["voice"]), fallback[0])
            used.add(pick)
            voices[name] = {"voice": pick, "speed": 1.0}
            print(f"WARNING: {slug}: no voice set for {name!r} in voices.yaml, using {pick}; add them to tune it")
    return voices


def speed_for(sentence, base):
    if base >= 1.0:
        if sentence.rstrip().endswith("!"):
            return base + 0.07
        if sentence.rstrip().endswith("?"):
            return base + 0.04
    elif len(sentence.split()) <= 3:
        return base - 0.05
    return base


def trim_head(x, thresh=0.012, pad=int(0.03 * SR)):
    """trim(), and how many samples it cut from the start."""
    loud = np.flatnonzero(np.abs(x) > thresh * max(1e-6, float(np.max(np.abs(x))))) if len(x) else []
    if not len(loud):
        return x[:0], 0
    head = max(0, loud[0] - pad)
    return x[head: loud[-1] + pad], head


def timed_words(timings, tokens, head, length, tts):
    """Word starts (seconds into the trimmed clip) from the model's sound-by-sound timings. The sounds come in words
    split by spaces; each written word may become several spoken ones ('1892' is 'eighteen ninety-two'), so each is
    phonemized alone to count them. If the counts disagree, the spoken words are shared out in proportion."""
    spoken, cur = [], None
    for tm in timings:
        if tm.phoneme == " ":
            cur = None
        elif tm.phoneme not in ",.;:!?—…\"'()":
            if cur is None:
                cur = tm.start
                spoken.append(cur)
    if not spoken:
        return None
    counts = []
    for tok in tokens:
        try:
            counts.append(max(1, len(tts.tokenizer.phonemize(speakable(tok), lang="en-gb").split())))
        except Exception:
            counts.append(1)
    total = sum(counts)
    out, acc = [], 0
    for c in counts:
        j = min(len(spoken) - 1, round(acc * len(spoken) / total))
        out.append(round(max(0.0, min(length, spoken[j] - head / SR)), 2))
        acc += c
    for k in range(1, len(out)):                                  # never earlier than the word before
        out[k] = max(out[k], out[k - 1])
    return out


def trim(x, thresh=0.012, pad=int(0.03 * SR)):
    loud = np.flatnonzero(np.abs(x) > thresh * max(1e-6, float(np.max(np.abs(x)))))
    if not len(loud):
        return x[:0]
    return x[max(0, loud[0] - pad): loud[-1] + pad]


def gap(kind, rng):
    base, jitter = PAUSE[kind]
    return np.zeros(int(max(0.05, base + rng.uniform(-jitter, jitter)) * SR), dtype=np.float32)


def syllables(token):
    """Rough spoken length of one written word, after speakable(): vowel groups, and about 1.3 per digit."""
    t = speakable(token).lower()
    n = len(re.findall(r"[aeiouy]+", t)) + 1.3 * len(re.findall(r"\d", t))
    return max(1.0, n)


def word_times(clip, tokens):
    """When each written word of one sentence starts, in seconds into its clip.
    Time is shared out by each word's spoken length, then pinned at the pauses: a word ending in , ; : or a dash
    is matched to the nearest real silence in the audio, so the estimate re-syncs inside long sentences too."""
    if not tokens:
        return []
    dur = len(clip) / SR
    w = np.array([syllables(x) for x in tokens])
    est = np.concatenate([[0], np.cumsum(w)])[:-1] / w.sum() * dur          # proportional estimate of each start
    # silent gaps inside the clip (10 ms frames, quieter than 6% of the peak for 90 ms or more)
    hop = SR // 100
    env = np.array([np.sqrt(np.mean(clip[i:i + hop] ** 2)) for i in range(0, max(1, len(clip) - hop), hop)])
    quiet = env < 0.06 * max(1e-6, float(env.max(initial=0)))
    gaps, i = [], 0
    while i < len(quiet):
        if quiet[i]:
            j = i
            while j < len(quiet) and quiet[j]:
                j += 1
            if j - i >= 9 and i > 0 and j < len(quiet):
                gaps.append(j * hop / SR)                       # speech resumes here
            i = j
        else:
            i += 1
    anchors = [(0, 0.0)]
    for k in range(1, len(tokens)):
        if re.search(r"[,;:\u2014\u2013]$", tokens[k - 1]) and gaps:
            g = min(gaps, key=lambda x: abs(x - est[k]))
            if abs(g - est[k]) < 0.25 * dur and g > anchors[-1][1]:
                anchors.append((k, g))
    anchors.append((len(tokens), dur))
    out = list(est)
    for (k0, t0), (k1, t1) in zip(anchors, anchors[1:]):       # spread each stretch between two anchors by length
        span = w[k0:k1]
        if len(span):
            out[k0:k1] = list(t0 + np.concatenate([[0], np.cumsum(span)])[:-1] / span.sum() * (t1 - t0))
    return [round(float(x), 2) for x in out]


def say(tts, text, voice, speed):
    """One sentence: (trimmed clip, (sound timings, samples trimmed from the start) or None)."""
    make = tts.create_timed if hasattr(tts, "create_timed") else (lambda *a, **k: (*tts.create(*a, **k), None))
    # kokoro-onnx 0.6.1 fails when its own silence trim leaves a very short input with no audio: try again untrimmed,
    # then without its pauses after commas
    for extra in ({}, {"trim": False}, {"trim": False, "sentence_pause": 0, "clause_pause": 0}):
        try:
            audio, sr, timings = make(text, voice=voice, speed=round(speed, 2), lang="en-gb", **extra)
            break
        except ValueError:
            if "clause_pause" in extra:
                raise
    assert sr == SR, sr
    clip, head = trim_head(np.asarray(audio, dtype=np.float32))
    return clip, ((timings, head) if timings and getattr(tts, "has_timings", False) else None)


def render_part(args):
    """Render lines [a, b) of the script. Returns the audio and each line's start (seconds into this part)."""
    slug, lines, sections, cast, a, b = args
    from kokoro_onnx import Kokoro
    tts = Kokoro(str(MODEL), str(VOICES))
    voices = load_cast(slug, cast)
    rng = random.Random(SEED * 1000 + a)
    out, starts, words, t = [], [], [], 0
    prev_mark = ""
    prev_spk, prev_text = None, ""
    for i in range(a, b):
        spk, text = lines[i][0], lines[i][1]
        mark = lines[i][2] if len(lines[i]) > 2 else ""
        v = voices[spk]
        n_words = len(text.split())
        if i > a:
            if i in sections:
                kind = "section"
            elif prev_mark == "title":
                kind = "section"                            # a full pause after the title, before the story starts
            elif prev_mark in ("heading", "label"):
                kind = "narr"                               # a beat after a chapter title or the note's label
            elif spk == prev_spk:
                kind = "long" if n_words >= 40 else "para"
            elif "Narrator" in (spk, prev_spk):
                kind = "narr"
            elif prev_text.rstrip().endswith("?"):
                kind = "snap"
            elif n_words <= 4 or len(prev_text.split()) <= 4:
                kind = "react"
            else:
                kind = "long" if n_words >= 40 else "turn"
            g = gap(kind, rng)
            out.append(g)
            t += len(g)
        starts.append(t / SR)
        line_t0, line_words = t, []
        for k, s in enumerate(sentences(text)):
            if k:
                g = gap("sentence", rng)
                out.append(g)
                t += len(g)
            said, speed = speakable(s), speed_for(s, float(v["speed"]))
            if mark in ("heading", "title"):                # a title: a little slower, ending as a statement
                speed *= 0.93
                if not said.rstrip().endswith((".", "?", "!")):
                    said = said.rstrip().rstrip(":") + "."
            clip, timing = say(tts, said, v["voice"], speed)
            # Kokoro hurries through long sentences (a 30-word sentence comes out near 210 words a minute). If one
            # runs faster than MAX_WPM, say it again, slower, so it matches the pace of the rest
            n = len(said.split())
            if n >= 8 and len(clip) and n / (len(clip) / SR) * 60 > MAX_WPM:
                slower = max(0.75, speed * MAX_WPM / (n / (len(clip) / SR) * 60))
                clip, timing = say(tts, said, v["voice"], slower)
            if mark != "calc":                                 # word timings (not for calc lines: their words are not the page's)
                found = timing and timed_words(timing[0], s.split(), timing[1], len(clip) / SR, tts)
                line_words += [round((t - line_t0) / SR + x, 2) for x in (found or word_times(clip, s.split()))]
            out.append(clip)
            t += len(clip)
        words.append(line_words)
        prev_spk, prev_text, prev_mark = spk, text, (lines[i][2] if len(lines[i]) > 2 else "")
    return (np.concatenate(out) if out else np.zeros(0, np.float32)), starts, words


def render(script_path, wav_path, parts=2):
    script = json.loads(Path(script_path).read_text())
    lines, sections, cast, slug = script["lines"], set(script["sections"]), script["cast"], script["slug"]
    # split at a line boundary so each part has about the same number of words
    total = sum(len(x[1].split()) for x in lines)
    cuts, acc = [0], 0
    for i, x in enumerate(lines):
        acc += len(x[1].split())
        if len(cuts) < parts and acc >= total * len(cuts) / parts and i + 1 < len(lines):
            cuts.append(i + 1)
    cuts.append(len(lines))
    jobs = [(slug, lines, sections, cast, cuts[k], cuts[k + 1]) for k in range(len(cuts) - 1)]
    with ProcessPoolExecutor(max_workers=len(jobs)) as pool:
        results = list(pool.map(render_part, jobs))
    audio, starts, words, offset = [], [], [], 0
    for k, (part, part_starts, part_words) in enumerate(results):
        words += part_words
        if k:
            pad = np.zeros(int(PAUSE["halves"][0] * SR), np.float32)
            audio.append(pad)
            offset += len(pad)
        starts += [round(offset / SR + s, 2) for s in part_starts]
        audio.append(part)
        offset += len(part)
    y = np.concatenate(audio)
    y = y / max(1e-6, float(np.max(np.abs(y)))) * 0.89
    with wave.open(str(wav_path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((y * 32767).astype(np.int16).tobytes())
    Path(wav_path).with_name("timings.json").write_text(json.dumps({"line_starts": starts, "line_words": words, "seconds": round(len(y) / SR, 2)}))
    print(f"{slug}: rendered {len(y) / SR / 60:.1f} min in {len(jobs)} parts")


if __name__ == "__main__":
    render(sys.argv[1], sys.argv[2], parts=int(os.environ.get("RENDER_PARTS", "2")))
