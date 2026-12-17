"""Prove the script says the post, word for word, before any audio is made. Exit 1 on any failure.

    python pipeline/verify.py posts/<slug>.md out/<slug>/script.json

Reads the raw post again on its own (it does not reuse build_script's parsing), so a bug there cannot hide here.
1. Coverage: every spoken line of the post (not headings, '> [!...]' callouts, images or calc blocks; '**Name:**' prefixes and
   list markers removed) appears as a contiguous run of words in the script.
2. Speaker: every '**Name:** text' line is in the script, as that exact text, said by that same character.
3. Nothing added: every script line except calc lines appears word for word in the post (no filler, no rewording).
4. Numbers: every calc block has one script line, said by the Narrator or the character doing the sum, that
   contains all of its numbers (superscript exponents such as the 2 in s² are not digits and are ignored).
"""
import json
import re
import sys
import unicodedata
from pathlib import Path

NUM = re.compile(r"\d[\d,]*\.?\d*")


def words(text):
    t = unicodedata.normalize("NFC", text)
    t = re.sub(r"\[\^\d+\]", " ", t)                          # footnote markers
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", t)               # images
    t = re.sub(r"\]\([^)]*\)", " ", t)                        # link URLs (the link text stays)
    t = re.sub(r"[*_\[\]>#\"“”]", " ", t)
    return re.findall(r"[^\W_]+", t.lower())


def numbers(text):
    return {n.rstrip(",.") for n in NUM.findall(text)}


def post_lines(raw):
    """(kind, speaker or None, text) for every line of the story that must be spoken; ('calc', speaker, block)."""
    body = raw.split("\n---\n", 1)[1]
    body = re.split(r"^## References\s*$", body, maxsplit=1, flags=re.M)[0]
    out, fence, calc, current = [], False, None, None   # current: whose turn it is (they do the next sum)
    callout = False                                       # inside a '> [!story]' (spoken) or '> [!key]' (not) box
    for line in body.split("\n"):
        s = line.strip()
        if not fence and s.startswith(">"):
            m = re.match(r"^>\s*\[!(\w+)\]\s*(.*)$", s)
            if m:
                callout = m.group(1).lower()
                if callout == "story" and m.group(2).strip():
                    out.append(("text", None, m.group(2)))
                continue
            if callout and callout != "story":       # '> [!key]' findings: not spoken
                continue
            s = re.sub(r"^>\s?", "", s)                  # a plain quote, or the story note: spoken
            line = s
        else:
            callout = False
        if s.startswith("#") and not fence:
            current = None
            heading = re.sub(r"^#{1,6}\s+", "", s)
            if heading.strip():
                out.append(("heading", None, heading))           # read by the Narrator
            continue
        if s.startswith("```"):
            if not fence:
                fence, calc = True, ([] if s[3:].strip() == "calc" else None)
            else:
                if calc is not None:
                    out.append(("calc", current, "\n".join(calc)))
                fence, calc = False, None
            continue
        if fence:
            if calc is not None:
                calc.append(line)
            continue
        if not s or s.startswith(("#", "![", "<!--")):
            continue
        is_item = bool(re.match(r"^\s*(?:[-*]|\d+\.)\s+", line))
        s = re.sub(r"^(?:[-*]|\d+\.)\s+", "", s)
        m = re.match(r"^\*\*([^*:\n]+):\*\*\s?(.*)$", s)
        if m and not is_item:
            out.append(("dialogue", m.group(1).strip(), m.group(2)))
            current = m.group(1).strip()
        else:
            out.append(("text", None, s))
            if not is_item:
                current = None
    return out


def contains(hay, needle):
    """Is the word list needle a contiguous run inside hay? (hay is joined once for speed)"""
    if not needle:
        return True
    return (" " + " ".join(needle) + " ") in hay


def verify(post_path, script_path):
    raw = Path(post_path).read_text(encoding="utf-8")
    script = json.loads(Path(script_path).read_text(encoding="utf-8"))
    lines = [x[:2] for x in script["lines"]]
    calc_lines = {i for i, x in enumerate(script["lines"]) if len(x) > 2 and x[2] == "calc"}
    label_lines = {i for i, x in enumerate(script["lines"]) if len(x) > 2 and x[2] in ("label", "title")}
    # the title: from the frontmatter, read first, by the Narrator, word for word
    fm = re.search(r"^title:\s*(.+?)\s*$", raw.split("\n---\n", 1)[0], flags=re.M)
    want = words(fm.group(1).strip().strip("\"'")) if fm else []
    first = script["lines"][0] if script["lines"] else ["", "", ""]
    title_ok = bool(want) and first[2:] == ["title"] and first[0] == "Narrator" and words(first[1]) == want
    if not title_ok:
        print("  title: not read first, or not word for word")
    bad_labels = [x[1] for x in script["lines"] if len(x) > 2 and x[2] == "label" and x[1] != "About this story."]
    cast = set(script["cast"])
    hay = " " + " ".join(w for _, t in lines for w in words(t)) + " "
    by_speaker = {}
    for spk, t in lines:
        by_speaker.setdefault(spk, set()).add(" ".join(words(t)))

    missing, speaker_err, number_err, extra = [], [], [], []
    plines = post_lines(raw)
    said = lambda kind, who, t: (who + ": " + t) if kind == "dialogue" and who not in cast else t   # labels are words too
    post_hay = " " + " ".join(w for kind, who, t in plines if kind != "calc" for w in words(said(kind, who, t))) + " "
    for i, (spk, t) in enumerate(lines):
        if i not in calc_lines and i not in label_lines and not contains(post_hay, words(t)):
            extra.append(f"{spk}: {t[:80]}")
    for kind, who, text in plines:
        if kind == "calc":
            need = numbers(text)
            ok = any(need <= numbers(t) for spk, t in lines if spk in ("Narrator", who))
            if not ok:
                number_err.append(text.strip().split("\n")[0][:80])
            continue
        if kind == "dialogue" and who in cast:
            w = words(text)
            if w and " ".join(w) not in by_speaker.get(who, set()):
                speaker_err.append(f"{who}: {text[:80]}")
            continue
        if kind == "heading":
            if " ".join(words(text)) not in by_speaker.get("Narrator", set()):
                missing.append("heading: " + text[:90])
            continue
        if kind == "dialogue":           # a bold label that is not a character: its words must still be spoken
            text = who + ": " + text
        if not contains(hay, words(text)):
            missing.append(text[:100])

    print(f"{script['slug']}: lines missing {len(missing)}, speaker errors {len(speaker_err)}, "
          f"number mismatches {len(number_err)}, added words {len(extra)}")
    for label, items in (("missing", missing), ("speaker", speaker_err), ("numbers", number_err), ("added", extra)):
        for x in items[:20]:
            print(f"  {label}: {x}")
    refs = re.search(r"^## References\s*$", raw, flags=re.M)
    tail = words(raw[refs.end():]) if refs else []
    leaked = refs and any(len(words(t)) >= 6 and contains(" " + " ".join(tail) + " ", words(t)) and
                          not contains(post_hay, words(t)) for _, t in lines)
    if bad_labels or leaked:
        print(f"  {'unexpected label ' + repr(bad_labels) if bad_labels else ''}{' references were spoken' if leaked else ''}")
    return not (missing or speaker_err or number_err or extra or bad_labels or leaked or not title_ok)


if __name__ == "__main__":
    sys.exit(0 if verify(sys.argv[1], sys.argv[2]) else 1)
