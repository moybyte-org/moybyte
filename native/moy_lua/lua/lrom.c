/*
** lrom.c -- Moybyte: a chunk's functions whole in read-only memory (lrom.h,
** MODIFICATIONS.md item 7). Not part of upstream Lua. It runs at an
** install and a state's making, with no dispatch loop, so it takes the
** port's -Os rather than item 1's pragma.
*/

#define lrom_c
#define LUA_CORE

#include "lprefix.h"

#include <limits.h>
#include <stdlib.h>
#include <string.h>

#include "lua.h"

#include "lapi.h"
#include "ldo.h"
#include "lfunc.h"
#include "lgc.h"
#include "llex.h"
#include "lobject.h"
#include "lrom.h"
#include "lstate.h"
#include "lstring.h"
#include "lundump.h"


#define ROM_MAGIC	0x4d4f524cu	/* "LROM", little-endian */
#define ROM_VERSION	2u
#define ROM_ALIGN	8	/* every object's and section's alignment */
#define ROM_MARK	cast_byte(bitmask(ROMBIT) | G_OLD)
#define ROM_DEPTH	200	/* nested functions at most (LUAI_MAXCCALLS) */
#define ROM_AFTER	(LUAI_MAXROM - 1)	/* images one is built after, at most */

#define align(n)	(((n) + (ROM_ALIGN - 1)) & ~(size_t)(ROM_ALIGN - 1))


/* An image's header, at its first byte. */
typedef struct RomImage {
  unsigned int magic;
  unsigned int layout;  /* romlayout(): the VM's shapes it was built for */
  unsigned int size;  /* the image's bytes, this header's included */
  unsigned int sum;  /* fnv1a over the bytes after the header, then its own
                        from 'self' on (romsum) */
  const struct RomImage *self;  /* where it was built to lie */
  Proto *main;
  int nupvals;  /* the main function's upvalues */
  int nstr;  /* short strings in 'index' */
  TString *const *index;  /* its short strings, by hash, length, bytes */
  int nafter;  /* the images it was built after, whose short strings it
                  refers to where it has the same ones */
  const struct RomImage *after[ROM_AFTER];  /* where each lay, in order */
  unsigned int aftersum[ROM_AFTER];  /* and each one's sum */
} RomImage;

#define HEAD	align(sizeof(RomImage))


/* The shapes an image bakes in: one change and every image is refused. */
static unsigned int romlayout (void) {
  static const unsigned int v[] = {
    ROM_VERSION, LUA_VERSION_NUM, LUA_ROMSEED, LUAI_MAXSHORTLEN,
    sizeof(void *), sizeof(Proto), sizeof(TString), sizeof(TValue),
    sizeof(Upvaldesc), sizeof(Instruction), sizeof(lua_Integer),
    sizeof(lua_Number), offsetof(Proto, k), offsetof(TString, contents),
    LUA_VPROTO, LUA_VSHRSTR, LUA_VLNGSTR, ROM_ALIGN, ROMBIT
  };
  unsigned int h = 2166136261u;
  size_t i;
  for (i = 0; i < sizeof(v) / sizeof(v[0]); i++)
    h = (h ^ v[i]) * 16777619u;
  return h;
}


static unsigned int fnv (unsigned int h, const void *p, size_t n) {
  const lu_byte *b = cast(const lu_byte *, p);
  while (n-- > 0)
    h = (h ^ *b++) * 16777619u;
  return h;
}


/* The sum an image's header carries: its body's sum 'body', then the
** header's fields from 'self' on. */
static unsigned int romsum (const RomImage *h, unsigned int body) {
  return fnv(body, &h->self, sizeof(RomImage) - offsetof(RomImage, self));
}


/* Whether 'h' is an image's header for this VM where it lies (its sum is
** lua_romcheck's to check). */
static int romvalid (const RomImage *h) {
  return h != NULL && h->magic == ROM_MAGIC && h->layout == romlayout()
         && h->self == h && h->nafter >= 0 && h->nafter <= ROM_AFTER;
}


