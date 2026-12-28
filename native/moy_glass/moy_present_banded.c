// The banded compositor (moy_present.h): the T-Deck's and the Guition S3's
// frame state machine over their panel module's transport.

#include "moy_present.h"

void moy_banded_init(moy_banded_t *b, const moy_banded_ops_t *ops, int nfbs,
                     bool overlap) {
    if (nfbs < 1) {
        nfbs = 1;
    }
    if (nfbs > MOY_PRESENT_MAX_FBS) {
        nfbs = MOY_PRESENT_MAX_FBS;
    }
    b->ops = ops;
    b->nfbs = (uint8_t)nfbs;
    b->back = 0;
    // The overlap needs two distinct buffers to ping-pong between -- with one
    // the DMA would read exactly what the next frame draws into -- and a
    // transport that can split the flush.
    b->overlap = (overlap && nfbs > 1 && ops->kick != NULL) ? 1u : 0u;
    b->presents = 0;
    b->front = -1;
    b->ground = -1;
    b->turn = MOY_BANDED_SHELL;
    b->ahead = b->over = b->keys = false;
    b->bare = 0;
    b->skip_y = b->skip_h = 0;
    b->copies = 0;
}

static uint8_t after(const moy_banded_t *b, int n) {
    return (uint8_t)((n + 1) % b->nfbs);
}

static void land(moy_banded_t *b) {
    if (b->ahead) {
        b->ahead = false;
        b->ops->copied(b->ops->ctx);
    }
}

static void copy(moy_banded_t *b, int dst, int src) {
    b->copies++;
    b->ops->copy(b->ops->ctx, dst, src);
}

void moy_banded_frame(moy_banded_t *b, int skip_y, int skip_h) {
    if (b->nfbs < 2 || b->ops->copy == NULL || b->turn != MOY_BANDED_SHELL) {
        return;
    }
    b->skip_y = (int16_t)skip_y;
    b->skip_h = (int16_t)skip_h;
    if (b->ground < 0) {
        // The run's first frame, or the first after the shell's: what stands
        // in the drawn-into buffer is its picture (its start's drawing, the
        // frame a closed menu put back).
        b->ground = (int8_t)b->back;
        b->bare = MOY_BANDED_BARE;
    } else if (b->ahead) {
        land(b);
        b->ahead = true;                // until the cover: `back` is a copy
    } else {
        b->back = (uint8_t)b->ground;
    }
    b->turn = MOY_BANDED_OPEN;
}

void moy_banded_cover(moy_banded_t *b) {
    if (b->turn != MOY_BANDED_OPEN) {
        return;
    }
    b->turn = MOY_BANDED_COVERED;
    b->keys = false;
    if (b->ahead) {
        if (b->ops->differ(b->ops->ctx, b->back, b->ground, (int)(b->presents & 3u),
                           b->skip_y, b->skip_h)) {
            b->bare = MOY_BANDED_BARE;
        }
    } else if (b->ground == b->front) {
        b->back = after(b, b->ground);
    }
}

void moy_banded_over(moy_banded_t *b, bool sure) {
    if (b->turn == MOY_BANDED_SHELL || b->over || sure) {
        return;
    }
    uint8_t clean = b->back;
    b->back = after(b, clean);
    b->ops->drain(b->ops->ctx);         // the panel may still read that one
    copy(b, b->back, clean);
    b->ops->copied(b->ops->ctx);
    b->ground = (int8_t)clean;
    b->over = true;
}

bool moy_banded_keys(moy_banded_t *b) {
    bool on = b->turn == MOY_BANDED_COVERED && b->bare == 0;
    b->keys = b->keys || on;
    return on;
}

bool moy_banded_unkey(moy_banded_t *b) {
    bool was = b->keys;
    b->keys = false;
    return was;
}

void moy_banded_shell(moy_banded_t *b) {
    land(b);
    b->ground = -1;
    b->turn = MOY_BANDED_SHELL;
    b->over = b->keys = false;
}

bool moy_banded_spare(const moy_banded_t *b) {
    return b->turn == MOY_BANDED_SHELL && !b->ahead && b->ground != (int8_t)b->back;
}

// The buffer just drawn is the front: where the next frame draws. Whether the
// ground is to be copied there once the frame is on its way.
static bool turned(moy_banded_t *b, uint8_t front) {
    uint8_t turn = b->turn;
    b->front = (int8_t)front;
    b->turn = MOY_BANDED_SHELL;
    b->ahead = false;
    if (b->nfbs > 1) {
        b->back = after(b, front);
    }
    if (turn == MOY_BANDED_SHELL) {
        b->ground = -1;
        return false;
    }
    if (turn == MOY_BANDED_OPEN) {
        b->bare = MOY_BANDED_BARE;
    } else if (b->bare > 0) {
        b->bare--;
    }
    if (b->over) {
        b->over = false;
        b->back = (uint8_t)b->ground;   // still the run's, and off the glass
        return false;
    }
    b->ground = (int8_t)front;
    return b->bare > 0;
}

int moy_banded_present(moy_banded_t *b) {
    const moy_banded_ops_t *o = b->ops;
    b->presents++;
    if (b->turn == MOY_BANDED_SHELL) {
        land(b);
    }
    uint8_t front = b->back;
    int e;
    bool keep;
    if (!b->overlap) {
        e = o->show(o->ctx, front);
        keep = turned(b, front);
    } else {
        // 1. The previous frame's residue: most of it went out behind the render
        //    that just ran.
        o->drain(o->ctx);
        // 2. The buffer just drawn becomes the FRONT; drawing moves to the other,
        //    which the drain just made safe to overwrite.
        keep = turned(b, front);
        // 3. Hand it to the feeder and return.
        e = o->kick(o->ctx, front);
    }
    if (keep) {
        copy(b, b->back, b->ground);
        b->ahead = true;
    }
    return e;
}

int moy_banded_last(const moy_banded_t *b) {
    return b->turn != MOY_BANDED_SHELL ? b->ground : b->front;
}

bool moy_banded_fence(moy_banded_t *b) {
    land(b);
    return b->ops->drain(b->ops->ctx);
}
