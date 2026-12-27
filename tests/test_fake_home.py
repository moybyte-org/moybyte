"""The pretend home (tests/fake_home.py) answers as the documented API does,
and refuses what a normal user's token is refused."""

import json
import urllib.error
import urllib.request

import pytest

from fake_home import Home


@pytest.fixture
def home():
    h = Home()
    yield h
    h.close()


def _ask(home, path, body=None, token=None):
    req = urllib.request.Request(home.url + path, None if body is None else json.dumps(body).encode(),
                                 {"Authorization": "Bearer " + (home.token if token is None else token)})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, None


def test_it_knows_its_token_and_what_an_admin_alone_may_do(home):
    assert _ask(home, "/api/states")[0] == 200
    assert _ask(home, "/api/states", token="wrong")[0] == 401
    assert _ask(home, "/api/template", {"template": "x"})[0] == 401


def test_a_service_changes_the_states_it_answers(home):
    players = [e for e in _ask(home, "/api/states")[1] if e["entity_id"].startswith("media_player.")]
    who = players[0]["entity_id"]
    code, _changed = _ask(home, "/api/services/media_player/volume_set",
                          {"entity_id": who, "volume_level": 0.25})
    assert code == 200
    assert _ask(home, "/api/states/" + who)[1]["attributes"]["volume_level"] == 0.25


def test_the_forecast_and_a_sentence_answer(home):
    sky = next(e["entity_id"] for e in _ask(home, "/api/states")[1] if e["entity_id"].startswith("weather."))
    code, got = _ask(home, "/api/services/weather/get_forecasts?return_response",
                     {"entity_id": sky, "type": "daily"})
    assert code == 200 and got["service_response"][sky]["forecast"][0]["condition"]
    code, got = _ask(home, "/api/conversation/process", {"text": "hello", "language": "en"})
    assert code == 200 and got["response"]["speech"]["plain"]["speech"]