/* Image 'h''s short string 'str' ('l' bytes, hash 'hash'), or NULL. */
static TString *romfind (const RomImage *h, const char *str, size_t l,
                         unsigned int hash) {
  int lo = 0, hi = h->nstr - 1;
  while (lo <= hi) {
    int m = lo + (hi - lo) / 2;
    const TString *ts = h->index[m];
    int c = ts->hash != hash ? (ts->hash < hash ? -1 : 1)
          : ts->shrlen != l ? (ts->shrlen < l ? -1 : 1)
          : memcmp(getshrstr(ts), str, l);
    if (c == 0) return cast(TString *, ts);
    if (c < 0) lo = m + 1;
    else hi = m - 1;
  }
  return NULL;
}


/* The earlier images' short string 'p' ('l' bytes), or NULL. */
static TString *afterfind (const RomImage *const *after, int nafter,
                           const char *p, size_t l) {
  unsigned int h;
  int i;
  if (nafter == 0 || l > LUAI_MAXSHORTLEN)
    return NULL;
  h = luaS_hash(p, l, LUA_ROMSEED);
  for (i = 0; i < nafter; i++) {
    TString *ts = romfind(after[i], p, l, h);
    if (ts != NULL) return ts;
  }
  return NULL;
}


/*
** {======================================================
** The chunk, read: from memory, or through a reader a piece at a time
** =======================================================
*/

typedef struct Src {
  const lu_byte *mem;  /* the whole chunk, or NULL: read through 'read' */
  lua_RomRead read;
  void *ud;
  size_t at, n;  /* bytes consumed, the chunk's length */
  size_t wat, wn;  /* the window's next byte, its bytes */
  int bad;
  lu_byte win[128];
} Src;


static int sbyte (Src *s) {
  if (s->bad || s->at >= s->n) {
    s->bad = 1;
    return 0;
  }
  s->at++;
  if (s->mem != NULL)
    return s->mem[s->at - 1];
  if (s->wat == s->wn) {
    size_t k = s->n - (s->at - 1);
    if (k > sizeof(s->win))
      k = sizeof(s->win);
    if (s->read(s->ud, s->win, k) != 0) {
      s->bad = 1;
      return 0;
    }
    s->wat = 0;
    s->wn = k;
  }
  return s->win[s->wat++];
}


static void sskip (Src *s, size_t k) {
  if (s->mem != NULL) {
    if (s->bad || k > s->n - s->at) s->bad = 1;
    else s->at += k;
    return;
  }
  while (k-- > 0 && !s->bad)
    (void)sbyte(s);
}


/* lundump.c's loadUnsigned */
static size_t sunsigned (Src *s, size_t limit) {
  size_t x = 0;
  int b;
  limit >>= 7;
  do {
    b = sbyte(s);
    if (x >= limit) {
      s->bad = 1;
      return 0;
    }
    x = (x << 7) | (b & 0x7f);
  } while ((b & 0x80) == 0 && !s->bad);
  return x;
}

#define sint(s)	cast_int(sunsigned(s, INT_MAX))


static void sraw (Src *s, void *p, size_t n) {
  lu_byte *b = cast(lu_byte *, p);
  while (n-- > 0)
    *b++ = cast_byte(sbyte(s));
}


