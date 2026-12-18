# Cheat sheets

One-page visual reference cards for the **Look up** shelf (runtime/apps/handbook_app.py
shows them; tools/handbook_build.py freezes them). Each card is short, scannable,
and links straight to the verb pages and tutorials.

## 64 Colours
<!-- id=cheat.colours -->

### The MOY64 palette
<!-- canvas=palette -->
Every colour on Moybyte has a number from 0 to 63. Pass that number to [cls](#v.cls), [rect](#v.rect), [circ](#v.circ), or [print](#v.print). Colour 0 is black and is also the usual see-through colour for [spr](#v.spr).

### Handy colour picks
{cheat:palette} You can also ask for a colour by name with [col](#v.col).

## Keys and Buttons
<!-- id=cheat.keys -->

### Game button names
Use [btn](#v.btn) while a button is held and [btnp](#v.btnp) for a single press. The six game buttons are {cheat:buttons}.

```python picture
def _draw():
    cls(1)
    print("btn('left')  btn('right')", 8, 24, 7)
    print("btn('up')    btn('down')", 8, 40, 7)
    print("btnp('a')    btnp('b')", 8, 64, 10)
```

### Console shortcuts
See [Shortcuts](#shortcuts) for this console's shortcuts.

## Screen and Tiles
<!-- id=cheat.grid -->

### Pixel coordinates
<!-- canvas=grid -->
(0, 0) is the top-left corner of the screen. x grows to the right up to W - 1, and y grows down to H - 1. A standard game screen is 320 by 240 pixels (40 by 30 tiles of 8 by 8 pixels). See [W](#v.W) and [map](#v.map).

### Sprite sheet and tiles
Sprites are 8 by 8 pixels each. Sprite 0 is left empty so map cells with 0 mean open space. Use [spr](#v.spr) to draw one tile, [sspr](#v.sspr) to stretch or crop any rectangle, and [mget](#v.mget) / [fget](#v.fget) to read map tiles and solid flags.

## Blocks Map
<!-- id=cheat.blocks -->

### From Blocks to Python
Every block in the *Blocks* tab matches a Python verb:

{cheat:blocks}

See [Make it move](#move) for a side-by-side Blocks and Python example.
