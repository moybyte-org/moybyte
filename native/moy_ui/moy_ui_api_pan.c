// A page that slides to the one beside it (moy_ui_api.h's THE PAGES' SLIDE): the
// finger that takes the page along, the glide its release or a tap makes, and where it lands.
// The pictures are the host's (runtime/shell/screens.py's Slide): the engine says how far.

#include "moy_ui_api_int.h"

#define PAN_MS_MIN 90                   // the shortest and the longest glide
#define PAN_MS_MAX 240

void moy_ui_api_pans(moy_ui_ctx_t *c, int on) {
    c->pan.on = (uint8_t)on;
    if (!(on & MOY_UI_PANS) && c->pan.state) {
        if (c->pan.state != MOY_UI_PAN_LANDED) {
            mua_pan_land(c);
        }
        c->pan.hold = 0;                // its picture went: the page draws in the frame begun next
    }
}

void moy_ui_api_pan_pages(moy_ui_ctx_t *c, uint32_t here, uint32_t left, uint32_t right) {
    c->pan.at[0] = here;
    c->pan.at[1] = left;
    c->pan.at[2] = right;
}

void moy_ui_api_pan_old(moy_ui_ctx_t *c, int sides) {
    c->pan.old = (uint8_t)sides;
}

int moy_ui_api_pan(const moy_ui_ctx_t *c, int32_t out[MOY_UI_PAN_LEN]) {
    const moy_ui_pan_t *p = &c->pan;
    if (out != NULL) {
        out[0] = p->state;
        out[1] = p->off;
        out[2] = p->w;
        out[3] = p->to;
        for (int i = 0; i < 3; i++) {
            out[4 + i] = (int32_t)(p->state ? p->page[i] : p->at[i]);
        }
        out[7] = p->old;
    }
    return p->state;
}

int mua_pan_can(const moy_ui_ctx_t *c, int dx) {
    return (c->pan.on & (dx < 0 ? MOY_UI_PANS_RIGHT : MOY_UI_PANS_LEFT)) && !c->modal
           && (c->swipes & (dx < 0 ? 1 : 2)) && c->pan.at[dx < 0 ? 2 : 1];
}

int moy_ui_api_peek(const moy_ui_ctx_t *c) {
    return c->pan.state ? 0 : c->pan.on & MOY_UI_PEEK_LEFT ? -1 : c->pan.on & MOY_UI_PEEK_RIGHT ? 1 : 0;
}

void mua_pan_take(moy_ui_ctx_t *c, int x) {
    moy_ui_pan_t *p = &c->pan;
    p->state = MOY_UI_PAN_HELD;
    p->swipe = p->to = 0;
    p->off = p->from = p->ms = p->len = 0;
    p->vel = 0.0f;
    memcpy(p->page, p->at, sizeof p->page);
    p->x = (int16_t)x;
    p->w = c->surface.w;
}

void mua_pan_move(moy_ui_ctx_t *c, int x, int dt) {
    moy_ui_pan_t *p = &c->pan;
    int off = p->x - x, was = p->off;
    int lo = (c->swipes & 2) && (p->on & MOY_UI_PANS_LEFT) && p->page[1] ? -p->w : 0;
    int hi = (c->swipes & 1) && (p->on & MOY_UI_PANS_RIGHT) && p->page[2] ? p->w : 0;
    off = off < lo ? lo : off > hi ? hi : off;
    p->off = (int16_t)off;
    if (dt > 0) {
        p->vel += ((float)(off - was) / (float)dt - p->vel) * MOY_UI_VEL_EMA;
    }
}

static void glide(moy_ui_pan_t *p, int to, float vel) {
    int32_t left = to * p->w - p->off, far = left < 0 ? -left : left;
    vel = vel < 0.0f ? -vel : vel;
    // a cubic ease's first speed is 3 lengths of the way a length of its time: the finger's
    int32_t ms = vel > 0.0f ? (int32_t)(3.0f * (float)far / vel) : PAN_MS_MAX;
    p->state = MOY_UI_PAN_GLIDE;
    p->to = (int8_t)to;
    p->from = p->off;
    p->ms = 0;
    p->len = (int16_t)(ms < PAN_MS_MIN ? PAN_MS_MIN : ms > PAN_MS_MAX ? PAN_MS_MAX : ms);
}

