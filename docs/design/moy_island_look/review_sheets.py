#!/usr/bin/env python3
"""Render the review sheets of the Moy Island cold open from the viewer (index.html) in headless Chrome.

    review_sheets.py OUTDIR [--shots 3,4,5] [--framing desk|tdeck]

Every shot is rendered at the film's 12 fps through MOY_SCENE.renderTraced, which returns the frame and the
characters drawn in it. Per shot, OUTDIR/shotNN/ gets:

  strip.png   every frame at x1, a run of identical frames collapsed into one "hold" cell
  beats.png   the first frame of each beat at x2: a character's row change, a cut-in, a burst of change
              outside the characters (a prop, a flash, a camera move)
  faces.png   each character, tight-cropped at 6 px per sprite pixel, wherever its drawn frame changes, with
              the library row and frame index
  cuts.png    the previous shot's last two frames over this shot's first two, at x2

A sheet taller than MAX_H splits into strip_1.png, strip_2.png, ... OUTDIR/index.md lists the shots and the
script headings each one answers to; OUTDIR/film_contact.png has one mid-beat frame per shot.
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import pathlib
import re
import statistics
import time

from PIL import Image, ImageChops, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[2]
VIEWER = HERE / "index.html"
SCRIPT = HERE.parent / "moy_island_coldopen_script_2026-12.md"
SHEETS = HERE.parent / "moy_island_characters" / "pixel" / "sheets.json"
FPS = 12
MAX_W, MAX_H = 1600, 1800
GAP = 6
BG, INK, DIM = (24, 24, 28), (255, 230, 90), (170, 170, 180)
FONT = ImageFont.load_default(size=14)
LINE = 17


# ---------------------------------------------------------------------------------------------------------
# The character library: each frame's opaque box in its cell, for tight face crops.
# ---------------------------------------------------------------------------------------------------------
class Library:
    def __init__(self) -> None:
        doc = json.loads(SHEETS.read_text(encoding="utf-8"))
        self.chars = doc["characters"]
        self.transp = doc["transparent_index"]
        self._img: dict[str, Image.Image] = {}
        self._box: dict[tuple, tuple | None] = {}

    def cell(self, name: str, size: str) -> tuple[int, int]:
        return tuple(self.chars[name][size]["cell"])

    def opaque_box(self, name: str, size: str, row: int, frame: int) -> tuple | None:
        key = (name, size, row, frame)
        if key not in self._box:
            ent = self.chars[name][size]
            img = self._img.get(ent["file"])
            if img is None:
                img = self._img[ent["file"]] = Image.open(SHEETS.parent / ent["file"])
            cw, ch = ent["cell"]
            cell = img.crop((frame * cw, row * ch, (frame + 1) * cw, (row + 1) * ch))
            mask = cell.point(lambda c: 0 if c == self.transp else 255, mode="L")
            self._box[key] = mask.getbbox()
        return self._box[key]


def sprite_box(lib: Library, c: dict, vw: int, vh: int) -> tuple | None:
    """The character's opaque pixels in frame pixels, clipped to the frame; (box, sprite px scale, clipped)."""
    cw, ch = lib.cell(c["name"], c["size"])
    s = c["w"] // cw
    ob = lib.opaque_box(c["name"], c["size"], c["row"], c["frame"])
    if ob is None or not c["placed"]:
        return None
    bx0, by0, bx1, by1 = ob
    if c["flip"]:
        bx0, bx1 = cw - bx1, cw - bx0
    box = (c["x"] + bx0 * s, c["y"] + by0 * s, c["x"] + bx1 * s, c["y"] + by1 * s)
    clip = (max(0, box[0]), max(0, box[1]), min(vw, box[2]), min(vh, box[3]))
    if clip[0] >= clip[2] or clip[1] >= clip[3]:
        return None
    return clip, s, clip != box


# ---------------------------------------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------------------------------------
class Viewer:
    def __init__(self, pw, chrome: str, framing: str) -> None:
        self.browser = pw.chromium.launch(executable_path=chrome, args=["--no-sandbox"])
        self.page = self.browser.new_page()
        self.errors: list[str] = []
        self.page.on("pageerror", lambda e: self.errors.append(str(e)))
        self.page.goto(VIEWER.as_uri())
        self.page.wait_for_function("window.MOY_SCENE && window.MOY_SCENE.ready")
        self.page.evaluate("window.MOY_SCENE.ready")
        self.page.evaluate(f"""(() => {{ const M = window.MOY_SCENE; M.state.playing = false;
            M.state.framing = {json.dumps(framing)}; M.applyLayout(); }})()""")
        self.shots = self.page.evaluate("window.MOY_SCENE.shots")

    def frames(self, shot: str, first: int, count: int) -> list[dict]:
        """Frames first..first+count-1 of a shot, rendered in order, each {i, img, chars, cut}."""
        out = self.page.evaluate(
            """([shot, first, count, fps]) => {
                const M = window.MOY_SCENE, c = document.getElementById('glCanvas'), res = [];
                M.state.shot = shot;
                for (let i = first; i < first + count; i++) {
                    const tr = M.renderTraced(i / fps + 0.004);
                    res.push({ i, png: c.toDataURL(), chars: tr.chars, cut: tr.cut });
                }
                return res;
            }""",
            [shot, first, count, FPS],
        )
        for f in out:
            f["img"] = Image.open(io.BytesIO(base64.b64decode(f.pop("png").split(",", 1)[1]))).convert("RGB")
            f["raw"] = f["img"].tobytes()
        return out

    def close(self) -> None:
        self.browser.close()


