// moy_house: the console as a device in the house's own Home Assistant, by
// ESPHome's native API (moy_house_wire.h has its bytes): a speaker, a screen,
// a place to show a message, each as far as the app that opened it offers it.
// One app at a time has it. What the house wants comes to that app as wishes
// (moy_house_read), which it carries out by its own means and permissions;
// what is so it says with moy_house_set. The app sees no key and no byte of the
// wire.
//
// THE PAIRING is the console's own page: while it stands open the console
// listens on MOY_HOUSE_PORT and says so by mDNS, a person adds it in Home
// Assistant and types the key the glass shows, and with the first session
// that key opens, the listening ends and the server's address is kept beside
// the key. From then on THE CONSOLE DIALS: MOY_HOUSE_DIALS at that address, which
// Home Assistant has from 2026.10 on. No port of the console's stands open
// outside the page. An address that stops answering is asked for again by
// mDNS, now and then.
//
// THE KEY is made here (moy_seal_random), kept in the board's own NVS beside
// the sign-ins (moy_vault.h), and answered by one call, the pairing page's.
// No log, no backup and no app has it.
//
// WHOSE IT IS: the pairing is the app's that asked for the page, by its id. To
// another app the console is unpaired; one it makes on the page ends the first
// app's, which the page says (moy_house_takes). It goes with its app's removal
// (moy_vault_forget).
//
// THE MEMORY is one block while there is a connection or a page
// (MOY_NET's, PSRAM on a board), and one task's stack beside it. A message
// longer than MOY_HOUSE_IN ends the connection, which is dialled anew: none
// the console offers for is, and its length alone is not sealed.

#ifndef MOY_HOUSE_H
#define MOY_HOUSE_H

#include <stddef.h>
#include <stdint.h>

#include "moy_house_wire.h"

#define MOY_HOUSE_PORT 6053
#define MOY_HOUSE_DIALS 6054
#define MOY_HOUSE_IN 2048u              // a sealed body's
#define MOY_HOUSE_OUT 1400u             // all that is sent at once: every thing, listed
#define MOY_HOUSE_WAITING 6             // wishes, the oldest dropped for a newer one
#define MOY_HOUSE_PAGE_MS 300000u       // the page's five minutes
#define MOY_HOUSE_PING_MS 60000u        // the house silent this long is asked
#define MOY_HOUSE_LOST_MS 20000u        // and this long after that is gone
#define MOY_HOUSE_RETRY_MS 60000u       // between two dials, at most
#define MOY_HOUSE_EVENT "house"

enum {
    MOY_HOUSE_OFF = 0,                  // nobody has it open
    MOY_HOUSE_UNPAIRED,
    MOY_HOUSE_AWAY,                     // paired; not connected
    MOY_HOUSE_HERE,
    MOY_HOUSE_OLD,                      // the house's Home Assistant takes no dialling
};
enum { MOY_HOUSE_PNONE = 0, MOY_HOUSE_PSHOWN, MOY_HOUSE_PPAIRED, MOY_HOUSE_PTIME, MOY_HOUSE_PFAILED };

// The console's names: `name` its own on the network (a-z 0-9 -), `title` a person's.
void moy_house_as(const char *name, const char *title, const char *board, const char *version);

// The app's: `things` MOY_HOUSE_SPEAKER | ..; 0, or -EBUSY with another
// app's, -EINVAL (a process of no app too), -ENOMEM.
int moy_house_open(uint32_t owner, uint32_t things);
int moy_house_close(uint32_t owner);
int moy_house_state(uint32_t owner);    // MOY_HOUSE_OFF .., -EINVAL for one that has it not
// The next wish as words into `buf`, a text's bytes %xx: how many, 0 for none.
//   want=play announce=<0|1> url=<text>    want=pause    want=resume    want=stop
//   want=volume to=<0..100>    want=mute on=<0|1>    want=message title=<text> text=<text>
//   want=screen on=<0|1> level=<0..100>, one or both
#define MOY_HOUSE_LINE (3u * MOY_HOUSE_URL + 32u)
int moy_house_read(uint32_t owner, void *buf, size_t cap);
// What is so: `play` MOY_HOUSE_IDLE .., the rest 0..100, 0 or 1; -1 as it was.
int moy_house_say(uint32_t owner, int play, int volume, int muted, int lit, int light);

// The page's, on the VM's task: the listening on, and the 44 characters to
// type, "" where no app has the house open; what became of it; its end, which
// wipes them. Both texts are gone with the next call.
#define MOY_HOUSE_TYPED 45
const char *moy_house_pair(void);
int moy_house_pairing(void);
void moy_house_pair_stop(void);
// 1 where a pairing now takes the place of another app's.
int moy_house_takes(void);
// Who last came in, as it names itself ("Home Assistant 2026.12.4"), "" for none.
const char *moy_house_met(void);
// Both ends of the pairing gone here; the house's own entry is the person's to remove.
int moy_house_forget(void);

// The responder's half (moy_wifi.c): the console as a device to add, NULL to
// end it; and an address that offers a service, another than `at` holds.
void moy_wifi_mdns_house(const moy_house_is_t *is);
void moy_wifi_mdns_find(const char *service, char *at, size_t n);
#ifndef MOY_ON_BOARD
// The host's: one pass of the task's, waiting at most `ms`; 0 where it would end.
int moy_house_host_pass(uint32_t ms);
extern uint16_t moy_house_host_port;    // the page's, and one above it the house's
#endif

#endif // MOY_HOUSE_H