/* lundump.c's checkHeader, for MOY_LUAC_FIXED alone: the main's upvalues */
static int sheader (Src *s) {
  static const char sig[] = LUA_SIGNATURE;
  static const char data[] = LUAC_DATA;
  lua_Integer i;
  lua_Number f;
  size_t k;
  for (k = 0; k < sizeof(sig) - 1; k++)
    if (sbyte(s) != cast_byte(sig[k])) s->bad = 1;
  if (sbyte(s) != LUAC_VERSION) s->bad = 1;
  if (sbyte(s) != MOY_LUAC_FIXED) s->bad = 1;
  for (k = 0; k < sizeof(data) - 1; k++)
    if (sbyte(s) != cast_byte(data[k])) s->bad = 1;
  if (sbyte(s) != sizeof(Instruction)) s->bad = 1;
  if (sbyte(s) != sizeof(lua_Integer)) s->bad = 1;
  if (sbyte(s) != sizeof(lua_Number)) s->bad = 1;
  sraw(s, &i, sizeof(i));
  sraw(s, &f, sizeof(f));
  if (i != LUAC_INT || f != LUAC_NUM) s->bad = 1;
  return sbyte(s);
}

/* }====================================================== */


/*
** {======================================================
** The walk: one function and those nested in it, in the chunk's order,
** each function before the functions nested in it (pre-order)
** =======================================================
*/

/* What a walk does at each piece. */
enum { MEASURE, COLLECT, PROTOS, CONSTS, NESTED, UPVALS };

typedef struct Str {  /* a distinct string constant */
  unsigned int hash;  /* luaS_hash's with LUA_ROMSEED; fnv1a's while measuring */
  unsigned int at;  /* its bytes' offset in the chunk; a second hash, measuring */
  unsigned int len;
  unsigned int off;  /* its TString's offset in the image */
} Str;

typedef struct Walk {
  Src s;
  int phase;
  int depth;
  /* the counts */
  int nproto, nk, np, nup;
  int nstr, nshort;  /* distinct strings, the short among them */
  size_t strbytes;  /* the strings' section */
  Str *str;  /* the distinct strings */
  int strcap;
  unsigned short *sub;  /* each function's functions, itself included */
  int subcap;
  /* the build */
  const lu_byte *at;  /* the image's address */
  size_t protos, ks, ps, ups, strs, index, size;  /* the sections' offsets */
  int pi, ki, pj, ui;  /* cursors: functions, constants, nested, upvalues */
  size_t out;  /* the next byte written */
  unsigned int sum;
  lua_RomWrite write;
  void *ud;
  const RomImage *const *after;  /* the images it is built after */
  int nafter;
} Walk;


static int grow (void **p, int *cap, int want, size_t each) {
  int n;
  void *q;
  if (want <= *cap)
    return 1;
  n = *cap > 0 ? *cap * 2 : 64;
  while (n < want) n *= 2;
  q = realloc(*p, cast_sizet(n) * each);
  if (q == NULL)
    return 0;
  *p = q;
  *cap = n;
  return 1;
}


/* 'n' bytes of the image written at its next byte, into the sum */
static void out (Walk *w, const void *p, size_t n) {
  if (w->s.bad || n == 0)
    return;
  if (w->out + n > w->size || w->write(w->ud, w->out, p, n) != 0) {
    w->s.bad = 1;
    return;
  }
  w->sum = fnv(w->sum, p, n);
  w->out += n;
}


/* zeros up to offset 'to' */
static void outpad (Walk *w, size_t to) {
  static const lu_byte z[ROM_ALIGN];
  while (w->out < to && !w->s.bad) {
    size_t k = to - w->out;
    out(w, z, k < sizeof(z) ? k : sizeof(z));
  }
}


/* the image's byte at offset 'off', where the image lies */
static void *addr (const Walk *w, size_t off) {
  return cast_voidp(w->at + off);
}


static int strorder (const Walk *w, const Str *a, unsigned int h, const char *p,
                     size_t l) {
  if (a->hash != h) return a->hash < h ? -1 : 1;
  if (a->len != l) return a->len < l ? -1 : 1;
  return memcmp(w->s.mem + a->at, p, l);
}


/* The distinct string 'p' ('l' bytes, hash 'h') in the sorted table. */
static const Str *strfind (const Walk *w, const char *p, size_t l, unsigned int h) {
  int lo = 0, hi = w->nstr - 1;
  while (lo <= hi) {
    int m = lo + (hi - lo) / 2;
    int c = strorder(w, &w->str[m], h, p, l);
    if (c == 0) return &w->str[m];
    if (c < 0) lo = m + 1;
    else hi = m - 1;
  }
  return NULL;
}


