#!/usr/bin/env python3
"""Render docs/design/moy_island_coldopen_animatic/boards.png directly from index.html's
deterministic MOY64 renderer, ensuring 100% pixel parity between the live player and
the 2x contact sheet (plus verifying every rendered pixel is inside MOY64).
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

DIR = Path(__file__).resolve().parent
INDEX_HTML = DIR / "index.html"
OUT_PNG = DIR / "boards.png"

# 32 key frames (4x8 grid): 1-3 per shot covering every Round 4 beat (46.75 s, labels OFF)
PANELS = [
    ("01",  2.24, "Shot 01 (0.0-3.5 s) - Sunrise & Zip Route",
     "Tiny 8x8 Zip runs Maze, Valley & bridge -> hides behind hill -> full on terrace."),
    ("02a", 4.15, "Shot 02a (3.5-7.0 s) - Moy Polishes Side",
     "Stool sits empty in middle; Moy polishes right side with white-and-lavender cloth."),
    ("02b", 6.22, "Shot 02b (3.5-7.0 s) - Middle Stool & Tap A",
     "Moy walks over, hops onto middle stool & taps A with a normal short reach."),
    ("03",  8.78, "Shot 03 (7.0-9.75 s) - Inside Screen: Slow Load",
     "Looking out behind hollow loading bar: Moy's big wide-eyed face tracks coughed pixel."),
    ("04",  11.65, "Shot 04 (9.75-12.25 s) - Inside Screen: Impatient",
     "Behind stuck bar: Zip on Moy's right bounces & grits teeth beside serene smiling Moy."),
    ("05a", 13.38, "Shot 05a (12.25-15.25 s) - Inside Screen: Burp",
     "Tighter inside-screen push-in: Zip slams A below glass; burp steam pops Moy wide-eyed."),
    ("05b", 14.60, "Shot 05b (12.25-15.25 s) - Inside Screen: Mash Face",
     "Zip's wild feral mashing face & 12 Hz fist blur; Moy's giant worried face & sweatdrop."),
    ("06a", 16.44, "Shot 06a (15.25-18.75 s) - Outside: Normal Click",
     "Back outside: Moy on middle stool, Zip on right clicks A w/ short arm -> 1-fr bulge!"),
    ("06b", 17.08, "Shot 06b (15.25-18.75 s) - Gems Pop First",
     "5 gems pop unobscured; bright-red Zip & lavender Moy stay distinct under power-out dim."),
    ("06c", 17.50, "Shot 06c (15.25-18.75 s) - Tumble & Cloth",
     "Moy tumbles gently off middle stool as checkered cloth lands clearly on terrace."),
    ("07",  19.50, "Shot 07 (18.75-19.75 s) - Five Gems Split",
     "1.0 s bay beat: 5 trails in crown order fan straight to each canonical island zone."),
    ("08a", 20.12, "Shot 08a (19.75-22.75 s) - Empty Road Beat",
     "Zip overshoots off right leaving 0.25 s empty still road ('where's Zip?') before skid."),
    ("08b", 21.75, "Shot 08b (19.75-22.75 s) - Zip Guilty Stare",
     "Coiled spaghetti road & red gem left; bright-red Zip holds 1.67 s guilty stare."),
    ("09a", 23.16, "Shot 09a (22.75-25.25 s) - Cove High Tide",
     "Crisp 0.5 s pre-roll: high tide, 2x calm fish forward R->L, blue gem arriving."),
    ("09b", 24.40, "Shot 09b (22.75-25.25 s) - Tide Out & Reversed",
     "Tide pulls out baring sand + starfish; 2x surprised fish drifts tail-first; Chill nods."),
    ("10a", 26.32, "Shot 10a (25.25-28.75 s) - Plughole Swirl",
     "Yellow gem lands in paint puddle as plughole: colour swirls off peak & Doodle into gem."),
    ("10b", 27.30, "Shot 10b (25.25-28.75 s) - Grey Doodle Gasps",
     "14% push-in onto crisp dark-outlined grey Doodle checking belly & gasping at pale peak."),
    ("10c", 28.10, "Shot 10c (25.25-28.75 s) - Gem Glare & Splat",
     "Grey Doodle glares at yellow gem & swipes brush toward lens (grey splat sticks 0.4 s)."),
    ("11a", 29.51, "Shot 11a (28.75-32.0 s) - Theatre Blackout",
     "Green gem slams beside door -> lit marquee snaps dark L->R into 1.7 s total silence."),
    ("11b", 30.77, "Shot 11b (28.75-32.0 s) - Silent Bellow",
     "Boom roars with shockwaves, flapping headphones & 4 px shake in TOTAL AUDIO SILENCE."),
    ("11c", 31.55, "Shot 11c (28.75-32.0 s) - Lone Cloud Plop",
     "Bewildered cloud drops & PLOPS flat on roof (sole sound); Boom blinks upward."),
    ("12a", 32.70, "Shot 12a (32.0-36.0 s) - Straight Path",
     "1.0 s pre-roll: straight 5-tile light-stone path & guard-bot walking straight along it."),
    ("12b", 34.95, "Shot 12b (32.0-36.0 s) - Grim Bad-Guy Hold",
     "+1.0 s bad-guy hold: Grim narrows yellow eyes & lingers on slow smirk before exiting."),
    ("12c", 35.62, "Shot 12c (32.0-36.0 s) - Exit & Bunny Ear",
     "Grim turns right into arch; pink plush bunny ear peeks on same right exit side (~0.55 s)."),
    ("13a", 36.40, "Shot 13a (36.0-39.0 s) - Moy Alone Beat",
     "0.75 s alone: lavender Moy droops beside checkered cloth looking up at empty crown."),
    ("13b", 38.75, "Shot 13b (36.0-39.0 s) - 5-Gem Plan & Freeze",
     "Blueprint's final panel shows machine with 5 gems while Cog freezes (0.4 s) at crown."),
    ("14a", 39.39, "Shot 14a (39.0-40.5 s) - Socket Ghosts",
     "Wrench taps 5 sockets L->R flashing 2-fr coloured gem ghosts (R-B-Y-G-K) back to hollow."),
    ("14b", 40.25, "Shot 14b (39.0-40.5 s) - Cog Can't Shrug",
     "Cog lifts wrench, glances at empty sockets, drops wrench & gives clear palms-up shrug."),
    ("15a", 41.25, "Shot 15a (40.5-44.5 s) - Full Cloth Shake",
     "Empty crown top-left; after brief look & Cog exit, Moy shakes checkered cloth full size."),
    ("15b", 42.55, "Shot 15b (40.5-44.5 s) - Moy-Face Bubble",
     "After 0.5 s sole camera hold: bubble leads with Moy face -> 5 gems + shrug & nod."),
    ("15c", 44.05, "Shot 15c (40.5-44.5 s) - Moy Steps Out",
     "Wearing checkered cloth over shoulder, Moy hops right glancing back warmly."),
    ("16",  46.45, "Shot 16 (44.5-46.75 s+) - Island Hub Map",
     "Unified map matching 01 & 07; crown-order beacons blink, Maze Meadow pulses + Moy pin."),
]


def load_font(size: int, bold: bool = False):
    candidates = (
        [
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ]
        if bold
        else [
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]
    )
    for p in candidates:
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def extract_engine_js() -> tuple[str, str]:
    html = INDEX_HTML.read_text(encoding="utf-8")
    s0 = html.index("<script>") + len("<script>")
    s1 = html.index("</script>", s0)
    full_script = html[s0:s1]
    start_tag = "/* === ENGINE_START === */"
    end_tag = "/* === ENGINE_END === */"
    i0 = html.index(start_tag) + len(start_tag)
    i1 = html.index(end_tag)
    return html[i0:i1], full_script


def render_panels_via_node(engine_js: str, times: list[float]) -> tuple[int, int, list[bytes], set[tuple[int, int, int]]]:
    runner = f"""
{engine_js}
// Guard script-to-engine timing invariants (contiguous 0.25 s grid, beats, skip target).
let prevEnd = 0;
for (const s of SHOTS) {{
  if (Math.abs(s.start - prevEnd) > 1e-9) throw new Error("Shot gap before " + s.code);
  const d = s.end - s.start;
  if (Math.abs(d * 4 - Math.round(d * 4)) > 1e-9) throw new Error("Non-0.25s shot " + s.code);
  prevEnd = s.end;
}}
if (Math.abs(prevEnd - TOTAL_DURATION) > 1e-9) throw new Error("TOTAL_DURATION mismatch: " + prevEnd);
if (Math.abs(SKIP_TARGET_T - SHOTS[SHOTS.length - 1].start) > 1e-9) throw new Error("SKIP_TARGET_T mismatch");
let prevBeat = 0;
for (const b of BEATS) {{
  if (Math.abs(b.start - prevBeat) > 1e-9) throw new Error("Beat gap before " + b.name);
  prevBeat = b.end;
}}
if (Math.abs(prevBeat - TOTAL_DURATION) > 1e-9) throw new Error("BEATS end mismatch: " + prevBeat);

