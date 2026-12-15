# Game controllers (2026-12)

Which gamepads a Moybyte console reads, by cable and over Bluetooth, and what
each of their buttons does. How a pad's report becomes the console's buttons is
`native/moy_input/moy_hid.h`'s THE PAD; the report-map parser is
`native/moy_input/moy_hidrep.h` (#26, #83).

## What the buttons do

One mapping for every pad, the same as the browser console's and the
simulator's. The face buttons go by where they sit, whatever is printed on
them:

| on the pad | on the console |
|---|---|
| d-pad, or the left stick pushed past half way | move, step a list |
| bottom face button (Xbox A, PlayStation Cross, Nintendo B) | `a`: choose, a game's A |
| right face button (Xbox B, Circle, Nintendo A) | `b`: back, a game's B |
| left face button (Xbox X, Square, Nintendo Y) | `x`: the menu of the card or row it is on (a right click's) |
| top face button (Xbox Y, Triangle, Nintendo X) | `y`: the more menu (Paint's More, Music's Player) |
| L / R shoulders | the tabs (the `l` and `r` buttons, which the router makes the tab keys, in a text field too), except in a game, which reads them raw |
| Back / Select / View / Create | `select` |
| Start / Menu / Options | `start`: the console's key (the system menu, a game's pause card) |
| the centre button (Xbox, PS, Home) | `home` |

Triggers, stick clicks, the right stick, touchpads and motion sensors do
nothing yet. A game reads the pad with `btn()` as it reads any controller.

While a pad is the input in use, every band names its buttons and no
keyboard's letter. Every shell surface is entered, used and left with the pad
alone (`tests/test_pad_journeys.py`): B leaves a surface on its first page,
a desk window too (Close, or Minimise where its back minimises it, as Music's
does); a canvas that holds the d-pad (Paint's drawing) hands focus on past its
edge; a field's on-screen keyboard hides on Select or its own Hide key,
after which B is back again.

**The minimum controller is the d-pad, A, B and Start** (owner, 2026-11-24,
`docs/theme_and_shell_2026-11.md` §1.6). X, Y, the shoulders and Select are
shortcuts a pad may lack: a tab row is reached by going up onto it, the
system menu Start opens offers what X and Y do on the surface under it (and
the desk Editor's workspaces, which L and R step), and the on-screen
keyboard's page and Hide keys are on the keyboard. `tests/test_pad_minimum.py`
drives every surface with the four alone.

## By cable

The P4 boards have a USB host: the Guition P4's USB3 port and the Waveshare
P4's Type-A socket. A pad in its HID mode is read as soon as it is plugged
in; two pads are two controllers (the play sheet's SAME SCREEN seats one
player on each). A pad in XInput mode (Xbox controllers, and the Xbox mode of
8BitDo's and other pads) is not a HID device and is not read: switch it to
its D-input or Android mode.

The T-Deck and the CoreS3 read a pad on their USB-C port while Settings'
USB gamepad is on (General, under USB drive; `runtime/system/usb_gamepad.py`).
That port is also their serial console, which is gone while it is on and
comes back when it is turned off or the board restarts; the mode is always off
after a start. The CoreS3 powers the pad from its battery, but not while
something else powers the port; the T-Deck's port cannot power a device, so a
pad there needs a powered OTG adapter or a powered USB hub (each board's
README, USB host). Under the switch, Settings says what the port holds: a pad,
a device that is not one (a pad in its Xbox mode among them), a hub with no
pad on it, or nothing. The
Guition S3 has no USB gamepad until its battery is fitted.

## Over Bluetooth

Every board's radio is Bluetooth LE only. A pad that speaks Bluetooth Classic
never shows in the picker: the DualShock 4, the DualSense, the Switch Pro
Controller and Joy-Cons, the Wii remotes, and many cheap pads. A pad is paired
where a keyboard is (Settings, Bluetooth), and as many devices are connected
at once as the board's Bluetooth budget names (`native/moy_input/moy_ble_task.c`,
THE BUDGET). Two pads are two controllers, as by cable: each is a source of
its own (`moy_hid.h`, A PAD). Over Bluetooth the console cannot ask a pad who made it, so it reads
its buttons in the Xbox order: a Nintendo-labelled pad (8BitDo's in Android
mode) has its A and B, and X and Y, the other way round.

## Pads

| pad | how | result |
|---|---|---|
| 8BitDo Micro, D-input (Android) mode | cable, Guition P4 | works, on glass (2026-12-04) |
| DualShock 4, DualSense | cable | mapped from their published report maps (`tests/fixtures/gamepads/`, host tests) |
| Xbox Wireless Controller (firmware 5 and later) | Bluetooth LE | mapped from its published report map (host tests) |
| Stadia Controller (Bluetooth mode), Amazon Luna Controller | Bluetooth LE | mapped from their published report maps (host tests) |
| Switch Pro Controller | cable | does not work: it sends nothing until a host sends Nintendo's handshake, which the console does not |
| any Bluetooth Classic pad | Bluetooth | never appears (above) |

## Mice and keyboards

| device | how | result |
|---|---|---|
| Logitech mouse | its USB dongle, Guition P4 | works (owner, 2026-12-08) |
| Razer Orochi V2, Bluetooth mode | Bluetooth LE, Waveshare P4 | works: pointer, buttons and wheel (owner, 2026-12-10), read in Report protocol through its map, since it notifies no Boot Mouse Input |