/* A string constant of 'l' bytes at the source's next byte. */
static void onstring (Walk *w, size_t l) {
  Src *s = &w->s;
  int i;
  if (w->phase == MEASURE) {  /* streamed: its bytes known by two hashes */
    unsigned int h = 2166136261u, h2 = 0x9e3779b9u ^ cast_uint(l);
    char shr[LUAI_MAXSHORTLEN];  /* a short one's bytes, to look up */
    size_t k;
    for (k = 0; k < l; k++) {
      unsigned int b = cast_uint(sbyte(s));
      if (l <= LUAI_MAXSHORTLEN) shr[k] = cast_char(b);
      h = (h ^ b) * 16777619u;
      h2 = ((h2 << 5) | (h2 >> 27)) ^ (b * 0x85ebca6bu);
    }
    if (!s->bad && afterfind(w->after, w->nafter, shr, l) != NULL)
      return;  /* an earlier image's */
    for (i = 0; i < w->nstr; i++)
      if (w->str[i].hash == h && w->str[i].at == h2 && w->str[i].len == l)
        return;
    if (!grow(cast(void **, &w->str), &w->strcap, w->nstr + 1, sizeof(Str))) {
      s->bad = 1;
      return;
    }
    w->str[w->nstr].hash = h;
    w->str[w->nstr].at = h2;
    w->str[w->nstr].len = cast_uint(l);
    w->nstr++;
    w->strbytes += align(sizelstring(l));
    if (l <= LUAI_MAXSHORTLEN) w->nshort++;
    return;
  }
  if (s->bad || l > s->n - s->at) {
    s->bad = 1;
    return;
  }
  if (w->phase == COLLECT || w->phase == CONSTS) {
    const char *p = cast_charp(s->mem + s->at);
    unsigned int h = luaS_hash(p, l, LUA_ROMSEED);
    TString *early = afterfind(w->after, w->nafter, p, l);
    if (early != NULL) {  /* an earlier image's: referred to, not made */
      if (w->phase == CONSTS) {
        TValue o;
        memset(&o, 0, sizeof(o));
        val_(&o).gc = obj2gco(early);
        settt_(&o, ctb(LUA_VSHRSTR));
        out(w, &o, sizeof(o));
      }
    }
    else if (w->phase == COLLECT) {
      for (i = 0; i < w->nstr; i++)
        if (w->str[i].hash == h && w->str[i].len == l
            && memcmp(s->mem + w->str[i].at, p, l) == 0)
          break;
      if (i == w->nstr) {
        if (!grow(cast(void **, &w->str), &w->strcap, w->nstr + 1, sizeof(Str))) {
          s->bad = 1;
          return;
        }
        w->str[i].hash = h;
        w->str[i].at = cast_uint(s->at);
        w->str[i].len = cast_uint(l);
        w->str[i].off = 0;
        w->nstr++;
      }
    }
    else {
      const Str *f = strfind(w, p, l, h);
      TValue o;
      if (f == NULL) {
        s->bad = 1;
        return;
      }
      memset(&o, 0, sizeof(o));
      val_(&o).gc = cast(GCObject *, addr(w, f->off));
      settt_(&o, ctb(l <= LUAI_MAXSHORTLEN ? LUA_VSHRSTR : LUA_VLNGSTR));
      out(w, &o, sizeof(o));
    }
  }
  sskip(s, l);
}


