# Moybyte Island: the viewer's sound against the cart's

Two excerpts of the film's sound, each three ways, to listen to side by side:

| excerpt | film time | what happens |
|---|---|---|
| `shot01_*.wav` | 0.00–12.00 s | Shot 01: Zip across the island, the cartridge, the screen coming on, the boot chime; Shot 02's game on the glass |
| `shot05_08_*.wav` | 17.75–30.00 s | Shots 05–08: the button mash, the burst, the five gem trails, Brick Valley |

- `*_html.wav` is the viewer's mix (`docs/design/moy_island_look/index.html`, `MOY_SCENE.renderMix`), rendered by Chrome's WebAudio.
- `*_cart_before.wav` is the cart before its phrases shared the bank's sounds (version 6 of `system_carts/moybyte.moybyte_island.moy`): each phrase a sound of its own, so the bank held the whole film only at coarse steps, and a click lasted a step.
- `*_cart_after.wav` is the cart as it is: its cues played on the host's `moy_audio`, the boards' libmoy, on its ticks.

`tools/island_ab.py` writes them (its docstring says how); `tools/island_sound.py` is how the viewer's voices become the cart's bank.
