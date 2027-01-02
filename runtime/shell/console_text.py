# Map (grep -n a name to jump there):
#   Text                     typing, the Editor's tab landings, the Code tab's file
#   Text.can_type            whether the console holds a keyboard that types
#   Text.edit_theme          a theme opened in the Editor's theme mode
#   Text.open_code_file      the Code tab on another of the cart's scripts
#   -- the Code tab's FILE        a cart's scripts and the one the Code tab shows
"""The Workstation's TEXT verbs: whether the console can type (`can_type`, a
board's declared keyboards, a connected Bluetooth one, the on-screen keyboard),
the Editor's tab landings that stay the tested `ws.` entry points
(`set_menu_view`, `open_menu`/`open_paint`/`open_map`/..., `edit_theme`,
`leave_menu`) and the Code tab's file (`code_sources`/`code_file_name`/
`open_code_file`). The console's `ws.text`; the keyboard's text mode is the
input policy's (runtime/shell/input_policy.py).
"""

import ui_draw as _ui_draw
import moy_carts as _carts
import open_guard

# The inputs that type (`can_type`).
_TYPING_INPUTS = ("keys", "tdeck")
# The input source a paired Bluetooth keyboard is (`use_inputs`): it types
# only while it is connected.
_BLE_SOURCE = "ble"


