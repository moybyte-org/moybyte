#!/usr/bin/env python3
# Map (grep -n a name to jump there):
#   -- the C            what goes into ff.c before f_rename: the note, its settling, f_replace, f_move
#   -- the hunks        where the stock files call it
#   apply               the patch, all of it or nothing
"""A FAT rename the power cuts is finished at the next mount.

    python3 tools/patch_fatfs_move.py <micropython checkout>

FAT has no atomic rename. f_rename writes the new directory entry, then marks
the old one deleted; where the two sit in different sectors, a power cut
between the two writes leaves two names of one cluster chain. Both read whole.
Whatever then removes, truncates or replaces one of them frees the other's
clusters, and the file is gone: a write over a file (its staging name, then
the rename) left both the old bytes and the new unreadable.

A FILE OVER ANOTHER. FatFs refuses a rename to a name in use, and removing
that file first leaves neither name while the power may go. `f_replace` writes
the file's place and size into the entry that is there: 32 bytes of one sector,
so the name has the old bytes whole or the new ones. `f_move` is it and
f_rename on a medium that refuses a write now and then: each is asked again,
and a rename that fails for good leaves its half to be settled before the
volume is next written, so removing or writing the one name does not free the
other's bytes. Python's os.rename is it, and the store's (moy_vol.c).

A FILE OPEN MEANWHILE. FatFs has no locks here (FF_FS_LOCK 0), and a file open
for writing wrote its entry and its clusters whoever had them by then: the
saver's, which lets the store go between two pieces while a push may replace
the file (moy_fs.c, `flat_next`), or a program's. Each write now looks whether
the entry is the file's own still, where an entry or a chain went since it
last did (`file_ours`), and is refused where it is not: FR_LOCKED.

THE NOTE. Before the new entry can reach the medium, f_rename writes one
sector of its own that says where the two entries are and which chain they
name (`FATFS.movesect`, 0 where the volume has none). `f_settle`, called once
after a mount, reads it: where both entries still name that chain, the old one
goes and the chain stays the new one's; a folder's `..` is set right first. A
note of a rename that finished finds no such pair, so none is ever cleared. An
exFAT entry's place and size are in two entries under one sum, and where a
sector ends between them f_replace takes two writes: its note says it was one,
and the mount writes them again. With no note on the medium it refuses there.
The note's sector is a file's (moy_vol.c, `moy_vol_fat_moves`), and is written
only while it still begins with the note's magic: a computer may have deleted
that file and another taken its cluster. A rename that goes without its note
says so in `FATFS.movelost`.

`f_untwin` is the same for two names the caller holds: where both are of one
chain, the second goes and the chain stays the first's. The store asks it
before it removes a staging file, for the pairs a cut left before a volume had
its note.

HALF A NAME. An exFAT name is a block of entries, and a cut between the two
sectors one lies in leaves it half written. Stock dir_read answers that with
an error, and every file listed after it in the folder is out of reach. Here
the block is passed over: the name the cut was writing is not there, and the
rest of the folder is.

Applied by `moybyte_patch_fatfs_move` in tools/esp32_build_lib.sh and by the
Makefile's unix build. All-or-nothing: every hunk must match exactly once or
nothing is written and the exit is non-zero, naming the hunk. The marker
carries the patch's digest (tools/patch_key.py): a tree patched by another
version is refused, and one that carries this one is left as it is.
"""

from __future__ import annotations

import os
import sys

import patch_key

MARKER = "Moybyte: the move note"

# -- the C -------------------------------------------------------------------------

