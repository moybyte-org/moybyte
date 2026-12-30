# Map (grep -n a name to jump there):
#   Layer            the protocol a surface answers: draw, keys, pointer, its menu, back
#   Layer.context    a right click or a long press: the menu of what is under it
#   AppLayer         a registered app's surface
#   _PlayerLayer     the running cart, a game or an app's pages
#   _MapLayer        the Editor's Map tab
#   _SceneLayer      the Editor's Scene tab
#   _SysMenuLayer    the one modal panel a bar widget or a context menu opens
"""The console's Layer protocol + the self-contained surface adapters, extracted
from Workstation (runtime/shell/console.py) -- docs/history/shell_layers_refactor_v1.md.

`Workstation` is the compositor/router over a z-ordered stack of Layers; this
module holds the shell-side building blocks that are NOT the router itself:

  * `Layer`      -- the uniform surface interface (id / domain / draw / handle_input
                    / handle_pointer) and the input protocol the console's input
                    policy asks of whatever holds the keys (runtime/shell/input_policy.py).
  * `_LegacyLayer` -- a Layer whose facets call injected callables: the permanent
                    home of the four draw-only overlays (splash / toast / notice /
                    cursor), which have no state worth a class of their own.
  * The Phase-1 adapters -- `_BlocksLayer` / `_UpdateLayer` / `_MapLayer` /
                    `_MusicLayer` / `_PerfLayer` / `_SysMenuLayer` / `_PauseLayer` /
                    `_ConfirmLayer` / `_AboutLayer` -- real Layer types for the
                    surfaces that were already their own objects (block_ui /
                    update_ui / map_ui / music_ui / perf_ui / menu_ui / pause /
                    confirm / about).

Every class here references ONLY its `self.ws` back-ref (and, for `_LegacyLayer`,
injected callables) -- no console module-level constants or
NAMES -- so this file is a leaf over the toolkit's engine: console.py imports
it, it imports nothing back (no circular import), and both the host and the
device freeze the identical source (build.sh stages it into modules/ like the
editor cores).
"""

import ui_draw as _ui_draw


def _strip_tap(ws):
    """A modal's pointer: the game pointer's tap and hold cleared, so a
    cart under it never sees the press. A pointer with neither stays the
    object it is: the router keeps its idle publish from frame to frame,
    and a new tuple there would make it publish afresh every frame. A console
    with keys alone has published none."""
    gp = getattr(ws.input, "game_pointer", None)
    if gp is not None and (gp[2] or (len(gp) > 3 and gp[3])):
        ws.input.game_pointer = (gp[0], gp[1], False, False)


