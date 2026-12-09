/*
** lrom.h -- Moybyte: a chunk's functions whole in read-only memory
** (MODIFICATIONS.md, item 7). Not part of upstream Lua.
**
** A MOY_LUAC_FIXED chunk (item 6) that lies where it stays for the life of
** every state that runs it (the code area's mapped flash) can have an IMAGE
** built beside it: every function's Proto, its constants, its nested
** functions' list, its upvalue descriptions and every string constant, laid
** out as the VM's own objects at the address the image is written to, with
** each function's code read from the chunk in place. A state made with the
** image (lua_newstaterom) runs it with none of that in its heap.
**
** Several images one state holds share their strings: an image built AFTER
** others (a service's scripts, in the order it loads them) refers to each
** short string an earlier one has, where that one lies, instead of making
** its own, and its header names each earlier image's address and sum. A
** state holds it only after holding every one of those, each as it was then
** (the same address and sum): one missing, moved or rewritten, and the image
** is not held.
**
** The rules the VM keeps for such an object (ROM, lgc.h's ROMBIT):
** - its 'marked' is ROMBIT and G_OLD, no colour: never white, so no mark,
**   barrier or sweep reaches it, and it is in no collector list (as a fixed
**   object it is gray and old forever, but never linked into 'fixedgc');
** - it points at nothing but objects of its own image, the strings of the
**   images it was built after and the chunk's code;
** - a short string is the state's ONE string of its contents: a state holds
**   images given at its making only, before any string exists, an image
**   whose strings another held image has is not held, and a short string
**   made later is looked up in the held images when the string table has
**   none (lstring.c's internshrstr), so it is never made twice;
** - its hash is the state's: a state that holds an image hashes with
**   LUA_ROMSEED, which the image's strings were hashed with.
*/

#ifndef lrom_h
#define lrom_h

#include <stddef.h>

#include "lua.h"


/* the seed of every state that holds an image, and of its strings' hashes */
#define LUA_ROMSEED	0x6d6f7962u

/* the images a state holds at most */
#define LUAI_MAXROM	4


/* a measure's source: the next 'n' bytes of the chunk into 'buf'; 0 when read */
typedef int (*lua_RomRead)(void *ud, void *buf, size_t n);

/* a build's sink: 'n' bytes at offset 'off' of the image; 0 when written */
typedef int (*lua_RomWrite)(void *ud, size_t off, const void *p, size_t n);


/* The bytes the image of the 'n'-byte chunk read through 'read' takes,
** built after the images 'after[0..nafter)' (each one lua_romcheck accepted,
** at most LUAI_MAXROM - 1): 0 for a chunk that can have none (not
** MOY_LUAC_FIXED, not stripped, bad). */
size_t lua_romsize(lua_RomRead read, void *ud, size_t n, const void *const *after, int nafter);

/* The image of the 'n'-byte chunk at 'chunk' (which stays where it is),
** built for address 'at' in 'size' bytes (lua_romsize's, given the same
** 'after') after the images 'after[0..nafter)' and written through 'write',
** its header last: LUA_OK, or an error and the header unwritten. */
int lua_rombuild(const void *chunk, size_t n, const void *at, size_t size, const void *const *after, int nafter, lua_RomWrite write, void *ud);

/* The size of the image at 'img' where it is one, built for that address by
** this VM, whole within 'room' bytes; else 0. The images it was built after
** are lua_romfits's to check. */
size_t lua_romcheck(const void *img, size_t room);

/* The images image 'img' was built after: how many, their addresses into
** 'after' (room for LUAI_MAXROM - 1). */
int lua_romafter(const void *img, const void **after);

/* Whether image 'img' was built after exactly the images 'after[0..n)', in
** that order, each as it is now (each one lua_romcheck accepted). */
int lua_romfits(const void *img, const void *const *after, int n);

/* A new state holding the images 'rom[0..n)' that lua_romcheck accepted,
** in order, each unless an image it was built after is not held before it
** as it was, or its strings collide with an earlier one's (lua_romheld). */
lua_State *lua_newstaterom(lua_Alloc f, void *ud, const void *const *rom, int n);

/* Whether state 'L' holds image 'img'. */
int lua_romheld(lua_State *L, const void *img);

/* Image 'img''s main function pushed, as lua_load pushes a chunk's: LUA_OK,
** or an error pushed (LUA_ERRMEM); -1, nothing pushed, for an image the
** state does not hold. */
int lua_loadrom(lua_State *L, const void *img);


#if defined(LUA_CORE)
struct global_State;
/* the held images' short string of 'str' ('l' bytes, hash 'h'), or NULL */
LUAI_FUNC struct TString *luaR_find (struct global_State *g, const char *str,
                                     size_t l, unsigned int h);
/* the images 'rom[0..n)' held by 'g', before its first string */
LUAI_FUNC void luaR_hold (struct global_State *g, const void *const *rom, int n);
#endif

#endif
