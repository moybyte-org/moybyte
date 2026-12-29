// moy_house_wire: the bytes of ESPHome's native API, the device's end of it,
// pure (moy_house.h is the connection, fuzz_house.c the fuzzer). Written from
// the protocol's description (api.proto, MIT) and what a Home Assistant sent.
//
// A FRAME is 0x01, its length in two bytes, high first, and its body. The
// hello: the client's is empty; ours is 0x01, the name, 0, the MAC as 12 hex
// digits, 0. Then one handshake frame each way, a 0 and the message of
// Noise_NNpsk0_25519_ChaChaPoly_SHA256 (the prologue "NoiseAPIInit", two 0s),
// the client its initiator: only who holds the key gets past it. From there on
// a body is sealed: the message's type and length in two bytes each, then
// the message, protocol buffers.
//
// Every length comes from the network: a reader here is given a span and
// never leaves it, and what does not fit a wish's texts is refused, not cut.

#ifndef MOY_HOUSE_WIRE_H
#define MOY_HOUSE_WIRE_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define MOY_HOUSE_KEY 32
#define MOY_HOUSE_HEAD 3u               // a frame's
#define MOY_HOUSE_TAG 16u
#define MOY_HOUSE_ROOM (MOY_HOUSE_HEAD + 4u + MOY_HOUSE_TAG)    // what a sealed message adds
#define MOY_HOUSE_NAME 32
#define MOY_HOUSE_URL 512
#define MOY_HOUSE_TITLE 64
#define MOY_HOUSE_TEXT 256

// -- the session ---------------------------------------------------------------------

typedef struct {
    uint8_t rk[MOY_HOUSE_KEY], wk[MOY_HOUSE_KEY];
    uint64_t rn, wn;
} moy_house_keys_t;

// The client's handshake message `p` answered under `psk` with the fresh
// random `eph`: the answer's 48 bytes into `out` and the session's keys, 0;
// -1 for one whose key is another.
#define MOY_HOUSE_ANSWER 48u
int moy_house_shake(const uint8_t psk[MOY_HOUSE_KEY], uint8_t eph[MOY_HOUSE_KEY],
                    const uint8_t *p, size_t n, uint8_t out[MOY_HOUSE_ANSWER],
                    moy_house_keys_t *k);
// A sealed body opened in place: its message's type, `*m` and `*mn` the
// message; -1 for one that does not check, after which the session is over.
int moy_house_unseal(moy_house_keys_t *k, uint8_t *body, size_t n, uint8_t **m, size_t *mn);
// A sealed body longer than its reader holds, passed over.
void moy_house_skip(moy_house_keys_t *k);

// -- messages out --------------------------------------------------------------------

typedef struct {
    uint8_t *p;
    size_t n, cap;
    bool over;                          // it did not fit: nothing of it is sent
} moy_house_out_t;

// What the console offers, and is.
enum { MOY_HOUSE_SPEAKER = 1, MOY_HOUSE_SCREEN = 2, MOY_HOUSE_MESSAGE = 4 };
enum { MOY_HOUSE_IDLE = 1, MOY_HOUSE_PLAYING = 2, MOY_HOUSE_PAUSED = 3 };   // the protocol's
typedef struct {
    uint8_t things;
    uint8_t play;                       // MOY_HOUSE_IDLE ..
    uint8_t volume, muted;              // 0..100
    uint8_t lit, light;                 // the screen on, its level 0..100
    uint16_t rate;                      // the sound it takes: MP3 of this rate and channels
    uint8_t channels;
    char name[MOY_HOUSE_NAME];          // the protocol's: a-z 0-9 -
    char title[MOY_HOUSE_NAME * 2];     // a person's
    char mac[13];                       // 12 hex digits
    char board[MOY_HOUSE_NAME], version[MOY_HOUSE_NAME];
} moy_house_is_t;

// The hello's body into `out`: its length.
size_t moy_house_hello(uint8_t *out, size_t cap, const moy_house_is_t *is);
// What a message of `type` gets for an answer, sealed frames into `o`: 1 where
// it was one of the protocol's own, 0 where it is not (a wish, or no matter
// of ours). `*seen` says what the client told: MOY_HOUSE_S*.
enum {
    MOY_HOUSE_SHELLO = 1,               // its hello, its version below
    MOY_HOUSE_SDIALS = 2,               // it takes our dialling
    MOY_HOUSE_SSTATES = 4,              // it wants the states from now on
    MOY_HOUSE_SBYE = 8,                 // it leaves
};
int moy_house_answer(moy_house_keys_t *k, moy_house_out_t *o, const moy_house_is_t *is, int type,
                     const uint8_t *m, size_t n, uint32_t *seen, char version[MOY_HOUSE_NAME]);
void moy_house_states(moy_house_keys_t *k, moy_house_out_t *o, const moy_house_is_t *is);
void moy_house_ping(moy_house_keys_t *k, moy_house_out_t *o);
void moy_house_bye(moy_house_keys_t *k, moy_house_out_t *o);

// -- a wish --------------------------------------------------------------------------

enum {
    MOY_HOUSE_WNONE = 0,
    MOY_HOUSE_WPLAY,                    // `text` the address, `a` 1 for an announcement
    MOY_HOUSE_WPAUSE, MOY_HOUSE_WRESUME, MOY_HOUSE_WSTOP,
    MOY_HOUSE_WVOLUME,                  // `a` 0..100
    MOY_HOUSE_WMUTE,                    // `a` 1 or 0
    MOY_HOUSE_WLIGHT,                   // `a` 1 on, 0 off, -1 as it is; `b` 0..100, -1 as it is
    MOY_HOUSE_WSAY,                     // `title` and `text`
};
typedef struct {
    uint8_t kind;
    int16_t a, b;
    char title[MOY_HOUSE_TITLE];
    char text[MOY_HOUSE_URL];
} moy_house_wish_t;

// The wishes in a message, at most MOY_HOUSE_WISHES: one command may carry a
// volume beside an address. 0 for a message that is none, or does not read.
#define MOY_HOUSE_WISHES 3
int moy_house_wishes(const moy_house_is_t *is, int type, const uint8_t *m, size_t n,
                     moy_house_wish_t w[MOY_HOUSE_WISHES]);

#endif // MOY_HOUSE_WIRE_H
