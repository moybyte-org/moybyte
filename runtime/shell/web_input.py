"""Browser input decode: the batch a browser event stream ships becomes
console input.

Transport-shaped, not raster-shaped: both the wasm head and the plan's 3.4
sync/controller RPC speak this same `{"events":[...]}` format, so the decode
is its own module with no draw path beside it.

The edge cases it carries: the hover-without-button rule and the held-key
latch that stops browser autorepeat flapping key() at 60fps. Backspace is a
plain typed 0x08; the console's key is the `super` event.
"""

import json
from array import array

import moy_input
from moy_input import InputTable
from ticks import _ticks_ms

# The console's button set, as the wire names them: the board's table, all
# sixteen, since a gamepad held at the page presses X, Y, Select and Start
# as a board's does.
BUTTON_NAMES = InputTable.BUTTONS
# The input source a page's on-screen gamepad writes (a hold's "src"); every
# other hold is the page keyboard's, the table's "local".
PAD_SOURCE = "pad"
# The source a gamepad held at the browser writes (the Gamepad API): it is
# an input while one is connected (the `gamepad` event).
GAMEPAD_SOURCE = "gamepad"
PAD_SOURCES = (PAD_SOURCE, GAMEPAD_SOURCE)


def apply_ws_text(payload, apply):
    """Decode one inbound WS text payload ({"events":[...]}) and feed the event list
    to `apply` -- the ONE input-decode path every WS consumer shares (the wasm
    head's worker pump today; the 3.4 controller role rides the same format), so
    the wire can't drift. A malformed message just yields no input (never raises)."""
    try:
        data = payload.decode("utf-8") if isinstance(payload, (bytes, bytearray)) else payload
        obj = json.loads(data)
        events = obj.get("events", []) if isinstance(obj, dict) else obj
        if isinstance(events, list):
            apply(events)
    except Exception:  # noqa: BLE001 -- a bad message just yields no input
        pass


def frame_cut(events):
    """How many of `events`, in order, one frame takes. The pointer is read
    once a frame, so a frame takes at most one change of it: a press, the
    held pointer's moves, or the release. A slow frame lets a whole gesture
    reach the next one in one batch, and taking it whole would lose what
    lies between -- a double click's second press merges into the first, a
    drag's last place is never seen held -- so the frame stops before a
    second press, before a move after its press (the press keeps its own
    place), and before a release after a move; the rest waits for the next
    frame. A press and its release together stay one frame: a click. A held
    button is a level the frame reads, so the frame also stops before a
    button's release whose press it took: the press is seen. A contact
    (`tdown`) is a level too, and may be the pointer (PageContacts): the
    frame stops before the move of one it saw press, and before the lift
    of one it saw press or move, so a quick tap of a second finger is held
    for a frame and a finger's press and last place are each seen."""
    pressed = moved = False
    downs = None
    touched = None
    slid = None
    i = 0
    for ev in events:
        t = ev.get("type") if isinstance(ev, dict) else None
        if t == "down":
            if pressed:
                return i
            pressed = True
        elif t == "move":
            if pressed:
                return i
            moved = True
        elif t == "up" and moved:
            return i
        elif t == "hold":
            k = (ev.get("name"), ev.get("src"))
            if ev.get("down"):
                downs = [k] if downs is None else downs + [k]
            elif downs is not None and k in downs:
                return i
        elif t == "tdown":
            touched = [ev.get("id")] if touched is None else touched + [ev.get("id")]
        elif t == "tmove":
            if touched is not None and ev.get("id") in touched:
                return i
            slid = [ev.get("id")] if slid is None else slid + [ev.get("id")]
        elif t == "tup" and ((touched is not None and ev.get("id") in touched)
                             or (slid is not None and ev.get("id") in slid)):
            return i
        i += 1
    return i


