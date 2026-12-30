"""The releases' notes: docs/releases/<NAME>.md, one file a release, read by
the release and by the site.

Each file is what a family or a maker notices in that release, in plain words,
and it is the one place a release says so: `make release NAME=x` refuses a
NAME whose file dev lacks, and takes the file's lead as the version
constant's comment when no NOTES are given (tools/release.py); the site's
"What's new" and its page of every release are rendered from the files
(site/build.py's whats_new), and the stable site's build fails where the
release it ships, FIRMWARE_NAME, has none (from FIRST on).

    # Moybyte 0.24

    date: 2026-12-18
    lead: One sentence: the release in brief.

    - **A highlight, bold.** What it means for the person holding the console.
      ![What the picture shows, for someone who cannot see it](media/0.24/x.png)
    - **Another.** A bullet may run over lines indented by two spaces.

The head is `# Moybyte NAME`, then `date:` and `lead:`, then the bullets.
A bullet's text takes **bold** and [links](https://...), nothing else; an
indented `![alt](media/NAME/file.png)` line under it is its picture, made by
tools/release_shots.py and kept small: the site serves them at their own
pixels, and nothing under docs/releases/ reaches a board image or the browser
console's pack.

A VIDEO is on YouTube, and only its still is here (640x360, tools/video.py's):

      [![What the video shows](media/0.24/x.webp "Recorded on a PC")](https://youtu.be/ID)

GitHub shows that line as the still, linked to the video. The site shows the
still with a play button and asks YouTube for nothing until somebody presses it
(site/film.js). What stands in quotes, if anything, is said beside it. A bullet
has one picture or one video. A video not uploaded yet has the link NO_VIDEO,
which the draft takes and a release's notes refuse.

THE DRAFT, docs/releases/next.md, holds the next release's notes as its work
lands: a notes file named `next` with no date, where a `  try on:` line under
a bullet names the boards to try it on, and the section `## Known limits` has
a bullet for each thing unfinished or known wrong. Its pictures and stills are in
media/next/. `make release-notes NAME=x` makes docs/releases/x.md of it
(from_draft), moves them to media/x/, and leaves an empty draft.
`site/build.py --whats-new DIR` builds the page with the draft on top.

SHORT, or nobody reads it: from_draft refuses more than MOST_BULLETS bullets,
MOST_WORDS words in one, or MOST_TOTAL in all. How it should sound is
.claude/rules/words.md.

Stdlib only: the site's build imports it.
"""

import html
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOTES_DIR = os.path.join(ROOT, "docs", "releases")
# The first release with notes. One before it has none, and nothing asks for
# them: dev's own tree states such a name (make release names master's alone).
FIRST = "0.18"
DRAFT = "next"
LIMITS = "## Known limits"
MOST_BULLETS, MOST_WORDS, MOST_TOTAL = 10, 45, 350   # the known limits are one bullet
EMPTY_DRAFT = "# Moybyte %s\n\nlead:\n\n%s\n" % (DRAFT, LIMITS)
NAME_SHAPE = re.compile(r"^\d+\.\d+(\.\d+)?$")
NAME_RE = re.compile(r'^FIRMWARE_NAME\s*=\s*"([^"]*)"', re.MULTILINE)
_HEAD = re.compile(r"^# Moybyte (\S+)$")
_FIELD = re.compile(r"^(date|lead):\s*(.+)$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_IMAGE = re.compile(r"^!\[([^\]]+)\]\((media/[^)\s]+\.(?:png|webp))\)$")
_VIDEO = re.compile(r"^\[!\[([^\]]+)\]\((media/[^)\s]+\.(?:png|webp))(?:\s+\"([^\"]+)\")?\)\]"
                    r"\((https://[^)\s]+)\)$")
_YOUTUBE = re.compile(r"^https://(?:youtu\.be/|(?:www\.)?youtube\.com/(?:watch\?v=|shorts/))"
                      r"([A-Za-z0-9_-]{11})(?:[?&]\S*)?$")
NO_VIDEO = "https://youtu.be/VIDEO"     # the link of a video nobody uploaded yet
_INLINE = re.compile(r"\*\*(.+?)\*\*|\[([^\]]+)\]\((https://[^)\s]+)\)")


class NotesError(Exception):
    """A notes file that is missing or not in the shape above."""


def path_of(name, notes_dir=NOTES_DIR):
    return os.path.join(notes_dir, name + ".md")


def key(name):
    """`name` as a sortable tuple: 0.22.2 after 0.22, 0.10 after 0.9."""
    return tuple(int(p) for p in name.split("."))


def names(notes_dir=NOTES_DIR):
    """Every release with notes, newest first."""
    try:
        files = os.listdir(notes_dir)
    except FileNotFoundError:
        return []
    found = [f[:-3] for f in files if f.endswith(".md") and NAME_SHAPE.match(f[:-3])]
    return sorted(found, key=key, reverse=True)


def firmware_name(root=ROOT):
    """FIRMWARE_NAME as device/moy_ota.py states it."""
    with open(os.path.join(root, "device", "moy_ota.py"), encoding="utf-8") as f:
        m = NAME_RE.search(f.read())
    if not m:
        raise NotesError("device/moy_ota.py states no FIRMWARE_NAME")
    return m.group(1)


def due(name):
    """Whether release `name` must have notes: FIRST and every one after."""
    return NAME_SHAPE.match(name) is not None and key(name) >= key(FIRST)


