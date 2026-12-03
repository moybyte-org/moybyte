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

# 24 key frames (4x6 grid): 1 per shot, 2 for shots with a major two-part action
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
    ("07a", 21.12, "Shot 07a (20.0-24.0 s) - Gems Arc L->R",
     "5 colour-coded comet arcs strike every 0.45 s: Peak drains grey, Maze shuffles."),
    ("07b", 23.20, "Shot 07b (20.0-24.0 s) - Five Broken Zones",
     "Peak stone-grey, Maze scrambled, Cove reversed, Theatre dark, Valley spaghetti coils."),
    ("08",  25.10, "Shot 08 (24.0-25.5 s) - Guardian: Zip",
     "Zip streaks L->R, skids back R->L staring guiltily left at curled bricks & red gem."),
    ("09",  26.30, "Shot 09 (25.5-27.0 s) - Guardian: Chill",
     "Chill lounges down-right unfazed while notes & tail-first fish scroll backwards."),
    ("10a", 27.55, "Shot 10a (27.0-28.75 s) - Grey Doodle",
     "Monochrome-grey Doodle checks grey belly and gasps; fallen yellow gem holds glint."),
    ("10b", 28.22, "Shot 10b (27.0-28.75 s) - Lens Splat",
     "Doodle glares dead-centre into camera; grey paint splat sticks 0.35 s & squeaks off."),
    ("11a", 29.62, "Shot 11a (28.75-30.75 s) - Boom Bellows",
     "After 0.35 s silence, Boom roars outward shaking frame 4 px with shockwave rings."),
    ("11b", 30.38, "Shot 11b (28.75-30.75 s) - Cloud Plop",
     "Bewildered cloud drops from top and PLOPS flat on theatre roof; Boom blinks upward."),
    ("12",  31.72, "Shot 12 (30.75-32.5 s) - Guardian: Grim",
     "Instant quiet: Grim deadpans 0.5 s, smirks & exits; pink bunny ear peeks left hedge."),
    ("13a", 33.35, "Shot 13a (32.5-35.0 s) - Endless Blueprint",
     "Cog marches in L->R and flicks blueprint streaming endlessly right past Moy's feet."),
    ("13b", 34.62, "Shot 13b (32.5-35.0 s) - Hatch Freeze",
     "Cog flips open the empty crown hatch and freezes rigid; march cuts off abruptly."),
    ("14",  35.85, "Shot 14 (35.0-36.5 s) - Empty Sockets CU",
     "After wrench tink-tink: 1.0 s hold as Cog's goggles scan 5 hollow sockets & slump."),
    ("15a", 37.70, "Shot 15a (36.5-39.25 s) - Moy's Bubble",
     "Moy picks up cloth, faces camera with shrug + picture-only 5-gem arrow bubble."),
    ("15b", 38.92, "Shot 15b (36.5-39.25 s) - Moy Steps Out",
     "Moy hops briskly right toward the castle steps, glancing back once with a warm smile."),
    ("16",  41.20, "Shot 16 (39.25-41.5 s+) - Island Hub Map",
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


def extract_engine_js() -> str:
    html = INDEX_HTML.read_text(encoding="utf-8")
    start_tag = "/* === ENGINE_START === */"
    end_tag = "/* === ENGINE_END === */"
    i0 = html.index(start_tag) + len(start_tag)
    i1 = html.index(end_tag)
    return html[i0:i1]


def render_panels_via_node(engine_js: str, times: list[float]) -> tuple[int, int, list[bytes], set[tuple[int, int, int]]]:
    runner = f"""
{engine_js}
const times = {json.dumps(times)};
const palette = [];
for (let i = 0; i < 64; i++) {{
  palette.push([MOY64_RGB[i*3], MOY64_RGB[i*3+1], MOY64_RGB[i*3+2]]);
}}
const bufs = [];
let w = 0, h = 0;
for (const t of times) {{
  const res = renderFrame(t, "desk", {{ showLabels: true, showSafeBox: false }});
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
    engine_js = extract_engine_js()
    times = [p[1] for p in PANELS]
    w, h, frames, pal_set = render_panels_via_node(engine_js, times)

    # Verify strict MOY64 compliance across every pixel of all 24 frames!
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
    cols, rows = 4, 6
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
        "24 key frames across 16 shots (41.5 s / 498 fr @ 12 fps) - Desk 340x200 at 2x (680x400) - Rendered directly from index.html",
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
