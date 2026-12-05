#!/usr/bin/env python3
"""Render 10 storyboard PNGs at 320x240 and assemble contact_sheet.png via Playwright + Pillow."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[4]
OUT_DIR = ROOT / "docs/history/moy_island_cold_open_2026-12-03"
INDEX_URL = (OUT_DIR / "index.html").as_uri()
CHAR_URL = (ROOT / "docs/design/moy_island_characters/index.html").as_uri()


def render_panels():
    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path="/usr/bin/google-chrome")
        # 1. Capture 10 panels at exact 320x240
        page = browser.new_page(viewport={"width": 320, "height": 240}, device_scale_factor=1)
        page.on("pageerror", lambda e: errors.append(f"panel pageerror: {e}"))
        page.on(
            "console",
            lambda m: errors.append(f"panel console.{m.type}: {m.text}")
            if m.type == "error"
            else None,
        )
        for i in range(1, 11):
            page.goto(f"{INDEX_URL}?hud=1&panel={i}", wait_until="load")
            page.wait_for_timeout(40)
            out_png = OUT_DIR / f"panel_{i:02d}.png"
            page.screenshot(
                path=str(out_png), clip={"x": 0, "y": 0, "width": 320, "height": 240}
            )
            im = Image.open(out_png)
            assert im.size == (320, 240), f"{out_png} wrong size {im.size}"
            print(f"Captured {out_png.name} {im.size}")

        # 2. Smoke-test interactive animatic controls (play/pause, scrub, exit)
        page2 = browser.new_page(viewport={"width": 1000, "height": 820}, device_scale_factor=1)
        page2.on("pageerror", lambda e: errors.append(f"animatic pageerror: {e}"))
        page2.on(
            "console",
            lambda m: errors.append(f"animatic console.{m.type}: {m.text}")
            if m.type == "error"
            else None,
        )
        page2.goto(INDEX_URL, wait_until="load")
        page2.wait_for_timeout(150)
        page2.click("#btn-play")  # pause
        page2.fill("#scrubber", "16.9")
        page2.dispatch_event("#scrubber", "input")
        shot_txt = page2.text_content("#shot-readout")
        assert "05" in shot_txt, f"Expected shot 05 after scrub, got {shot_txt}"
        page2.click("#btn-exit")
        assert page2.locator("#exit-overlay.visible").count() == 1, "Exit overlay did not open"
        page2.click("#btn-replay")
        assert (
            page2.locator("#exit-overlay.visible").count() == 0
        ), "Replay did not close exit overlay"
        print("Animatic interactive controls verified OK")

        # 3. Smoke-test character sheet blink fix
        page3 = browser.new_page(viewport={"width": 1000, "height": 820}, device_scale_factor=1)
        page3.on("pageerror", lambda e: errors.append(f"chars pageerror: {e}"))
        page3.on(
            "console",
            lambda m: errors.append(f"chars console.{m.type}: {m.text}")
            if m.type == "error"
            else None,
        )
        page3.goto(CHAR_URL, wait_until="load")
        page3.wait_for_timeout(200)
        print("Character sheet loaded OK")

        browser.close()

    if errors:
        raise RuntimeError("Browser errors:\n" + "\n".join(errors))


def build_contact_sheet():
    cols, rows = 2, 5
    pw, ph = 320, 240
    pad = 14
    header_h = 46
    w = pad + cols * (pw + pad)
    h = header_h + pad + rows * (ph + pad)

    sheet = Image.new("RGB", (w, h), (18, 21, 32))
    draw = ImageDraw.Draw(sheet)
    try:
        font_title = ImageFont.truetype(
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf", 15
        )
        font_sub = ImageFont.truetype(
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", 10
        )
    except Exception:
        font_title = ImageFont.load_default()
        font_sub = ImageFont.load_default()

    draw.rectangle([0, 0, w, header_h], fill=(27, 32, 48))
    draw.line([0, header_h, w, header_h], fill=(46, 54, 80), width=2)
    draw.text(
        (pad, 8),
        "MOY ISLAND — COLD OPEN STORYBOARD (10 PANELS · 40.0s)",
        fill=(255, 236, 39),
        font=font_title,
    )
    draw.text(
        (pad, 28),
        "Native 320x240 T-Deck framing · MOY64 palette · Approved SVG cutout rigs · Caption-only sound",
        fill=(175, 182, 199),
        font=font_sub,
    )

    for idx in range(10):
        r, c = divmod(idx, cols)
        x = pad + c * (pw + pad)
        y = header_h + pad + r * (ph + pad)
        panel = Image.open(OUT_DIR / f"panel_{idx + 1:02d}.png").convert("RGB")
        draw.rectangle([x - 2, y - 2, x + pw + 1, y + ph + 1], outline=(88, 93, 107), width=2)
        sheet.paste(panel, (x, y))

    out_sheet = OUT_DIR / "contact_sheet.png"
    sheet.save(out_sheet, optimize=True)
    print(f"Wrote {out_sheet.name} {sheet.size}")


if __name__ == "__main__":
    render_panels()
    build_contact_sheet()