void mua_pan_let(moy_ui_ctx_t *c) {
    moy_ui_pan_t *p = &c->pan;
    int way = p->off > 0 ? 1 : p->off < 0 ? -1 : 0, to = 0;
    float vel = p->vel * (float)way;    // toward the page that comes in
    if (vel >= MOY_UI_MIN_FLING) {
        to = way;
    } else if (vel > -MOY_UI_MIN_FLING && 2 * p->off * way >= p->w) {
        to = way;
    }
    p->swipe = 1;
    glide(p, to, (to != 0) == (vel > 0.0f) ? vel : 0.0f);
}

// A finger that only rolled: the page stands where it stood, and is drawn from this frame on.
void mua_pan_back(moy_ui_ctx_t *c) {
    c->pan.off = 0;
    c->pan.state = MOY_UI_PAN_NONE;
    c->pan.done = 1;
}

int moy_ui_api_pan_go(moy_ui_ctx_t *c, int to) {
    if (to == 0 || !(c->pan.on & (to > 0 ? MOY_UI_PANS_RIGHT : MOY_UI_PANS_LEFT)) || c->pan.state || c->pan.done) {
        return 0;
    }
    mua_pan_take(c, 0);
    glide(&c->pan, to > 0 ? 1 : -1, 0.0f);
    c->pan.ms = -1;                     // its clock starts with the frame begun next
    return 1;
}

void mua_pan_land(moy_ui_ctx_t *c) {
    moy_ui_pan_t *p = &c->pan;
    p->off = (int16_t)(p->to * p->w);
    p->state = MOY_UI_PAN_LANDED;
    p->hold = p->to ? MOY_UI_PAN_HOLD : 0;
    if (p->swipe && p->to) {
        c->swiped = p->to > 0 ? 1 : 2;
    }
}

int mua_pan_late(moy_ui_ctx_t *c, int p, int *x, int *y) {
    moy_ui_pan_t *n = &c->pan;
    int edge = (p & MOY_UI_P_LIVE) && (p & MOY_UI_P_EDGE), other = n->peeked;
    n->peeked = (uint8_t)moy_ui_api_peek(c);
    if (n->state >= MOY_UI_PAN_GLIDE || n->done || other) {     // (the stops are another page's)
        if (edge) {
            n->late = n->state == MOY_UI_PAN_GLIDE ? 2 : 1;
            n->lx = (int16_t)*x;
            n->ly = (int16_t)*y;
            if (n->state == MOY_UI_PAN_GLIDE) {
                mua_pan_land(c);
            }
            c->gesture = 0;
            c->press = 0;
        }
        return p & ~MOY_UI_P_EDGE;
    }
    if (n->late && !edge) {
        *x = n->lx;
        *y = n->ly;
        p |= MOY_UI_P_LIVE | MOY_UI_P_HELD | MOY_UI_P_EDGE;
    }
    return p;
}

void mua_pan_tick(moy_ui_ctx_t *c, int dt) {
    moy_ui_pan_t *p = &c->pan;
    p->done = p->done == 2;             // (moy_ui_api_pan_done's: the frame begun now draws the page)
    if (p->state == MOY_UI_PAN_LANDED) {
        if (p->hold) {
            p->hold--;
        } else {
            p->state = MOY_UI_PAN_NONE;
            p->done = 1;
        }
    } else if (p->state == MOY_UI_PAN_GLIDE) {
        p->ms = p->ms < 0 && dt > 0 ? 0 : (int16_t)(p->ms + (dt > MOY_UI_FRAME_MS_MAX ? MOY_UI_FRAME_MS_MAX : dt));
        if (dt <= 0 || p->ms >= p->len) {
            mua_pan_land(c);
        } else {
            float u = 1.0f - (float)p->ms / (float)p->len;
            p->off = (int16_t)(p->from + (int)((float)(p->to * p->w - p->from) * (1.0f - u * u * u)));
        }
    }
}

void moy_ui_api_pan_done(moy_ui_ctx_t *c) {
    if (c->pan.state == MOY_UI_PAN_LANDED) {
        c->pan.state = MOY_UI_PAN_NONE;
        c->pan.hold = 0;
        c->pan.done = 2;
    }
}
