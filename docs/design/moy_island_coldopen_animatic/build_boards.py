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

# 32 key frames (4x8 grid): 1-3 per shot covering every Round 2 beat, gem arrival, zone break & Moy arc (labels OFF)
PANELS = [
    ("01",  1.65, "Shot 01 (0.0-3.5 s) - Sunrise & Zip",
     "Zip rockets L->R across terrace leaving smoke; 0.4 s peace, then blasts back R->L."),
    ("02a", 4.15, "Shot 02a (3.5-7.0 s) - Moy Polishes CRT",
     "Moy rubs lower CRT bezel with polishing cloth (squeak-squeak) & beams at glint."),
    ("02b", 6.22, "Shot 02b (3.5-7.0 s) - One Hop & Tap A",
     "Cloth draped over shoulder, Moy hops onto stool in 1 hop & politely taps A."),
    ("03",  8.78, "Shot 03 (7.0-9.75 s) - Slow Loader CU",
     "Bar stalls dead 0.7 s, shudders & coughs stray pixel; bezel reflection dropped."),
    ("04",  11.10, "Shot 04 (9.75-12.25 s) - Zip Skids & Taps",
     "Zip skids in before 10 s beside Moy (cloth on shoulder), taps smoking sneaker."),
    ("05a", 12.37, "Shot 05a (12.25-15.25 s) - Test Taps CU",
     "Stage 1 (48x48 CU): two deliberate test taps on A while checking stalled CRT."),
    ("05b", 14.60, "Shot 05b (12.25-15.25 s) - Overload Blur CU",
     "Stage 3: 12 Hz smear blur, sparks, red-hot pipes, CRT snow; Moy peeks bottom-left."),
    ("06a", 16.40, "Shot 06a (15.25-18.75 s) - Beat & Re-Reach",
     "1.25 s Beat: after freeze, pffft/bolt & relief exhale, Zip reaches back toward A!"),
    ("06b", 17.08, "Shot 06b (15.25-18.75 s) - Gems Pop First",
     "Staggered burst (1): 5 gems (R-B-Y-G-K) pop cleanly unobscured above low crown puff."),
    ("06c", 17.50, "Shot 06c (15.25-18.75 s) - Tumble & Cloth",
     "Staggered burst (2): Moy tumbles softly as shoulder cloth lands clearly on terrace."),
    ("07",  19.50, "Shot 07 (18.75-19.75 s) - Five Gems Split",
     "1.0 s bay beat: 5 trails in R-B-Y-G-K stagger fan over bay; zones still intact."),
    ("08a", 20.72, "Shot 08a (19.75-22.5 s) - Valley Gem Hit",
     "After Zip's quick overshoot skid-back, red gem slams brick road into spaghetti coils."),
    ("08b", 21.65, "Shot 08b (19.75-22.5 s) - Zip Guilty Stare",
     "Coiled spaghetti road & pulsing red gem left; Zip holds guilty stare + sweatdrop."),
    ("09a", 23.38, "Shot 09a (22.5-25.5 s) - Cove High Tide",
     "1.0 s intact pre-roll: high tide laps rock, 2x calm fish swims forward R->L, gem arrives."),
    ("09b", 24.65, "Shot 09b (22.5-25.5 s) - Tide Out & Reversed",
     "Tide pulls out baring sand + starfish; 2x surprised fish drifts tail-first; Chill nods."),
    ("10a", 26.64, "Shot 10a (25.5-29.0 s) - Peak Bath-Drain",
     "Yellow gem clangs bucket -> top-down bath-drain strips colour down Peak & Doodle."),
    ("10b", 27.55, "Shot 10b (25.5-29.0 s) - Grey Doodle Gasps",
     "All-grey Doodle checks grey belly & gasps (beret pops); only yellow gem stays warm."),
    ("10c", 28.35, "Shot 10c (25.5-29.0 s) - Grey Lens Splat",
     "Doodle glares dead-centre into camera; grey splat sticks 0.4 s & wipes cleanly off."),
    ("11a", 29.76, "Shot 11a (29.0-32.25 s) - Theatre Blackout",
     "Green gem slams beside door -> lit marquee snaps dark L->R into 1.7 s total silence."),
    ("11b", 31.02, "Shot 11b (29.0-32.25 s) - Silent Bellow",
     "Boom roars with shockwaves, flapping headphones & 4 px shake in TOTAL AUDIO SILENCE."),
    ("11c", 31.80, "Shot 11c (29.0-32.25 s) - Lone Cloud Plop",
     "Bewildered cloud drops & PLOPS flat on roof (sole sound); Boom blinks upward."),
    ("12a", 33.10, "Shot 12a (32.25-35.25 s) - Straight Patrol",
     "1.0 s quiet pre-roll: neat hedges & guard-bot completes full straight patrol leg L->R."),
    ("12b", 34.55, "Shot 12b (32.25-35.25 s) - Grim Smirks",
     "Scrambled hedges & spinning bot; Grim holds 0.5 s deadpan & smirks (ear not out yet)."),
    ("12c", 34.86, "Shot 12c (32.25-35.25 s) - Exit & Bunny Ear",
     "After Grim turns right into arch, pink bunny ear peeks on same right side (~0.5 s)."),
    ("13a", 35.60, "Shot 13a (35.25-38.5 s) - Moy Alone Beat",
     "0.75 s alone: small drooping Moy sits beside fallen cloth looking up at empty crown."),
    ("13b", 37.15, "Shot 13b (35.25-38.5 s) - Endless Blueprint",
     "Cog marches in & flicks blueprint streaming endlessly right for 1.0 s past Moy's feet."),
    ("13c", 38.15, "Shot 13c (35.25-38.5 s) - Crown Freeze",
     "Hatch dropped: Cog looks up at empty crown & freezes while paper rolls under cut."),
    ("14",  38.92, "Shot 14 (38.5-40.0 s) - Five Socket Taps",
     "Cog's wrench taps all 5 hollow sockets L->R (R..K pitches) as goggles track & slump."),
    ("15a", 41.22, "Shot 15a (40.0-44.5 s) - Crown & Cloth",
     "Dimmed empty crown kept top-left; Cog exits left; Moy shakes soot off cloth (no tuck)."),
    ("15b", 42.30, "Shot 15b (40.0-44.5 s) - Eye Hold & Bubble",
     "After 0.5 s camera hold, Moy shrugs + 5-gem bubble (R-B-Y-G-K ->) under empty crown."),
    ("15c", 44.05, "Shot 15c (40.0-44.5 s) - Moy Steps Out",
     "Wearing caretaker cloth over shoulder, Moy hops briskly right glancing back warmly."),
    ("16",  46.45, "Shot 16 (44.5-46.75 s+) - Island Hub Map",
     "Centred map: 5 broken zones, R-B-Y-G-K beacons blink, Maze Meadow pulses + Moy pin."),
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
// Guard Finding 8: canonical L->R gem order matches montage & story doc (red, blue, yellow, green, black)
const expectedGems = ["VALLEY", "COVE", "PEAK", "THEATRE", "MEADOW"];
if (GEM_SPECS.map(g => g.name).join(",") !== expectedGems.join(",")) {{
  throw new Error("GEM_SPECS order mismatch: " + GEM_SPECS.map(g => g.name).join(","));
}}
for (const t of times) {{
  // Render contact sheet strictly with labels OFF (default wordless playback, Finding 9)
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
        "32 key frames across 16 shots (46.75 s / 561 fr @ 12 fps, Round 2) - Desk 340x200 at 2x (680x400) - Zero on-frame labels",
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