class Layer:
    """One composited surface of the console (docs/history/shell_layers_refactor_v1.md): it
    owns its own pixels, input, state, and constants, and plugs into Workstation's
    z-ordered layer stack. `Workstation` is the compositor/router over the stack; a
    Layer is a consumer of the shared draw toolkit (`_glyph`/`_icon`/`_btn`/...) and
    lifecycle verbs (`go_home`/`open`/...) reached through its `self.ws` back-ref.

      id      -- stable router key ("launcher", "cards", "code", "bar", ...).
      domain  -- "system" (drawn straight on the reflowed sys_canvas) or "game"
                 (drawn on the fixed 320x240 game canvas, composited into the system
                 canvas as one viewport, #39). The router owns the single composite.

    handle_input / handle_pointer return a *handled* bool so the router can stop at
    the top-most layer that claims the event (overlay > content > chrome).

    The INPUT PROTOCOL is what the console's input policy asks of the surface
    that holds the keys (runtime/shell/input_policy.py), each verb defaulted
    here: `ui_host` (the AppHost its pages draw through, which answers the
    toolkit's half: a field's open edit types, back cancels it and
    dismisses a popover), `typing`, `back` and `has_page` (its own
    page step, after the toolkit's), `paste` (a paste from outside the
    console taken whole), `close` (leaving it, by any route),
    `page_title`, `ball_steps`, `step_tab` (Q and E: its tabs) and `context`
    and `context_menu` (a right click's menu of what is under it).
    `OWN_QE`:
    Q and E are keys of its own (the sprite tab's sprites), so they step no
    Editor tab there. `B_BACK`: its B is the host's back, as
    every app's is; a surface whose B is a button of its own leaves it
    False. `ESC_LEAVES`: Esc on its first page leaves it. `KEYS_IDLE`: a
    frame of no key input after another (a finger's drag is its
    `handle_pointer`'s) does nothing in its `handle_input` (which answers
    True to it), so a window's route hands it none
    (`WindowRoute._keys_idle`); a surface whose `handle_input` also asks
    whether its page is still moving leaves it False.

    The FRAME PROTOCOL is what the console's frame asks of a surface,
    whichever it is, so no surface is named there: `moved` (it changed on
    its own since it drew, and draws again), `ON_WALLPAPER` (it shows the
    live wallpaper behind it, whose animation keeps frames coming), `BAR`
    (the strip the bar's keys walk while a registered app is on top: the
    host's "app" strip, its own, or None for none), `CLOCK` (the glass may
    show the time over it, so a minute turning draws: False for a surface
    whose page is all the glass holds), `TITLE_BAR` (on the
    desk its bar is its window's title strip, lent no band), `leave` (its own way
    back past its first page, else the host's) and `blur` (the keys went
    to another surface)."""

    id = "layer"
    domain = "system"
    B_BACK = False
    ESC_LEAVES = True
    KEYS_IDLE = False
    ON_WALLPAPER = False
    TITLE_BAR = False
    OWN_QE = False
    BAR = "app"
    CLOCK = True

    def unsaved(self):
        """Whether an edit here waits for its save: a page asks before its
        tab closes over one (`Workstation.unsaved`)."""
        return False

    def keep(self):
        """Write what this surface holds unsaved now and stay open: False when
        its storage refused it (docs/app_api_v1.md)."""
        return True

    def __init__(self, ws):
        self.ws = ws

    def visible(self):
        return True

    def draw(self, dt):
        pass

    def handle_input(self, i):
        return False

    def handle_pointer(self, px, py, click):
        return False

    def ui_host(self):
        """The AppHost the surface's page draws through, or None."""
        return None

    def page_host(self):
        """The AppHost whose frame holds the surface's page: what names its
        bar (`page_ctx`) and the field it types into (`typing`, `cancel`).
        Its `ui_host()` by default; a uitree App answers its engine's, whose
        Back stays the engine's own (`ui_host` is what the input policy's
        Back steps the toolkit of)."""
        return self.ui_host()

    def page_ctx(self):
        """The ui context whose top page names the surface's bar, or None."""
        h = self.page_host()
        return None if h is None else h.ctx

    def takes_char(self, ch):
        """Whether a key typing byte `ch` is the surface's own outside text:
        an action of its page names it (`chars=`). The T-Deck's Backspace
        is back wherever no text is typed but on a surface that takes it
        (`InputRouter._backspace`): Calc's digit delete."""
        return False

    def typing(self):
        """Whether the surface takes typed bytes: by default, a field focused
        on its page (`ui_draw.app_typing`)."""
        h = self.page_host()
        return h is not None and _ui_draw.app_typing(h.ctx)

    def back(self):
        """One page of the surface back, after the toolkit's step (a field's
        edit, a popover): True where it took it, False on its first page,
        where the host leaves it."""
        return False

    def has_page(self):
        """Whether a page of its own is open, which `back` steps out of."""
        return False

    def dismiss(self):
        """Esc in a text of its own (docs/history/input_review_2026-12.md §5.1 rule
        4): drop the selection, else the text's focus, and keep what was
        typed. True where it dropped one; False where nothing is focused,
        and Esc is back (`InputPolicy.typed_escape`)."""
        return False

    def back_offered(self):
        """Whether its `back` has a step to take though no page of its own
        shows (an app's declared back: Notes' open note): Esc on a text
        surface takes it (`InputPolicy.typed_escape`)."""
        return False

    def paste(self, text):
        """A paste from outside the console (a browser page's clipboard),
        taken whole: True where the surface typed it. By default False, and
        the host presses the console's Paste, which a field and an editor
        take from the clipboard."""
        return False

    def close(self):
        """Leaving the surface, by any route: what it holds is written.
        Change-gated and cheap (#154)."""

    def page_title(self):
        """The open page's name, after the back chevron; None: the surface's."""
        return None

    def ball_steps(self):
        """Whether the trackball steps the surface as W A S D do."""
        return True

    def step_tab(self, d):
        """The next (`d` 1) or the previous (-1) of its own tabs, for Q and
        E (`InputPolicy.tab_step`): True where it has tabs of its own."""
        return False

    def context(self, x, y):
        """A secondary press at (x, y), in the coordinates its pointer
        takes (a mouse's right button or a finger's long press,
        `InputPolicy.context`): the menu of
        what is there. By default its page's stop there takes focus (a
        list's row or a grid's card under it current), activating nothing,
        and the host opens its `context_menu` at the frame's tail, once the frame
        made that row current. True where it took the press."""
        h = self.page_host()
        if h is None or not _ui_draw.focus_at(h.ctx, x, y):
            return False
        h.owed = True
        return True

    def context_menu(self):
        """The menu of what has focus, a press held on it (a long press's)
        ending untapped where one opened: True where one opened."""
        return False

    def ball_click(self):
        """The trackball pressed on a surface whose caret takes its roll
        (`InputRouter.ball`): True where the surface took the press, else
        it is the pointer's."""
        return False

    def pad_roles(self):
        """What only a pad's X and Y (as its band names them) or its
        shoulders reach on it now: ((words, run), ...), `run` doing what
        the button does. The system menu offers each as a row, so the
        minimum controller (the d-pad, A, B and Start) reaches them too
        (#275)."""
        return ()

    def moved(self):
        """Whether what it shows moved on its own since it drew (an async
        state it follows): the frame draws it again with nothing dirty."""
        return False

    def leave(self):
        """Leave it past its first page by its own way back: True where it
        has one, False for the host's (the caller, the Editor's home)."""
        return False

    def blur(self):
        """The keys went to another surface: what is typed is kept."""

    def holds_work(self):
        """Whether the app has work going that outlives its screen (a
        stream playing, a session kept): an app that holds none is let go
        once nothing shows it (`Spine.release_closed`)."""
        return False

    def release(self):
        """It is let go (`Spine.release_closed`): what outside it refers
        back to it lets go of it, so nothing keeps it."""

    def put_away(self):
        """Nothing shows it now, and it stays built (an app with a declared
        service, `Spine.release_closed`): what only a visit reads goes."""