# ---------------------------------------------------------------------------------------------------------
# Sheets
# ---------------------------------------------------------------------------------------------------------
def grid(cells: list[tuple[list[str], Image.Image]], out: pathlib.Path, stem: str,
         cols: int | None = None) -> list[str]:
    """Lay cells (label lines, image) in rows under MAX_W, splitting into stem_1.png... past MAX_H."""
    if not cells:
        return []
    cw = max(im.width for _, im in cells)
    nl = max(len(lines) for lines, _ in cells)
    lab = nl * LINE + 2
    cols = cols or max(1, (MAX_W + GAP) // (cw + GAP))
    rows = [cells[k:k + cols] for k in range(0, len(cells), cols)]
    pages: list[list] = [[]]
    hgt = 0
    for r in rows:
        rh = lab + max(im.height for _, im in r) + GAP
        if pages[-1] and hgt + rh > MAX_H:
            pages.append([])
            hgt = 0
        pages[-1].append((r, rh))
        hgt += rh
    names = []
    for n, pg in enumerate(pages, 1):
        W = min(cols, len(cells)) * (cw + GAP) - GAP
        H = sum(rh for _, rh in pg) - GAP
        sheet = Image.new("RGB", (W, H), BG)
        d = ImageDraw.Draw(sheet)
        y = 0
        for r, rh in pg:
            for k, (lines, im) in enumerate(r):
                x = k * (cw + GAP)
                for j, ln in enumerate(lines):
                    d.text((x + 2, y + j * LINE), ln, fill=INK if j == 0 else DIM, font=FONT)
                sheet.paste(im, (x, y + lab))
            y += rh
        name = f"{stem}.png" if len(pages) == 1 else f"{stem}_{n}.png"
        sheet.save(out / name, optimize=True)
        names.append(name)
    return names


def up(im: Image.Image, k: int) -> Image.Image:
    return im if k == 1 else im.resize((im.width * k, im.height * k), Image.NEAREST)


def ftime(start: float, i: int) -> str:
    return f"{start + i / FPS:.2f}s"


def visible(lib: Library, f: dict) -> list[tuple[str, dict, tuple]]:
    """The characters seen in a frame as (key, record, sprite box); a second draw of one character is #2."""
    seen: dict[str, int] = {}
    out = []
    w, h = f["img"].size
    for c in f["chars"]:
        sb = sprite_box(lib, c, w, h)
        if sb is None:
            continue
        base = f"{c['name']} {c['size']}"
        seen[base] = seen.get(base, 0) + 1
        out.append((base if seen[base] == 1 else f"{base} #{seen[base]}", c, sb))
    return out


def outside_diff(a: dict, b: dict, boxes: list[tuple]) -> int:
    """Pixels that change between two frames outside every character's box (2 px margin)."""
    r, g, bl = ImageChops.difference(a["img"], b["img"]).split()
    diff = ImageChops.lighter(ImageChops.lighter(r, g), bl).point(lambda v: 255 if v else 0)
    d = ImageDraw.Draw(diff)
    for x0, y0, x1, y1 in boxes:
        d.rectangle((x0 - 2, y0 - 2, x1 + 1, y1 + 1), fill=0)
    return diff.histogram()[255]


def find_beats(lib: Library, frames: list[dict]) -> list[tuple[int, list[str]]]:
    """(frame index, reasons) for each beat: frame 0, a change of any character's row or of the cut-in, and
    the onset of a burst of change outside the characters well above the shot's usual motion."""
    vis = [visible(lib, f) for f in frames]
    diffs = [0]
    for k in range(1, len(frames)):
        if frames[k]["raw"] == frames[k - 1]["raw"]:
            diffs.append(0)
            continue
        boxes = [sb[0] for _, _, sb in vis[k]] + [sb[0] for _, _, sb in vis[k - 1]]
        diffs.append(outside_diff(frames[k], frames[k - 1], boxes))
    base = statistics.median(diffs[1:]) if len(diffs) > 1 else 0
    beats = [(0, ["opens"])]
    for k in range(1, len(frames)):
        why = []
        if frames[k]["cut"] != frames[k - 1]["cut"]:
            why.append("cut-in x2" if frames[k]["cut"] else "cut-in ends")
        prev = {key: c["pose"] for key, c, _ in vis[k - 1]}
        cur = {key: c["pose"] for key, c, _ in vis[k]}
        for key in cur:
            if key not in prev:
                why.append(f"{key.split()[0]} in: {cur[key]}")
            elif cur[key] != prev[key]:
                why.append(f"{key.split()[0]}: {prev[key]} -> {cur[key]}")
        for key in prev:
            if key not in cur:
                why.append(f"{key.split()[0]} out")
        burst = diffs[k] >= max(40, 3 * base) and diffs[k - 1] * 2 < diffs[k]
        if burst and frames[k]["cut"] == frames[k - 1]["cut"]:
            why.append(f"change outside the characters ({diffs[k]} px)")
        if why:
            beats.append((k, why))
    return beats


def wrap(text: str, width: int) -> list[str]:
    lines, cur = [], ""
    for word in text.split(" "):
        if cur and FONT.getlength(cur + " " + word) > width:
            lines.append(cur)
            cur = word
        else:
            cur = (cur + " " + word).strip()
    return lines + ([cur] if cur else [])


def shot_sheets(lib: Library, v: Viewer, shot: str, out: pathlib.Path) -> dict:
    lens, start = v.shots["len"], v.shots["start"][shot]
    n = round(lens[shot] * FPS)
    frames = v.frames(shot, 0, n)
    out.mkdir(parents=True, exist_ok=True)
    num = shot[4:]

    # strip: runs of identical frames collapse to one cell
    cells, k, holds = [], 0, 0
    while k < n:
        j = k
        while j + 1 < n and frames[j + 1]["raw"] == frames[k]["raw"]:
            j += 1
        label = f"f{k}  {ftime(start, k)}" if j == k else f"f{k}-{j} hold  {ftime(start, k)}"
        holds += j > k
        cells.append(([label], frames[k]["img"]))
        k = j + 1
    files = {"strip": grid(cells, out, "strip")}

    # beats
    beats = find_beats(lib, frames)
    bw = frames[0]["img"].width * 2
    cells = []
    for k, why in beats:
        lines = wrap(f"f{k}  {ftime(start, k)}  " + "; ".join(why), bw - 4)
        cells.append((lines[:3], up(frames[k]["img"], 2)))
    files["beats"] = grid(cells, out, "beats", cols=2)

    # faces: each character wherever its drawn sprite frame changes
    per: dict[str, list] = {}
    last: dict[str, tuple] = {}
    for f in frames:
        for key, c, (box, s, clipped) in visible(lib, f):
            sig = (c["pose"], c["frame"], c["flip"], s)
            if last.get(key) == sig:
                continue
            last[key] = sig
            m = max(1, round(2 * s))
            vw, vh = f["img"].size
            crop = f["img"].crop((max(0, box[0] - m), max(0, box[1] - m), min(vw, box[2] + m), min(vh, box[3] + m)))
            flags = " ".join(x for x in ("flip" * c["flip"], f"x{s}" * (s > 1), "clipped" * clipped) if x)
            per.setdefault(key, []).append(([f"{key}  f{f['i']}", f"{c['pose']}[{c['frame']}]  {flags}".rstrip()],
                                            up(crop, max(1, round(6 / s)))))
    cells = [cell for key in per for cell in per[key]]
    if cells:
        cw = max(max(im.width for _, im in cells), 200)
        cells = [(lines, pad(im, cw)) for lines, im in cells]
    files["faces"] = grid(cells, out, "faces")
    faces = len(cells)

    # cuts: the previous shot's last two frames over this shot's first two
    order = v.shots["order"]
    cells = []
    if order.index(shot) > 0:
        prev = order[order.index(shot) - 1]
        pn = round(lens[prev] * FPS)
        for f in v.frames(prev, pn - 3, 3)[1:]:
            cells.append(([f"Shot {prev[4:]} f{f['i']}  {ftime(v.shots['start'][prev], f['i'])}"], up(f["img"], 2)))
    for f in frames[:2]:
        cells.append(([f"Shot {num} f{f['i']}  {ftime(start, f['i'])}"], up(f["img"], 2)))
    files["cuts"] = grid(cells, out, "cuts", cols=2)

    mid = n // 2
    rep = max(k for k, _ in beats if k <= mid)
    nxt = [k for k, _ in beats if k > rep] + [n]
    rep = (rep + nxt[0] - 1) // 2
    return {"shot": shot, "start": start, "len": lens[shot], "frames": n, "holds": holds, "beats": len(beats),
            "faces": faces, "files": files, "contact": (rep, frames[rep]["img"])}


def pad(im: Image.Image, w: int) -> Image.Image:
    if im.width >= w:
        return im
    out = Image.new("RGB", (w, im.height), BG)
    out.paste(im, ((w - im.width) // 2, 0))
    return out


# ---------------------------------------------------------------------------------------------------------
# index.md: the shots and the script headings each answers to
# ---------------------------------------------------------------------------------------------------------
def slug(heading: str) -> str:
    s = re.sub(r"[^\w\- ]", "", heading.strip().lower())
    return s.replace(" ", "-")


def script_refs() -> dict[int, list[tuple[str, str]]]:
    """Shot number -> [(heading, anchor)]: the shot list for every shot, plus each heading naming the shot."""
    refs: dict[int, list] = {}
    shot_list = None
    for line in SCRIPT.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^(#{2,4})\s+(.*)$", line)
        if not m:
            continue
        text = m.group(2)
        if re.search(r"shot list", text, re.I):
            shot_list = (text, slug(text))
        for a, b in re.findall(r"Shots? (\d\d)(?:[–-](\d\d))?", text):
            for k in range(int(a), int(b or a) + 1):
                refs.setdefault(k, []).append((text, slug(text)))
    return {k: ([shot_list] if shot_list else []) + refs.get(k, []) for k in range(1, 100)}


def write_index(out: pathlib.Path, results: list[dict], framing: str, argv: str, secs: float) -> None:
    refs = script_refs()
    rel = SCRIPT.relative_to(REPO).as_posix()
    lines = [
        "# Moy Island cold open: review sheets",
        "",
        f"Rendered from `{VIEWER.relative_to(REPO).as_posix()}` in the `{framing}` framing at {FPS} fps by "
        f"`{argv}` ({secs:.0f} s). Frame numbers (`f12`) count from the shot's start; times are film times.",
        "",
        "Per shot: `strip` is every frame at x1 (a `hold` cell is a run of identical frames), `beats` the first "
        "frame of each beat at x2, `faces` each character wherever its drawn library frame changes "
        "(row name and frame index under it), `cuts` the previous shot's last two frames over this shot's "
        "first two. `film_contact.png` has one mid-beat frame per shot.",
        "",
        "The sheets do not carry the sound (the viewer's animatic audio), the viewer's continuous playback "
        "between 12 fps samples, or the T-Deck framing unless rendered with `--framing tdeck`.",
        "",
        "| Shot | Start | Length | Frames | Holds | Beats | Face crops | Files | Script |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        num = int(r["shot"][4:])
        files = ", ".join(f"[{f}]({r['shot']}/{f})" for kind in ("strip", "beats", "faces", "cuts")
                          for f in r["files"][kind])
        script = "<br>".join(f"`{rel}#{a}`" for _, a in refs[num])
        lines.append(f"| {num:02d} | {r['start']:.2f} s | {r['len']:.2f} s | {r['frames']} | {r['holds']} | "
                     f"{r['beats']} | {r['faces']} | {files} | {script} |")
    lines.append("")
    (out / "index.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("outdir", type=pathlib.Path)
    ap.add_argument("--shots", default="", help="comma-separated shot numbers (default: every shot)")
    ap.add_argument("--framing", default="desk", choices=("desk", "tdeck"))
    ap.add_argument("--chrome", default="/usr/bin/google-chrome")
    a = ap.parse_args()
    t0 = time.time()
    lib = Library()
    a.outdir.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        v = Viewer(pw, a.chrome, a.framing)
        order = v.shots["order"]
        shots = [f"shot{int(s):02d}" for s in a.shots.split(",") if s.strip()] or order
        for s in shots:
            if s not in order:
                raise SystemExit(f"no {s} in the viewer (it has {', '.join(order)})")
        results = []
        for s in shots:
            r = shot_sheets(lib, v, s, a.outdir / s)
            results.append(r)
            print(f"{s}: {r['frames']} frames, {r['beats']} beats, {r['faces']} face crops", flush=True)
        if v.errors:
            raise SystemExit("viewer errors: " + "; ".join(v.errors[:3]))
        v.close()
    cells = [([f"Shot {r['shot'][4:]} f{r['contact'][0]}  {ftime(r['start'], r['contact'][0])}"], r["contact"][1])
             for r in results]
    grid(cells, a.outdir, "film_contact")
    argv = "docs/design/moy_island_look/review_sheets.py OUTDIR" + (f" --shots {a.shots}" if a.shots else "") + \
        (f" --framing {a.framing}" if a.framing != "desk" else "")
    write_index(a.outdir, results, a.framing, argv, time.time() - t0)
    print(f"{a.outdir}/index.md  ({time.time() - t0:.0f} s)")


if __name__ == "__main__":
    main()
