"""How far the word highlight is from the voice at pauses, measured on the MP3.

    python tools/sync_probe.py out/<slug>

Uses out/<slug>/episode.json and out/<slug>/<slug>.mp3. Negative numbers (about -90 ms) are normal: speech
onsets are detected a frame or two late. A large positive median would mean the highlight runs ahead.
"""
import json, sys, subprocess, numpy as np
D = sys.argv[1]; slug = D.rstrip('/').split('/')[-1]
e = json.load(open(f"{D}/episode.json"))
# decode the published MP3 (what listeners hear) to 24 kHz mono
pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", f"{D}/{slug}.mp3", "-f", "f32le", "-ac", "1", "-ar", "24000", "-"], capture_output=True).stdout
x = np.frombuffer(pcm, np.float32); SR = 24000; hop = 240
env = np.sqrt(np.add.reduceat(x[: len(x)//hop*hop] ** 2, np.arange(0, len(x)//hop*hop, hop)) / hop)
quiet = env < 0.03 * np.percentile(env, 99)
# speech-resume points: end of a quiet run of >= 120 ms
resumes = []
i = 0
while i < len(quiet):
    if quiet[i]:
        j = i
        while j < len(quiet) and quiet[j]: j += 1
        if j - i >= 12 and j < len(quiet): resumes.append(j * hop / SR)
        i = j
    else: i += 1
resumes = np.array(resumes)
diffs = []
for start, key, steps in e["lines"]:
    if not steps: continue
    acc = start; ws = []
    for c in steps.split(","): acc += int(c) / 100; ws.append(acc)
    for w in ws:
        k = np.argmin(np.abs(resumes - w))
        d = resumes[k] - w           # > 0: the highlight comes before the voice
        if abs(d) < 0.4: diffs.append(d)
d = np.array(diffs)
print(f"{len(d)} words at a pause; highlight leads the voice by median {np.median(d)*1000:.0f} ms, "
      f"25-75%: {np.percentile(d,25)*1000:.0f} to {np.percentile(d,75)*1000:.0f} ms")
# does it grow through the episode?
n = len(d); print("by quarter (ms):", [round(float(np.median(q))*1000) for q in np.array_split(d, 4)])
