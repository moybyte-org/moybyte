"""A stand-in home server for Moy Home's tests and for running the app on a PC:
the part of Home Assistant's REST API the app asks, written from its public
documentation (the REST, conversation, weather and media player pages), with a
small made-up house behind it. It holds none of its code.

    .venv/bin/python tests/fake_home.py [--port 8123] [--extra 1000]

prints its address and a token made for that run. The user the token stands
for is no administrator, as the app's guide asks for: `/api/template` and what
else the documentation keeps for one answers 401. A console signs in at it too
(the authentication page): its sign-in page has one key and asks no password.

What a test turns: `home.states` (the entities), `home.asked` (each request:
method, path, its JSON), `home.up` (False hangs up on everyone), `home.slow`
(seconds before an answer), `home.big(n)` (n entities more), `home.line` (its
WebSocket: "whole", "old" with neither `subscribe_entities` nor templates, None
for a home with none), `home.lines` (each connection of it, to `drop()`),
`home.areas` (the room each entity is in), `home.user` (who every token stands
for, `is_admin` in it), `home.given` (the access tokens a sign-in was given),
`home.kept` (its refresh tokens: one taken out is one signed out), and
`home.instead`: called with (handler, method, path) for every request, and with
(handler, "LINE", message, say) for a command on the line, it is true where it
answered in the home's place.
"""

import argparse
import base64
import copy
import datetime
import hashlib
import html
import http.server
import io
import json
import secrets
import socket
import struct
import threading
import time
import zlib
from urllib.parse import parse_qsl, quote

import ws_server

DEG = "\u00b0C"
FAVOURITES = ["Morning Calm", "Kitchen Jazz", "Kids Party", "News"]


# An answer in steps, in the form a language model is asked for (moyhome.moy/steps.lua).
PANCAKES = """# Pancakes for four
- 200 g flour
- 2 eggs
- 300 ml milk
- salt, butter, sugar and a lemon
1. Whisk 200 g of flour, 2 eggs, 300 ml of milk and a pinch of salt until nothing is lumpy.
2. Leave the batter alone for 20 minutes. [20:00]
3. Melt a little butter in a pan, and pour in just enough batter to cover it.
4. Turn it when the edge is brown, about 1 minute a side. [1:00]
5. Keep them warm under a cloth, and eat them with sugar and lemon."""


MOVES = {("lock", "lock"): "locked", ("lock", "unlock"): "unlocked", ("cover", "open_cover"): "open",
         ("cover", "close_cover"): "closed", ("alarm_control_panel", "alarm_disarm"): "disarmed",
         ("alarm_control_panel", "alarm_arm_home"): "armed_home", ("alarm_control_panel", "alarm_arm_away"): "armed_away"}
CODE = "2580"           # the alarm's


def _png(side, top, bottom):
    """A picture of two colours, `side` pixels square."""
    rows = b"".join(b"\0" + bytes(top if y < side // 2 else bottom) * side for y in range(side))

    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data)))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", side, side, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def cover(kind="png"):
    """A cover the console's picture part reads: a "png" of 128 pixels square, a "jpeg" of 640 as
    a speaker hands one over, or a "progressive" one, which it does not read."""
    if kind == "png":
        return _png(128, (91, 91, 230), (232, 120, 77))
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (640, 640), (91, 91, 230))
    d = ImageDraw.Draw(im)
    d.rectangle((0, 320, 640, 640), fill=(232, 120, 77))
    d.ellipse((200, 200, 440, 440), fill=(250, 236, 200))
    out = io.BytesIO()
    im.save(out, "JPEG", quality=88, progressive=kind == "progressive")
    return out.getvalue()


def _now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