NOTE = r"""
/*-----------------------------------------------------------------------*/
/* %s (tools/patch_fatfs_move.py)                                        */
/*-----------------------------------------------------------------------*/
/* One sector: the magic, the chain, the new entry's place, the old's, a sum;
/  then whether the new entry was another file's (f_replace), with a sum of its
/  own: a note from before that was said has none, and is a plain rename's. */

#define MOVE_NEW    8
#define MOVE_OLD    32
#define MOVE_SUM    56
#define MOVE_OVER   60
#define MOVE_SUM2   64
#define MOVE_NONE   0xFFFFFFFFUL    /* move_at: no entry in use there */

static DWORD move_sum (const BYTE* b, UINT n)
{
    DWORD s = 0x811C9DC5UL;
    for (UINT i = 0; i < n; i++) s = (s ^ b[i]) * 16777619UL;
    return s;
}

/* Where an entry is: its folder's chain, its block's first entry and its last. */
static void move_put (BYTE* b, const DIR* dp)
{
    st_dword(b, dp->obj.sclust);
    st_dword(b + 4, dp->obj.stat);
    st_dword(b + 8, (DWORD)dp->obj.objsize);
#if FF_FS_EXFAT
    st_dword(b + 12, dp->obj.n_cont);
#endif
    st_dword(b + 16, dp->blk_ofs);
    st_dword(b + 20, dp->dptr);
}

/* A rare way with a name buffer on its stack, which no common one is to hold. */
#define MOVE_APART __attribute__((noinline))

#if FF_FS_REENTRANT
#define MOVE_LET_GO(fs, res)    unlock_fs(fs, res)
#else
#define MOVE_LET_GO(fs, res)    (void)0
#endif
/* What stops one note is told in `movelost` and stops no other: a medium that
/  refuses it is asked again at the next rename, and a sector that is no longer
/  the note's is given up for its file to be made anew (moy_vol.c). FR_OK with
/  the note on the medium, FR_NO_FILE with none to write in. */
static FRESULT move_note (FATFS* fs, const DIR* djo, const DIR* djn, DWORD clst, DWORD over)
{
    BYTE *b = fs->movebuf;

    fs->movenoted = 0;
    if (fs->movesect == 0 || (clst < 2 && !over)) return FR_NO_FILE;
    if (disk_read(fs->drv, b, fs->movesect, 1) != RES_OK) {
        fs->movelost = 1;
        return FR_DISK_ERR;
    }
    if (ld_dword(b) != FF_MOVE_MAGIC) {
        fs->movesect = 0;
        fs->movelost = 1;
        return FR_NO_FILE;
    }
    st_dword(b + 4, clst);
    move_put(b + MOVE_NEW, djn);
    move_put(b + MOVE_OLD, djo);
    st_dword(b + MOVE_SUM, move_sum(b, MOVE_SUM));
    st_dword(b + MOVE_OVER, over);
    st_dword(b + MOVE_SUM2, move_sum(b, MOVE_SUM2));
    if (disk_write(fs->drv, b, fs->movesect, 1) != RES_OK) {
        fs->movelost = 1;
        return FR_DISK_ERR;
    }
    fs->movenoted = 1;
    return FR_OK;
}

/* A folder's `..` made its folder `up`'s (on exFAT it has none). */
static FRESULT move_dots (FATFS* fs, DWORD clst, DWORD up)
{
    FRESULT res;

    if (FF_FS_EXFAT && fs->fs_type == FS_EXFAT) return FR_OK;
    res = move_window(fs, clst2sect(fs, clst));
    if (res == FR_OK && fs->win[SZDIRE + 1] == '.') {
        st_clust(fs, fs->win + SZDIRE, up);
        fs->wflag = 1;
    }
    return res;
}

/* A FAT entry's block holds its long name and no more: an entry that is not of
/  that name is another file's, and the block is the short entry alone then. */
static void move_block (FATFS* fs, DIR* dp)
{
    DWORD last = dp->dptr, sect = dp->sect, top = dp->blk_ofs;
    BYTE sum = sum_sfn(dp->dir), *dir = dp->dir;
    FRESULT res = (top < last && last - top <= 20 * SZDIRE) ? dir_sdi(dp, top) : FR_NO_FILE;

    while (res == FR_OK && dp->dptr < last) {
        res = move_window(fs, dp->sect);
        if (res == FR_OK && (dp->dir[DIR_Name] == DDEM || (dp->dir[DIR_Attr] & AM_MASK) != AM_LFN
                             || dp->dir[LDIR_Chksum] != sum)) res = FR_NO_FILE;
        if (res == FR_OK) res = dir_next(dp, 0);
    }
    dp->blk_ofs = res == FR_OK && dp->dptr == last ? top : 0xFFFFFFFF;
    dp->dptr = last; dp->sect = sect; dp->dir = dir;
}

/* The chain the entry in place `b` names, MOVE_NONE where none is in use there. */
static DWORD move_at (FATFS* fs, DIR* dp, const BYTE* b)
{
    memset(dp, 0, sizeof *dp);
    dp->obj.fs = fs;
    dp->obj.sclust = ld_dword(b);
    dp->obj.stat = (BYTE)ld_dword(b + 4);
    dp->obj.objsize = ld_dword(b + 8);
#if FF_FS_EXFAT
    dp->obj.n_cont = ld_dword(b + 12);
    if (fs->fs_type == FS_EXFAT) {
        if (dir_sdi(dp, ld_dword(b + 16)) != FR_OK || move_window(fs, dp->sect) != FR_OK
            || dp->dir[XDIR_Type] != ET_FILEDIR) return MOVE_NONE;
        dp->blk_ofs = dp->dptr;
        if (load_xdir(dp) != FR_OK) return MOVE_NONE;
        dp->obj.attr = fs->dirbuf[XDIR_Attr] & AM_MASK;
        return ld_dword(fs->dirbuf + XDIR_FstClus);
    }
#endif
    if (dir_sdi(dp, ld_dword(b + 20)) != FR_OK || move_window(fs, dp->sect) != FR_OK
        || dp->dir[DIR_Name] == 0 || dp->dir[DIR_Name] == DDEM || dp->dir[DIR_Name] == '.'
        || (dp->dir[DIR_Attr] & AM_VOL)) return MOVE_NONE;
    dp->blk_ofs = ld_dword(b + 16);
    dp->obj.attr = dp->dir[DIR_Attr] & AM_MASK;
    return ld_clust(fs, dp->dir);
}

#if FF_FS_EXFAT
/* The exFAT block at place `b`, whose first two entries lie in two sectors and
/  were being written over when the power went: whole but for its sum, its name
/  as it was. Made `head`'s, the first two entries of the file put over it. */
static FRESULT move_mend (FATFS* fs, DIR* dp, const BYTE* b, const BYTE* head)
{
    BYTE *x = fs->dirbuf, ns, nn;
    WORD nh;

    dp->obj.fs = fs;
    dp->obj.sclust = ld_dword(b);
    dp->obj.stat = (BYTE)ld_dword(b + 4);
    dp->obj.objsize = ld_dword(b + 8);
    dp->obj.n_cont = ld_dword(b + 12);
    dp->blk_ofs = ld_dword(b + 16);
    if (dir_sdi(dp, dp->blk_ofs) != FR_OK) return FR_NO_FILE;
    x[XDIR_NumSec] = 0;
    if (load_xdir(dp) != FR_INT_ERR || x[XDIR_NumSec] < 2 || dp->dir[XDIR_Type] != ET_FILENAME
        || dp->dptr != dp->blk_ofs + x[XDIR_NumSec] * SZDIRE) return FR_NO_FILE;
    ns = x[XDIR_NumSec]; nn = x[XDIR_NumName]; nh = ld_word(x + XDIR_NameHash);
    mem_cpy(x, head, SZDIRE * 2);
    x[XDIR_NumSec] = ns; x[XDIR_NumName] = nn; st_word(x + XDIR_NameHash, nh);
    x[XDIR_Attr] |= AM_ARC;
    return store_xdir(dp);
}
#endif

/* The name buffers were the caller's stack: the boards' compiler holds a
/  pointer to them that outlives the call to be an error. */
static void move_names_gone (FATFS* fs)
{
#if FF_USE_LFN == 2
    fs->lfnbuf = 0;
#if FF_FS_EXFAT
    fs->dirbuf = 0;
#endif
#endif
    (void)fs;
}

/* What the note in `sect` says of a rename that was cut is finished. Its file's
/  maker wrote the magic there: a sector without it is not the note's, and is
/  not written (FR_INT_ERR). A note cut in half fails its sum, and its rename
/  had not begun. `*done`: the new entry has the chain, and the old is gone. */
static FRESULT move_settle (FATFS* fs, DWORD sect, UINT* done)
{
    FRESULT res = FR_OK;
    DIR djo, djn;
    DWORD clst, to, from;
    BYTE *b = fs->movebuf;
#if FF_FS_EXFAT
    BYTE head[SZDIRE * 2];
#endif

    *done = 0;
    if (disk_read(fs->drv, b, sect, 1) != RES_OK) return FR_DISK_ERR;
    if (ld_dword(b) != FF_MOVE_MAGIC) return FR_INT_ERR;
    if (ld_dword(b + MOVE_SUM) != move_sum(b, MOVE_SUM)) return FR_OK;
    clst = ld_dword(b + 4);
    to = move_at(fs, &djn, b + MOVE_NEW);
    from = move_at(fs, &djo, b + MOVE_OLD);
    if (from != MOVE_NONE && djo.sect == djn.sect && djo.dptr == djn.dptr) return FR_OK;
#if FF_FS_EXFAT
    if (to == MOVE_NONE && from == clst && fs->fs_type == FS_EXFAT && ld_dword(b + MOVE_OVER) != 0
        && ld_dword(b + MOVE_SUM2) == move_sum(b, MOVE_SUM2)) {
        mem_cpy(head, fs->dirbuf, sizeof head);
        res = move_mend(fs, &djn, b + MOVE_NEW, head);
        if (res == FR_OK) res = sync_window(fs);
        if (res == FR_OK) to = clst;
        if (res == FR_NO_FILE) res = FR_OK;     /* Not a block this note's replace cut */
    }
#endif
    if (res != FR_OK || clst < 2 || to != clst) return res;
    if (from == clst) {
        if ((djo.obj.attr & AM_DIR) && djo.obj.sclust != djn.obj.sclust) res = move_dots(fs, clst, djn.obj.sclust);
        if (res == FR_OK) res = move_window(fs, djo.sect);
        if (res == FR_OK && !(FF_FS_EXFAT && fs->fs_type == FS_EXFAT)) move_block(fs, &djo);
        if (res == FR_OK) res = dir_remove(&djo);
        if (res == FR_OK) res = sync_fs(fs);
    }
    if (res == FR_OK) *done = 1;
    return res;
}

/* A rename the medium refused half way, before the volume is written again:
/  whatever would free one name's clusters finds the pair settled first. */
MOVE_APART static FRESULT move_due (FATFS* fs)
{
    FRESULT res;
    UINT done;
    DEF_NAMBUF

    fs->movedue = 0;
    if (fs->movesect == 0) return FR_OK;
    INIT_NAMBUF(fs);
    res = move_settle(fs, fs->movesect, &done);
    FREE_NAMBUF();
    move_names_gone(fs);
    if (res != FR_DISK_ERR) return FR_OK;
    fs->wflag = 0; fs->winsect = 0xFFFFFFFF;
    fs->movedue = 1;
    return res;
}

/* The note's sector is `sect` from here on, and what it says is settled. */
FRESULT f_settle (
    FATFS *fs,
    DWORD sect
)
{
    FRESULT res;
    UINT done;
    DEF_NAMBUF

    res = find_volume(fs, FA_WRITE);
    if (res == FR_OK) {
        INIT_NAMBUF(fs);
        res = move_settle(fs, sect, &done);
        if (res == FR_OK) fs->movesect = sect;
        FREE_NAMBUF();
        move_names_gone(fs);
    }

    LEAVE_FF(fs, res);
}

/* `name` goes where it names the chain `keep` names, and the chain stays:
/  FR_NO_FILE where they are no such pair. */
FRESULT f_untwin (
    FATFS *fs,
    const TCHAR* keep,
    const TCHAR* name
)
{
    FRESULT res;
    DIR dj;
    DWORD clst[2] = {0, 0}, sect = 0, ofs = 0, up = 0;
    DEF_NAMBUF

    res = find_volume(fs, FA_WRITE);
    if (res == FR_OK) {
        dj.obj.fs = fs;
        INIT_NAMBUF(fs);
        for (UINT i = 0; i < 2 && res == FR_OK; i++) {
            res = follow_path(&dj, i ? name : keep);
            if (res == FR_OK && (dj.fn[NSFLAG] & (NS_DOT | NS_NONAME))) res = FR_NO_FILE;
            if (res != FR_OK) break;
#if FF_FS_EXFAT
            if (fs->fs_type == FS_EXFAT) clst[i] = ld_dword(fs->dirbuf + XDIR_FstClus); else
#endif
            clst[i] = ld_clust(fs, dj.dir);
            if (clst[i] < 2 || (i && (clst[1] != clst[0] || (dj.sect == sect && dj.dptr == ofs)))) res = FR_NO_FILE;
            sect = dj.sect; ofs = dj.dptr;
            if (i == 0) up = dj.obj.sclust;
        }
        if (res == FR_OK) {
            if (dj.obj.attr & AM_DIR) res = move_dots(fs, clst[0], up);
            if (res == FR_OK) res = dir_remove(&dj);
            if (res == FR_OK) res = sync_fs(fs);
        }
        FREE_NAMBUF();
        move_names_gone(fs);
    }

    LEAVE_FF(fs, res);
}

/* The file `path_old` put over the file `path_new`, which goes: one write turns
/  its entry from its own bytes to the other's, so the name has the one or the
/  other whole whenever the power goes. A cut after it leaves two names of the
/  new bytes, for the note; one while the old ones are freed loses their room
/  and no file, as a medium that refuses that does. Only where both are there,
/  and files: FR_NO_FILE, FR_EXIST. An exFAT entry whose first two parts lie in
/  two sectors takes two writes, and stays as it is with no note to finish them
/  by (FR_DENIED). */
FRESULT f_replace (
    FATFS *fs,
    const TCHAR* path_old,
    const TCHAR* path_new
)
{
    FRESULT res;
    DIR djo, djn;
    FFOBJID was;
    BYTE buf[FF_FS_EXFAT ? SZDIRE * 2 : SZDIRE];
    DWORD clst;
    DEF_NAMBUF

    res = find_volume(fs, FA_WRITE);
    if (res == FR_OK) {
        djo.obj.fs = was.fs = fs;
        INIT_NAMBUF(fs);
        res = follow_path(&djo, path_old);
        if (res == FR_OK && (djo.fn[NSFLAG] & (NS_DOT | NS_NONAME))) res = FR_INVALID_NAME;
        if (res == FR_OK) {
#if FF_FS_EXFAT
            if (fs->fs_type == FS_EXFAT) {
                mem_cpy(buf, fs->dirbuf, SZDIRE * 2);
                clst = ld_dword(buf + XDIR_FstClus);
            } else
#endif
            {
                mem_cpy(buf, djo.dir, SZDIRE);
                clst = ld_clust(fs, buf);
            }
            mem_cpy(&djn, &djo, sizeof djo);
            res = follow_path(&djn, path_new);
            if (res == FR_OK && (djn.fn[NSFLAG] & (NS_DOT | NS_NONAME))) res = FR_INVALID_NAME;
        }
        if (res == FR_OK) {
            if ((djo.obj.attr | djn.obj.attr) & AM_DIR) res = FR_EXIST;
            else if (djn.obj.attr & AM_RDO) res = FR_DENIED;
        }
        if (res == FR_OK && !(djn.sect == djo.sect && djn.dptr == djo.dptr)) {
#if FF_FS_EXFAT
            if (fs->fs_type == FS_EXFAT) init_alloc_info(fs, &was); else
#endif
            was.sclust = ld_clust(fs, djn.dir);
            res = move_note(fs, &djo, &djn, clst, 1);
#if FF_FS_EXFAT
            if (fs->fs_type == FS_EXFAT) {
                BYTE ns = fs->dirbuf[XDIR_NumSec], nn = fs->dirbuf[XDIR_NumName];
                WORD nh = ld_word(fs->dirbuf + XDIR_NameHash);

                if (res != FR_OK && djn.blk_ofs %% SS(fs) == SS(fs) - SZDIRE) {
                    if (res != FR_DISK_ERR) res = FR_DENIED;
                } else {
                    mem_cpy(fs->dirbuf, buf, SZDIRE * 2);
                    fs->dirbuf[XDIR_NumSec] = ns; fs->dirbuf[XDIR_NumName] = nn;
                    st_word(fs->dirbuf + XDIR_NameHash, nh);
                    fs->dirbuf[XDIR_Attr] |= AM_ARC;
                    res = store_xdir(&djn);
                }
            } else
#endif
            {
                mem_cpy(djn.dir + 13, buf + 13, SZDIRE - 13);
                djn.dir[DIR_Attr] = buf[DIR_Attr] | AM_ARC;
                fs->wflag = 1;
                res = FR_OK;                    /* A FAT card with no note goes on */
            }
            if (res == FR_OK) res = sync_window(fs);
            if (res == FR_OK) res = dir_remove(&djo);
            if (res == FR_OK) res = sync_fs(fs);
            /* Of one chain already: two names a cut left, the one written anew
            /  since, or not. The entry's size is taken, and nothing is freed. */
            if (res == FR_OK && was.sclust >= 2 && was.sclust != clst
                && remove_chain(&was, was.sclust, 0) == FR_OK) sync_fs(fs);
        }
        FREE_NAMBUF();
        move_names_gone(fs);
    }

    LEAVE_FF(fs, res);
}

#define MOVE_TRIES  3

/* After a try the medium refused: what the note says of it done, or on the
/  `last` what was not written let go, and `res` its answer. */
MOVE_APART static FRESULT move_again (FATFS* fs, UINT last, FRESULT res, UINT* done)
{
    FRESULT r = find_volume(fs, 0);

    if (r == FR_OK) {
        DEF_NAMBUF
        INIT_NAMBUF(fs);
        if (fs->movenoted) move_settle(fs, fs->movesect, done);
        FREE_NAMBUF();
        move_names_gone(fs);
        if (!*done && last) {
            fs->wflag = 0; fs->winsect = 0xFFFFFFFF;
            fs->movedue = 1;
            r = res;
        }
    }
    LEAVE_FF(fs, r);
}

/* f_rename, or with `over` f_rename and f_replace, on a medium that may refuse
/  a write: tried again, what the note says of the last try done, and at the end
/  what was not written is let go. A pair that may stand on the medium then is
/  settled before the volume is written again (`movedue`). */
FRESULT f_move (
    FATFS *fs,
    const TCHAR* path_old,
    const TCHAR* path_new,
    BYTE over
)
{
    UINT done = 0;
    FRESULT now, res = find_volume(fs, FA_WRITE);

    if (res == FR_OK) res = sync_window(fs);    /* Another's, and not this one's to let go */
    fs->movenoted = 0;
    MOVE_LET_GO(fs, res);
    for (UINT i = 0; res == FR_OK && !done && i < MOVE_TRIES; i++) {
        now = f_rename(fs, path_old, path_new);
        if (now == FR_EXIST && over) now = f_replace(fs, path_old, path_new);
        if (now != FR_DISK_ERR && now != FR_INT_ERR) return now;
        if (!fs->movenoted && f_untwin(fs, path_new, path_old) == FR_OK) return FR_OK;
        res = move_again(fs, i + 1 == MOVE_TRIES, now, &done);
    }
    return res;
}

/* A sum of a file's entry as it stands: its name, place, size and time. */
static DWORD file_sum (FATFS* fs, const BYTE* dir)
{
#if FF_FS_EXFAT
    if (fs->fs_type == FS_EXFAT) return move_sum(fs->dirbuf, SZDIRE * 2);
#endif
    (void)fs;
    return move_sum(dir, SZDIRE);
}

/* Whether the entry a file open for writing was opened by is its own still: it
/  is looked at when anything of the volume was freed or renamed since. One that
/  is another's now, or nobody's, is not written, nor are the file's clusters,
/  which are as free (FR_LOCKED): the file is closed for its writer. */
MOVE_APART static FRESULT file_ours (FATFS* fs, FIL* fp)
{
    FRESULT res;
    DWORD sum = 0;

#if FF_FS_EXFAT
    if (fs->fs_type == FS_EXFAT) {
        DIR dj;
        DEF_NAMBUF

        INIT_NAMBUF(fs);
        res = load_obj_xdir(&dj, &fp->obj);
        if (res == FR_OK) sum = file_sum(fs, 0);
        FREE_NAMBUF();
        move_names_gone(fs);
        if (res == FR_INT_ERR) res = FR_OK;
    } else
#endif
    {
        res = move_window(fs, fp->dir_sect);
        if (res == FR_OK) sum = file_sum(fs, fp->dir_ptr);
    }
    if (res == FR_OK) {
        if (sum != fp->own_sum) {
            fp->obj.fs = 0;
            return FR_LOCKED;
        }
        fp->own_freed = fs->freed;
    }
    return res;
}

""" % MARKER