class PageContacts:
    """The page's touch and pen pointers on the canvas as the contact set of
    the page's own source (moy_input.h, CONTACTS), and how many the page
    reads at once (`max`, what a cart's `needs` is held to:
    player_fit.touches). Each pointer the page names by its pointerId is a
    contact from its `tdown` to its `tup`, in the glass coordinates the
    page's `down` speaks, with its size ("s", CSS px) and whether it is a
    pen. Every change is a report to the C set (moy_touch.h, THE PAGE), so
    palm rejection is a board's rules: a rejected contact is no contact and
    never the pointer. The set's primary is the pointer, touch(0), as a
    board's touch driver makes it (`heard`'s answer), and the others are
    the cart's touch(1)..touch(4), each in the lowest free slot from press
    to lift (moy_input.h, CART SLOTS). Past the table's cap a pointer is no
    contact to its lift. The set is written whole on every change; nothing
    is written for a frame with none."""

    def __init__(self, source, max):
        self._src = source
        self.max = max
        self._st = array("i", [0] * (moy_input.TOUCH_PAGE_BYTES // 4))
        moy_input.touch_page_init(self._st)
        self._rows = array("i", [0] * (moy_input.CONTACTS * moy_input.TOUCH_PAGE_ROW))
        self._out = array("i", [0] * (moy_input.CONTACTS * 4))
        self._held = []         # [pointerId, x, y, size, pen, row id], press order
        self._ptr = 0           # the contact id the pointer is, 0 none
        self._at = (0, 0)

    def heard(self, ev):
        """One `tdown`, `tmove` or `tup` from the page; what it does to the
        pointer: None nothing, False a release, else (x, y, press)."""
        t = ev.get("type")
        pid = ev.get("id")
        held = self._held
        at = None
        for row in held:
            if row[0] == pid:
                at = row
                break
        if t == "tdown":
            if at is not None or len(held) >= moy_input.CONTACTS:
                return None
            ids = [r[5] for r in held]
            rid = 0
            while rid in ids:
                rid += 1
            held.append([pid, int(ev.get("x", 0)), int(ev.get("y", 0)), int(ev.get("s", 0)),
                         1 if ev.get("pen") else 0, rid])
        elif at is None:
            return None
        elif t == "tmove":
            at[1] = int(ev.get("x", 0))
            at[2] = int(ev.get("y", 0))
            at[3] = int(ev.get("s", at[3]))
        elif t == "tup":
            held.remove(at)
        else:
            return None
        rows = self._rows
        w = moy_input.TOUCH_PAGE_ROW
        for i, r in enumerate(held):
            rows[i * w] = r[5]
            rows[i * w + 1] = r[1]
            rows[i * w + 2] = r[2]
            rows[i * w + 3] = r[3]
            rows[i * w + 4] = r[4]
        out = self._out
        n = moy_input.touch_page(self._st, rows, len(held), out, _ticks_ms() & 0x3FFFFFFF)
        got = []
        ptr = None
        for i in range(max(n, 0)):
            c = (out[i * 4], out[i * 4 + 1], out[i * 4 + 2], out[i * 4 + 3])
            got.append(c)
            if c[3] & moy_input.C_PRIMARY:
                ptr = c
        self._src.contacts(got)
        if ptr is None:
            was = self._ptr
            self._ptr = 0
            return False if was else None
        press = ptr[2] != self._ptr
        if not press and self._at == (ptr[0], ptr[1]):
            return None
        self._ptr = ptr[2]
        self._at = (ptr[0], ptr[1])
        return (ptr[0], ptr[1], press)


def apply_events(events, input, pointer, on_press=None, on_pan=None,
                 on_key=None, on_esc=None, on_hold=None, on_key_hold=None,
                 on_super=None, on_full=None, on_key_down=None, on_key_up=None,
                 on_mods=None, on_wheel=None, on_middle=None, on_secondary=None, on_gamepad=None,
                 on_paste=None, on_glass=None, on_page=None, on_touch=None):
    """Inject a batch of browser events into an InputState + Pointer. Each event is fully
    guarded (a malformed one is skipped, never raised) so a buggy client can't crash the loop.

      {"type":"down","x":..,"y":..}  -> pointer tap (place + click + down)
      {"type":"move","x":..,"y":..}  -> pointer drag (place, down, no tap)
      {"type":"up"}                  -> release (pointer up)
      {"type":"tdown","id":..,"x":..,"y":..,"s":..,"mods":..} -> a touch
                                        pointer down on the canvas, by its
                                        pointerId, "s" its size in CSS px
                                        (0 none), "pen" 1 for a pen's
      {"type":"tmove","id":..,"x":..,"y":..,"s":..} -> ...moved, and
      {"type":"tup","id":..}         -> ...lifted or cancelled (on_touch:
                                        PageContacts.heard, whose primary
                                        is the pointer, as down/move/up)
      {"type":"pan","dx":..,"dy":..} -> trackball nudge (on_pan)
      {"type":"press","name":..}     -> one-shot button press (on_press)
      {"type":"hold","name":..,"down":bool} -> held button (on_hold, else input.set_button)
      {"type":"hold",...,"src":"pad"} -> the same from the page's on-screen
                                        gamepad, written to the "pad" source;
                                        "src":"gamepad" from a gamepad held at
                                        the browser, to that source
      {"type":"kd","code":..,"mods":..} -> a desk keyboard's key down: its
                                        code and modifiers (on_key_down)
      {"type":"kd",...,"rep":1}      -> the browser's repeat of a key held
                                        (on_key_down's `repeat`)
      {"type":"ku","code":..,"mods":..} -> ...and up (on_key_up)
      {"type":"mods","mods":..}      -> the modifiers it holds now (on_mods)
      {"type":"mods",...,"lost":1}   -> ...let go as the page lost the
                                        keyboard (on_mods' `tap` False)
      {"type":"wheel","dx":..,"dy":..,"mods":..} -> wheel notches (on_wheel)
      {"type":"mdown"|"mup","x":..,"y":..} -> the middle button (on_middle)
      {"type":"rdown"|"rup","x":..,"y":..} -> the right button (on_secondary)
      a "down" with "mods" says the modifiers held as it went down
      {"type":"key","code":<ascii>}  -> typed key (on_key)
      {"type":"key",...,"src":"gamepad"} -> a key the pad presses (its
                                        shoulders' Q and E) into that source,
                                        Ctrl+PgUp or Ctrl+PgDn while a field
                                        takes text (`pad_tab_key`); none while
                                        a game owns the keys
      {"type":"gamepad","on":bool}   -> a gamepad connected, or the last one
                                        gone (on_gamepad)
      {"type":"esc"}                 -> Esc (on_esc): a menu closes, a page
                                        steps back, a fullscreen game pauses
      {"type":"full"}                -> F11 (on_full): a desk window full
                                        screen, and back
      {"type":"super"}               -> the system key (on_super): the system
                                        menu, or the pause menu in play
      {"type":"glass","w","h","zoom","zooms"} -> the page's viewport moved
                                        (on_glass): the glass resized, the
                                        UI scale and the ones it offers
      {"type":"page",..}             -> the page's word (on_page): full
                                        screen, where it keeps the carts,
                                        what it has to say (page_link.py)
      {"type":"paste","text":..}     -> the browser's clipboard pasted
                                        (on_paste): the text whole; with no
                                        text, the console's own Paste
    """
    for ev in events:
        try:
            t = ev.get("type")
            if t == "down":
                if isinstance(ev.get("mods"), int) and on_mods is not None:
                    on_mods(ev["mods"] & 0xFF)
                pointer.place(int(ev.get("x", 0)), int(ev.get("y", 0)))
                pointer.down = True
                pointer.click = True
            elif t == "move":
                pointer.place(int(ev.get("x", 0)), int(ev.get("y", 0)))
                pointer.down = True
            elif t == "hover":
                # POINTER POSITION WITHOUT A BUTTON: the shell has real hover
                # feedback (the desk icon highlight `_lhover`, the cards grid's
                # msel), so a browser mouse reports its position between
                # clicks too, as ConsoleDriver.hover does for the sim.
                # Deliberately NOT "move": that one asserts `down`, which would
                # fake a drag out of an idle mouse (drag-scrolling grids, moving
                # windows).
                pointer.place(int(ev.get("x", 0)), int(ev.get("y", 0)))
                pointer.hovers = True   # a browser mouse has a position always
            elif t == "up":
                pointer.down = False
            elif t == "tdown" or t == "tmove" or t == "tup":
                step = on_touch(ev) if on_touch is not None else None
                if step is False:
                    pointer.down = False
                elif step is not None:
                    if (step[2] and t == "tdown" and isinstance(ev.get("mods"), int)
                            and on_mods is not None):
                        on_mods(ev["mods"] & 0xFF)
                    pointer.place(step[0], step[1])
                    pointer.down = True
                    if step[2]:
                        pointer.click = True
            elif t == "pan":
                if on_pan is not None:
                    on_pan(int(ev.get("dx", 0)), int(ev.get("dy", 0)))
            elif t == "press":
                name = ev.get("name")
                if name in BUTTON_NAMES and on_press is not None:
                    on_press(name)
            elif t == "hold":
                name = ev.get("name")
                if name in BUTTON_NAMES:
                    # Route to on_hold when wired (the device's keyboard.poll clears buttons,
                    # so a hold must be re-asserted AFTER the poll); else a direct set.
                    # A hold from a gamepad names its source, so the pad,
                    # not the keyboard, becomes the input in use.
                    down = bool(ev.get("down"))
                    src = ev.get("src")
                    src = src if src in PAD_SOURCES else None
                    if on_hold is not None:
                        if src is None:
                            on_hold(name, down)
                        else:
                            on_hold(name, down, src)
                    elif src is not None and hasattr(input, "source"):
                        input.source(src).set_button(name, down)
                    else:
                        input.set_button(name, down)
            elif t == "key":
                code = ev.get("code")
                src = ev.get("src")
                if not (isinstance(code, int) and 0 <= code <= 0xFF):
                    pass
                elif src in PAD_SOURCES:
                    if not getattr(input, "cart_keys", False):
                        input.source(src).key(pad_tab_key(code, getattr(input, "text_mode", False)))
                elif on_key is not None:
                    on_key(code)
            elif t == "gamepad":
                if on_gamepad is not None:
                    on_gamepad(bool(ev.get("on")))
            elif t == "kd" or t == "ku":
                code = ev.get("code")
                mods = ev.get("mods", 0)
                fn = on_key_down if t == "kd" else on_key_up
                if (isinstance(code, int) and 0 < code <= 0xFFFF and isinstance(mods, int)
                        and fn is not None):
                    if t == "kd" and ev.get("rep"):
                        fn(code, mods & 0xFF, True)
                    else:
                        fn(code, mods & 0xFF)
            elif t == "wheel":
                if on_wheel is not None:
                    on_wheel(int(ev.get("dx", 0)), int(ev.get("dy", 0)),
                             int(ev.get("mods", 0)) & 0xFF)
            elif t == "mdown" or t == "mup":
                if on_middle is not None:
                    on_middle(int(ev.get("x", 0)), int(ev.get("y", 0)), t == "mdown")
            elif t == "rdown" or t == "rup":
                if on_secondary is not None:
                    on_secondary(int(ev.get("x", 0)), int(ev.get("y", 0)), t == "rdown")
            elif t == "mods":
                mods = ev.get("mods", 0)
                if isinstance(mods, int) and on_mods is not None:
                    if ev.get("lost"):
                        on_mods(mods & 0xFF, False)
                    else:
                        on_mods(mods & 0xFF)
            elif t == "khold":
                # A physically HELD printable key (browser keydown/keyup edges):
                # outside text mode the driver latches it so key() streams every
                # frame, matching the device raw matrix -- browser autorepeat is
                # ~30Hz and made key() flap code/0/code at 60fps. Text mode
                # ignores the down (typing is the queued-byte path) but always
                # takes the release, so leaving text mode can't strand a latch.
                down = bool(ev.get("down"))
                if down and getattr(input, "text_mode", False):
                    pass
                elif on_key_hold is not None:
                    on_key_hold(ev.get("code"), down)
            elif t == "esc":
                if on_esc is not None:
                    on_esc()
            elif t == "super":
                if on_super is not None:
                    on_super()
            elif t == "full":
                if on_full is not None:
                    on_full()
            elif t == "glass":
                if on_glass is not None:
                    on_glass(int(ev["w"]), int(ev["h"]), int(ev.get("zoom", 1)),
                             ev.get("zooms") or (1,))
            elif t == "page":
                if on_page is not None:
                    on_page(ev)
            elif t == "paste":
                text = ev.get("text", "")
                if isinstance(text, str) and on_paste is not None:
                    on_paste(text)
        except Exception:  # noqa: BLE001 -- one bad event must not drop the batch
            pass


def pad_tab_key(code, text):
    """The key a pad's shoulder presses for `code` (Q or E, which the page
    sends): those, or where a text field has the keys and they would type,
    Ctrl+PgUp or Ctrl+PgDn, which step tabs there too (THE PAD's
    MOY_INPUT_TAB_KEY, native/moy_input/moy_input.h)."""
    if not text or code not in (0x71, 0x65):
        return code
    return (moy_input.KEY_PGUP if code == 0x71 else moy_input.KEY_PGUP + 1) | (
        moy_input.CTRL << moy_input.MODS_AT)


def effective_input_kinds(ws):
    """The manifest input hint (#42 Thread 3), but only while the RUNNING cart
    actually owns the keyboard (wm.keys_to_cart: fullscreen play / the focused
    game window). Any system surface -- Editor, launcher, Settings -- needs
    the FULL control set: the Code tab is exactly where the phone's soft-
    keyboard summon matters, and gating it by the open cart's hint hid the
    ⌨ button the moment a buttons-only game was opened for CHANGE. Shared by
    both web transports so host and device can't drift."""
    try:
        if ws is not None and ws.wm.keys_to_cart():
            cart = getattr(ws, "cart", None)
            return cart.get("input") if cart else None
    except Exception:  # noqa: BLE001 -- a hint failure just shows every control
        pass
    return None