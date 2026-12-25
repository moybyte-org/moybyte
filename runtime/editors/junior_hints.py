# Map (grep -n a name to jump there):
#   Hints             Moy's hints and the stars: what Junior reads of the run it hosts
#   Hints.watch       one tick of the run: progress, restarts, the level moving on
#   Hints.current     the hint showing now: (kind, level or None, stage)
#   Hints.goal_level  the level whose goal card Moy shows and whose page's tab wears the ring
#   Hints._contacts   Moy touching a thing that does not work yet: Moy asks about it
#   Hints.page        the page the showing hint's step is on; Hints.there, whether it is open
#   Hints.follow      the hint followed: hint 2, its page for Junior to open
#   Hints.path        the hand's steps through Junior's own targets, in order
#   Hints.pointed     the step the hand points at among what the last draw placed
#   Hints.edited      a page edited: its hint goes, a "?" stays
#   Hints.draw        the bubble beside Moy, and the hand over its target
"""Moy's hints and the stars (docs/junior_learning_2026-12.md §3.11, §4):
Junior watches the run it hosts, never the cart (rule L1), and reads the
program only to pick a hint (rule L2).

WHAT IT READS. The program's `level` and `won` (the last level left, its
YOU WIN), the hero's actor in the run's world
(a new actor object while the level stays is a restart), the keys the game
holds, and the time the game has them, in Junior's frame and in its Play
full screen alike (`EditorApp.junior_runs`). Per level it keeps the hero's
furthest point to the right and how long it has played since that last grew.

THE GOAL (§4.4). From a level's start, while it earns a star and has none,
Moy's resting bubble is its goal card and its page's tab wears a ring
(`goal_level`). Moy touching a thing of that page, or a solid thing (a
closed door), while the fix is missing has Moy ask about it for a second
(its picture and a "?", `asked`), and the touch counts toward the stall as
a restart does.

STUCK (§4.2). 10 seconds of play, or three restarts or touches, with no new
furthest point (in a cart whose field names a `goal` counter, no rise of it):
hint 1. Another 10 seconds, two more restarts or touches, or the hint
followed (a tap on Moy or on its bubble, or the more key): hint 2. Following a hint whose
step is on a page opens that page (`follow`, `Junior.follow_hint`), and the
hand points at the step only there (`path`).
The general hints: idle (30 seconds with no play and no edit), can't move
(left or right held 3 seconds with the hero still), runaway (three restarts in
two seconds), no hero, falling through (three restarts in which the hero never
stood).

WHICH (§4.3). The level's challenge, from the cart's Junior field, unless an
earlier level it needs has lost its target (the action that level's fix put
on its page): that level's hint shows first. A level that earns no star
(Level 1) shows the can't-move hint.

STARS (§3.11). A level is beaten when the game moves on from it with the hero
in its right quarter (with a `goal` counter, wherever the hero is); a beaten level that earns one has a star, kept in the
console's settings by the cart's path, never in the cart. The last star
sends the console's Game Maker badge (§8.4) and is "you made a game" (§4.5,
`Junior.made_a_game`); once the last level is beaten the free level pulses
until a level is made after the ladder (`free`).
"""

import ui_draw as _ui
import junior_rules as R

STALL_S = 10.0                  # play with no new furthest point: a hint's next tier
STALL_RESTARTS = (3, 2)         # restarts or touches with no progress: hint 1, then hint 2
ASK_S = 1.0                     # Moy asks about a touched thing that does not work yet
IDLE_S = 30.0                   # no play and no edit on a starter
STILL_S = 3.0                   # left or right held with the hero still
RUNAWAY = (3, 2.0)              # restarts within that many seconds of play
FALLS = 3                       # restarts with the hero never standing
STOOD = 8                       # frames at one height that count as standing
STARS = "junior_stars"          # the settings row: {cart path: [levels]}
BADGE = "game_maker"
MADE_S = 4.0                    # Moy jumps with the stars this long, drawn