# -- the hunks ---------------------------------------------------------------------

RENAME_HEAD = (
    "/*-----------------------------------------------------------------------*/\n"
    "/* Rename a File/Directory                                               */\n"
    "/*-----------------------------------------------------------------------*/\n")

HUNKS = [
    ("lib/oofatfs/ff.h", "volume",
     "    DWORD   winsect;        /* Current sector appearing in the win[] */\n",
     "    DWORD   movesect;       /* %s's sector, 0:none (tools/patch_fatfs_move.py) */\n"
     "    BYTE    movebuf[FF_MAX_SS];\n"
     "    BYTE    movelost;       /* A rename went without its note since this was cleared */\n"
     "    BYTE    movenoted;      /* The last rename's note is on the medium */\n"
     "    BYTE    movedue;        /* A rename the medium refused is to be settled before a write */\n"
     "    DWORD   freed;          /* Counts the entries and chains that went: file_ours */\n"
     "    DWORD   winsect;        /* Current sector appearing in the win[] */\n" % MARKER),
    ("lib/oofatfs/ff.h", "file",
     "    BYTE*   dir_ptr;        /* Pointer to the directory entry in the win[] (not used at exFAT) */\n",
     "    BYTE*   dir_ptr;        /* Pointer to the directory entry in the win[] (not used at exFAT) */\n"
     "    DWORD   own_sum;        /* Its entry's sum as this file last had it (file_ours) */\n"
     "    DWORD   own_freed;      /* The volume's count when that was so */\n"),
    ("lib/oofatfs/ff.h", "api",
     "FRESULT f_rename (FATFS *fs, const TCHAR* path_old, const TCHAR* path_new);",
     "#define FF_MOVE_MAGIC 0x4D59424DUL  /* The first four bytes of the note's sector, its file's maker's to write */\n"
     "FRESULT f_replace (FATFS *fs, const TCHAR* path_old, const TCHAR* path_new);   /* A file over another, in one write */\n"
     "FRESULT f_move (FATFS *fs, const TCHAR* path_old, const TCHAR* path_new, BYTE over);   /* Either, on a medium that may refuse a write */\n"
     "FRESULT f_settle (FATFS *fs, DWORD sect);  /* Finish the rename a power cut left, by the note in the sector */\n"
     "FRESULT f_untwin (FATFS *fs, const TCHAR* keep, const TCHAR* name);    /* Drop one of two names of a chain */\n"
     "FRESULT f_rename (FATFS *fs, const TCHAR* path_old, const TCHAR* path_new);"),
    ("lib/oofatfs/ff.c", "note", RENAME_HEAD, NOTE + RENAME_HEAD),
    ("lib/oofatfs/ff.c", "block",
     "                    if (res == FR_OK) {\n"
     "                        dp->obj.attr = fs->dirbuf[XDIR_Attr] & AM_MASK; /* Get attribute */\n"
     "                    }\n"
     "                    break;\n",
     "                    if (res == FR_OK) {\n"
     "                        dp->obj.attr = fs->dirbuf[XDIR_Attr] & AM_MASK; /* Get attribute */\n"
     "                    }\n"
     "                    if (res != FR_INT_ERR) break;\n"
     "                    res = dir_sdi(dp, dp->blk_ofs);     /* A block cut half written: past its first entry */\n"
     "                    if (res != FR_OK) break;\n"),
    ("lib/oofatfs/ff.c", "mount",
     "    fs->fs_type = 0;                    /* Clear new fs object */\n",
     "    fs->fs_type = 0;                    /* Clear new fs object */\n"
     "    fs->movesect = 0;\n"
     "    fs->movelost = fs->movenoted = fs->movedue = 0;\n"),
    ("lib/oofatfs/ff.c", "exfat",
     "/* Start of critical section where an interruption can cause a cross-link */\n"
     "                        res = store_xdir(&djn);\n",
     "                        move_note(fs, &djo, &djn, ld_dword(buf + XDIR_FstClus), 0);\n"
     "/* Start of critical section where an interruption can cause a cross-link */\n"
     "                        res = store_xdir(&djn);\n"),
    ("lib/oofatfs/ff.c", "fat",
     "                        dir = djn.dir;                  /* Copy directory entry of the object except name */\n",
     "                        move_note(fs, &djo, &djn, ld_clust(fs, buf), 0);\n"
     "                        dir = djn.dir;                  /* Copy directory entry of the object except name */\n"),
    ("lib/oofatfs/ff.c", "due",
     "static FRESULT find_volume (    /* FR_OK(0): successful, !=0: an error occurred */\n",
     "static FRESULT move_due (FATFS* fs);\n"
     "static FRESULT file_ours (FATFS* fs, FIL* fp);\n"
     "static DWORD file_sum (FATFS* fs, const BYTE* dir);\n"
     "#define FILE_OURS(fs, fp) ((!((fp)->flag & FA_WRITE) || (fp)->own_freed == (fs)->freed) ? FR_OK : file_ours(fs, fp))\n\n"
     "static FRESULT find_volume (    /* FR_OK(0): successful, !=0: an error occurred */\n"),
    ("lib/oofatfs/ff.c", "volume",
     "            return FR_OK;               /* The filesystem object is valid */\n",
     "            return (mode && fs->movedue) ? move_due(fs) : FR_OK;    /* The filesystem object is valid */\n"),
    ("lib/oofatfs/ff.c", "chain",
     "    if (clst < 2 || clst >= fs->n_fatent) return FR_INT_ERR;    /* Check if in valid range */\n\n"
     "    /* Mark the previous cluster 'EOC' on the FAT if it exists */\n",
     "    if (clst < 2 || clst >= fs->n_fatent) return FR_INT_ERR;    /* Check if in valid range */\n"
     "    if (pclst == 0) fs->freed++;\n\n"
     "    /* Mark the previous cluster 'EOC' on the FAT if it exists */\n"),
    ("lib/oofatfs/ff.c", "entry",
     "    DWORD last = dp->dptr;\n\n"
     "    res = (dp->blk_ofs == 0xFFFFFFFF)",
     "    DWORD last = dp->dptr;\n\n"
     "    fs->freed++;\n"
     "    res = (dp->blk_ofs == 0xFFFFFFFF)"),
    ("lib/oofatfs/ff.c", "open",
     "            fp->obj.fs = fs;        /* Validate the file object */\n",
     "            fp->own_sum = file_sum(fs, dj.dir);\n"
     "            fp->own_freed = fs->freed;\n"
     "            fp->obj.fs = fs;        /* Validate the file object */\n"),
    ("lib/oofatfs/ff.c", "write",
     "    if (!(fp->flag & FA_WRITE)) LEAVE_FF(fs, FR_DENIED);    /* Check access mode */\n\n"
     "    /* Check fptr wrap-around",
     "    if (!(fp->flag & FA_WRITE)) LEAVE_FF(fs, FR_DENIED);    /* Check access mode */\n"
     "    if ((res = FILE_OURS(fs, fp)) != FR_OK) LEAVE_FF(fs, res);\n\n"
     "    /* Check fptr wrap-around"),
    ("lib/oofatfs/ff.c", "truncate",
     "    if (!(fp->flag & FA_WRITE)) LEAVE_FF(fs, FR_DENIED);    /* Check access mode */\n\n"
     "    if (fp->fptr < fp->obj.objsize) {",
     "    if (!(fp->flag & FA_WRITE)) LEAVE_FF(fs, FR_DENIED);    /* Check access mode */\n"
     "    if ((res = FILE_OURS(fs, fp)) != FR_OK) LEAVE_FF(fs, res);\n\n"
     "    if (fp->fptr < fp->obj.objsize) {"),
    ("lib/oofatfs/ff.c", "seek",
     "    if (res == FR_OK) res = (FRESULT)fp->err;\n"
     "#if FF_FS_EXFAT && !FF_FS_READONLY\n",
     "    if (res == FR_OK) res = (FRESULT)fp->err;\n"
     "    if (res == FR_OK) res = FILE_OURS(fs, fp);\n"
     "#if FF_FS_EXFAT && !FF_FS_READONLY\n"),
    ("lib/oofatfs/ff.c", "sync",
     "        if (fp->flag & FA_MODIFIED) {   /* Is there any change to the file? */\n",
     "        if (fp->flag & FA_MODIFIED) {   /* Is there any change to the file? */\n"
     "            if ((res = FILE_OURS(fs, fp)) != FR_OK) LEAVE_FF(fs, res);\n"),
    ("lib/oofatfs/ff.c", "synced exfat",
     "                        res = store_xdir(&dj);  /* Restore it to the directory */\n",
     "                        res = store_xdir(&dj);  /* Restore it to the directory */\n"
     "                        fp->own_sum = file_sum(fs, 0);\n"),
    ("lib/oofatfs/ff.c", "synced",
     "                    st_word(dir + DIR_LstAccDate, 0);\n"
     "                    fs->wflag = 1;\n"
     "                    res = sync_fs(fs);",
     "                    st_word(dir + DIR_LstAccDate, 0);\n"
     "                    fp->own_sum = file_sum(fs, dir);\n"
     "                    fs->wflag = 1;\n"
     "                    res = sync_fs(fs);"),
    ("extmod/vfs_fat.c", "over",
     "    FRESULT res = f_rename(&self->fatfs, old_path, new_path);\n"
     "    if (res == FR_EXIST) {\n"
     "        // if new_path exists then try removing it (but only if it's a file)\n"
     "        fat_vfs_remove_internal(vfs_in, path_out, 0); // 0 == file attribute\n"
     "        // try to rename again\n"
     "        res = f_rename(&self->fatfs, old_path, new_path);\n"
     "    }\n",
     "    // a file goes over a file in one write, and over a folder not at all\n"
     "    // (%s, tools/patch_fatfs_move.py)\n"
     "    FRESULT res = f_move(&self->fatfs, old_path, new_path, 1);\n"
     "    MP_WEAK void moy_vol_fat_noted(void *fs);\n"
     "    if (moy_vol_fat_noted != NULL) {\n"
     "        moy_vol_fat_noted(&self->fatfs);\n"
     "    }\n" % MARKER),
]