class AppLayer(Layer):
    """A registered app's surface (docs/app_api_v1.md): its pages draw through
    the AppHost its context lends (`ctx.ui`, held as `_ui`), and B is its
    back. `BACK_MINIMISES`: a back on its first page minimises it on the
    desk."""

    B_BACK = True
    BACK_MINIMISES = False
    _ui = None

    def ui_host(self):
        return self._ui


class _LegacyLayer(Layer):
    """A Layer whose draw / input / pointer facets call injected Workstation
    methods. It is the permanent home of the four draw-only overlays -- splash,
    toast, notice and the cursor -- each a `_draw_*` method with no state that
    would earn a class of its own (docs/history/shell_layers_refactor_v1.md §5
    is where the shape came from).

    `draw` is a callable(dt); `kbd` is a callable(i) -> handled bool; `ptr` is a
    callable(px, py, click) -> handled bool. Any may be None (that facet no-ops)."""

    def __init__(self, ws, id, domain="system", draw=None, kbd=None, ptr=None):
        self.ws = ws
        self.id = id
        self.domain = domain
        self._draw_fn = draw
        self._kbd_fn = kbd
        self._ptr_fn = ptr

    def draw(self, dt):
        if self._draw_fn is not None:
            self._draw_fn(dt)

    def handle_input(self, i):
        return bool(self._kbd_fn(i)) if self._kbd_fn is not None else False

    def handle_pointer(self, px, py, click):
        return bool(self._ptr_fn(px, py, click)) if self._ptr_fn is not None else False


