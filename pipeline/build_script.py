"""Turn a story post into a script: who says which line, in order.

    python pipeline/build_script.py posts/<slug>.md out/<slug>/script.json

Rules (from the handoff, checked by verify.py):
- '**Name:** text' is that character's line. Narration paragraphs go to the Narrator.
- A list or calc block right after a character's line is said by that character ("Seven things." then the list);
  after a heading or a narration paragraph it is the Narrator's.
- The episode opens with the post's title, read by the Narrator (marked "title").
- Headings are read by the Narrator, like chapter titles (marked "heading"). The '> [!story]' note (who and what is
  made up) is read by the Narrator after the label "About this story" (marked "label": the site prints it).
- The '> [!key]' findings box (a repeat of the story), images, footnote markers and link URLs are not spoken;
  link text is. Nothing from '## References' on is part of the story.
- A ```calc block becomes one line of readable sentences with every number kept.
Words are never changed: the text in script.json is the post's own text with the markdown removed. Making it
easy to pronounce (dashes, symbols) happens only at render time (render.py speakable()).
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from parse_post import DIALOGUE, blocks, plain, read_post  # noqa: E402

NARRATOR = "Narrator"

SUPER = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")
UNITS = {"kJ": "kilojoules", "J": "joules", "kg": "kilograms", "m": "metres", "km": "kilometres", "s": "seconds", "h": "hours",
         "min": "minutes", "mph": "miles per hour", "km/h": "kilometres per hour", "m/s": "metres per second",
         "kWh": "kilowatt hours", "W": "watts", "N": "newtons", "Hz": "hertz"}


def calc_line(line):
    """One line of a worked sum as words: 'v ÷ c = 0.5 → 10 × 1.009 = 10.1 minutes' becomes
    'v divided by c equals 0.5, giving 10 times 1.009 equals 10.1 minutes'. Every number stays as written."""
    t = re.sub(r"\s{2,}", "\t", line.strip())                             # columns of a table, read as a list
    t = re.sub(r"([A-Za-z])₀", r"\1 nought", t)
    t = re.sub(r"[₁₂₃₄₅₆₇₈₉]", lambda m: " sub " + str("₁₂₃₄₅₆₇₈₉".index(m.group()) + 1), t)
    t = re.sub(r"([\w)\]])([⁰¹²³⁴⁵⁶⁷⁸⁹]+)", lambda m: m.group(1) + (" squared" if m.group(2) == "²" else
               " cubed" if m.group(2) == "³" else " to the power " + m.group(2).translate(SUPER)), t)
    t = re.sub(r"\^\s*([\d.]+)", r" to the power \1", t)
    t = re.sub(r"\b([A-Za-z])\((\w)\)", r"\1 of \2", t)                    # S(t) -> S of t
    # brackets: around words they become a pause; around a sum they are dropped
    t = re.sub(r"\(([^()]*)\)", lambda m: (" " + m.group(1) + " ") if re.search(r"[×÷+=/^−\d]", m.group(1))
               else (", " + m.group(1) + ", "), t)
    t = re.sub(r"\(([^()]*)\)", r" \1 ", t).replace("(", " ").replace(")", " ")
    t = t.replace("[", " ").replace("]", " ")
    t = re.sub(r"\bJ/kg/m\b", "joules per kilogram per metre", t)
    # units after a number, longest first (km/h before km)
    for u in sorted(UNITS, key=len, reverse=True):
        t = re.sub(r"(?<=\d)\s*" + re.escape(u) + r"(?![\w/])", " " + UNITS[u], t)
    t = re.sub(r"(?<=[A-Za-z])/(?=[A-Za-z])", " per ", t)                   # crashes/km -> crashes per km
    t = re.sub(r"(?<=\d)/(?=\d)", " out of ", t)                            # 8/10
    t = re.sub(r"(\d)\+(?=\s|$)", r"\1 plus", t)                            # 20+ (still waiting)
    for sym, word in [("×", " times "), ("÷", " divided by "), ("≈", " about "), ("→", ", giving "),
                      ("±", " plus or minus "), ("√", " the square root of "), ("≤", " at most "),
                      ("≥", " at least "), ("<", " less than "), (">", " more than "), (" / ", " divided by "),
                      ("+", " plus "), (" − ", " minus "), (" - ", " minus "), ("=", " equals ")]:
        t = t.replace(sym, word)
    t = re.sub(r"[ ]+", " ", t)
    t = re.sub(r"\s*\t\s*", ", ", t)                                       # table columns
    t = re.sub(r":\s*,", ":", t)
    t = re.sub(r"\s*,(\s*,)+", ",", t)
    t = re.sub(r"\s+,", ",", t)
    return re.sub(r"\s+", " ", t).strip(" ,")


def calc_text(lines):
    out = []
    for line in lines:
        if not line.strip():
            continue
        if line[:1].isspace() and out and re.match(r"^\s*=", line):        # '            = 22.4 crashes' continues
            out[-1] = out[-1].rstrip(".") + ", " + calc_line(line).lstrip(", ") + "."
            continue
        s = calc_line(line)
        out.append(s if s.endswith((".", ":", "?")) else s + ".")
    return " ".join(out)


def build(post):
    """[[speaker, text], ...] plus the indices where a new section starts (for a longer pause)."""
    lines, sections = [], []
    current = None                       # the character whose turn it is, for lists and calc blocks after their line
    if plain(post.title):
        lines.append([NARRATOR, plain(post.title), "title"])                # the episode opens with the post's title
    for kind, content in blocks(post.body):
        if kind == "heading":
            current = None
            sections.append(len(lines))
            if plain(content[0]):
                lines.append([NARRATOR, plain(content[0]), "heading"])       # read like a chapter title
        elif kind == "callout" and content and content[0].strip().lower().startswith("[!story]"):
            # 'About this story': who and what is made up. Readers see it on the page, so listeners hear it too.
            # The label is the one the site prints above the note.
            current = None
            note = " ".join([content[0].strip()[len("[!story]"):].strip()] + [c.strip() for c in content[1:]]).strip()
            if plain(note):
                lines.append([NARRATOR, "About this story.", "label"])
                lines.append([NARRATOR, plain(note)])
        elif kind == "para":
            for p in content:
                d = DIALOGUE.match(p)
                if d and d.group(1).strip() in post.characters:
                    current = d.group(1).strip()
                    if plain(d.group(2)):
                        lines.append([current, plain(d.group(2))])
                else:
                    current = None
                    if plain(p):
                        lines.append([NARRATOR, plain(p)])
        elif kind == "list":
            for item in content:
                if plain(item):
                    lines.append([current or NARRATOR, plain(item)])
        elif kind == "quote":
            # a box that opens with a bold label ('**A myth to skip:**', '**Why it matters:**') is the author's note,
            # shown apart from the dialogue: the Narrator reads it. A plain quote (a text message, a sign) stays
            # with whoever is speaking.
            boxed = bool(content) and bool(re.match(r"^\*\*[^*]+:\*\*", content[0].strip())) and \
                re.match(r"^\*\*([^*]+):\*\*", content[0].strip()).group(1).strip() not in post.characters
            if boxed:
                current = None
            for q in content:
                if plain(q):
                    lines.append([NARRATOR if boxed else (current or NARRATOR), plain(q)])
        elif kind == "calc":
            lines.append([current or NARRATOR, calc_text(content), "calc"])   # the only words not in the post
        # other callouts ('> [!key]' repeats the story's findings), images and other code blocks are not spoken
    return lines, sections


def main(src, dst):
    src = Path(src)
    post = read_post(src.stem, src.read_bytes())
    lines, sections = build(post)
    out = {"slug": post.slug, "title": post.title, "date": post.date.isoformat(), "source_sha": post.sha,
           "cast": [NARRATOR] + post.characters, "sections": sections, "lines": lines}
    Path(dst).parent.mkdir(parents=True, exist_ok=True)
    Path(dst).write_text(json.dumps(out, ensure_ascii=False, indent=1))
    words = sum(len(x[1].split()) for x in lines)
    print(f"{post.slug}: {len(lines)} lines, {words} words, cast {out['cast']}")
    return out


if __name__ == "__main__":
    main(*sys.argv[1:3])
