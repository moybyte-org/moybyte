"""The pause and stop cards, a `uitree` page that `shell_cards.PauseMenu`
hosts over the held game: a popover with nothing to hang from, centred on
the glass.

- Paused (`card` "menu"): the game's title and Paused, then its rows (the
  host's: Resume, Keyboard over a game whose keys wait, the game's own,
  Restart, Quit and the rows a tier adds;
  or the game's own alone, the page Game menu opens).
- Options (`card` "options", the desk's card): the console's Volume.
  Over a game Editor Junior opens, on a small screen, four pictures
  (`pics`): Fix in Junior, Resume, Restart and Home, their rows chosen as
  the words' are.
- Stopped (`card` "stop"): the cart's title and Stopped (a notice's: no
  state), the sentence, on the desk a crash's error exact under it, then
  what to do -- or with Details chosen the error exact -- and the rows;
  with Tell its maker chosen, a code of the crash report alone (`code`),
  its place in the set the hint of its Enter.

The handlers hand each choice to the host (`uitree_app.env()`).
"""

import uitree as ui
import uitree_app

s = ui.state(
    card=ui.enum("menu", "options", "stop", init="menu"),
    title="",
    state="",
    rows=ui.model(key="id", id="", icon=""),
    sel=ui.row_of("rows"),
    sentence="",
    words="",
    error="",
    details=False,
    crash=False,
    code=False,
    qr_hint="",
    qr_h=0,
    vol=0,
    vlo=0,
    vhi=1,
    vicon="volume",
    w=188,
    back_word="Resume",
    pics=False,
    pic=0,
    pics_h=0,
)
ui.derive("error_desk", cond="card=stop && @desk && !code && (crash || details)")


def put():
    """The card the host holds, as the page shows it, the keys on its code
    or on the row it names."""
    row = uitree_app.env().put(s)
    if s.code:
        ui.focus("qr")
    elif s.pics:
        ui.focus("pics")
    elif row is not None:
        ui.focus(row + "/choose")


def _choose(row):
    uitree_app.env().chosen(row.id)


def _away():
    uitree_app.env().away()


def _louder():
    uitree_app.env().volume(s.vol)


def draw_qr(cv, x, y, w, h):
    uitree_app.env().draw_qr(cv, (x, y, w, h))


def qr_keys(i):
    return uitree_app.env().qr_keys(i)


def _qr_press(ev):
    if ev.kind == "up":
        uitree_app.env().next_code()


def draw_pics(cv, x, y, w, h):
    uitree_app.env().draw_pics(cv, x, y, w)


def pic_keys(i):
    """The pictures' keys: up and down over the four, Enter chooses."""
    d = i.pressed("down") - i.pressed("up")
    if d:
        s.pic = (s.pic + d) % 4
    elif i.pressed("a") or i.pressed("run"):
        uitree_app.env().chosen(uitree_app.env().rows[s.pic])
    else:
        return False
    return True


def _pic_press(ev):
    """A finger on a picture has it; lifted there, it is chosen."""
    k = uitree_app.env().pic_at(ev.y)
    if k is None:
        return
    s.pic = k
    if ev.kind == "up":
        uitree_app.env().chosen(uitree_app.env().rows[k])


ui.hook("put", put)
ui.action("pic_press", "Choose", _pic_press, takes="pointer")
ui.action("choose", "Choose", _choose, takes="row")
ui.action("away", "Close", _away, hint="{back_word}")
ui.action("louder", "Volume", _louder)
ui.action("qr_press", "Next", _qr_press, takes="pointer")


def page():
    with ui.page(""):
        with ui.popover("Pictures", w="{w}", shown="pics"):
            ui.canvas("pics", draw_pics, h="{pics_h}", reads=("pic",), keys=pic_keys,
                      pointer="pic_press", mark=False)
        with ui.popover("Pause", w="{w}", close="away", shown="!pics"):
            ui.info("{title}", "{state}", icon="moy", shown="!code")
            ui.rule(shown="card=stop && !code")
            ui.label("{sentence}", wrap="word", lines=2, shown="card=stop && !code")
            # The error exact: under the sentence on the desk, a crash's
            # always; under Details on the handheld, whose card has no room
            # for it beside the words and the rows, and for a notice's cause.
            ui.label("{error}", face="mono", wrap="word", lines=4, shown="error_desk")
            ui.label("{words}", tone="dim", wrap="word", lines=4, shown="card=stop && !details && !code")
            ui.label("{error}", face="mono", wrap="word", lines=3,
                     shown="card=stop && details && !@desk && !code")
            ui.canvas("qr", draw_qr, h="{qr_h}", reads=("qr_hint",), keys=qr_keys,
                      pointer="qr_press", hint="{qr_hint}", mark=False, shown="code")
            ui.slider("Volume", "vol", "{vlo}", "{vhi}", look="steps", icon="{vicon}", on="louder",
                      shown="card=options")
            with ui.menu("", shown="card!=options && !code"):
                with ui.rows("rows", cur="sel"):
                    ui.item("choose", label="{.id}", icon="{.icon}")