# -- Phase-1 adapters: real Layer types for the surfaces that were already their
#    own objects (BlockEditorUI / MapEditorUI / MusicEditorUI / UpdateUI /
#    SystemMenuUI / Eggs / PerfHud). Each is thin -- it delegates to the
#    UI object (+ the minimal Workstation glue: coord translation, the shared
#    editor-panel backdrop) through its `self.ws` back-ref -- but it gives the
#    surface a named Layer identity (the step toward its own module) and drops the
#    generic _LegacyLayer shim. Behavior + draw order are byte-identical.


class _PlayerLayer(Layer):
    """The running cart (Stage 2 of docs/history/shell_ux_technical_plan_v1.md): a thin
    adapter over `ws.run.player` -- the run-loop black box that starts a cart, ticks it
    each frame, feeds it input, and guarantees it exits. Game domain (drawn on the
    fixed 320x240 canvas, composited by the router). All the logic lives on the
    Player; this just gives it the "desktop" content-layer identity the string-keyed
    router still switches to."""

    id = "desktop"
    domain = "game"
    KEYS_IDLE = True                  # `Player.handle_input` takes nothing: the cart reads its own keys

    @property
    def B_BACK(self):
        """An app run as a cart takes B as back on its first page, as a
        registered app does; a game's B is its own."""
        return self.ws.run.player.is_app()

    @property
    def ESC_LEAVES(self):
        """Esc on an app cart's first page leaves it; a game's Esc is its
        own, but where it plays fullscreen (`InputPolicy.takes_stop`)."""
        return self.ws.run.player.is_app()

    def ball_steps(self):
        """An app's page takes the trackball as its W A S D (`AppFace.ball_steps`);
        a game's trackball is its pointer."""
        return self.ws.run.player.face.ball_steps()

    def pad_roles(self):
        return self.ws.run.player.face.pad_roles()

    def typing(self):
        return self.ws.run.player.face.typing()

    def takes_char(self, ch):
        tree = self.ws.run.player.tree
        return tree is not None and tree.engine.takes_char(ch)

    def typing_ctx(self):
        """The context of the page the run's field types on (the on-screen
        keyboard's: `AppFace.typing_ctx`)."""
        return self.ws.run.player.face.typing_ctx()

    def back(self):
        return self.ws.run.player.face.back()

    def has_page(self):
        return self.ws.run.player.face.has_page()

    def dismiss(self):
        tree = self.ws.run.player.tree
        return tree is not None and tree.dismiss()

    def back_offered(self):
        return self.ws.run.player.face.back_offered()

    def close(self):
        """Leaving the run: what a cart app's editor handles hold is written."""
        pl = self.ws.run.player
        if pl is not None:
            pl.flush_editors()

    def draw(self, dt):
        self.ws.run.player.tick(dt)

    def handle_input(self, i):
        return self.ws.run.player.handle_input(i)

    def handle_pointer(self, px, py, click):
        return self.ws.run.player.handle_pointer(px, py, click)

    def context(self, x, y):
        """A running app's page: in its own coordinates (`AppFace.context`)."""
        gx, gy = self.ws.game_xy(x, y)
        return self.ws.run.player.face.context(gx, gy)


class _BlocksLayer(Layer):
    """The block editor (#29), full-screen on the SYSTEM canvas (covers the cart)."""

    id = "blocks"
    domain = "system"

    def draw(self, dt):
        self.ws.block_ui._draw_blocks(dt)

    def at_top(self):
        """Up goes on to the bar from the outline's first row
        (InputRouter._bar_keys)."""
        bu = self.ws.block_ui
        be = bu.blocks_ed
        return (be is not None and be.cur == 0 and bu.blk_menu is None
                and bu.blk_kbd is None and not be.moving())

    def handle_input(self, i):
        self.ws.block_ui._blocks_input()   # cursor nav + insert menu (#29)
        return True

    def typing(self):
        """An entry prompt's keypad types, and the value editor's field
        (the on-screen keyboard's 123 where no keyboard is in hand)."""
        bu = self.ws.block_ui
        return bu.blk_kbd is not None or (bu.blk_val is not None and _ui_draw.app_typing(bu._host.ctx))

    def typing_ctx(self):
        """The context of the page the value editor's field types on (the
        on-screen keyboard's, which opens on its 123)."""
        return self.ws.block_ui._host.ctx

    def back(self):
        """Esc or B in an entry prompt: it closes, as its Cancel does."""
        if not self.ws.block_ui.cancel_prompt():
            return False
        self.ws.mark_dirty()
        return True

    def handle_pointer(self, px, py, click):
        self.ws.block_ui._blocks_pointer(px, py, click)   # outline + insert menu
        return True