class Text:

    def __init__(self, ws):
        self.ws = ws
        self.code_home = (None, None)   # the code editor of a cart, and that cart's path (`Project.editor`)

    def set_menu_view(self, view):
        # The tab builder moved to EditorApp.set_tab (Stage 3, editor_app.py); this
        # stays as the tested ws. entry point (cards_layer/block_editor_ui + tests +
        # the _open_* forwards call it).
        ws = self.ws
        ws.editor_app.set_tab(view)

    def can_type(self):
        """Can the console type into a text field? Where it holds a keyboard:
        one its board declares (`use_inputs` names a `keys` or `tdeck` input,
        the desk's, the T-Deck's), a paired Bluetooth keyboard while it is
        connected, or the on-screen keyboard where the console offers it
        (touch or a pad, `Osk.available`). It is the device's answer, not
        the last event's: a tap on a T-Deck leaves its keyboard able to type.
        A console with none of them cannot, and a field there says
        NO_KEYBOARD_TEXT in place of a hint that promises a keystroke. A
        console that declares no inputs answers for the input in use."""
        ws = self.ws
        if ws.osk.available():
            return True
        kinds = ws.input_kinds
        if kinds is None:
            return _ui_draw.input_kind() in _TYPING_INPUTS
        for source in kinds:            # no item tuples: Settings asks every frame
            if kinds[source] in _TYPING_INPUTS and (source != _BLE_SOURCE or self._ble_typing()):
                return True
        return False

    def _ble_typing(self):
        """Is the paired Bluetooth keyboard connected? It is the T-Deck's
        `ble_keyboard` beside its own, the touch boards' `keyboard`; the
        service that answers Settings (`settings_capable`) says."""
        ws = self.ws
        for svc in (getattr(ws, "ble_keyboard", None), getattr(ws, "keyboard", None)):
            if getattr(svc, "settings_capable", False):
                try:
                    return svc.settings_status()[1] == "ready"
                except Exception:  # noqa: BLE001 -- a radio error is no keyboard
                    return False
        return False

    # The per-tab landing entry points moved to EditorApp (Stage 3, editor_app.py);
    # these stay as the tested ws. entry points (bar_layer's tool switcher + the
    # player pause-B + tests call them). open_menu is the Config-first landing --
    # EditorApp.open(project) -- so it forwards the open workspace.
    def open_menu(self):
        ws = self.ws
        if open_guard.refuse(ws, ws.run.project.cart):
            return                      # the page this console serves is editing it
        ws.editor_app.open(ws.run.project)

    def open_paint(self):
        ws = self.ws
        ws.editor_app.open_paint()

    @property
    def editing_theme(self):
        """Whether the Editor holds a theme (its theme mode, runtime/editors/theme_editor.py):
        the windowed WM's name for it, whose window X commits it through
        `look.save_theme`."""
        ws = self.ws
        app = getattr(ws, "editor_app", None)
        return app is not None and app.theme is not None

    def edit_theme(self, made=None):
        """Appearance's Edit theme… (`Appearance.edit_file`, which makes `custom`
        first): the theme opened in the Editor's theme mode, on its Config tab;
        `made` names the theme a copy was just made from, which Config's status
        line names once. A text its store refused is opened as it was left.
        Done comes back to the surface it was opened from."""
        ws = self.ws
        from theme_editor import ThemeDoc
        doc = ws.editor_app.refused_theme()
        if doc is not None:
            doc.again()
        else:
            doc = ThemeDoc(ws, made)
        ws.editor_app.open_theme(doc, ws.wm.top_kind())
        doc.ask()
        return True

    def open_map(self):
        ws = self.ws
        ws.editor_app.open_map()

    def open_scene(self):
        ws = self.ws
        ws.editor_app.open_scene()

    def open_blocks(self):
        ws = self.ws
        ws.editor_app.open_blocks()

    def open_music(self):
        ws = self.ws
        ws.editor_app.open_music()

    def takes_blocks(self):
        """Whether the open cart has a Blocks tab: a Python cart, the one tier
        the block compiler writes (moy_carts.is_python)."""
        cart = self.ws.run.project.cart if self.ws.run.project is not None else None
        return cart is None or _carts.is_python(cart)

    def cart_has_handwritten_code(self):
        """True if the current cart's main.py is code the block editor must not
        overwrite: there is non-trivial source AND the cart has no blocks that
        the block compiler emitted it from (BLOCK_MARKER: with blocks.json lost,
        main.py is all there is of the game) AND it isn't the throwaway new-cart
        template. A brand-new / template-only cart returns False, so a kid
        can freely start authoring it with blocks."""
        ws = self.ws
        cart = ws.run.project.cart
        if cart is None:
            return False
        src = _carts.source_text(cart) or ""
        import blocks                            # the block compiler (#29)
        if blocks.is_block_authored_source(src):
            return cart.get("blocks") is None    # already block-authored main.py
        # The default new-cart template is fair game to blockify (it's boilerplate,
        # not the kid's own code) -- treat it as no real code.
        tmpl = getattr(ws.carts_store, "NEW_TEMPLATE", None) if ws.carts_store else None
        if tmpl is not None and src.strip() == str(tmpl.get("src", "")).strip():
            return False
        # Any remaining non-whitespace source is the kid's own code -> protect it.
        return bool(src.strip())

    def leave_menu(self):
        # PLAY: leaving a tab RUNS the cart -- moved to EditorApp.leave (Stage 3,
        # editor_app.py). Stays as the tested ws. entry point (cards_layer/map/music/
        # block/code surfaces + host_app.escape + tests dispatch to it).
        ws = self.ws
        ws.editor_app.leave()

    # -- the Code tab's FILE (SPEC.md 4, #89) --------------------------------
    #
    # A hand-written cart is one script and the Code tab is that file; it always
    # was, and nothing below changes for it. A PICO-8 port is not: it arrives as
    # p8.lua (the generated layer), main.lua (the game) and one file per PICO-8
    # tab, and until now the two thirds of it that are not main.lua were
    # reachable only through the Config tab's Files -- which opens them
    # in the text handle, where there is no PLAY, no journal and no
    # crash-to-code. A crash reported at `p8.lua:412:` threw the kid at a tab
    # that could not show line 412.
    #
    # There is deliberately NO create verb here. The file list is a list; the
    # one door that adds a script is the Config tab's Files, where a
    # project's own folder already lives (docs/history/text_editing_2026-09.md step 5).

    def code_sources(self):
        """The scripts the Code tab can open, in load order. One entry for a
        one-file cart -- and at one entry the switcher draws nothing at all."""
        ws = self.ws
        if ws.run.project.cart is None or ws.carts_store is None:
            return []
        return ws.carts_store.cart_sources(ws.run.project.cart)

    def code_source_size(self, name):
        """Script `name`'s size in bytes, or None where the cart has none."""
        ws = self.ws
        text = ws.carts_store.source_text(ws.run.project.cart, name) if ws.run.project.cart else None
        return len(text) if text is not None else None

    def code_file_name(self):
        """The script the Code tab is on. Never None once a cart with code is
        open; a compiled cart's code is its first `src/` file, and one that
        ships none has no Code tab and answers None."""
        ws = self.ws
        if ws.code_file:
            return ws.code_file
        cart = ws.run.project.cart or {}
        if _carts.is_compiled(cart):
            srcs = self.code_sources()
            return srcs[0] if srcs else None
        return cart.get("main", "main.py")

    def open_code_file(self, name):
        """Show another of the cart's scripts in the Code tab.

        A FILE switch is an exit path for the file being left, exactly as a TAB
        switch is for the tab being left (#111/#154): the outgoing buffer is
        hard-committed before the editor is rebuilt, so a half-typed line
        survives the switch, and the in-RAM op history re-baselines at the
        boundary rather than carrying one file's ops into another's journal
        line. Reusing the tab-switch discipline rather than inventing a second
        one is the whole reason this is three lines and not a subsystem."""
        ws = self.ws
        if ws.run.project.cart is None or name not in self.code_sources():
            return False
        if name == self.code_file_name():
            return True
        if ws.editor is not None and ws.run.project is ws.editor_app.project:
            ws.editor_app.save_current()
        ws.code_file = name
        ws.editor = None            # set_menu_view rebuilds it over the new file
        ws.code_err = None
        ws.code_err_row = None
        self.set_menu_view("code")
        ws.frame_state.dirty = True
        return True
