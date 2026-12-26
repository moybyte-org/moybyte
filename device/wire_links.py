"""The links' provider: everything the console reaches the outside through,
constructed in one place for every console board (docs/history/kernel_survival_2026-10.md
section 2 item 1).

`build_desktop` (device/desktop_spine.py) calls `wire_links` once, after the
shared core wiring; the P4 desk asks `c6_updater_class` for its companion
radio's updater. What it builds, in this order, each a missing Settings row or
a notice rather than a boot failure when it cannot be built:

  ws.link              the ESP-NOW link, INERT until a multiplayer cart arms it
  ws.updater           the OTA updater over the board's store gate
  ws.cart_net          Get Carts' network (device/cart_net.py, over the kernel's client)
  ws.addon             the browser console add-on: an update's, and the confirm's tidy (runtime/carts/web_addon.py)
  ws.c6_updater        the companion radio's updater, where there is one
  ws.reboot_hook       the system menu's real reset
  ws.webhost           the web console, constructed and not started

The WiFi service itself is `make_wifi`, which the core wiring takes.
"""

from device_wifi import autoconnect_wifi
import device_wifi


def make_wifi(store, root):
    """The console's WiFi service over the store (device/device_wifi.py)."""
    return device_wifi.make_wifi(store, root)


def c6_updater_class():
    """The companion C6's updater class, or None on a build without a C6."""
    try:
        import moy_c6              # the radio this updater talks to
        from moy_ota_c6 import C6Updater
    except ImportError:            # no C6 on this board: no Settings row
        return None
    del moy_c6
    return C6Updater


from cart_net import CartNet  # noqa: F401 -- ws.cart_net's class, and the tests'


def wire_links(ws, link_id, update_dir, carts_root, with_sd, c6_updater, log,
               _census):
    """Attach the links to `ws`. `update_dir` is where the board's store put
    the updater's directory, `with_sd` the store gate the web console's writes
    go through (None where there is none), `c6_updater` the companion radio's
    updater class or None, `log(tag, msg)` the boot's sink and `_census` its
    stage meter."""
    # THE RADIO LINK (#7/#65): the console's one ESP-NOW owner. Built here,
    # INERT until a cart with the "multiplayer" permission runs (ws.link_arm
    # starts the radio: a console on its shelf has nobody to talk to).
    try:
        from players import make_link
        from ssh_service import name as console_name
        ws.link = make_link(board=link_id, name=console_name(ws))
        ws.net = True
    except Exception as exc:  # noqa: BLE001 -- no radio must never cost a console
        log("boot", "link unavailable: %s" % exc)
        ws.link = None
    _census("link")
    # OTA (#53): update_dir is where the board's store said (a copied image,
    # the pending marker), and every write -- the slot's included -- goes
    # through the console's store gate: the SD bracket where the card shares
    # the panel's bus, a plain call-through elsewhere.
    try:
        import moy_ota
        ws.updater = moy_ota.OtaUpdater(ws.with_sd, update_dir=update_dir)
    except Exception as exc:  # noqa: BLE001
        log("boot", "OTA updater unavailable: %s" % exc)
    if ws.updater is not None:
        try:
            if ws.updater.installer():
                import moy_ota_card
                ws.updater.images = moy_ota_card.CardImages(ws.updater)
        except Exception as exc:  # noqa: BLE001
            log("boot", "the card's OS images unavailable: %s" % exc)
        try:
            ws.updater.set_wifi(ws.wifi, go_online=lambda: autoconnect_wifi(ws.wifi))
        except Exception as exc:  # noqa: BLE001
            log("boot", "OTA wifi wiring failed: %s" % exc)
        # An image a computer sent, on trial until it is kept: the card's
        # images are put in order before anything else asks for them.
        try:
            if ws.updater.installer():
                import moy_ota_trial
                ws.updater.trial = moy_ota_trial.Trial(ws.updater)
                ws.updater.trial.settle()
        except Exception as exc:  # noqa: BLE001
            log("boot", "update trial unavailable: %s" % exc)
    # The network Get Carts fetches indexes and carts through (#124), over the
    # kernel's client; the app takes its own radio lease.
    ws.cart_net = CartNet(ws.wifi, autoconnect_wifi)
    # The browser console add-on (runtime/carts/web_addon.py): the release's own
    # index beside the update manifest is one more Get Carts reads; an update
    # installs the add-on its new image names from it before the reboot
    # (update_ui's download), and the confirm takes the ones that no longer
    # fit off the shelf (desktop_spine.make_service, `tidy`).
    if ws.updater is not None:
        try:
            import web_addon
            from shell_servers import ShellInstall
            ws.cart_own = ws.updater.own_index()
            ws.addon = web_addon.AddonStep(ShellInstall(ws), ws.updater.own_index,
                                           absent=True, reserve=web_addon.CONSOLE_RESERVE)
        except Exception as exc:  # noqa: BLE001
            log("boot", "browser console add-on step unavailable: %s" % exc)
    if c6_updater is not None and ws.updater is not None:
        # The companion radio's own updater (#7/#58): Settings -> UPGRADE C6
        # RADIO. Failure is a missing Settings row, never a boot failure.
        try:
            ws.c6_updater = c6_updater(ws.updater)
        except Exception as exc:  # noqa: BLE001
            log("boot", "C6 updater unavailable: %s" % exc)
    try:
        import machine
        ws.reboot_hook = machine.reset
    except Exception as exc:  # noqa: BLE001
        log("boot", "reboot hook unavailable: %s" % exc)
    _census("ota")
    # WEB CONSOLE (moycore plan 3.4 pull half): the wasm console baked into
    # the image, served from the board. Constructed, NOT started -- __init__
    # binds no socket, so injecting it only makes the Settings row appear.
    try:
        from console_webhost import make_webhost, own_copy
        ws.console_offline = own_copy(ws)
        ws.webhost = make_webhost(ws, carts_root,
                                  autoconnect=autoconnect_wifi,
                                  with_sd=with_sd)
    except Exception as exc:  # noqa: BLE001
        log("boot", "web console unavailable: %s" % exc)
    _census("webhost")