class _UpdateLayer(Layer):
    """The firmware-update screen (#53): pump the install/reboot flow, then draw it."""

    id = "update"
    domain = "system"
    KEYS_IDLE = True                  # its phases move on a press alone; the pump is the draw's

    def draw(self, dt):
        self.ws.update_ui._pump_update(dt)   # advance the install / reboot countdown
        self.ws.update_ui._draw_update(dt)

    def handle_input(self, i):
        self.ws.update_ui._update_input(i)
        return True

    def handle_pointer(self, px, py, click):
        self.ws.update_ui._update_pointer(px, py, click)
        return True

    def close(self):
        """Left by a route of the shell's (going home): the install or
        download it started dropped and the radio let go (update_ui's
        `close`)."""
        self.ws.update_ui.close()

    def back(self):
        """Esc (`InputPolicy.back`) is its page's back, as B, on every
        tier: back to Settings, the install dropped; past the point of no
        return it stays (update_ui's `leave`)."""
        self.ws.update_ui._page().role("back")
        return True


class _WebConsoleLayer(Layer):
    """The browser console's connection screen (#197): the QR a browser
    pairs by, opened from Settings in the shape of the update screen, and
    left back to it with the server serving on (web_console.py). Its entry
    state is reset by `WebConsole.show`, NOT by the Layer protocol's
    `on_enter`: nothing in the router calls that hook today."""

    id = "webconsole"
    domain = "system"

    def draw(self, dt):
        ws = self.ws
        lay = ws.layout
        ws.web.ui.draw((lay.cx, lay.cy, lay.cw, lay.ch), dt)

    def close(self):
        self.ws.web.ui.close()

    def handle_input(self, i):
        return self.ws.web.ui.handle_input(i)

    def handle_pointer(self, px, py, click):
        return self.ws.web.ui.handle_pointer(px, py, click)

    def back(self):
        """Esc (`InputPolicy.back`) is its page's back, as B: to Settings."""
        self.ws.web.ui.page().role("back")
        return True


class _SignInLayer(Layer):
    """The page a person signs an app in to their home on (signin.py), over
    the app that asked and left back to it."""

    id = "signin"
    domain = "system"

    def _ui(self):
        return self.ws.signin.ui

    def draw(self, dt):
        lay = self.ws.layout
        self._ui().draw((lay.cx, lay.cy, lay.cw, lay.ch), dt)

    def handle_input(self, i):
        return self._ui().handle_input(i)

    def handle_pointer(self, px, py, click):
        return self._ui().handle_pointer(px, py, click)

    def back(self):
        """Esc (`InputPolicy.back`) is its page's back, as B."""
        self._ui().page().role("back")
        return True


class _PairHomeLayer(_SignInLayer):
    """The page the console is paired with the house on (pair_home.py)."""

    id = "pairhome"

    def _ui(self):
        return self.ws.pair_home.ui


class _SecretLayer(_SignInLayer):
    """The page an app's secret is typed on (secret_page.py)."""

    id = "secret"

    def _ui(self):
        return self.ws.secret_page

    def page_host(self):
        return self.ws.secret_page.host

    def back(self):
        self.ws.secret_page.leave()
        return True


