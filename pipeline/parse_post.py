"""Read a story post from rahulraoniar.com: frontmatter, the published check, and the body split into blocks.

Posts come from the live site (https://www.rahulraoniar.com/audio-src/), which lists only posts that are already
published there, so this repo needs no access to the private site repo. The rules match the site's build.py:
frontmatter between the first two '---' lines, a post unlocks at 06:00 IST on its date, story posts carry
'> [!story]', and everything from '## References' on is not part of the story.
"""
import hashlib
import re
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
PUBLISH_HOUR_IST = 6   # same as PUBLISH_HOUR_IST in the site's build.py

DIALOGUE = re.compile(r"^\*\*([^*:\n]+):\*\*\s?(.*)$")
LIST_ITEM = re.compile(r"^\s*(?:[-*]|\d+\.)\s+")


@dataclass
class Post:
    slug: str
    title: str
    date: date
    sha: str
    body: str                       # the story, up to (not including) '## References'
    characters: list = field(default_factory=list)   # in order of their first line


def now_ist():
    return datetime.now(IST).replace(tzinfo=None)


def is_published(d, now=None):
    """True once 06:00 IST on the post's date has passed (the site's rule)."""
    return (now or now_ist()) >= datetime.combine(d, time(PUBLISH_HOUR_IST))


def read_post(slug, raw: bytes) -> Post:
    text = raw.decode("utf-8")
    m = re.match(r"---\n(.*?)\n---\n(.*)", text, re.S)
    if not m:
        raise ValueError(f"{slug}: no frontmatter")
    meta = {}
    for k, v in re.findall(r"^(\w+):\s*(.*)$", m.group(1), re.M):
        v = v.strip()
        if len(v) > 1 and v[0] == v[-1] and v[0] in "\"'":
            v = v[1:-1]
        meta[k] = v
    body = m.group(2)
    cut = re.search(r"^## References\s*$", body, re.M)
    if cut:
        body = body[:cut.start()]
    post = Post(slug=slug, title=meta.get("title", slug), date=date.fromisoformat(meta["date"]),
                sha=hashlib.sha256(raw).hexdigest(), body=body)
    for kind, lines in blocks(body):
        if kind == "para":                # a bold label at the start of a list item ('- **Myth:**') is not a character
            for line in lines:
                d = DIALOGUE.match(line)
                if d and d.group(1).strip() not in post.characters:
                    post.characters.append(d.group(1).strip())
    return post


def is_story(post: Post) -> bool:
    return "> [!story]" in post.body


def blocks(body):
    """Split the story into blocks, in order: ('heading', [text]), ('callout', lines), ('quote', lines),
    ('image', [line]), ('calc', lines), ('code', lines), ('list', items), ('para', lines).
    A paragraph that holds dialogue gives one entry per '**Name:**' line."""
    lines = body.split("\n")
    i, out = 0, []
    while i < len(lines):
        line = lines[i]
        s = line.strip()
        if not s or s.startswith("<!--"):
            i += 1
            continue
        if s.startswith("```"):
            lang = s[3:].strip()
            j = i + 1
            while j < len(lines) and not lines[j].strip().startswith("```"):
                j += 1
            out.append(("calc" if lang == "calc" else "code", lines[i + 1:j]))
            i = j + 1
            continue
        if re.match(r"^#{1,6} ", s):
            out.append(("heading", [re.sub(r"^#{1,6} ", "", s)]))
            i += 1
            continue
        if s.startswith(">"):
            j = i
            while j < len(lines) and lines[j].strip().startswith(">"):
                j += 1
            kind = "callout" if re.match(r"^>\s*\[!", s) else "quote"
            out.append((kind, [re.sub(r"^>\s?", "", x.strip()) for x in lines[i:j]]))
            i = j
            continue
        if re.match(r"^!\[", s):
            out.append(("image", [s]))
            i += 1
            continue
        if LIST_ITEM.match(line):
            items = []
            j = i
            while j < len(lines) and lines[j].strip() and not lines[j].strip().startswith(("```", ">", "#", "![")):
                if LIST_ITEM.match(lines[j]):
                    items.append(LIST_ITEM.sub("", lines[j]).strip())
                else:                                   # a wrapped continuation of the item above
                    items[-1] += " " + lines[j].strip()
                j += 1
            out.append(("list", items))
            i = j
            continue
        j = i
        para = []
        while j < len(lines) and lines[j].strip() and not lines[j].strip().startswith(("```", ">", "#", "![")) \
                and not (j > i and LIST_ITEM.match(lines[j])):
            para.append(lines[j].strip())
            j += 1
        # one entry per dialogue line; a line that is not dialogue joins the line before it
        merged = []
        for p in para:
            if merged and not DIALOGUE.match(p):
                merged[-1] += " " + p
            else:
                merged.append(p)
        out.append(("para", merged))
        i = j
    return out


def plain(text):
    """Written words of a line, as a reader sees them: markdown, footnote markers and link URLs removed."""
    t = re.sub(r"\[\^\d+\]", "", text)                       # footnote markers
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", t)               # images
    t = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", t)           # links: keep the text, drop the URL
    t = re.sub(r"<[^>]+>", "", t)                             # stray inline HTML
    t = re.sub(r"(\*\*|__)(.+?)\1", r"\2", t)                 # bold
    t = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"\1", t)   # italic
    t = re.sub(r"(?<![\w_])_(?!\s)(.+?)(?<!\s)_(?![\w_])", r"\1", t)
    t = t.replace("`", "")
    return re.sub(r"\s+", " ", t).strip()