const times = {json.dumps(times)};
const palette = [];
for (let i = 0; i < 64; i++) {{
  palette.push([MOY64_RGB[i*3], MOY64_RGB[i*3+1], MOY64_RGB[i*3+2]]);
}}
const bufs = [];
let w = 0, h = 0;
// Guard canonical L->R crown gem order (red, blue, yellow, green, black) & unified island geography across Shots 01, 07, 16
const expectedGems = ["VALLEY", "COVE", "PEAK", "THEATRE", "MEADOW"];
if (GEM_SPECS.map(g => g.name).join(",") !== expectedGems.join(",")) {{
  throw new Error("GEM_SPECS order mismatch: " + GEM_SPECS.map(g => g.name).join(","));
}}
if (ISLAND_ZONES.map(z => z.key).join(",") !== expectedGems.join(",")) {{
  throw new Error("ISLAND_ZONES crown order mismatch");
}}
const wideXOrder = [...ISLAND_ZONES].sort((a, b) => a.wide.x - b.wide.x).map(z => z.key).join(",");
const mapXOrder  = [...ISLAND_ZONES].sort((a, b) => a.map.x  - b.map.x ).map(z => z.key).join(",");
if (wideXOrder !== mapXOrder) {{
  throw new Error("Island geography X-order mismatch: wide=" + wideXOrder + " map=" + mapXOrder);
}}
const wideYOrder = [...ISLAND_ZONES].sort((a, b) => a.wide.y - b.wide.y).map(z => z.key).join(",");
const mapYOrder  = [...ISLAND_ZONES].sort((a, b) => a.map.y  - b.map.y ).map(z => z.key).join(",");
if (wideYOrder !== mapYOrder) {{
  throw new Error("Island geography Y-order mismatch: wide=" + wideYOrder + " map=" + mapYOrder);
}}
for (let i = 1; i < ISLAND_ZONES.length; i++) {{
  if (ISLAND_ZONES[i].map.pingT <= ISLAND_ZONES[i - 1].map.pingT) {{
    throw new Error("Shot 16 pingT not strictly increasing in crown order");
  }}
}}
for (const t of times) {{
  // Render contact sheet strictly with labels OFF (default wordless playback)
  const res = renderFrame(t, "desk", {{ showLabels: false, showSafeBox: false }});
  renderFrame(t, "tdeck", {{ showLabels: false, showSafeBox: false }});
  w = res.w; h = res.h;
  bufs.push(Buffer.from(res.rgba.buffer, res.rgba.byteOffset, res.rgba.byteLength));
}}
const header = Buffer.from(JSON.stringify({{ w, h, palette }}) + "\\n", "utf8");
process.stdout.write(header);
for (const b of bufs) process.stdout.write(b);
"""
    proc = subprocess.run(
        ["node"],
        input=runner.encode("utf-8"),
        capture_output=True,
        check=True,
    )
    raw = proc.stdout
    nl = raw.index(b"\n")
    meta = json.loads(raw[:nl].decode("utf-8"))
    w, h = meta["w"], meta["h"]
    pal_set = {tuple(rgb) for rgb in meta["palette"]}
    frame_bytes = w * h * 4
    frames = []
    offset = nl + 1
    for _ in times:
        frames.append(raw[offset : offset + frame_bytes])
        offset += frame_bytes
    assert offset == len(raw), f"expected {offset} bytes, got {len(raw)}"
    return w, h, frames, pal_set


def main() -> int:
    engine_js, full_script = extract_engine_js()
    subprocess.run(["node", "--check"], input=full_script.encode("utf-8"), check=True)
    times = [p[1] for p in PANELS]
    w, h, frames, pal_set = render_panels_via_node(engine_js, times)

    # Verify strict MOY64 compliance across every pixel of all 32 frames!
    off_palette = 0
    for idx, fb in enumerate(frames):
        img1x = Image.frombytes("RGBA", (w, h), fb).convert("RGB")
        raw_rgb = img1x.tobytes()
        unique_rgb = {(raw_rgb[k], raw_rgb[k + 1], raw_rgb[k + 2]) for k in range(0, len(raw_rgb), 3)}
        for rgb in unique_rgb:
            if rgb not in pal_set:
                off_palette += 1
                print(f"ERROR: panel {PANELS[idx][0]} has non-MOY64 colour {rgb}", file=sys.stderr)
    if off_palette:
        return 1

    scale = 2
    pw, ph = w * scale, h * scale  # 680 x 400
    cols, rows = 4, 8
    pad = 20
    gap_x = 18
    gap_y = 18
    head_h = 68
    cap_h = 54
    cell_w = pw + 4
    cell_h = ph + cap_h + 4

    sheet_w = pad * 2 + cols * cell_w + (cols - 1) * gap_x
    sheet_h = pad * 2 + head_h + rows * cell_h + (rows - 1) * gap_y

    sheet = Image.new("RGB", (sheet_w, sheet_h), (17, 19, 26))
    draw = ImageDraw.Draw(sheet)

    f_title = load_font(26, bold=True)
    f_sub = load_font(15, bold=False)
    f_head = load_font(15, bold=True)
    f_body = load_font(13, bold=False)

    draw.text(
        (pad, pad),
        "Moy Island Cold Open - Storyboard Contact Sheet (2x Stand-Ins, MOY64, Labels Off)",
        fill=(255, 241, 232),
        font=f_title,
    )
    draw.text(
        (pad, pad + 34),
        "32 key frames across 16 shots (46.75 s / 561 fr @ 12 fps, Round 4) - Desk 340x200 at 2x (680x400) - Zero on-frame labels",
        fill=(152, 162, 189),
        font=f_sub,
    )

    for i, ((code, t_sec, heading, desc), fb) in enumerate(zip(PANELS, frames)):
        r = i // cols
        c = i % cols
        x0 = pad + c * (cell_w + gap_x)
        y0 = pad + head_h + r * (cell_h + gap_y)

        # Card background & border
        draw.rectangle([x0, y0, x0 + cell_w - 1, y0 + cell_h - 1], fill=(25, 29, 40), outline=(57, 61, 71), width=2)

        # 2x nearest-neighbor panel image
        img1x = Image.frombytes("RGBA", (w, h), fb).convert("RGB")
        img2x = img1x.resize((pw, ph), Image.Resampling.NEAREST)
        sheet.paste(img2x, (x0 + 2, y0 + 2))

        # Subtle badge top-left of caption strip
        ty = y0 + ph + 8
        draw.text((x0 + 10, ty), f"[{code}] {heading}  @{t_sec:.2f}s", fill=(255, 236, 39), font=f_head)
        draw.text((x0 + 10, ty + 22), desc, fill=(232, 235, 244), font=f_body)

    sheet.save(OUT_PNG, optimize=True)
    print(f"Wrote {OUT_PNG} ({sheet_w}x{sheet_h}, {OUT_PNG.stat().st_size // 1024} KB), verified 0 non-MOY64 pixels across {len(frames)} frames.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