class Home:
    def __init__(self, port=0, host="127.0.0.1"):
        self.token = secrets.token_urlsafe(48)
        self.user = {"id": secrets.token_hex(16), "name": "Kitchen screen", "is_owner": False, "is_admin": False,
                     "credentials": [], "mfa_modules": []}
        self.codes, self.kept, self.given = {}, set(), set()
        self.asked_in_vain = 0          # the logins it refused, which a real one counts too
        self.states, self.asked = {}, []
        self.up, self.slow = True, 0
        self.line, self.lines, self.errors = "whole", [], []
        self.instead = lambda *a: False
        self.on = []                    # the lines that are up
        self.areas = {}
        self.talks = {}                 # conversation id -> the sentences said
        self.answered_by = []           # each sentence's agent, the built-in one where none was named
        self.picture = _png(320, (91, 91, 230), (232, 120, 77))
        self._house()
        for e in self.states:
            for room in ("Living room", "Kitchen", "Bedroom"):
                if room.lower().replace(" ", "_") in e:
                    self.areas[e] = room
        self.areas["light.hall_light"] = "Hallway"      # not as its name says
        home = self

        class Handler(_Handler):
            pass
        Handler.home = home
        self.server = http.server.ThreadingHTTPServer((host, port), Handler)
        self.server.daemon_threads = True
        self.url = "http://%s:%d" % (host, self.server.server_address[1])
        self._thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self._thread.start()

    def close(self):
        self.up = False
        self.server.shutdown()
        self.server.server_close()

    def knows(self, token):
        ok = token == self.token or token in self.given
        self.asked_in_vain += not ok
        return ok

    # -- signing in (developers.home-assistant.io/docs/auth_api) --------------

    def allow(self, ask):
        """The way back to who asked, with a code."""
        code = secrets.token_hex(16)
        self.codes[code] = ask
        back = ask["redirect_uri"]
        return "%s%scode=%s&state=%s" % (back, "&" if "?" in back else "?", code, quote(ask["state"], safe=""))

    def tokens(self, form):
        """`/auth/token`'s (status, answer)."""
        out = {"access_token": secrets.token_urlsafe(32), "token_type": "Bearer", "expires_in": 1800}
        if form.get("grant_type") == "refresh_token":
            if form.get("refresh_token") not in self.kept:
                return 400, {"error": "invalid_grant"}
        else:
            ask = self.codes.pop(form.get("code"), None)
            if ask is None or ask["client_id"] != form.get("client_id"):
                return 400, {"error": "invalid_request", "error_description": "Invalid code"}
            says = hashlib.sha256(form.get("code_verifier", "").encode()).digest()
            if ask.get("code_challenge") != base64.urlsafe_b64encode(says).decode().rstrip("="):
                return 400, {"error": "invalid_grant"}
            out["refresh_token"] = secrets.token_hex(64)
            self.kept.add(out["refresh_token"])
        self.given.add(out["access_token"])
        return 200, out

    # -- the house ------------------------------------------------------------

    def put(self, entity, state, **attributes):
        now = _now()
        self.states[entity] = {
            "entity_id": entity, "state": str(state), "attributes": attributes,
            "last_changed": now, "last_reported": now, "last_updated": now,
            "context": {"id": secrets.token_hex(13), "parent_id": None, "user_id": None}}
        return self.states[entity]

    def _sensor(self, name, title, kind, value, unit):
        self.put("sensor." + name, value, state_class="measurement", unit_of_measurement=unit,
                 device_class=kind, friendly_name=title)

    def _lamp(self, name, title, brightness=None, whites=None, kelvin=None, **more):
        """A lamp, on where it has a brightness (0 to 255), and one of many whites where it has two."""
        self.put("light." + name, "on" if brightness else "off", brightness=brightness, friendly_name=title,
                 supported_color_modes=["color_temp"] if whites else ["brightness"],
                 **(dict(min_color_temp_kelvin=whites[0], max_color_temp_kelvin=whites[1],
                         color_temp_kelvin=kelvin if brightness else None) if whites else {}), **more)

    def _player(self, name, title, state="idle", **more):
        self.put("media_player." + name, state, volume_level=0.3, is_volume_muted=False,
                 source_list=list(FAVOURITES), group_members=["media_player." + name],
                 device_class="speaker", friendly_name=title, supported_features=4127295, **more)

    def _house(self):
        self.put("conversation.home_assistant", "unknown", friendly_name="Home Assistant")
        self.put("conversation.kitchen_helper", "unknown", friendly_name="Kitchen helper")
        self._sensor("living_room_temperature", "Living room temperature", "temperature", 21.4, DEG)
        self._sensor("living_room_humidity", "Living room humidity", "humidity", 48, "%")
        self._sensor("kitchen_temperature", "Kitchen temperature", "temperature", 22.1, DEG)
        self._sensor("kitchen_humidity", "Kitchen humidity", "humidity", 52, "%")
        self._sensor("bedroom_temperature", "Bedroom temperature", "temperature", "unavailable", DEG)
        self.put("weather.home", "partlycloudy", temperature=16.0, temperature_unit=DEG, humidity=62,
                 pressure=1019.0, pressure_unit="hPa", wind_speed=11.2, wind_speed_unit="km/h",
                 precipitation_unit="mm", attribution="Made up", friendly_name="Home",
                 supported_features=3)
        self._player("living_room", "Living room", "playing", media_content_type="music",
                     media_title="Paper Boats", media_artist="Milo & The Pines",
                     media_album_name="Harbour", media_duration=214, media_position=61,
                     media_position_updated_at=_now())
        self._player("kitchen", "Kitchen")
        # What it asks about each time.
        self.put("lock.front_door", "locked", supported_features=0, friendly_name="Front door")
        self.put("alarm_control_panel.house", "armed_home", code_format="number", code_arm_required=False,
                 supported_features=3, friendly_name="House alarm")
        self.put("cover.garage", "closed", device_class="garage", supported_features=3, friendly_name="Garage door")
        # What the app must never offer, and what it does not show yet.
        self.put("binary_sensor.front_door", "off", device_class="door", friendly_name="Front door")
        self.put("cover.bedroom_blind", "closed", device_class="blind", supported_features=3, friendly_name="Bedroom blind")
        self.put("valve.water", "open", friendly_name="Water main")
        self.put("switch.heater", "off", friendly_name="Heater")
        for id_, kind, name in (("kitchen_sink", "moisture", "Kitchen sink"), ("hall_smoke", "smoke", "Hall")):
            self.put("binary_sensor." + id_, "off", device_class=kind, friendly_name=name)
        self._lamp("kitchen_ceiling", "Kitchen ceiling", 204, whites=(2200, 6500), kelvin=2700)
        self._lamp("kitchen_island", "Kitchen island", 204, whites=(2200, 6500), kelvin=2700)
        self._lamp("kitchen_window", "Kitchen window", 77)
        self._lamp("living_room_floor_lamp", "Living room floor lamp", 102, whites=(2700, 5000), kelvin=2700)
        self._lamp("living_room_shelf", "Living room shelf")
        self._lamp("bedroom_lamp", "Bedroom lamp")
        self._lamp("hall_light", "Hall light", 180)
        self.put("light.porch", "off", supported_color_modes=["onoff"], friendly_name="Porch light")
        # a group of the home's own, whose lamps stand above one by one
        self._lamp("all_lights", "All lights", 180, entity_id=["light.kitchen_ceiling", "light.hall_light"])

    def big(self, n):
        """`n` more entities, each with the attributes a real one carries."""
        for i in range(n):
            self.put("sensor.extra_%d" % i, i, state_class="measurement", unit_of_measurement="W",
                     device_class="power", friendly_name="Extra plug %d power" % i,
                     options=["a", "b"], icon="mdi:flash", note='a "quoted" \\ {brace} [list]')

    # -- what is asked of it --------------------------------------------------

    def forecast(self, kind):
        start = datetime.datetime.now(datetime.timezone.utc).replace(minute=0, second=0, microsecond=0)
        step = datetime.timedelta(hours=1) if kind == "hourly" else datetime.timedelta(days=1)
        looks = ["partlycloudy", "cloudy", "rainy", "rainy", "cloudy", "sunny", "sunny", "clear-night"]
        out = []
        for i in range(24 if kind == "hourly" else 7):
            row = {"datetime": (start + step * i).isoformat(), "condition": looks[i % len(looks)],
                   "temperature": 16.0 + (i % 5), "precipitation_probability": (i * 10) % 100,
                   "precipitation": 0.0, "humidity": 60, "wind_speed": 11.2, "wind_bearing": 200.0}
            if kind != "hourly":
                row["templow"] = 9.0 + (i % 3)
            out.append(row)
        return out

    def service(self, domain, name, data, wants):
        """(status, answer) of an action: the states it changed, and what it
        returns where one was asked for."""
        targets = data.get("entity_id") or []
        targets = [targets] if isinstance(targets, str) else list(targets)
        returns = (domain, name) in (("weather", "get_forecasts"), ("media_player", "browse_media"))
        if returns != wants:
            return 400, {"message": "Service call requires responses but caller did not ask for responses"
                         if returns else "Service does not support responses. Remove return_response from request."}
        if any(t not in self.states for t in targets):
            return 200, []
        if (domain, name) == ("weather", "get_forecasts"):
            if data.get("type") not in ("daily", "hourly", "twice_daily"):
                return 400, {"message": "required key not provided @ data['type']"}
            answer = {t: {"forecast": self.forecast(data["type"])} for t in targets}
        elif returns:
            answer = {t: {"title": "Sonos Favorites", "media_class": "directory",
                          "media_content_type": "favorites", "media_content_id": "",
                          "children_media_class": "directory", "can_play": False, "can_expand": True,
                          "thumbnail": None, "not_shown": 0,
                          "children": [{"title": f, "media_class": "music",
                                        "media_content_type": "favorite_item_id",
                                        "media_content_id": "FV:2/%d" % i, "can_play": True,
                                        "can_expand": False, "thumbnail": None}
                                       for i, f in enumerate(FAVOURITES)]} for t in targets}
        else:
            changed = [self._act(domain, name, self.states[t], data) for t in targets]
            if None in changed:
                return 400, {"message": "Bad request"}
            return 200, changed
        return 200, {"changed_states": [], "service_response": answer}

    def _act(self, domain, name, e, data):
        a = e["attributes"]
        if domain == "media_player":
            if name == "media_play_pause":
                e["state"] = "paused" if e["state"] == "playing" else "playing"
            elif name in ("media_play", "media_pause"):
                e["state"] = {"media_play": "playing", "media_pause": "paused"}[name]
            elif name in ("media_next_track", "media_previous_track"):
                a["media_title"] = "Lighthouse" if name == "media_next_track" else "Paper Boats"
            elif name == "volume_set":
                if not 0 <= data.get("volume_level", -1) <= 1:
                    return None
                a["volume_level"] = data["volume_level"]
            elif name == "select_source":
                if data.get("source") not in a["source_list"]:
                    return None
                e["state"], a["source"] = "playing", data["source"]
                a["media_title"], a["media_artist"] = data["source"], ""
            elif name == "join":
                a["group_members"] = [e["entity_id"]] + list(data["group_members"])
            elif name == "unjoin":
                a["group_members"] = [e["entity_id"]]
            else:
                return None
        elif domain in ("lock", "cover", "alarm_control_panel"):
            to = MOVES.get((domain, name))
            if to is None:
                return None
            if domain == "alarm_control_panel" and (name == "alarm_disarm" or a["code_arm_required"]) and data.get("code") != CODE:
                return None
            e["state"] = to
        elif name in ("turn_on", "turn_off"):
            e["state"] = name[5:]
            if domain == "light":
                on = name == "turn_on"
                if set(data) - {"entity_id", "brightness_pct", "color_temp_kelvin"} or not on and len(data) > 1:
                    return None
                if "onoff" not in a["supported_color_modes"]:
                    pct = data.get("brightness_pct")
                    a["brightness"] = (round(pct * 2.55) if pct else a["brightness"] or 255) if on else None
                if "color_temp" in a["supported_color_modes"]:
                    a["color_temp_kelvin"] = data.get("color_temp_kelvin", a["color_temp_kelvin"] or 2700) if on else None
        else:
            return None
        e["last_changed"] = e["last_updated"] = _now()
        return e

    def converse(self, data):
        text = str(data.get("text", ""))
        talk = data.get("conversation_id")
        if talk not in self.talks:
            talk = secrets.token_hex(13).upper()
            self.talks[talk] = []
        self.talks[talk].append(text)
        kind, more = "query_answer", {"success": [], "failed": []}
        low = text.partition("\n\n")[0].lower()         # the rest says how to answer
        agent = data.get("agent_id") or "conversation.home_assistant"
        self.answered_by.append(agent)
        built_in = agent == "conversation.home_assistant"
        if "what time" in low:
            say = datetime.datetime.now().strftime("It is %H:%M")
        elif "the date" in low:
            say = datetime.date.today().strftime("%B %-d, %Y")
        elif "temperature" in low:
            say = "It is 21.4 degrees in the living room."
        elif "pause" in low:
            self.states["media_player.living_room"]["state"] = "paused"
            kind, say = "action_done", "Paused the living room."
            more["success"] = [{"name": "Living room", "type": "entity", "id": "media_player.living_room"}]
        elif not built_in and ("recipe" in low or "pancake" in low):
            say = PANCAKES
        elif not built_in and "sky blue" in low:
            say = "Air scatters the sun's blue light more than its red, so blue comes from every side."
        elif not built_in and "bear" in low:
            say = "A small bear counted the stars every night until the stars began to count back."
        else:
            kind, say, more = "error", "Sorry, I couldn't understand that", {"code": "no_intent_match"}
        return {"response": {"speech": {"plain": {"speech": say, "extra_data": None}}, "card": {},
                             "language": "en", "response_type": kind, "data": more},
                "conversation_id": talk, "continue_conversation": False}