class _MapLayer(Layer):
    """The map/tilemap editor (#32), SYSTEM-domain responsive (#39 step 3): the
    Map page (`editor_map.py`, hosted by `map_editor_ui.MapEditorUI`), the
    handheld's tab or a desk pane's view. Tap = paint one cell, drag = pan
    (#37); the arrows pan the view.

    The frame draws the "menu" strip over it (`bar_layer.STRIP_OF`), the
    Editor's lent top-bar zone (the tab ladder + PLAY); handle_pointer routes a
    tap through ws.bar_layer.handle_bar_tap("menu", ...) FIRST, before the
    page's."""

    id = "map"
    domain = "system"
    def ball_steps(self):
        """The trackball moves the map's cursor."""
        return False

    def draw(self, dt):
        ws = self.ws
        ws.reset_canvas_state()          # game-canvas hygiene (degradation shares it)
        ws.map_ui.draw(dt)

    def at_top(self):
        """Up goes on to the bar from the map's top row (InputRouter._bar_keys)."""
        return self.ws.map_ui.at_top()

    def handle_input(self, i):
        self.ws.map_ui.handle_input(i)
        return True

    def handle_pointer(self, px, py, click):
        ws = self.ws
        # SYSTEM coords (#39 step 3): the editor draws on the system canvas at
        # native size, so it hit-tests the raw pointer -- no _game_xy translation.
        if click and ws.bar_layer.handle_bar_tap("menu", px, py):
            return True         # the Editor's lent zone (Stage 4) claimed the tap
        ws.map_ui.handle_pointer(px, py, click)
        return True

    def context(self, x, y):
        """A secondary press: the view's under it (a long press or a right
        click picks the cell's tile, `MapEditorUI.view_menu`), else the
        page's stop (`Layer.context`)."""
        return self.ws.map_ui.context(x, y) or Layer.context(self, x, y)


class _SceneLayer(Layer):
    """The scene placement editor (#85 Stage 2), SYSTEM-domain responsive (#39):
    the Scene page (`editor_scene.py`, hosted by
    `scene_editor_ui.SceneEditorUI`), the handheld's tab or a desk pane's
    world view. Tap = pick or place, drag = move an actor or pan the world
    (the map editor's gesture grammar).

    The frame draws the "menu" strip over it (`bar_layer.STRIP_OF`), the
    Editor's lent top-bar zone (the tab ladder + PLAY, no SAVE -- #111);
    handle_pointer routes a tap through ws.bar_layer.handle_bar_tap("menu", ...)
    FIRST, before the page's -- the exact _MapLayer shape."""

    id = "scene"
    domain = "system"
    def ball_steps(self):
        """The trackball points at the placements."""
        return False

    def typing(self):
        """A tag's popover types."""
        return self.ws.scene_ui.popover()

    def back(self):
        """Esc or B in a tag's popover: it closes."""
        su = self.ws.scene_ui
        if not su.popover():
            return False
        su.close_pop()
        return True

    def draw(self, dt):
        ws = self.ws
        ws.reset_canvas_state()          # game-canvas hygiene (degradation shares it)
        ws.scene_ui.draw(dt)

    def at_top(self):
        """Up goes on to the bar from the world's top, nothing picked
        (InputRouter._bar_keys)."""
        return self.ws.scene_ui.at_top()

    def handle_input(self, i):
        self.ws.scene_ui.handle_input(i)
        return True

    def handle_pointer(self, px, py, click):
        ws = self.ws
        # SYSTEM coords (#39): the editor draws on the system canvas at native
        # size, so it hit-tests the raw pointer -- no _game_xy translation.
        if click and ws.bar_layer.handle_bar_tap("menu", px, py):
            return True         # the Editor's lent zone (Stage 4) claimed the tap
        ws.scene_ui.handle_pointer(px, py, click)
        return True

    def context(self, x, y):
        """A secondary press: the world's under it (a long press or a right
        click takes the actor's sprite as the stamp,
        `SceneEditorUI.view_menu`), else the page's stop (`Layer.context`)."""
        return self.ws.scene_ui.context(x, y) or Layer.context(self, x, y)