/* One constant: its tag, then its value. */
static void onconst (Walk *w) {
  Src *s = &w->s;
  int t = sbyte(s);
  TValue o;
  memset(&o, 0, sizeof(o));
  switch (t) {
    case LUA_VNIL: setnilvalue(&o); break;
    case LUA_VFALSE: setbfvalue(&o); break;
    case LUA_VTRUE: setbtvalue(&o); break;
    case LUA_VNUMFLT: {
      lua_Number x;
      sraw(s, &x, sizeof(x));
      setfltvalue(&o, x);
      break;
    }
    case LUA_VNUMINT: {
      lua_Integer x;
      sraw(s, &x, sizeof(x));
      setivalue(&o, x);
      break;
    }
    case LUA_VSHRSTR: case LUA_VLNGSTR: {
      size_t size = sunsigned(s, MAX_SIZET);
      if (size == 0) s->bad = 1;
      else onstring(w, size - 1);
      return;
    }
    default:
      s->bad = 1;
      return;
  }
  if (w->phase == CONSTS)
    out(w, &o, sizeof(o));
}


/* One function and every function nested in it: how many, itself included. */
static int walk (Walk *w) {
  Src *s = &w->s;
  int me = w->pi++;
  int numparams, is_vararg, maxstack, linedefined, lastlinedefined;
  int sizecode, sizek, sizeup, sizep, i, n;
  size_t code;
  if (++w->depth > ROM_DEPTH || me >= USHRT_MAX)
    s->bad = 1;
  if (sunsigned(s, MAX_SIZET) != 0)  /* a source: a chunk not stripped */
    s->bad = 1;
  linedefined = sint(s);
  lastlinedefined = sint(s);
  numparams = sbyte(s);
  is_vararg = sbyte(s);
  maxstack = sbyte(s);
  sizecode = sint(s);
  sskip(s, cast_sizet(sbyte(s)));  /* the pad (lundump.c's loadCode) */
  code = s->at;
  sskip(s, cast_sizet(sizecode) * sizeof(Instruction));
  if (w->phase == PROTOS && point2uint(s->mem + code) % sizeof(Instruction) != 0)
    s->bad = 1;  /* lundump.c's loadCode would copy it: no image */
  sizek = sint(s);
  for (i = 0; i < sizek && !s->bad; i++)
    onconst(w);
  sizeup = sint(s);
  for (i = 0; i < sizeup && !s->bad; i++) {
    Upvaldesc u;
    memset(&u, 0, sizeof(u));
    u.instack = cast_byte(sbyte(s));
    u.idx = cast_byte(sbyte(s));
    u.kind = cast_byte(sbyte(s));
    if (w->phase == UPVALS)
      out(w, &u, sizeof(u));
  }
  sizep = sint(s);
  if (w->phase == MEASURE || w->phase == COLLECT) {
    w->nproto++;
    w->nk += sizek;
    w->np += sizep;
    w->nup += sizeup;
  }
  else if (w->phase == PROTOS) {
    Proto f;
    memset(&f, 0, sizeof(f));
    f.tt = LUA_VPROTO;
    f.marked = ROM_MARK;
    f.numparams = cast_byte(numparams);
    f.is_vararg = cast_byte(is_vararg);
    f.maxstacksize = cast_byte(maxstack);
    f.fixed = 1;
    f.sizeupvalues = sizeup;
    f.sizek = sizek;
    f.sizecode = sizecode;
    f.sizep = sizep;
    f.linedefined = linedefined;
    f.lastlinedefined = lastlinedefined;
    f.k = sizek ? cast(TValue *, addr(w, w->ks + cast_sizet(w->ki) * sizeof(TValue))) : NULL;
    f.code = cast(Instruction *, cast_voidp(s->mem + code));
    f.p = sizep ? cast(Proto **, addr(w, w->ps + cast_sizet(w->pj) * sizeof(Proto *))) : NULL;
    f.upvalues = sizeup
        ? cast(Upvaldesc *, addr(w, w->ups + cast_sizet(w->ui) * sizeof(Upvaldesc))) : NULL;
    w->ki += sizek;
    w->pj += sizep;
    w->ui += sizeup;
    out(w, &f, sizeof(f));
  }
  else if (w->phase == NESTED) {
    int at = me + 1;
    for (i = 0; i < sizep && !s->bad; i++) {
      Proto *p;
      if (at >= w->nproto) {
        s->bad = 1;
        break;
      }
      p = cast(Proto *, addr(w, w->protos + cast_sizet(at) * sizeof(Proto)));
      out(w, &p, sizeof(p));
      at += w->sub[at];
    }
  }
  n = 1;
  for (i = 0; i < sizep && !s->bad; i++)
    n += walk(w);
  /* debug information: a stripped chunk's is four empty counts */
  for (i = 0; i < 4; i++)
    if (sint(s) != 0) s->bad = 1;
  if (w->phase == COLLECT && !s->bad) {
    if (!grow(cast(void **, &w->sub), &w->subcap, me + 1, sizeof(unsigned short)))
      s->bad = 1;
    else
      w->sub[me] = cast(unsigned short, n);
  }
  w->depth--;
  return n;
}


