# #9 — Lego support

- **State:** OPEN
- **Labels:** maturity:idea, area:hardware, status:pending-decision
- **Author:** nikola-j
- **Created:** 2026-06-24
- **Updated:** 2026-08-25
- **URL:** https://github.com/moybyte-org/moybyte/issues/9

## Description

Use the esp32 device to control lego motors, using wireless or device pins

## Comments (4)

### nikola-j — 2026-06-26

**Decision needed: what does "Lego support" concretely mean?** Too open to action as-is. Plausible interpretations:
- (a) **Lego-brick-styled build mode / sprites** (a creative cart),
- (b) **physical Lego control** — Technic / Powered-Up motors over BLE (ties to #26 BLE-HID, hardware+firmware work),
- (c) a **Lego-themed game cart**.

**To decide:** pick a direction (a/b/c) with a sentence of intent, or close it. I can spec whichever you choose into a concrete issue.

### nikola-j — 2026-06-26

B, i dont have real lego hardware, but i do have fake temu motors https://share.temu.com/vLS3xNVPc5B
Can they be connected?

### nikola-j — 2026-06-29

**Yes — almost certainly drivable.** The shared link is a Temu **"Power Function" motor set** (the listing family is gray-ABS "Power Function Motor Set" — 2 motors + IR remote + receiver + extension wires). These are clones of Lego's older **Power Functions (PF)** system, and PF motors are **plain brushed DC motors** — no smart protocol, no hub required. That's the easy case.

### How to connect it (recommended: direct H-bridge)
The PF connector is 4 wires: the **two outer** are constant **9V + GND**, the **two inner are C1/C2 — the actual motor leads**. C1 high / C2 low = forward; swap = reverse. So you ignore the outer pair and drive C1/C2 from a motor-driver IC:

- **ESP32 GPIO → H-bridge IN pins → H-bridge OUT → C1/C2.** Use a **DRV8833** (~$2, fine for the small PF motors; its 1.8–7V logic means the ESP32's 3.3V GPIO wire straight in, no level shifter) or a **TB6612 / L298N** for the bigger PF L/XL motors.
- Speed = PWM on the IN pin via the ESP32 **LEDC** peripheral (`machine.PWM` in MicroPython); direction = which IN pin is high.
- **Power the motor rail (~9V) from the set's battery box / a 6×AA pack — NOT from the ESP32 3V3.** Tie all grounds together.
- No soldering needed if you grab a **PF-to-bare-wire / screw-terminal adapter cable** (also cheap on Temu) so you don't cut the original cable.

This is a well-trodden path (several ESP32 + DRV8833 + Lego-motor projects exist).

### One thing to confirm — count the connector wires
- **4-wire connector → Power Functions** (the above, the easy/likely case). ✅
- **6-wire flat connector → "Powered Up" (LPF2)** — newer. Some clones are still dumb DC (drive the same way off the right pins), but genuine PUP motors expect the hub's protocol and are harder to drive raw.

📷 **Send a photo of the motor's plug** (4-pin vs 6-pin) and I'll confirm exact wiring.

### Effort on our side, once a driver board is in hand
Small: a `motor.py` helper exposing something like `motor(channel, speed)` over `machine.PWM` on two GPIOs per motor → a kid-facing block/API verb. The hardware (DRV8833 breakout + the motors you have + a battery box) is the only thing to order. Alternative path if you'd rather not wire a driver: the set's **IR receiver + remote** means the ESP32 could instead blink the documented **Lego PF IR protocol** out of an IR LED — but the H-bridge route is simpler and more reliable for "the console controls motors."

So: **direction B is unblocked with a concrete path** — it just needs a ~$2 motor-driver board and a connector photo to lock the wiring.

### nikola-j — 2026-08-25

**A first honest slice landed on the Zero (branch `wasm-sync`, #41's board): digital in/out, browser to board.**

The Zero is the board where this fits: it has no panel, so its header is free, and the console it serves already runs in the browser. A cart calls `pin_write(n, v)` / `pin_read(n)`; the page batches them and POSTs to `/gpio` on whoever served it; the board drives the pin. The verbs are capability-gated — present only when the serving host answered a probe, absent everywhere else, so a cart on moybyte.com gets a `NameError` rather than a write that silently does nothing.

Allowlist: `1, 2, 4, 5, 6, 7, 8, 9` and `21` (the on-board LED). A pin outside it is refused, never driven — the ones left out are the board's flash, PSRAM, USB, UART0 REPL and boot straps.

Verified on hardware: write→read round trip, pull-up on an untouched input, four refusals by name in one batch whose fifth op still applied. Documented in `docs/moy_cart_api.md`.

**Deliberately not built, and these are the next steps in order:**

1. **`pin_pwm(n, duty)`** over `machine.PWM` (LEDC). The batch protocol already carries a mode field, so this is one more op kind plus a duty range decision. It is the prerequisite for everything below.
2. **`motor(channel, speed)`** — the verb this issue actually asked for. Two GPIOs per motor into a **DRV8833** breakout (~$2; its 1.8–7V logic takes the ESP32's 3.3V directly), direction = which IN pin is high, speed = PWM on it. Needs the driver board in hand and the motor rail (~9V) off the set's own battery box, never the 3V3. That is the whole hardware bill.
3. **`servo(n, angle)`** — same PWM peripheral, 50Hz and a pulse-width map. Free once (1) exists.
4. **A pin *map* in the manifest**, so a cart says `LED = pin("led")` instead of hard-coding 21 and breaking on the next board. Worth doing before the second board grows a header.
5. **Still open from the 2026-06 comment:** the connector photo. 4-wire = Power Functions and the DRV8833 path above is unblocked; 6-wire = Powered Up (LPF2), where some clones are dumb DC and genuine motors want the hub protocol.

The rate limit is worth writing down: a write queues and the page pumps at ~30Hz with one POST in flight, so a pin changes about one to two frames after the cart decides, plus WiFi. Fine for a light, a buzzer, a button or a motor's speed setting; not a substrate for bit-banging a protocol, and not meant to be.
