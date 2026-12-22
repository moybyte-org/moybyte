"""The dev channel's link words: `link`, `web`, `recv`, and the tier-1
sideload lines `moy?`, `moy-put`, `moy-del`, `moy-rescan` and `moy-run` (see
runtime/boot/devch_input.py for the shape of a word). `recv` and `moy-put` leave
the line discipline, so the byte readers they hand the stream to stay the
channel's (DevChannel._recv, DevChannel._moy_put).
"""


def _find_cart(ws, name):
    """Find a cart dict on `ws` by exact or case-insensitive title/id, or the
    currently open cart when `name` is empty."""
    if not name:
        return getattr(ws, "cart", None)
    want = name.strip().lower()
    for it in getattr(getattr(ws, "carts", None), "all", ()) or ():
        if str(it.get("title") or "").lower() == want or str(it.get("id") or "").lower() == want:
            return it
    return None


def link(chan, ws, parts, line):
    # `link` alone reports; `link on|off` arms the radio by hand;
    # `link host [cart]`, `link look [cart]`, `link join [name]`, `link start`,
    # `link back`, `link leave`, `link pause [on|off]` drive the #350 lobby.
    lk = getattr(ws, "link", None)
    if lk is None:
        print("REMOTE link: no radio on this board")
        return
    action = parts[1] if len(parts) > 1 else ""
    if action == "on":
        ws.spine.wifi_hold("link")
        lk.start()
    elif action == "off":
        lk.stop()
        ws.spine.wifi_release("link")
    elif action == "rate" and len(parts) > 2:
        lk.rate_force = int(parts[2]) if parts[2] in ("30", "60") else None
    elif action == "check" and len(parts) > 2:
        lk.check_worlds(parts[2] == "on")
    elif action == "cart" and len(parts) > 2:
        lk.announce(" ".join(parts[2:]), 1)
    elif action == "look":
        ws.spine.wifi_hold("link")
        name = " ".join(parts[2:]) if len(parts) > 2 else ""
        it = _find_cart(ws, name)
        lk.looking((it.get("title") if it else name) or "", fps=it.get("fps") if it else None)
    elif action == "host":
        ws.spine.wifi_hold("link")
        name = " ".join(parts[2:]) if len(parts) > 2 else ""
        it = _find_cart(ws, name)
        title = (it.get("title") if it else name) or ""
        lk.lobby_host(ws, title,
                      cart_id=(it.get("id") if it else "") or "",
                      version=int((it.get("version") if it else 0) or 0),
                      fps=it.get("fps") if it else None, cart=it)
    elif action == "join":
        ws.spine.wifi_hold("link")
        want = (" ".join(parts[2:]) if len(parts) > 2 else "").strip().lower()
        from players import PROTO as _PROTO
        sessions = lk.sessions_for()
        pick = None
        for p in sessions:
            if p.proto != _PROTO or (p.want and p.have >= p.want):
                continue
            if not want or want in (p.name or "").lower() or want in (p.cart or "").lower():
                pick = p
                break
        if pick is not None:
            it = _find_cart(ws, pick.cart)
            lk.lobby_join(pick.mac, pick.lobby_id, pick.cart,
                          cart_id=pick.cart_id, version=pick.cart_version,
                          host_ch=pick.ch, fps=it.get("fps") if it else None)
        else:
            print("REMOTE link join: no matching host")
    elif action == "start":
        if lk.lobby_start(ws):
            title = lk.cart
            it = _find_cart(ws, title)
            if it is not None:
                ws.open(it, plan="nearby")
            elif getattr(ws, "cart", None) is not None:
                ws.start(plan="nearby")
        else:
            print("REMOTE link start: not ready")
    elif action == "back":
        lk.lobby_back(ws)
        ws.play_sheet.reopen_lobby(ws, lk.cart, "")
    elif action == "leave":
        lk.lobby_leave(ws)
        if ws.play_sheet.open:
            ws.play_sheet.close()
    elif action == "pause":
        np = getattr(ws, "netplay", None)
        if np is not None:
            np.pause(not (len(parts) > 2 and parts[2] == "off"))
    import json
    print("LINK %s" % json.dumps(lk.stats()))


def _settle(wh, limit_ms=25000):
    """The dev word answers with the outcome, so it waits out the join the
    Settings row never waits for: the switch's poll, the watchdog fed."""
    import time
    sleep_ms = getattr(time, "sleep_ms", None)
    waited = 0
    while getattr(wh, "joining", False) and waited < limit_ms:
        wh.poll()
        try:
            import moy_ota
            moy_ota.keep_alive()
        except ImportError:
            pass
        if sleep_ms is not None:
            sleep_ms(100)
        else:
            time.sleep(0.1)
        waited += 100
    wh.poll()


def web(chan, ws, parts, line):
    # Serve the browser console FROM this board (moy_webhost), in the
    # background, as Settings' switch does. The PAIRED url is what gets
    # printed -- its token pairs the browser that opens it, so
    # a bare address would be an address that signs nothing in.
    try:
        wh = getattr(ws, "webhost", None)
        if wh is None:
            print("WEB no service")
        else:
            if not wh.serving and not getattr(wh, "joining", False):
                ws.web.toggle()
            _settle(wh)
            url = ws.web.url() or wh.url()
            print("WEB %s %s" % (url, wh.error or ""))
    except Exception as exc:  # noqa: BLE001
        print("WEB ERR %s: %s" % (type(exc).__name__, exc))


def recv(chan, ws, parts, line):
    # The one command that leaves the line discipline: everything after
    # its newline is payload, not commands. See _recv.
    chan._recv(line, parts, ws)


def moy(chan, ws, parts, line):
    return chan._moy(ws, parts[0], parts, line) or False


WORDS = {"link": link, "web": web, "recv": recv,
         "moy?": moy, "moy-put": moy, "moy-del": moy, "moy-rescan": moy, "moy-run": moy}
