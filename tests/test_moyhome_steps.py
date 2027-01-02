"""Moy Home reads an answer in steps by its signs (steps.lua), in any language and in the habits
language models have, and shows it a step at a time with a timer that goes on elsewhere."""

from pathlib import Path

import pytest

import fake_home
from test_moyhome_doors import ask  # noqa: F401 -- a fixture
from test_moyhome_pages import FOOT, W_, _recipe, _title, _until, hand  # noqa: F401 -- a fixture

CART = Path(__file__).parent / "fixtures" / "apps" / "moyhome.moy"
SHOWN = "home_now().shown."

# (the answer, its title, what is needed, the steps, their waits)
STEPS = {
    "as asked": ("# Pancakes\n- 2 eggs\n- 300 ml milk\n1. Whisk it all.\n2. Leave it for 20 minutes. [20:00]\n3. Bake.",
                 "Pancakes", ["2 eggs", "300 ml milk"], ["Whisk it all.", "Leave it for 20 minutes.", "Bake."], [0, 1200, 0]),
    "a sentence before and after": (
        "Sure! Here is a simple one:\n\n# Tomato soup\n\n- 1 kg tomatoes\n\n1. Chop them.\n\n2. Cook them. [25:00]\n\n"
        "Enjoy your meal!",
        "Tomato soup", ["1 kg tomatoes"], ["Chop them.", "Cook them. Enjoy your meal!"], [0, 1500]),
    "bold everywhere": (
        "**Omelette**\n\n**You need:**\n- **3 eggs**\n- *salt*\n\n**What to do:**\n1. **Beat** the eggs with `salt`.\n"
        "2. **Fry** them. **[03:00]**",
        "Omelette", ["3 eggs", "salt"], ["Beat the eggs with salt.", "Fry them."], [0, 180]),
    "headings and rules": (
        "## Bread ##\n\n---\n\n### You need\n* 500 g flour\n* 1\u00bd tsp salt\n\n### Steps\n1. Knead.\n2. Let it rise. [1:30:00]\n"
        "\n***\n\n### Tips\n",
        "Bread", ["500 g flour", "1\u00bd tsp salt"], ["Knead.", "Let it rise."], [0, 5400]),
    "steps with headings of their own": (
        "# Tea\n\n- tea\n\n1. **Boil**\n   Bring the water to the boil.\n\n2. **Steep:**\n   - leave it alone [4:00]\n   - take the leaves out",
        "Tea", ["tea"], ["Boil. Bring the water to the boil.",
                         "Steep: \u2022 leave it alone \u2022 take the leaves out"], [0, 240]),
    "brackets for numbers": ("# A wheel\n\u2022 a spanner\n1) Loosen the nuts.\n2) Lift the car.\n3) Change it.",
                             "A wheel", ["a spanner"], ["Loosen the nuts.", "Lift the car.", "Change it."], [0, 0, 0]),
    "every number a one": ("# Rice\n- rice\n1. Wash it.\n1. Boil it. [12:00]", "Rice", ["rice"], ["Wash it.", "Boil it."], [0, 720]),
    "no title": ("- 2 lemons\n- sugar\n1. Press them.\n2. Stir.", "", ["2 lemons", "sugar"], ["Press them.", "Stir."], [0, 0]),
    "nothing needed": ("# Plank\n1. Lie down.\n2. Hold. [0:45]\n3. Rest. [1:00]", "Plank", [], ["Lie down.", "Hold.", "Rest."], [0, 45, 60]),
    "Windows lines": ("# Tost\r\n- hleb\r\n1. Ise\u010di 1.5 cm hleba.\r\n2. Pr\u017ei. [2:00 min]\r\n",
                                         "Tost", ["hleb"], ["Ise\u010di 1.5 cm hleba.", "Pr\u017ei."], [0, 120]),
    "Serbian": ("# Pala\u010dinke\n- 2 jaja\n- 300 ml mleka\n1. Umutite testo.\n2. Neka odstoji 20 minuta. [20:00]",
                "Pala\u010dinke", ["2 jaja", "300 ml mleka"], ["Umutite testo.", "Neka odstoji 20 minuta."], [0, 1200]),
    "Serbian in Cyrillic": (
        "# \u041f\u0430\u043b\u0430\u0447\u0438\u043d\u043a\u0435\n- 2 \u0458\u0430\u0458\u0430\n- 300 \u043c\u043b \u043c\u043b\u0435\u043a\u0430\n"
        "1. \u0423\u043c\u0443\u0442\u0438\u0442\u0435 \u0442\u0435\u0441\u0442\u043e.\n"
        "2. **\u041d\u0435\u043a\u0430 \u043e\u0434\u0441\u0442\u043e\u0458\u0438** 20 \u043c\u0438\u043d\u0443\u0442\u0430. [20:00]",
        "\u041f\u0430\u043b\u0430\u0447\u0438\u043d\u043a\u0435", ["2 \u0458\u0430\u0458\u0430", "300 \u043c\u043b \u043c\u043b\u0435\u043a\u0430"],
        ["\u0423\u043c\u0443\u0442\u0438\u0442\u0435 \u0442\u0435\u0441\u0442\u043e.",
         "\u041d\u0435\u043a\u0430 \u043e\u0434\u0441\u0442\u043e\u0458\u0438 20 \u043c\u0438\u043d\u0443\u0442\u0430."], [0, 1200]),
}