def apply(mpy_dir):
    """Patch the checkout under `mpy_dir`; returns "patched" or "already", or
    exits naming the hunk that did not match exactly once, or the reset a
    tree carrying another version needs."""
    paths = sorted({f for f, _, _, _ in HUNKS})
    texts = {}
    for rel in paths:
        with open(os.path.join(mpy_dir, rel), encoding="utf-8") as fh:
            texts[rel] = fh.read()
    k, hunks = patch_key.keyed(MARKER, HUNKS)
    if patch_key.state(texts, MARKER, k, mpy_dir, "FatFS move patch") == "applied":
        return "already"
    for rel, name, old, new in hunks:
        n = texts[rel].count(old)
        if n != 1:
            sys.exit("!! FatFS move patch did not apply -- %s hunk %r matches %d "
                     "times (the stock lines changed shape); nothing written"
                     % (rel, name, n))
        texts[rel] = texts[rel].replace(old, new)
    for rel in paths:
        with open(os.path.join(mpy_dir, rel), "w", encoding="utf-8") as fh:
            fh.write(texts[rel])
    return "patched"


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mpy_dir", help="the MicroPython checkout to patch (its oofatfs)")
    a = ap.parse_args(argv)
    if apply(a.mpy_dir) == "patched":
        print("== patched lib/oofatfs/ff.c: a rename the power cuts is finished at the next mount")


if __name__ == "__main__":
    main()