class _Handler(http.server.BaseHTTPRequestHandler):
    home = None

    def _say(self, status, body, kind="application/json"):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _hang_up(self):
        self.close_connection = True
        self.connection.shutdown(socket.SHUT_RDWR)

    # -- the line (developers.home-assistant.io/docs/api/websocket, and the two
    # commands its own page lives by) ------------------------------------------

    def _line(self):
        home = self.home
        key = self.headers["Sec-WebSocket-Key"].encode()
        self.send_response(101)
        self.send_header("Upgrade", "websocket")
        self.send_header("Connection", "Upgrade")
        self.send_header("Sec-WebSocket-Accept", base64.b64encode(hashlib.sha1(key + ws_server.GUID).digest()).decode())
        self.end_headers()
        self.wfile.flush()
        self.close_connection = True
        c, sent, lock, gone_ = ws_server.Conn(home, self.connection, b""), {}, threading.Lock(), []

        def say(**what):
            with lock:
                if not gone_:
                    c.text(json.dumps(what, ensure_ascii=False))

        def small(e):
            return {"s": e["state"], "a": copy.deepcopy(e["attributes"]), "c": e["context"]["id"], "lc": 1766880000.5}

        def changes():
            """What moved since it was last told, as Home Assistant writes it."""
            while home.up and not gone_:
                time.sleep(0.02)
                for id_, (follows, asked) in list(sent.items()):
                    diff, gone_now = {}, [k for k in follows if k not in home.states]
                    came = {k: small(home.states[k]) for k in asked if k not in follows and k in home.states}
                    for k in gone_now:
                        del follows[k]
                    follows.update(came)
                    if gone_now or came:
                        say(id=id_, type="event", event={**({"a": came} if came else {}), **({"r": gone_now} if gone_now else {})})
                    for k, was in follows.items():
                        e = home.states.get(k)
                        now = small(e) if e else was
                        if now == was:
                            continue
                        more = {x: v for x, v in now["a"].items() if was["a"].get(x, ...) != v}
                        gone = [x for x in was["a"] if x not in now["a"]]
                        diff[k] = {"+": dict({"lu": 1766880001.5}, **({"s": now["s"]} if now["s"] != was["s"] else {}),
                                             **({"a": more} if more else {})), **({"-": {"a": gone}} if gone else {})}
                        follows[k] = now
                    if diff:
                        say(id=id_, type="event", event={"c": diff})
            try:
                self.connection.shutdown(socket.SHUT_RDWR)      # no goodbye
            except OSError:                     # (gone already)
                pass
        threading.Thread(target=changes, daemon=True).start()
        try:
            say(type="auth_required", ha_version="2026.12.3")
            got = c.recv()
            home.lines.append(c)
            sent_ = json.loads(got[1]) if got else {}
            if sent_.get("type") != "auth" or not home.knows(sent_.get("access_token")):
                say(type="auth_invalid", message="Invalid access token or password")
                return c.close(1000)
            home.on.append(c)
            say(type="auth_ok", ha_version="2026.12.3")
            while True:
                got = c.recv()
                if got is None:
                    return
                msg = json.loads(got[1])
                self._command(msg, say, sent, small)
        except (OSError, ValueError):
            pass
        finally:
            if c in home.on:
                home.on.remove(c)
            with lock:
                gone_.append(True)

    def _command(self, msg, say, sent, small):
        home, id_, kind = self.home, msg["id"], msg["type"]

        def result(ok, what=None):
            say(id=id_, type="result", success=ok, **({"result": what} if ok else {"error": {"code": what, "message": ""}}))
        if home.instead(self, "LINE", msg, say):
            return
        if kind == "subscribe_entities" and home.line == "whole":
            has = {k: small(home.states[k]) for k in msg["entity_ids"] if k in home.states}
            result(True)
            say(id=id_, type="event", event={"a": has} if has else {})
            sent[id_] = has, msg["entity_ids"]
        elif kind == "call_service":
            data = msg.get("service_data") or {}
            home.asked.append(("LINE", "/api/services/%s/%s" % (msg["domain"], msg["service"]), data))
            status, _ = home.service(msg["domain"], msg["service"], data, False)
            result(*((True, {"context": {}}) if status == 200 else
                     (False, "service_validation_error" if msg["domain"] == "alarm_control_panel" else "home_assistant_error")))
        elif kind == "render_template" and home.line == "whole":
            ids = json.loads(msg["template"].partition(" in ")[2].partition(" %}")[0])
            result(True)
            say(id=id_, type="event", event={"result": "".join("%s\t%s\n" % (e, home.areas.get(e, "")) for e in ids),
                                             "listeners": {}})
        elif kind == "conversation/process":
            home.asked.append(("LINE", "/api/conversation/process", msg))
            result(True, home.converse(msg))
        elif kind == "auth/current_user":
            result(True, home.user)
        elif kind == "unsubscribe_events":
            sent.pop(msg["subscription"], None)
            result(True)
        else:
            result(False, "unknown_command")

    def _sign_in(self, method, path, query, sent):
        """The pages a sign-in asks: True where `path` is one."""
        home = self.home
        if path == "/.well-known/oauth-authorization-server":
            self._say(200, {"authorization_endpoint": "/auth/authorize", "token_endpoint": "/auth/token",
                            "revocation_endpoint": "/auth/revoke", "response_types_supported": ["code"],
                            "code_challenge_methods_supported": ["S256"]})
        elif path == "/auth/authorize":
            self._say(200, ('<!doctype html><meta name=viewport content="width=device-width"><title>Pretend home</title>'
                            '<h1>A pretend home</h1><p>Nobody lives here, so it asks no password.'
                            '<p><a id="in" href="%s">Sign in as %s</a>'
                            % (html.escape(home.allow(dict(parse_qsl(query)))), html.escape(home.user["name"]))
                            ).encode(), "text/html; charset=utf-8")
        elif path == "/auth/token" and method == "POST":
            self._say(*home.tokens(dict(parse_qsl(sent.decode()))))
        elif path == "/auth/revoke" and method == "POST":
            home.kept.discard(dict(parse_qsl(sent.decode())).get("token"))
            self._say(200, b"")
        else:
            return False
        return True

    def _serve(self, method):
        home = self.home
        sent = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if not home.up:
            return self._hang_up()
        if home.slow:
            time.sleep(home.slow)
        if home.instead(self, method, self.path):
            return None
        path, _, query = self.path.partition("?")
        if self._sign_in(method, path, query, sent):
            return None
        try:
            data = json.loads(sent) if sent else {}
        except ValueError:
            return self._say(400, {"message": "Invalid JSON specified."})
        if home.line and path == "/api/websocket" and "Sec-WebSocket-Key" in self.headers:
            return self._line()
        home.asked.append((method, self.path, data))
        if not home.knows((self.headers.get("Authorization") or "").removeprefix("Bearer ")):
            return self._say(401, b"401: Unauthorized", "text/plain; charset=utf-8")
        part = path.strip("/").split("/")
        if part[:1] != ["api"]:
            return self._say(404, b"404: Not Found", "text/plain; charset=utf-8")
        part = part[1:]
        if method == "GET" and not part:
            return self._say(200, {"message": "API running."})
        if method == "GET" and part == ["states"]:
            return self._say(200, list(home.states.values()))
        if method == "GET" and part[0] == "states" and len(part) == 2:
            e = home.states.get(part[1])
            return self._say(200, e) if e else self._say(404, {"message": "Entity not found."})
        if method == "GET" and part[0] == "media_player_proxy" and len(part) == 2:
            if home.states.get(part[1], {}).get("state") == "playing":
                return self._say(200, home.picture, "image/png" if home.picture[1:4] == b"PNG" else "image/jpeg")
            return self._say(404, b"", "text/plain")
        if method == "POST" and part[0] == "services" and len(part) == 3:
            if part[1] not in {e.partition(".")[0] for e in home.states}:
                return self._say(400, {"message": "Bad request"})
            return self._say(*home.service(part[1], part[2], data, "return_response" in query))
        if method == "POST" and part == ["conversation", "process"]:
            return self._say(200, home.converse(data))
        if method == "POST" and part == ["template"]:
            return self._say(401, b"401: Unauthorized", "text/plain; charset=utf-8")
        return self._say(404, b"404: Not Found", "text/plain; charset=utf-8")

    def do_GET(self):  # noqa: N802
        self._serve("GET")

    def do_POST(self):  # noqa: N802
        self._serve("POST")

    def log_message(self, *a):
        pass


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--port", type=int, default=8123)
    ap.add_argument("--host", default="127.0.0.1", help="the address it listens on: this computer's own on the "
                    "local network, for a console on glass")
    ap.add_argument("--extra", type=int, default=0, help="how many entities more")
    a = ap.parse_args()
    home = Home(a.port, a.host)
    home.big(a.extra)
    print("address  %s\ntoken    %s" % (home.url, home.token), flush=True)
    try:
        home._thread.join()
    except KeyboardInterrupt:
        home.close()


if __name__ == "__main__":
    main()