class _MusicLayer(Layer):
    """The music/sound editor (#50), SYSTEM-domain responsive (#39 step 3): the
    handheld's Music page (`editor_music.py`). The live mixer is ticked so a
    preview keeps sounding, then the preview flag auto-clears when it ends.

    The frame draws the "menu" strip over it (`bar_layer.STRIP_OF`), the
    Editor's lent top-bar zone (the tab ladder + PLAY + X, no SAVE -- #111);
    handle_pointer routes a tap through ws.bar_layer.handle_bar_tap("menu", ...)
    FIRST, before the page's verbs."""

    id = "music"
    domain = "system"

    def draw(self, dt):
        ws = self.ws
        ws.reset_canvas_state()
        if ws.audio_out is not None:
            ws.audio_out.tick(dt)
        mu = ws.music_ui
        if mu.music_preview is not None and not mu._music_preview_active():
            mu.music_preview = None
            ws.input_policy.sound(again=True)
        mu._draw_music()

    def at_top(self):
        """Up goes on to the bar from the first step (InputRouter._bar_keys)."""
        return self.ws.music_ui.at_top()

    def back(self):
        """Back one level inside the tab (`InputPolicy.back`: the T-Deck's
        Backspace): False from its buttons, which leaves the Editor."""
        return self.ws.music_ui.back()

    def handle_input(self, i):
        # D-pad navigates the steps (#50): up/down move the step/slot cursor,
        # left/right change the value under it (pitch / SFX-id), A plays/stops the
        # preview, B leaves. Tap remains the primary path.
        self.ws.music_ui._music_input()
        return True

    def handle_pointer(self, px, py, click):
        ws = self.ws
        # SYSTEM coords (#39 step 3): hit-test the raw pointer, no _game_xy.
        if click and ws.bar_layer.handle_bar_tap("menu", px, py):
            return True         # the Editor's lent zone (Stage 4) claimed the tap
        ws.music_ui.pointer(px, py, click)   # the page's verbs
        return True

    def context(self, x, y):
        """A secondary press: the page's canvas under it (a slot's menu)."""
        return self.ws.music_ui.context(x, y)


class _PerfLayer(Layer):
    """The perf HUD (#43/#44): the bottom-right FPS chip + optional frame-time
    breakdown. Game domain -- drawn on the 320x240 canvas before the composite, so
    it rides the viewport (a read-only consumer of the timing fields)."""

    id = "perf"
    domain = "game"

    def draw(self, dt):
        self.ws.perf_ui.draw()


class _PauseLayer(Layer):
    """The pause menu's layer (docs/history/look_2026-10.md step 25a): its card over
    the frozen game, drawn on the system canvas; it takes every key and tap
    while it shows, and clears the game pointer's tap so the held cart never
    sees one, but for a press off the game's window on the windowed desk,
    which leaves the card (`PauseMenu.step_aside`) and reaches the window
    under it. A popover the bar opened over it (the system menu, the control
    center) is the topmost surface: it draws above the card (`PauseMenu._draw`)
    and its layer, under this one, takes the keys and taps while it is open,
    so B closes it and the card stays."""

    id = "pause"
    domain = "system"

    def draw(self, dt):
        full = getattr(self.ws.wm, "pause_full", None)
        if full is not None:
            full()                    # the windowed desk: a whole frame under it
        self.ws.pause.draw()
        if full is not None:
            full(True)

    def handle_input(self, i):
        if self.ws.sysmenu.open:
            return False
        self.ws.pause.handle_input(i)
        return True

    def handle_pointer(self, px, py, click):
        ws = self.ws
        if ws.sysmenu.open:
            return False
        if click and ws.pause.off_game(px, py):
            ws.pause.step_aside()
            return False              # the press is the window's under it
        ws.pause.handle_pointer(px, py, click)
        _strip_tap(ws)
        return True


class _ConfirmLayer(Layer):
    """The delete confirm's layer (`shell_cards.DeleteConfirm`): its
    dialog over the content, drawn on the system canvas; it takes every key
    and tap while it shows, and clears the game pointer's tap so a cart
    underneath never sees one."""

    id = "confirm"
    domain = "system"

    def draw(self, dt):
        self.ws.confirm.draw()

    def handle_input(self, i):
        self.ws.confirm.handle_input(i)
        return True

    def handle_pointer(self, px, py, click):
        ws = self.ws
        ws.confirm.handle_pointer(px, py, click)
        _strip_tap(ws)
        return True


class _PlaySheetLayer(Layer):
    """The Players sheet / lobby overlay (`play_sheet.PlaySheet`): its card
    over the dimmed screen, taking every key and tap while open."""

    id = "play_sheet"
    domain = "system"

    def draw(self, dt):
        self.ws.play_sheet.draw()

    def handle_input(self, i):
        self.ws.play_sheet.handle_input(i)
        return True

    def handle_pointer(self, px, py, click):
        ws = self.ws
        ws.play_sheet.handle_pointer(px, py, click)
        _strip_tap(ws)
        return True