/* A walk of the whole chunk in 'phase': the main's upvalues, or -1. */
static int walkall (Walk *w, int phase) {
  int nup;
  w->s.at = 0;
  w->s.wat = w->s.wn = 0;
  w->phase = phase;
  w->depth = 0;
  w->pi = w->ki = w->pj = w->ui = 0;
  nup = sheader(&w->s);
  walk(w);
  if (w->s.at != w->s.n)  /* bytes past the main function */
    w->s.bad = 1;
  return w->s.bad ? -1 : nup;
}


/* The sections' offsets from the counts; the image's size. */
static size_t lay (Walk *w) {
  size_t at = HEAD;
  w->protos = at;
  at = align(at + cast_sizet(w->nproto) * sizeof(Proto));
  w->ks = at;
  at = align(at + cast_sizet(w->nk) * sizeof(TValue));
  w->ps = at;
  at = align(at + cast_sizet(w->np) * sizeof(Proto *));
  w->ups = at;
  at = align(at + cast_sizet(w->nup) * sizeof(Upvaldesc));
  w->strs = at;
  at = align(at + w->strbytes);
  w->index = at;
  at = align(at + cast_sizet(w->nshort) * sizeof(TString *));
  return at;
}

/* }====================================================== */


/* Whether 'after[0..n)' can be built after: images for this VM, each where
** it lies, and no more than ROM_AFTER of them. */
static int aftervalid (const void *const *after, int n) {
  int i;
  if (n < 0 || n > ROM_AFTER || (n > 0 && after == NULL))
    return 0;
  for (i = 0; i < n; i++)
    if (!romvalid(cast(const RomImage *, after[i]))) return 0;
  return 1;
}


LUA_API size_t lua_romsize (lua_RomRead read, void *ud, size_t n,
                            const void *const *after, int nafter) {
  Walk w;
  size_t size;
  if (!aftervalid(after, nafter))
    return 0;
  memset(&w, 0, sizeof(w));
  w.s.read = read;
  w.s.ud = ud;
  w.s.n = n;
  w.after = cast(const RomImage *const *, after);
  w.nafter = nafter;
  size = walkall(&w, MEASURE) < 0 ? 0 : lay(&w);
  free(w.str);
  return size;
}


/* the distinct strings in their order: hash, length, bytes */
static void strsort (Walk *w) {
  int i, j;
  for (i = 1; i < w->nstr; i++) {
    Str x = w->str[i];
    for (j = i; j > 0
         && strorder(w, &w->str[j - 1], x.hash, cast_charp(w->s.mem + x.at), x.len) > 0;
         j--)
      w->str[j] = w->str[j - 1];
    w->str[j] = x;
  }
}