# (the answer, how it is shown)
PLAIN = {
    "words": ("The sky is blue because air scatters blue light.",) * 2,
    "three facts": ("Three facts about bears:\n1. They sleep in winter.\n2. They swim well.\n3. They like **honey**.",
                    "Three facts about bears:\n1. They sleep in winter.\n2. They swim well.\n3. They like honey."),
    "a list": ("**Today**\n* milk\n* bread", "Today\n\u2022 milk\n\u2022 bread"),
    "steps in a sentence": ("First boil the water, then steep the tea for 4 minutes.",) * 2,
    "Markdown": ("## Bears\n\nA *small* bear, __not__ a `cub`, says [the book](https://example.org/a_b).\n\n---\n",
                 "Bears\n\nA small bear, not a cub, says the book."),
    "signs that are words": ("2 * 3 * 4 is 24, and light.living_room_lamp is on.",) * 2,
    "a time": ("The bus is at [10:15].", "The bus is at 10:15."),
    "one step": ("# Eggs\n1. Boil them.", "Eggs\n1. Boil them."),
}


@pytest.fixture
def steps(ask):  # noqa: F811
    ask((CART / "steps.lua").read_text())

    def read(text):
        ask("T = '%s'" % "".join("\\%03d" % b for b in text.encode()))
        ask("R = STEPS.read(T)")
        return ask
    return read


@pytest.mark.parametrize("name", STEPS)
def test_an_answer_in_steps_is_read(steps, name):
    text, title, needs, told, waits = STEPS[name]
    got = steps(text)
    assert got.value("R ~= nil") == "true"
    got("N, S, W = table.concat(R.needs, '|'), {}, {}; for i, s in ipairs(R.steps) do S[i], W[i] = s.text, s.secs end")
    assert got.value("R.title") == title
    assert got.value("N") == "|".join(needs)
    assert got.value("table.concat(S, '|')") == "|".join(told)
    assert got.value("table.concat(W, ' ')") == " ".join(map(str, waits))


@pytest.mark.parametrize("name", PLAIN)
def test_any_other_answer_is_shown_as_words_without_markdown_s_signs(steps, name):
    text, shown = PLAIN[name]
    got = steps(text)
    assert got.value("R") == "nil"
    assert got.value("(STEPS.plain(T):gsub('\\n', '|'))") == shown.replace("\n", "|")


def _said(hand):  # noqa: F811
    return [t for talk in hand.home.talks.values() for t in talk]


def test_a_language_model_is_told_the_form_and_the_person_does_not_see_it(hand):  # noqa: F811
    _recipe(hand, 1)
    (said,) = _said(hand)
    assert said.startswith("A recipe for pancakes\n\n") and "[10:00]" in said
    assert hand.value(SHOWN + "asked") == "A recipe for pancakes"


def test_the_built_in_agent_gets_the_words_alone(hand):  # noqa: F811
    hand.source()
    hand.lua("A = HomeAssistant({ address = '%s', secret = 'home', talker = 'conversation.home_assistant' });" % hand.home.url
             + "A:say('What time is it?', function(t) D = t end)")
    hand.tick(until="D")
    assert _said(hand) == ["What time is it?"]