def forget(system, path):
    """The stars and the first steps of the cart at `path` gone from their
    settings rows: its removal takes them (`pkg.removed`), or a cart made later at that path
    would open on levels it never beat."""
    for row in (STARS, GONE):
        rows = system.get(row, None)
        if isinstance(rows, dict) and path in rows:
            rows = dict(rows)
            del rows[path]
            system.set(row, rows)


IDLE, STILL, RUNAWAY_K, NOHERO, FALLING, LEVEL, FIRST = (
    "idle", "still", "runaway", "nohero", "falling", "level", "first")

# The first steps of a game with no challenges (docs/junior_learning_2026-12.md
# §4.7): the tab each is taken on, and Moy's words.
STEPS = (("paint", "Draw someone to play"), ("map", "Put them on the level"),
         ("rules", "Make them move"))
GONE = "junior_steps"           # the settings row: {cart path: how many are gone}
DRAWN = 10                      # painted pixels that are someone, the pencil still at it


class Hints:
    """Moy's hints and the stars of Junior `j` (runtime/editors/junior.py)."""

    def __init__(self, j):
        self.j = j
        self.ws = j.ws
        self.reset()

    def reset(self):
        """A cart (or a session) begins: nothing seen, nothing shown."""
        self.step = None            # the first step showing (`STEPS`), or None
        self._level = None          # the run's level when last read
        self._fresh = True          # the run has not ticked yet
        self._actor = None          # the hero's actor when last read
        self._won = False           # the run's `won` when last read
        self.far = {}               # level -> the hero's furthest x in it
        self.far_y = {}             # level -> the hero's y there
        self._gv = None             # the goal counter's value when last read
        self.stall = 0.0            # play since the furthest point last grew
        self.restarts = 0           # restarts since it last grew
        self.bumps = 0              # touches of a thing that does not work yet, since
        self.asks = []              # (level, tag, until): Moy asks about a touched thing
        self._touch = set()         # the things the hero touched last frame (ids)
        self.stage = 0              # 0 none, 1 hint 1, 2 hint 2
        self.kind = None            # the hint showing: LEVEL or a general one
        self.mark = False           # a small "?": a hint went, it may come back
        self.hidden = set()         # levels whose hints the bubble's x hid
        self.idle = 0.0
        self.still = 0.0
        self._last_x = None
        self.recent = []            # when the last restarts were (`clock`)
        self.clock = 0.0            # seconds the run has ticked
        self._stood = None          # the cart whose levels had a thing on them
        self.falls = 0
        self._stood = 0             # frames the hero has kept one height
        self._ever = False          # it stood in this attempt
        self._last_y = None
        self.x = 0                  # the hero's last x and y in the level
        self.y = 0
        self.won = False
        self.card = False           # the first open's card shows (§4.5)
        self.made = 0.0             # seconds left of "you made a game" (§4.5)

    # -- the cart's field --------------------------------------------------------------

    def challenges(self):
        got = self.j.field().get("challenges")
        return got if isinstance(got, list) else []

    def goal(self):
        """The counter whose rise is progress (the field's `goal`), else
        None: the hero's furthest point to the right is."""
        g = self.j.field().get("goal")
        return g if isinstance(g, str) and g else None

    def challenge(self, n):
        ch = self.challenges()
        c = ch[n] if 0 <= n < len(ch) else None
        return c if isinstance(c, dict) else None

    def earns(self, n):
        c = self.challenge(n)
        return c is not None and c.get("star", True) is not False

    def _begun(self, c):
        """Whether challenge `c`'s rule stands with its trigger alone."""
        rule = c and (c.get("rule") or c.get("add"))
        return bool(rule) and any(s.when == rule[0] and not s.acts for s in R.strips(
            self.j.program(), c.get("page")))

    def _act(self, c):
        for k in ("rule", "add"):
            v = c.get(k)
            if isinstance(v, list) and len(v) == 2:
                return v[1]
        return c.get("number")

    def target(self, n):
        """Whether level `n`'s fix is on its page: its action anywhere on
        it (a move any way)."""
        c = self.challenge(n)
        if c is None:
            return True
        act = self._act(c)
        page = c.get("page")
        prog = self.j.program()
        for s in R.strips(prog, page):
            for a in s.acts or ():
                got = R.action_of(prog, a)
                if got == act or (got and act and got.split(":")[0] == act.split(":")[0]
                                  and act.startswith("move:")):
                    return True
        return False

    def wanted(self, n):
        """The level whose hint shows for level `n`: the first level it
        needs whose target is missing, else `n`."""
        c = self.challenge(n)
        for k in (c.get("needs") or ()) if c else ():
            if isinstance(k, int) and not self.target(k):
                return k
        return n

    # -- the stars ---------------------------------------------------------------------

    def _path(self):
        return self.ws.editor_app._path()

    def stars(self):
        rows = self.ws.system.get(STARS, None)
        got = rows.get(self._path()) if isinstance(rows, dict) else None
        return set(got) if isinstance(got, list) else set()

    def star(self, n):
        have = self.stars()
        if n in have or not self.earns(n):
            return
        have.add(n)
        rows = self.ws.system.get(STARS, None)
        rows = dict(rows) if isinstance(rows, dict) else {}
        rows[self._path()] = sorted(have)
        self.ws.system.set(STARS, rows)
        if self.finished():
            self.ws.ach.award(BADGE)
            self.made = MADE_S
            self.j.made_a_game()

    def finished(self):
        want = [n for n in range(len(self.challenges())) if self.earns(n)]
        have = self.stars()
        return bool(want) and all(n in have for n in want)

    def free(self):
        """Whether the free level pulses (§3.10): the last challenge's level
        beaten and no level made after the ladder's yet."""
        ch = self.challenges()
        if not ch or not self.earns(len(ch) - 1) or len(ch) - 1 not in self.stars():
            return False
        import junior_map
        n = self.j.mapview().count()
        return n <= len(ch) and n < junior_map.MAX_LEVELS

    def opened(self):
        """A cart opened in Junior: the first open's card (§4.5) while the
        copy has challenges and no star yet, until the first tap."""
        self.card = bool(self.challenges()) and not self.stars()

    def card_tile(self):
        """The card's picture: the field's `card` sheet tile (Moy's Jump's
        wrench sign), else the hero's."""
        t = self.j.field().get("card")
        if type(t) is int and t >= 0:
            return t
        hero = self.j.hero()
        return self.j.kinds().tile_of(hero) if hero else None

    def first_open(self, count):
        """The level a copy opens on: the first that earns a star and has
        none (Level 2 for a fresh copy), else the first."""
        have = self.stars()
        for n in range(min(count, len(self.challenges()))):
            if self.earns(n) and n not in have:
                return n
        return 0

    # -- watching the run --------------------------------------------------------------

    def _each(self, tag):
        """The run's things of kind `tag`: a loop, empty where no world runs."""
        w = self.ws.run.player.world
        return w.each(tag) if w is not None else ()

    def _hero(self):
        hero = self.j.hero()
        if hero is not None:
            for a in self._each(hero):
                return a
        return None

    def steps(self):
        """The first step showing, read as Junior draws: what moves it is an
        edit."""
        if not self.challenges():
            self.step = self._first()

    def watch(self, dt):
        """A tick of the run: it read, the timers moved, a hint raised
        where the child is stuck."""
        ws = self.ws
        j = self.j
        if not self.challenges():
            return
        dt = min(dt, 0.1)
        self.clock += dt
        ns = ws.ns
        level = ns.get("level") if ns is not None else None
        if type(level) is not int:
            return
        if self._fresh:                 # not ticked yet: its level is not the one it starts on
            self._fresh = False
            return
        playing = ws.wm.input_holder() == "desktop" and not ws.pause.open
        if playing:
            self.idle = 0.0
        else:
            self.idle += dt
        a = self._hero()
        won = ns.get("won")
        if self._level is not None and level != self._level:
            self._moved_on(self._level, level)
        elif won and not self._won and level == self._level:
            self._moved_on(level, level + 1)        # the last level: the game's YOU WIN
        elif a is not None and self._actor is not None and a != self._actor:
            self._restarted()
        self._level = level
        self._actor = a
        self._won = bool(won)
        if a is None:
            if self.kind is None and playing:
                self._show(NOHERO, 1)
            return
        x = a.x - j.mapview().origin(level)[0] * 8
        self.x = x
        self.y = a.y - j.mapview().origin(level)[1] * 8
        goal = self.goal()
        on = False
        if x > self.far.get(level, -1):
            self.far[level] = x
            self.far_y[level] = self.y
            on = goal is None
        if goal is not None:
            v = ns.get(goal)
            if type(v) in (int, float):
                on = self._gv is not None and v > self._gv
                self._gv = v
        if on:
            self.stall = 0.0
            self.restarts = 0
            self.bumps = 0
        elif playing:
            self.stall += dt
        # standing: one height for a few frames
        if a.y == self._last_y:
            self._stood += 1
            if self._stood >= STOOD:
                self._ever = True
        else:
            self._stood = 0
        self._last_y = a.y
        # can't move: left or right held, the hero still
        btn = ns.get("btn")
        held = playing and btn is not None and (btn("left") or btn("right"))
        if held and self._last_x == a.x:
            self.still += dt
        else:
            self.still = 0.0
        self._last_x = a.x
        self._contacts(level, a, on)
        self._raise()

    def _contacts(self, level, a, on):
        """Moy touching a thing that does not work yet (§4.4): a thing of
        the goal level's page, or a solid thing (a closed door), within a
        pixel, while that level's fix is missing. A touch begun has Moy ask
        about the thing for ASK_S and, with no progress in the frame, counts
        toward the stall as a restart does."""
        self.asks = [q for q in self.asks if q[2] > self.clock]
        k = self.goal_level()
        touch = set()
        if k is not None and not self.target(k):
            page = self.challenge(k).get("page")
            kinds = self.j.kinds()
            tags = set()
            for r in self.ws.ns["scene"]():
                tags.add(r.tag)
            for tag in tags:
                for o in self._each(tag):
                    if o == a or abs(o.x - a.x) > 8 or abs(o.y - a.y) > 8 \
                            or (tag != page and not kinds.solid(tag)):
                        continue
                    touch.add(o)
                    if o not in self._touch:
                        self.asks.append((level, tag, self.clock + ASK_S))
                        if not on:
                            self.bumps += 1
                        self.ws.mark_dirty()
        self._touch = touch

    def _restarted(self):
        now = self.clock
        self.recent = [t for t in self.recent if now - t < RUNAWAY[1]] + [now]
        self.restarts += 1
        self.falls = 0 if self._ever else self.falls + 1
        self._ever = False
        self._stood = 0
        if len(self.recent) >= RUNAWAY[0]:
            self._show(RUNAWAY_K, 1)

    def _moved_on(self, was, now):
        """The game went from level `was` to `now`: beaten where it went on
        with the hero in the level's right quarter, or in a cart with a
        goal counter, wherever the hero was (its own code ends a level)."""
        lw = self.j.mapview().cols(was) * 8
        if now == was + 1 and (self.goal() is not None or self.x >= lw * 3 // 4):
            self.star(was)
        self.stall = 0.0
        self.restarts = 0
        self.bumps = 0
        self.falls = 0
        self.recent = []
        self.asks = []
        self._go()

    def _raise(self):
        """The tier the child's stall has reached, for the hint it wants."""
        if self.kind in (RUNAWAY_K, NOHERO) or (self._level in self.hidden):
            return
        if self.falls >= FALLS:
            self._show(FALLING, 1)
            return
        if self.still >= STILL_S:
            self._show(STILL, 2)
            return
        if self.idle >= IDLE_S and self.kind is None:
            self._show(IDLE, 1)
            return
        tier = 0
        tries = self.restarts + self.bumps
        if self.stall >= 2 * STALL_S or tries >= sum(STALL_RESTARTS):
            tier = 2
        elif self.stall >= STALL_S or tries >= STALL_RESTARTS[0]:
            tier = 1
        if tier > (self.stage if self.kind == LEVEL else 0):
            self._show(LEVEL, tier)

    def _show(self, kind, stage):
        if self.kind == kind and self.stage >= stage:
            return
        self.kind = kind
        self.stage = stage
        self.mark = False
        self.card = False           # a hint takes the card's bubble
        self.ws.mark_dirty()

    def stuck(self):
        """The child asked for the fix itself (the pause card): the hint of
        a level that lacks one, its hand with it."""
        if self.goal_level() is not None:
            self.card = False
            self._show(LEVEL, 2)

    def _go(self):
        if self.kind is not None:
            self.mark = True
            self.ws.mark_dirty()
        self.kind = None
        self.stage = 0

    # -- the child's own moves ---------------------------------------------------------

    def rerun(self):
        """Junior started the run again (an edit, Undo, a level's page): no
        restart and no level moving on of the game's own."""
        self._level = None
        self._fresh = True
        self._actor = None
        self._won = False

    def edited(self, page=None):
        """An edit: the idle clock starts again, and a hint whose path goes
        through `page` goes, a "?" left (it comes back if the child stalls
        again), but where the edit began the rule the hand asks for: it goes
        on to the action."""
        self.idle = 0.0
        if self.kind in (RUNAWAY_K, FALLING, NOHERO, IDLE):
            self._go()
            return
        lvl = self.level()
        c = self.challenge(lvl) if lvl is not None else None
        if self.kind == LEVEL and (c is None or page is None or c.get("page") == page):
            if self.stage == 2 and self._begun(c):
                return
            self._go()
            self.stall = 0.0
            self.restarts = 0
            self.bumps = 0

    def follow(self):
        """The hint followed (a tap on Moy or on its bubble, or the more
        key): hidden hints back, the hint grown to hint 2 (none showing: the
        level's hint 2); the page its step is on (`page`), or None."""
        self.hidden.discard(self._level)
        if self.kind is None:
            if self.challenge(self.j.level) is not None:
                self._show(LEVEL, 2)
        elif self.stage < 2:
            self.stage = 2
            self.mark = False
        return self.page()

    def dismiss(self):
        """The bubble's x: this level's hints hidden for the session, a
        first step gone for good."""
        if self.kind is None and self.step is not None:
            self._gone(self.step + 1)
            self.step = self._first()
            return
        if self._level is not None:
            self.hidden.add(self._level)
        self._go()
        self.mark = True

    # -- the first steps (§4.7) ----------------------------------------------------------

    def someone(self):
        """The kind of thing the steps are about: the hero once it has a
        picture, else one on a level, else one with a picture; None where the
        game has none."""
        k = self.j.kinds()
        hero = self.j.hero()
        if hero is not None and not k.blank(k.picture(hero)):
            return hero
        drawn = None
        for tag in k.tags():
            if k.placed(tag):
                return tag
            if drawn is None and not k.blank(k.picture(tag)):
                drawn = tag
        return drawn

    def _first(self):
        """The step showing: the first that is neither done nor tapped away
        and that the game is ready for, or None. A step seen done is gone,
        kept by the cart's path, and comes back only with the others, as the
        last thing on the levels goes."""
        rows = self.ws.system.get(GONE, None)
        gone = rows.get(self._path(), 0) if isinstance(rows, dict) else 0
        if self.j.kinds().actors():
            self._stood = self._path()
        elif self._stood == self._path():
            self._stood = None
            if gone:
                gone = 0
                self._gone(0)
        if gone >= len(STEPS):
            return None
        tag = self.someone()
        was = gone
        while gone < len(STEPS) and self._did(gone, tag):
            gone += 1
        if gone != was:
            self._gone(gone)
        if gone == len(STEPS) or (gone and tag is None) \
                or (gone == 2 and not self.j.kinds().placed(tag)):
            return None
        return gone

    def _did(self, n, tag):
        if tag is None:
            return False
        k = self.j.kinds()
        if n == 0:
            return self.j.tab != "paint" or k.painted(k.picture(tag)) >= DRAWN
        if n == 1:
            return k.placed(tag)
        prog = self.j.program()
        for s in R.strips(prog, tag):
            for a in s.acts or ():
                got = R.action_of(prog, a) or ""
                if got == "walk" or got.startswith("move:"):
                    return True
        return False

    def _gone(self, n):
        rows = self.ws.system.get(GONE, None)
        rows = dict(rows) if isinstance(rows, dict) else {}
        rows[self._path()] = n
        self.ws.system.set(GONE, rows)
        self.ws.mark_dirty()

    def step_tab(self):
        """The tab the showing first step is taken on, or None."""
        return STEPS[self.step][0] if self.kind is None and self.step is not None else None

    def _first_path(self, n):
        """The hand's steps for the drawing and the placing: the tab, then
        what is tapped there."""
        tab = STEPS[n][0]
        if self.j.tab != tab:
            return [lambda t: t == ("tab", tab)]
        k = self.j.kinds()
        if n == 0:
            pic = self.j.paintview().pic
            if type(pic) is not str:
                return [lambda t: t == ("drawer", "things"), lambda t: t[0] == "pic"
                        and type(t[1]) is str]
            return [lambda t: t == ("grid",)] if k.blank(k.picture(pic)) else []
        m = self.j.mapview()
        if m.count() == 0:
            return [lambda t: t == ("level", -1)]
        if type(m.stamp) is str and not k.blank(k.picture(m.stamp)):
            return [lambda t: t == ("grid",)]
        tag = self.someone()
        return [lambda t: t == ("drawer", "things"), lambda t: t == ("stamp", tag)]

    # -- what shows ---------------------------------------------------------------------

    def level(self):
        """The level whose challenge the showing level hint is: the frame's,
        or one it needs (§4.3)."""
        n = self.j.level
        if self.challenge(n) is None:
            return None
        return self.wanted(n)

    def goal_level(self):
        """The level whose goal card Moy's resting bubble shows and whose
        page's tab wears the ring (§4.4): while the frame's level earns a
        star and has none, its wanted level (§4.3); a level with its star
        whose needed fix went missing, that level; else None."""
        n = self.j.level
        if not self.earns(n):
            return None
        k = self.wanted(n)
        if k == n and n in self.stars():
            return None
        return k

    def asked(self):
        """The tag of the thing Moy asks about now (`_contacts`), or None."""
        for lv, tag, until in reversed(self.asks):
            if lv == self._level and until > self.clock:
                return tag
        return None

    def current(self):
        """(kind, its challenge's level or None, stage), or None; a first
        step's (FIRST, its number, 2)."""
        if self.kind is None:
            return None if self.step is None else (FIRST, self.step, 2)
        if self.kind == LEVEL:
            n = self.level()
            if n is None:
                return None
            if not self.earns(n):
                return (STILL, n, self.stage)
            return (LEVEL, n, self.stage)
        return (self.kind, None, self.stage)

    def page(self):
        """The page the showing hint's step is on: its level's challenge's,
        the hero's for can't move; None for a hint on no page."""
        cur = self.current()
        if cur is None:
            return None
        if cur[0] == STILL:
            return self.j.hero()
        if cur[0] == FIRST:
            return self.someone() if self.step == 2 else None
        if cur[0] == LEVEL:
            return self.challenge(cur[1]).get("page")
        return None

    def there(self):
        """Whether the showing hint's page is open on the Rules tab."""
        page = self.page()
        return page is not None and self.j.tab == "rules" and self.j._page() == page

    def path(self):
        """The hand's steps (§4.4), each a test on a target the draw places,
        in the order the child takes them; [] where the hand has none. Hint 2
        has a hand; hint 1 has one where its page is open. Away from its
        page the path ends at the page's tab: the steps on a page are its
        targets, never another page's."""
        cur = self.current()
        if cur is None:
            return []
        kind, n, stage = cur
        there = self.there()
        if stage < 2 and not there:
            return []
        if kind == RUNAWAY_K:
            return [lambda t: t == ("undo", False)]
        if kind == FIRST and n < 2:
            return self._first_path(n)
        page = self.page()
        if page is None:
            return []
        steps = [lambda t: t == ("tab", "rules"), lambda t: t == ("page", page)]
        if not there:
            return steps
        if kind == STILL:
            return steps + self._rule_steps(page, "held:lr", "walk")
        if kind == FIRST:
            if page == self.j.hero():
                return steps + self._rule_steps(page, "held:lr", "walk")
            ss = R.strips(self.j.program(), page)
            way = R.way_of(ss[-1].when) if ss else None
            act = "move:" + (way if way in R.MOVES else "right")
            return steps + ([lambda t: t == ("add", len(ss) - 1, -1), lambda t: t == ("pick", act)]
                            if ss else self._rule_steps(page, "held:right", act))
        c = self.challenge(n)
        if c.get("solid") and not self.j.kinds().solid(page):
            return steps + [lambda t: t == ("solid", page)]
        if c.get("number"):
            i, k = self._tile_of(page, c["number"])
            if i is None:
                return steps
            return steps + [lambda t: t == ("tile", i, k), lambda t: t[0] == "num"
                            and t[1] == self._more(i, k)]
        rule = c.get("rule") or c.get("add")
        if isinstance(rule, list) and len(rule) == 2:
            return steps + self._rule_steps(page, rule[0], rule[1])
        return steps

    def _strip_of(self, page, when):
        """The last strip of `page` on trigger `when`, or None."""
        i = None
        for k, s in enumerate(R.strips(self.j.program(), page)):
            if s.when == when:
                i = k
        return i

    def _rule_steps(self, page, when, act):
        i = self._strip_of(page, when)
        if i is None:
            out = [lambda t: t == ("rule", -1, -1), lambda t: t == ("pick", when)]
        else:
            out = [lambda t: t == ("add", i, -1)]
        return out + [lambda t: t == ("pick", act)]

    def _tile_of(self, page, act):
        prog = self.j.program()
        for i, s in enumerate(R.strips(prog, page)):
            for k, a in enumerate(s.acts or ()):
                if R.action_of(prog, a) == act:
                    return i, k
        return None, None

    def _more(self, i, k):
        prog = self.j.program()
        n = R.number_of(R.strips(prog, self.j.page)[i].acts[k]) \
            if self.j.page is not None and i < len(R.strips(prog, self.j.page)) else None
        return min(10, (n or 0) + 2)

    def pointed(self, targets=None):
        """The rect the hand points at: the furthest step of the path the
        last draw placed a target for, so it follows the child pick by pick;
        and whether it is a picker's tile (it wears a ring). Of `targets`
        ((rect, target), ...) where given."""
        steps = self.path()
        targets = self.j._targets if targets is None else targets
        for k in range(len(steps) - 1, -1, -1):
            for r, t in targets:
                try:
                    hit = steps[k](t)
                except (IndexError, TypeError):
                    hit = False
                if hit:
                    return r, t[0] in ("pick", "num")
        return None
