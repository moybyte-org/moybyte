#!/usr/bin/env python3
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
so the name has the old bytes whole or the new ones. Python's os.rename over a
file is it, and the store's (moy_vol.c, `moy_vol_replace`).

THE NOTE. Before the new entry can reach the medium, f_rename writes one
sector of its own that says where the two entries are and which chain they
name (`FATFS.movesect`, 0 where the volume has none). `f_settle`, called once
after a mount, reads it: where both entries still name that chain, the old one
goes and the chain stays the new one's; a folder's `..` is set right first. A
note of a rename that finished finds no such pair, so none is ever cleared. An
exFAT entry's place and size are in two entries under one sum, and where a
sector ends between them f_replace takes two writes: its note says it was one,
and the mount writes them again.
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

/* What stops one note is told in `movelost` and stops no other: a medium that
/  refuses it is asked again at the next rename, and a sector that is no longer
/  the note's is given up for its file to be made anew (moy_vol.c). */
static void move_note (FATFS* fs, const DIR* djo, const DIR* djn, DWORD clst, DWORD over)
{
    BYTE *b = fs->movebuf;

    if (fs->movesect == 0 || (clst < 2 && !over)) return;
    if (disk_read(fs->drv, b, fs->movesect, 1) != RES_OK) {
        fs->movelost = 1;
        return;
    }
    if (ld_dword(b) != FF_MOVE_MAGIC) {
        fs->movesect = 0;
        fs->movelost = 1;
        return;
    }
    st_dword(b + 4, clst);
    move_put(b + MOVE_NEW, djn);
    move_put(b + MOVE_OLD, djo);
    st_dword(b + MOVE_SUM, move_sum(b, MOVE_SUM));
    st_dword(b + MOVE_OVER, over);
    st_dword(b + MOVE_SUM2, move_sum(b, MOVE_SUM2));
    if (disk_write(fs->drv, b, fs->movesect, 1) != RES_OK) fs->movelost = 1;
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

/* The note's sector is `sect` from here on; what it says of a rename that was
/  cut is finished. Its file's maker wrote the magic there: a sector without it
/  is not the note's, and is not written (FR_INT_ERR). A note cut in half fails
/  its sum, and its rename had not begun. */
FRESULT f_settle (
    FATFS *fs,
    DWORD sect
)
{
    FRESULT res;
    DIR djo, djn;
    DWORD clst, to;
    BYTE *b = fs->movebuf;
#if FF_FS_EXFAT
    BYTE head[SZDIRE * 2];
#endif
    DEF_NAMBUF

    res = find_volume(fs, FA_WRITE);
    if (res == FR_OK) {
        INIT_NAMBUF(fs);
        if (disk_read(fs->drv, b, sect, 1) != RES_OK) {
            res = FR_DISK_ERR;
        } else if (ld_dword(b) != FF_MOVE_MAGIC) {
            res = FR_INT_ERR;
        } else if (ld_dword(b + MOVE_SUM) == move_sum(b, MOVE_SUM)
                   && mem_cmp(b + MOVE_NEW, b + MOVE_OLD, MOVE_SUM - MOVE_OLD) != 0) {
            clst = ld_dword(b + 4);
            to = move_at(fs, &djn, b + MOVE_NEW);
#if FF_FS_EXFAT
            if (to == MOVE_NONE && fs->fs_type == FS_EXFAT && ld_dword(b + MOVE_OVER) != 0
                && ld_dword(b + MOVE_SUM2) == move_sum(b, MOVE_SUM2)
                && move_at(fs, &djo, b + MOVE_OLD) == clst) {
                mem_cpy(head, fs->dirbuf, sizeof head);
                res = move_mend(fs, &djn, b + MOVE_NEW, head);
                if (res == FR_OK) res = sync_window(fs);
                if (res == FR_OK) to = clst;
                if (res == FR_NO_FILE) res = FR_OK;     /* Not a block this note's replace cut */
            }
#endif
            if (res == FR_OK && clst >= 2 && to == clst && move_at(fs, &djo, b + MOVE_OLD) == clst) {
                if ((djo.obj.attr & AM_DIR) && djo.obj.sclust != djn.obj.sclust
                    && !(FF_FS_EXFAT && fs->fs_type == FS_EXFAT)) {
                    res = move_window(fs, clst2sect(fs, clst));     /* The folder's .. */
                    if (res == FR_OK && fs->win[SZDIRE + 1] == '.') {
                        st_clust(fs, fs->win + SZDIRE, djn.obj.sclust);
                        fs->wflag = 1;
                    }
                }
                if (res == FR_OK && !(FF_FS_EXFAT && fs->fs_type == FS_EXFAT)) {
                    res = move_window(fs, djo.sect);
                    if (res == FR_OK) move_block(fs, &djo);
                }
                if (res == FR_OK) res = dir_remove(&djo);
                if (res == FR_OK) res = sync_fs(fs);
            }
        }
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
    DWORD clst[2] = {0, 0}, sect = 0, ofs = 0;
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
        }
        if (res == FR_OK) res = dir_remove(&dj);
        if (res == FR_OK) res = sync_fs(fs);
        FREE_NAMBUF();
        move_names_gone(fs);
    }

    LEAVE_FF(fs, res);
}