def test_a_timer_goes_on_over_other_steps_and_rings_there(hand, monkeypatch):  # noqa: F811
    monkeypatch.setattr(fake_home, "PANCAKES", STEPS["Serbian in Cyrillic"][0])
    _recipe(hand, 2)
    assert hand.value(SHOWN + "dish") == STEPS["Serbian in Cyrillic"][1]
    assert hand.value(SHOWN + "step_wait") == "20:00"
    hand.tap(W_ * 37 // 100, FOOT)
    hand.tap(W_ * 62 // 100, FOOT)
    assert [hand.value(SHOWN + k) for k in ("step_no", "timing", "timer_does")] == ["1", "true", "Stop"]
    hand.lua("SHIFT = 1201")
    hand.until(lambda w: hand.value(SHOWN + "timing") == "false")
    hand.frames(20)
    assert hand.value(SHOWN + "timer_step") == "2"
    assert hand.ws.run.player.face.back()
    hand.frames(20)
    assert hand.value(SHOWN + "step_no") == "1", "back at the step the person was at"
    assert hand.where()[:2] == ("home", 1)
    hand.tap(W_ * 88 // 100, FOOT)
    assert hand.value(SHOWN + "step_no") == "2"


def test_a_timer_runs_in_home_s_bar_and_takes_no_room_from_the_page(hand):  # noqa: F811
    _recipe(hand, 2)
    hand.tap(W_ * 37 // 100, FOOT)
    hand.tap(W_ * 12 // 100, FOOT)
    _until(hand, lambda: hand.where()[1] == 0)
    assert [hand.value(SHOWN + k) for k in ("bar_is", "over")] == ["timer", "no"]
    hand.tap_open(W_ // 2, 53)                  # its key in the bar
    assert [hand.value(SHOWN + k) for k in ("rung_is", "timer_text")] == ["left", hand.value(SHOWN + "step")]
    hand.lua("SHIFT = 1201")                    # it ends while it is looked at: the same page says so
    _until(hand, lambda: hand.value(SHOWN + "rung_is") == "up")
    hand.frames(20)
    hand.tap(W_ // 2, FOOT)
    _until(hand, lambda: hand.where()[1] == 0)
    assert hand.value(SHOWN + "bar_is") == "dots"


def test_a_timer_is_stopped_on_its_page(hand):  # noqa: F811
    _recipe(hand, 2)
    hand.tap(W_ * 37 // 100, FOOT)
    hand.tap(W_ * 12 // 100, FOOT)
    _until(hand, lambda: hand.where()[1] == 0)
    hand.tap_open(W_ // 2, 53)
    hand.frames(10)
    hand.tap(W_ * 75 // 100, FOOT)
    _until(hand, lambda: hand.where()[1] == 0)
    assert [hand.value(SHOWN + k) for k in ("timing", "bar_is")] == ["false", "dots"]


def test_a_timer_that_ends_under_a_warning_waits_for_it(hand):  # noqa: F811
    """The warning keeps the page and its sound until somebody saw it."""
    _recipe(hand, 2)
    hand.lua("SOUNDS = {}; sfx = function(n) SOUNDS[#SOUNDS + 1] = n end")
    hand.tap(W_ * 37 // 100, FOOT)
    hand.tap(W_ * 12 // 100, FOOT)
    _until(hand, lambda: hand.where()[1] == 0)
    hand.lua("SHIFT = SHIFT + 1100")
    hand.home.states["binary_sensor.hall_smoke"]["state"] = "on"
    _until(hand, lambda: _title() == "Warning")
    _until(hand, lambda: hand.value("SOUNDS[1]") == "1")
    hand.lua("SHIFT = SHIFT + 101")
    hand.frames(40)
    hand.lua("SOUNDS = {}; SHIFT = SHIFT + 5")
    _until(hand, lambda: hand.value("SOUNDS[1]") == "1")
    assert _title() == "Warning"
    _until(hand, lambda: hand.value(SHOWN + "warn_ok") == "true")
    hand.frames(3)
    hand.tap(640, FOOT)
    _until(hand, lambda: _title() == "Timer" and hand.value(SHOWN + "rung_is") == "up")
    _until(hand, lambda: hand.value("SOUNDS[#SOUNDS]") == "0")