class _SysMenuLayer(Layer):
    """The popover layer (#52, docs/theme_and_shell_2026-11.md §8.6): the ONE modal
    panel a bar widget opens -- the system menu's rows, or a component. Rows:
    Up/Down move (skipping headers), Enter/A/RUN select (close-on-select). A
    component takes the keys itself, every key while it is typing. B, STOP,
    ESC and HOME close it; a tap outside closes it, a tap inside is the panel's.
    Always consumes the event + clears the game pointer's tap so a running
    cart underneath never also sees it.

    A change that stays inside the panel tells the WM (`popover_touch`),
    which paints the panel's rect alone where it can; one that reaches
    outside it (an action, a connect, a stepped setting) marks the frame
    dirty."""

    id = "sysmenu"
    domain = "system"

    def draw(self, dt):
        p = self.ws.pause
        if p.open and p.shows_bar():
            return                    # over the paused game the pause draws it
        paint = getattr(self.ws.wm, "pop_paint", None)
        if paint is not None:
            paint(False)              # the windowed WM: the scrim, its snapshots, the menu
        else:
            self.ws.menu_ui.draw_full(dt)   # a full frame: dim the content first

    def _comp(self, was, got):
        """A component's handler ran, the frame's dirty mark `was` before
        it, answering `got`: a change inside the panel is the popover's
        (whatever dirty mark the handler left), one outside it marks the
        frame. Its callers read the mark and run the handler in its
        arguments: no bound method or argument tuple a frame."""
        ws = self.ws
        if got == "global":
            ws.mark_dirty()
        elif got == "local":
            ws.frame_state.dirty = was
            ws.popover_touch()

    def handle_input(self, i):
        ws = self.ws
        m = ws.sysmenu
        comp = m.comp
        if comp is not None and comp.typing():
            self._comp(ws.frame_state.dirty, comp.handle_input(i))
        elif (i.pressed("b") or i.pressed("stop") or i.pressed("home")
              or i.last_key == 27):
            m.close()
            ws.popover_touch()
        elif comp is not None:
            self._comp(ws.frame_state.dirty, comp.handle_input(i))
        elif i.steps("up"):
            m.move(-1)
            ws.popover_touch()
        elif i.steps("down"):
            m.move(1)
            ws.popover_touch()
        elif i.pressed("a") or i.pressed("run"):
            m.activate()
            ws.popover_touch()
            ws.mark_dirty()
        return True

    def handle_pointer(self, px, py, click):
        ws = self.ws
        m = ws.sysmenu
        if not click:
            if m.comp is None:
                ws.menu_ui.point(px, py, False)   # a finger's drag scrolls the rows
        else:
            comp = m.comp
            if comp is not None:
                r = m.panel_rect()
                if px >= r[0] and py >= r[1] and px < r[0] + r[2] and py < r[1] + r[3]:
                    self._comp(ws.frame_state.dirty, comp.click(px, py, r))
                else:
                    m.close()             # outside dismisses
                    ws.popover_touch()
                    c = ws.layout.clock_hit()
                    if c[0] <= px < c[0] + c[2] and c[1] <= py < c[1] + c[3]:
                        ws.ach_ui._tap_clock()    # the clock's egg counts the tap that closes it
            else:
                ws.menu_ui.point(px, py, click)   # a row runs, outside dismisses
        _strip_tap(ws)
        return True


class _AboutLayer(Layer):
    """About's card (shell_cards.AboutCard, about_ui's page) over the washed
    content: its rows take the keys and taps; Esc, B or a press outside
    closes it. Modal -- always consumes + clears the game pointer's tap."""

    id = "about"
    domain = "system"

    def draw(self, dt):
        self.ws.menu_ui.scrim()
        self.ws.menu_ui.about.draw()

    def handle_input(self, i):
        card = self.ws.menu_ui.about
        if i.pressed("b") or i.pressed("stop"):
            card.close()
        else:
            card.keys(i)
        return True

    def handle_pointer(self, px, py, click):
        ws = self.ws
        ws.menu_ui.about.point(px, py, click)
        _strip_tap(ws)
        return True