def video_id(link, where, draft=False):
    """The YouTube id `link` names, "" for NO_VIDEO in a draft."""
    m = _YOUTUBE.match(link)
    if m:
        return m.group(1)
    if link == NO_VIDEO:
        if draft:
            return ""
        raise NotesError("%s: this video is not on YouTube yet: upload it and put its link in "
                         "place of %s" % (where, NO_VIDEO))
    raise NotesError("%s: a video is a YouTube link, https://youtu.be/ID" % where)


def parse(text, name, draft=False):
    """{name, date, lead, items: [{text, image, alt, video, said}]} of one
    notes file's `text`: `video` a YouTube id, None for none; a NotesError
    names the first thing out of shape. `draft`: a video may lack its link."""
    lines = text.rstrip("\n").split("\n")
    m = _HEAD.match(lines[0]) if lines else None
    if not m or m.group(1) != name:
        raise NotesError("%s.md: the first line must be '# Moybyte %s'" % (name, name))
    out = {"name": name, "date": None, "lead": None, "items": []}
    item = None
    for n, line in enumerate(lines[1:], 2):
        where = "%s.md line %d" % (name, n)
        if not line.strip():
            continue
        f = _FIELD.match(line)
        if f and not out["items"]:
            out[f.group(1)] = f.group(2).strip()
        elif line.startswith("- "):
            item = {"text": line[2:].strip(), "image": None, "alt": None, "video": None,
                    "said": None}
            out["items"].append(item)
        elif line.startswith("  ") and item is not None:
            img, film = _IMAGE.match(line.strip()), _VIDEO.match(line.strip())
            if img or film:
                if item["image"]:
                    raise NotesError("%s: a bullet has one picture or one video" % where)
                item["alt"], item["image"] = (img or film).group(1).strip(), (img or film).group(2)
                if film:
                    item["said"] = film.group(3)
                    item["video"] = video_id(film.group(4), where, draft)
            elif line.strip().startswith("[!["):
                raise NotesError("%s: a video is [![alt text](media/...png|webp \"said beside "
                                 "it\")](https://youtu.be/ID)" % where)
            elif line.strip().startswith("!["):
                raise NotesError("%s: a picture is ![alt text](media/...png|webp)" % where)
            else:
                item["text"] += " " + line.strip()
        else:
            raise NotesError("%s: expected a field, a bullet or its indented line" % where)
    if not out["date"] or not _DATE.match(out["date"]):
        raise NotesError("%s.md: no 'date: YYYY-MM-DD'" % name)
    if not out["lead"]:
        raise NotesError("%s.md: no 'lead:' sentence" % name)
    if not out["items"]:
        raise NotesError("%s.md: no bullets" % name)
    return out


def read(name, notes_dir=NOTES_DIR):
    """The notes of release `name`, parsed; a NotesError where it has none."""
    try:
        with open(path_of(name, notes_dir), encoding="utf-8") as f:
            text = f.read()
    except FileNotFoundError:
        raise NotesError("release %s has no notes: write docs/releases/%s.md "
                         "(the shape is tools/release_notes.py's)" % (name, name))
    return parse(text, name)


def from_draft(text, name, date, draft=False):
    """The draft's `text` as release `name`'s notes: its `try on:` lines left
    out, its pictures in media/<name>/, its known limits one last bullet.
    NotesError where that is no notes file, or a video has no link yet and
    this is no `draft` of them."""
    text, _, limits = text.partition(LIMITS)
    head, *lines = text.rstrip().split("\n")
    if head != "# Moybyte " + DRAFT:
        raise NotesError("%s.md: the first line must be '# Moybyte %s'" % (DRAFT, DRAFT))
    out = ["# Moybyte " + name, "", "date: " + date]
    out += [ln.replace("](media/%s/" % DRAFT, "](media/%s/" % name) for ln in lines[1:]
            if not ln.startswith("  try on:")]
    limits = [ln[2:].strip() for ln in limits.split("\n") if ln.strip()]
    if limits:
        out.append("- **Known limits.** " + " ".join(limits))
    out = "\n".join(out) + "\n"
    items = [i["text"] for i in parse(out, name, draft)["items"]]
    words = [len(t.split()) for t in items]
    if len(items) > MOST_BULLETS or max(words) > MOST_WORDS or sum(words) > MOST_TOTAL:
        raise NotesError("%s.md is too long to be read: %d bullets (at most %d), the longest %d "
                         "words (%d), %d in all (%d)" % (DRAFT, len(items), MOST_BULLETS,
                                                       max(words), MOST_WORDS, sum(words), MOST_TOTAL))
    return out


def read_draft(date, notes_dir=NOTES_DIR):
    """The draft's notes, parsed, as they stand: a video may lack its link."""
    with open(path_of(DRAFT, notes_dir), encoding="utf-8") as f:
        return parse(from_draft(f.read(), DRAFT, date, True), DRAFT, True)


def inline(text):
    """A bullet's text as HTML: escaped, its **bold** and [links](https://)
    made."""
    out, at = [], 0
    for m in _INLINE.finditer(text):
        out.append(html.escape(text[at:m.start()], quote=False))
        if m.group(1) is not None:
            out.append("<b>%s</b>" % html.escape(m.group(1), quote=False))
        else:
            out.append('<a href="%s">%s</a>' % (html.escape(m.group(3)),
                                                html.escape(m.group(2), quote=False)))
        at = m.end()
    out.append(html.escape(text[at:], quote=False))
    return "".join(out)