LUA_API int lua_rombuild (const void *chunk, size_t n, const void *at, size_t size,
                          const void *const *after, int nafter,
                          lua_RomWrite write, void *ud) {
  Walk w;
  RomImage h;
  int nupvals, i, ok = 0;
  if (!aftervalid(after, nafter))
    return LUA_ERRSYNTAX;
  memset(&w, 0, sizeof(w));
  w.after = cast(const RomImage *const *, after);
  w.nafter = nafter;
  w.s.mem = cast(const lu_byte *, chunk);
  w.s.n = n;
  w.at = cast(const lu_byte *, at);
  w.write = write;
  w.ud = ud;
  w.size = size;
  w.sum = 2166136261u;
  nupvals = walkall(&w, COLLECT);
  if (nupvals < 0)
    goto done;
  strsort(&w);
  w.strbytes = 0;
  w.nshort = 0;
  for (i = 0; i < w.nstr; i++) {
    w.strbytes += align(sizelstring(w.str[i].len));
    if (w.str[i].len <= LUAI_MAXSHORTLEN) w.nshort++;
  }
  if (lay(&w) != size)  /* not what the measure said: no image */
    goto done;
  {
    size_t off = w.strs;
    for (i = 0; i < w.nstr; i++) {
      w.str[i].off = cast_uint(off);
      off += align(sizelstring(w.str[i].len));
    }
  }
  w.out = HEAD;
  walkall(&w, PROTOS);
  outpad(&w, w.ks);
  walkall(&w, CONSTS);
  outpad(&w, w.ps);
  walkall(&w, NESTED);
  outpad(&w, w.ups);
  walkall(&w, UPVALS);
  outpad(&w, w.strs);
  for (i = 0; i < w.nstr && !w.s.bad; i++) {  /* the strings */
    const Str *x = &w.str[i];
    const char *p = cast_charp(w.s.mem + x->at);
    union { TString ts; lu_byte b[sizeof(TString)]; } t;
    size_t whole = sizelstring(x->len), head = offsetof(TString, contents);
    memset(&t, 0, sizeof(t));
    t.ts.marked = ROM_MARK;
    t.ts.hash = x->hash;
    if (x->len <= LUAI_MAXSHORTLEN) {
      t.ts.tt = LUA_VSHRSTR;
      t.ts.shrlen = cast_byte(x->len);
      t.ts.extra = cast_byte(luaX_reservedextra(p, x->len));
    }
    else {
      t.ts.tt = LUA_VLNGSTR;
      t.ts.shrlen = 0xFF;
      t.ts.extra = 1;  /* its hash is made (luaS_hashlongstr's) */
      t.ts.u.lnglen = x->len;
    }
    out(&w, t.b, head);
    out(&w, p, x->len);
    outpad(&w, w.out + 1);  /* its ending 0 */
    outpad(&w, x->off + align(whole));
  }
  outpad(&w, w.index);
  for (i = 0; i < w.nstr; i++) {  /* the short ones, in the same order */
    if (w.str[i].len <= LUAI_MAXSHORTLEN) {
      TString *ts = cast(TString *, addr(&w, w.str[i].off));
      out(&w, &ts, sizeof(ts));
    }
  }
  outpad(&w, size);
  if (w.s.bad || w.out != size)
    goto done;
  memset(&h, 0, sizeof(h));
  h.magic = ROM_MAGIC;
  h.layout = romlayout();
  h.size = cast_uint(size);
  h.self = cast(const RomImage *, at);
  h.main = cast(Proto *, addr(&w, w.protos));
  h.nupvals = nupvals;
  h.nstr = w.nshort;
  h.index = cast(TString *const *, addr(&w, w.index));
  h.nafter = nafter;
  for (i = 0; i < nafter; i++) {
    h.after[i] = w.after[i];
    h.aftersum[i] = w.after[i]->sum;
  }
  h.sum = romsum(&h, w.sum);
  ok = write(ud, 0, &h, sizeof(h)) == 0;
done:
  free(w.str);
  free(w.sub);
  return ok ? LUA_OK : LUA_ERRSYNTAX;
}