/* The file `path_old` put over the file `path_new`, which goes: one write turns
/  its entry from its own bytes to the other's, so the name has the one or the
/  other whole whenever the power goes. A cut after it leaves two names of the
/  new bytes, for the note; one while the old ones are freed loses their room
/  and no file. Only where both are there, and files: FR_NO_FILE, FR_EXIST. */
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
            if (clst < 2 || was.sclust != clst) {       /* else the two names of a cut are there already */
                move_note(fs, &djo, &djn, clst, 1);
#if FF_FS_EXFAT
                if (fs->fs_type == FS_EXFAT) {
                    BYTE ns = fs->dirbuf[XDIR_NumSec], nn = fs->dirbuf[XDIR_NumName];
                    WORD nh = ld_word(fs->dirbuf + XDIR_NameHash);

                    mem_cpy(fs->dirbuf, buf, SZDIRE * 2);
                    fs->dirbuf[XDIR_NumSec] = ns; fs->dirbuf[XDIR_NumName] = nn;
                    st_word(fs->dirbuf + XDIR_NameHash, nh);
                    fs->dirbuf[XDIR_Attr] |= AM_ARC;
                    res = store_xdir(&djn);
                } else
#endif
                {
                    mem_cpy(djn.dir + 13, buf + 13, SZDIRE - 13);
                    djn.dir[DIR_Attr] = buf[DIR_Attr] | AM_ARC;
                    fs->wflag = 1;
                }
                if (res == FR_OK) res = sync_window(fs);
            } else {
                was.sclust = 0;
            }
            if (res == FR_OK) res = dir_remove(&djo);
            if (res == FR_OK) res = sync_window(fs);
            if (res == FR_OK && was.sclust >= 2) res = remove_chain(&was, was.sclust, 0);
            if (res == FR_OK) res = sync_fs(fs);
        }
        FREE_NAMBUF();
        move_names_gone(fs);
    }

    LEAVE_FF(fs, res);
}

""" % MARKER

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
     "    DWORD   winsect;        /* Current sector appearing in the win[] */\n" % MARKER),
    ("lib/oofatfs/ff.h", "api",
     "FRESULT f_rename (FATFS *fs, const TCHAR* path_old, const TCHAR* path_new);",
     "#define FF_MOVE_MAGIC 0x4D59424DUL  /* The first four bytes of the note's sector, its file's maker's to write */\n"
     "FRESULT f_replace (FATFS *fs, const TCHAR* path_old, const TCHAR* path_new);   /* A file over another, in one write */\n"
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
     "    fs->movelost = 0;\n"),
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
    ("extmod/vfs_fat.c", "over",
     "        // if new_path exists then try removing it (but only if it's a file)\n"
     "        fat_vfs_remove_internal(vfs_in, path_out, 0); // 0 == file attribute\n"
     "        // try to rename again\n"
     "        res = f_rename(&self->fatfs, old_path, new_path);\n",
     "        // a file goes over a file in one write, and over a folder not at all\n"
     "        // (%s, tools/patch_fatfs_move.py)\n"
     "        res = f_replace(&self->fatfs, old_path, new_path);\n" % MARKER),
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
