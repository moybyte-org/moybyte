#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Nikola Jovicic
"""Moybyte Island's sound, the viewer's against a cart's, as WAV excerpts to listen to side by side.

    python3 tools/island_ab.py OUT                                  # the official cart against the viewer
    python3 tools/island_ab.py OUT --cart A.moy --cart B.moy        # ...against each cart named (its folder's name a tag)

The viewer's mix is MOY_SCENE.renderMix (docs/design/moy_island_look/README.md, "Reviewing the Film") rendered in
headless Chrome (the system's, by Playwright, as tools/web.py drives it); a cart's is its main.lua's CUES fired as
the cart fires them, on the first tick at or after each cue's film ms (its manifest's fps, 30 without one, a
free cart's ticks the display's DISPLAY_HZ), into the host's moy_audio (runtime/host/audio_binding.py: the
boards' libmoy) with its sounds.json and clips. Each excerpt (EXCERPTS) is written as OUT/<excerpt>_<tag>.wav, mono at RATE.
"""

import argparse
import base64
import os
import re
import sys
import wave

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from tools import island_cart  # noqa: E402

RATE = 22050
DISPLAY_HZ = 60
EXCERPTS = (("shot01", 0.0, 12.0), ("shot05_08", 17.75, 12.25))   # (name, film s, length s)
VIEWER = os.path.join(ROOT, "docs", "design", "moy_island_look", "shotA_standalone.html")
CHROME = "/usr/bin/google-chrome"

_MIX = """async (rate) => {
  await window.MOY_SCENE.ready;
  const ch = (await window.MOY_SCENE.renderMix(rate)).getChannelData(0);
  const pcm = new Int16Array(ch.length);
  for (let i = 0; i < ch.length; i++) pcm[i] = Math.max(-32768, Math.min(32767, Math.round(ch[i] * 32767)));
  const u8 = new Uint8Array(pcm.buffer);
  let s = "";
  for (let i = 0; i < u8.length; i += 0x8000) s += String.fromCharCode.apply(null, u8.subarray(i, i + 0x8000));
  return btoa(s);
}"""


def viewer_mix():
    """The viewer's whole mix, signed 16-bit mono PCM at RATE."""
    import pathlib
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
        page = browser.new_page()
        page.goto(pathlib.Path(VIEWER).as_uri())
        page.wait_for_function("window.MOY_SCENE && window.MOY_SCENE.ready")
        data = page.evaluate(_MIX, RATE)
        browser.close()
    return base64.b64decode(data)


def cart_mix(cart):
    """The cart's whole mix, signed 16-bit mono PCM at RATE, its cues fired on its ticks."""
    import json
    from runtime.host import audio_binding
    with open(os.path.join(cart, "manifest.json"), encoding="utf-8") as f:
        fps = json.load(f).get("fps", 30)
    hz = fps if isinstance(fps, int) else DISPLAY_HZ
    with open(os.path.join(cart, "main.lua"), encoding="utf-8") as f:
        lua = f.read()
    body = lua[lua.index("local CUES = {"):]
    nums = [int(x) for x in re.findall(r"-?\d+", body[:body.index("}")])]
    cues = [nums[i:i + 5] for i in range(0, len(nums), 5)]          # ms, sound, channel, offset, length
    m = audio_binding.get()
    if m is None:
        sys.exit("no moy_audio on this host (it needs a C compiler)")
    m.set_rate(RATE)
    m.volume(7)
    with open(os.path.join(cart, "sounds.json"), encoding="utf-8") as f:
        h = m.open(1, f.read())
    for name in os.listdir(cart):
        if name.endswith(".pcm"):
            with open(os.path.join(cart, name), "rb") as f:
                m.clip(h, name, f.read())
    m.focus(h)
    out, buf, done, k, i = bytearray(), bytearray(2 * 4096), 0, 0, 0
    end = cues[-1][0] / 1000 + 3.0
    while k / hz < end:
        while i < len(cues) and cues[i][0] <= 1000 * k / hz:
            ms, n, chan, offset, length = cues[i]
            if n < 0:
                m.stop(h, -1)
            else:
                m.sfx(h, n, chan, offset, length)
            i += 1
        k += 1
        want = k * RATE // hz - done
        while want > 0:
            got = m.render(buf, min(want, 4096))
            out += buf[:2 * got]
            want -= got
            done += got
    m.close(h)
    return bytes(out)


def write(path, pcm):
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm)


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("out", help="the folder the excerpts go into")
    ap.add_argument("--cart", action="append", default=[], help="a cart folder (repeatable; default: the official)")
    args = ap.parse_args(argv)
    os.makedirs(args.out, exist_ok=True)
    mixes = [("html", viewer_mix())]
    for cart in args.cart or [island_cart.CART]:
        tag = "cart" if not args.cart else os.path.basename(os.path.normpath(cart)).replace(".moy", "")
        mixes.append((tag, cart_mix(cart)))
    for name, at, length in EXCERPTS:
        for tag, pcm in mixes:
            a = 2 * int(at * RATE)
            path = os.path.join(args.out, "%s_%s.wav" % (name, tag))
            write(path, pcm[a:a + 2 * int(length * RATE)])
            print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
