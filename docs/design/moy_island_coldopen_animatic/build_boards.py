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

# 28 key frames (4x7 grid): 1-3 per shot covering every gem arrival, live zone break & guardian beat
PANELS = [
    ("01",  1.65, "Shot 01 (0.0-3.5 s) - Sunrise & Zip",
     "Zip rockets L->R across terrace leaving smoke; 0.4 s peace, then blasts back R->L."),
    ("02a", 4.40, "Shot 02a (3.5-8.0 s) - Moy Polishes CRT",
     "Moy rubs lower CRT bezel with polishing cloth (squeak-squeak) and beams at glint."),
    ("02b", 7.22, "Shot 02b (3.5-8.0 s) - Moy Taps A",
     "Moy hops onto stool in two bounces and taps A once; CRT wakes cyan and sags low."),
    ("03",  9.76, "Shot 03 (8.0-11.5 s) - Slow Loader CU",
     "Bar stalls dead 0.7 s, shudders and coughs a stray pixel; Moy blinks in bezel."),
    ("04", 12.85, "Shot 04 (11.5-14.0 s) - Zip Skids & Taps",
     "Zip skids in beside happy Moy, taps smoking sneaker faster (2->4->6 Hz), eyes A."),
    ("05a", 14.12, "Shot 05a (14.0-17.0 s) - Test Taps CU",
     "Stage 1 (48x48 CU): two deliberate test taps on A while checking stalled CRT."),
    ("05b", 16.35, "Shot 05b (14.0-17.0 s) - Overload Blur CU",
     "Stage 3: 12 Hz smear blur, sparks, red-hot pipes, CRT snow; Moy peeks bottom-left."),
    ("06a", 17.52, "Shot 06a (17.0-20.0 s) - The Beat (0.75 s)",
     "Total silence: bulged machine, hovering finger, mouse pffft and falling loose bolt."),
    ("06b", 18.28, "Shot 06b (17.0-20.0 s) - The Burst",
     "After 2-fr flash: 5 gems pop upward-right like corks; Moy tumbles, Zip bolts right."),
    ("07",  20.75, "Shot 07 (20.0-21.0 s) - Five Gems Split",
     "1.0 s bay beat: 5 gem trails leave Castle Hill in 5 directions; zones still intact."),
    ("08a", 21.92, "Shot 08a (21.0-23.75 s) - Valley Gem Hit",
     "Red gem slams intact brick road -> bricks ripple into spaghetti coils; Zip flinches."),
    ("08b", 22.90, "Shot 08b (21.0-23.75 s) - Zip Guilty Stare",
     "Coiled spaghetti road & pulsing red gem left; Zip stares guiltily with sweatdrop."),
    ("09a", 24.56, "Shot 09a (23.75-26.5 s) - Cove Gem Splash",
     "Blue gem splashes bottom-right -> notes & fish halt on scratch and reverse L->R."),
    ("09b", 25.60, "Shot 09b (23.75-26.5 s) - Chill Unbothered",
     "Tail-first fish & reversed notes drift past Chill; Chill nods down-right unfazed."),
    ("10a", 27.64, "Shot 10a (26.5-30.0 s) - Peak Bath-Drain",
     "Yellow gem clangs bucket -> top-down bath-drain strips colour down Peak & Doodle."),
    ("10b", 28.55, "Shot 10b (26.5-30.0 s) - Grey Doodle Gasps",
     "All-grey Doodle checks grey belly & gasps (beret pops); only yellow gem stays warm."),
    ("10c", 29.35, "Shot 10c (26.5-30.0 s) - Grey Lens Splat",
     "Doodle glares dead-centre into camera; grey splat sticks 0.4 s & wipes cleanly off."),
    ("11a", 30.76, "Shot 11a (30.0-33.25 s) - Theatre Blackout",
     "Green gem slams beside door -> lit marquee snaps dark L->R into 0.5 s dead silence."),
    ("11b", 32.02, "Shot 11b (30.0-33.25 s) - Boom Bellows",
     "Boom pops out, inhales huge & roars outward shaking frame 4 px with shockwaves."),
    ("11c", 32.80, "Shot 11c (30.0-33.25 s) - Cloud Plop",
     "Bewildered cloud drops from top and PLOPS flat on theatre roof; Boom blinks upward."),
    ("12a", 33.80, "Shot 12a (33.25-36.0 s) - Maze Shuffles",
     "Instant quiet: obsidian gem lands -> hedges clack-shuffle & guard-bot spins dizzy."),
    ("12b", 35.22, "Shot 12b (33.25-36.0 s) - Grim & Bunny Ear",
     "Grim holds 0.5 s deadpan, smirks & ducks back inside; pink bunny ear peeks left."),
    ("13a", 36.85, "Shot 13a (36.0-38.5 s) - Endless Blueprint",
     "Cog marches in L->R and flicks blueprint streaming endlessly right past Moy's feet."),
    ("13b", 38.12, "Shot 13b (36.0-38.5 s) - Hatch Freeze",
     "Cog flips open the empty crown hatch and freezes rigid; march cuts off abruptly."),
    ("14",  39.35, "Shot 14 (38.5-40.0 s) - Empty Sockets CU",
     "After wrench tink-tink: 1.0 s hold as Cog's goggles scan 5 hollow sockets & slump."),
    ("15a", 41.20, "Shot 15a (40.0-42.75 s) - Moy's Bubble",
     "Moy picks up cloth, faces camera with shrug + picture-only 5-gem arrow bubble."),
    ("15b", 42.42, "Shot 15b (40.0-42.75 s) - Moy Steps Out",
     "Moy hops briskly right toward the castle steps, glancing back once with a warm smile."),
    ("16",  44.70, "Shot 16 (42.75-45.0 s+) - Island Hub Map",
     "Centred BG-ISLAND-MAP: 5 broken zones, beacons blink, Maze Meadow pulses + Moy pin."),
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
for (const t of times) {{
  const res = renderFrame(t, "desk", {{ showLabels: true, showSafeBox: false }});
  renderFrame(t, "tdeck", {{ showLabels: true, showSafeBox: false }});
  w = res.w; h = res.h;
  bufs.push(Buffer.from(res.rgba.buffer, res.rgba.byteOffset, res.rgba.byteLength));
}}
const header = Buffer.from(JSON.stringify({{ w, h, palette }}) + "\\n", "utf8");
process.stdout.write(header);
for (const b of bufs) process.stdout.write(b);
"""
    proc = subprocess.run(
        ["node", "-e", runner],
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

    # Verify strict MOY64 compliance across every pixel of all 28 frames!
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
    cols, rows = 4, 7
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
        "Moy Island Cold Open - Storyboard Contact Sheet (2x Stand-Ins, MOY64)",
        fill=(255, 241, 232),
        font=f_title,
    )
    draw.text(
        (pad, pad + 34),
        "28 key frames across 16 shots (45.0 s / 540 fr @ 12 fps, Round 1) - Desk 340x200 at 2x (680x400) - Rendered directly from index.html",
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