LUA_API size_t lua_romcheck (const void *img, size_t room) {
  const RomImage *h = cast(const RomImage *, img);
  if (room < HEAD || !romvalid(h) || h->size < HEAD || h->size > room
      || h->sum != romsum(h, fnv(2166136261u, cast(const lu_byte *, img) + HEAD,
                                 h->size - HEAD)))
    return 0;
  return h->size;
}


/*
** {======================================================
** A state's images
** =======================================================
*/

TString *luaR_find (global_State *g, const char *str, size_t l, unsigned int h) {
  int i;
  for (i = 0; i < g->nrom; i++) {
    TString *ts = romfind(cast(const RomImage *, g->rom[i]), str, l, h);
    if (ts != NULL) return ts;
  }
  return NULL;
}


/* Whether 'g' holds image 'h''s earlier ones, each as it was built after. */
static int afterheld (const global_State *g, const RomImage *h) {
  int k, j;
  for (k = 0; k < h->nafter; k++) {
    for (j = 0; j < g->nrom; j++)
      if (g->rom[j] == cast(const void *, h->after[k])
          && h->after[k]->sum == h->aftersum[k])
        break;
    if (j == g->nrom) return 0;
  }
  return 1;
}


void luaR_hold (global_State *g, const void *const *rom, int n) {
  int i, j;
  g->nrom = 0;
  for (i = 0; i < n && g->nrom < LUAI_MAXROM; i++) {
    const RomImage *h = cast(const RomImage *, rom[i]);
    int clash;
    if (!romvalid(h))
      continue;
    clash = !afterheld(g, h);
    for (j = 0; j < h->nstr && !clash; j++) {
      const TString *ts = h->index[j];
      clash = luaR_find(g, getshrstr(ts), ts->shrlen, ts->hash) != NULL;
    }
    for (j = 0; j < g->nrom && !clash; j++)
      clash = g->rom[j] == rom[i];
    if (!clash)
      g->rom[g->nrom++] = rom[i];
  }
}


LUA_API int lua_romafter (const void *img, const void **after) {
  const RomImage *h = cast(const RomImage *, img);
  int i;
  for (i = 0; i < h->nafter; i++)
    after[i] = h->after[i];
  return h->nafter;
}


LUA_API int lua_romfits (const void *img, const void *const *after, int n) {
  const RomImage *h = cast(const RomImage *, img);
  int i;
  if (n != h->nafter)
    return 0;
  for (i = 0; i < n; i++)
    if (after[i] != cast(const void *, h->after[i])
        || cast(const RomImage *, after[i])->sum != h->aftersum[i])
      return 0;
  return 1;
}


LUA_API int lua_romheld (lua_State *L, const void *img) {
  global_State *g = G(L);
  int i;
  for (i = 0; i < g->nrom; i++)
    if (g->rom[i] == img) return 1;
  return 0;
}


static void f_romload (lua_State *L, void *ud) {
  const RomImage *h = cast(const RomImage *, ud);
  LClosure *cl = luaF_newLclosure(L, h->nupvals);
  setclLvalue2s(L, L->top.p, cl);
  luaD_inctop(L);
  cl->p = h->main;
  luaF_initupvals(L, cl);
}


LUA_API int lua_loadrom (lua_State *L, const void *img) {
  const RomImage *h = cast(const RomImage *, img);
  int status;
  if (!lua_romheld(L, img) || h->nupvals != h->main->sizeupvalues)
    return -1;
  lua_lock(L);
  status = luaD_pcall(L, f_romload, cast_voidp(h), savestack(L, L->top.p), L->errfunc);
  if (status == LUA_OK) {  /* lua_load's: the global table its first upvalue */
    LClosure *f = clLvalue(s2v(L->top.p - 1));
    if (f->nupvalues >= 1) {
      const TValue *gt = &hvalue(&G(L)->l_registry)->array[LUA_RIDX_GLOBALS - 1];
      setobj(L, f->upvals[0]->v.p, gt);
      luaC_barrier(L, f->upvals[0], gt);
    }
  }
  lua_unlock(L);
  return status;
}

/* }====================================================== */
