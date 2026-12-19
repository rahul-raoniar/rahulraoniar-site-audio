"""Final mix: the approved ffmpeg chain, mono 24 kHz 96 kbps MP3, plus the waveform the site's player draws.

    python pipeline/mix.py out/<slug>/episode.wav out/<slug>/<slug>.mp3
"""
import json
import os
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

# Setting D, the default since 19 Dec 2026 (owner's choice): full model (render.py), no echo, 96 kbps.
CHAIN = "highpass=f=70,loudnorm=I=-16:TP=-1.5:LRA=11"
# Per run only: MIX_ECHO=1 adds back the old small echo, MIX_BITRATE sets another MP3 rate (old setting: 64k).
if os.environ.get("MIX_ECHO") == "1":
    CHAIN = CHAIN.replace("highpass=f=70,", "highpass=f=70,aecho=0.85:0.6:18:0.06,")
BITRATE = os.environ.get("MIX_BITRATE", "96k")
BARS = 100


def mix(wav, mp3, title=None):
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), "-af", CHAIN, "-ac", "1", "-ar", "24000",
           "-codec:a", "libmp3lame", "-b:a", BITRATE]
    if title:
        cmd += ["-metadata", f"title={title}", "-metadata", "artist=Rahul Raoniar"]
    subprocess.run(cmd + [str(mp3)], check=True)
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(mp3)],
                         check=True, capture_output=True, text=True)
    return round(float(out.stdout.strip()), 2)


def bars(wav, line_starts, line_cast, n=BARS):
    """About 100 [height 0-1, cast index] pairs: the loudness of each slice and who is speaking at its middle."""
    with wave.open(str(wav)) as w:
        sr = w.getframerate()
        y = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    seg = max(1, len(y) // n)
    rms = np.array([float(np.sqrt(np.mean(y[i * seg:(i + 1) * seg] ** 2))) for i in range(n)])
    rms = rms / max(1e-6, float(np.percentile(rms, 98)))
    out = []
    for i in range(n):
        mid = (i + 0.5) * seg / sr
        who = 0
        for start, c in zip(line_starts, line_cast):
            if start <= mid:
                who = c
            else:
                break
        out.append([round(min(1.0, float(rms[i])), 3), who])
    return out


if __name__ == "__main__":
    print(json.dumps({"duration": mix(sys.argv[1], sys.argv[2])}))
