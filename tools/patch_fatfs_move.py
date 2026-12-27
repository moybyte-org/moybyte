#!/usr/bin/env python3
"""A FAT rename the power cuts is finished at the next mount.

    python3 tools/patch_fatfs_move.py <micropython checkout>

FAT has no atomic rename. f_rename writes the new directory entry, then marks
the old one deleted; where the two sit in different sectors, a power cut
between the two writes leaves two names of one cluster chain. Both read whole.
Whatever then removes, truncates or replaces one of them frees the other's
clusters, and the file is gone: a write over a file (its staging name, then
the rename) left both the old bytes and the new unreadable.

THE NOTE. Before the new entry can reach the medium, f_rename writes one
sector of its own that says where the two entries are and which chain they
name (`FATFS.movesect`, 0 where the volume has none). `f_settle`, called once
after a mount, reads it: where both entries still name that chain, the old one
goes and the chain stays the new one's; a folder's `..` is set right first. A
note of a rename that finished finds no such pair, so none is ever cleared.
The note's sector is a file's (moy_vol.c, `moy_vol_fat_moves`), and is written
only while it still begins with the note's magic: a computer may have deleted
that file and another taken its cluster.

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
/* One sector: the magic, the chain, the new entry's place, the old's, a sum. */

#define MOVE_MAGIC  0x4D59424DUL
#define MOVE_NEW    8
#define MOVE_OLD    32
#define MOVE_SUM    56

static DWORD move_sum (const BYTE* b)
{
    DWORD s = 0x811C9DC5UL;
    for (UINT i = 0; i < MOVE_SUM; i++) s = (s ^ b[i]) * 16777619UL;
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

static void move_note (FATFS* fs, const DIR* djo, const DIR* djn, DWORD clst)
{
    BYTE *b = fs->movebuf;

    if (fs->movesect == 0 || clst < 2) return;
    if (disk_read(fs->drv, b, fs->movesect, 1) != RES_OK || ld_dword(b) != MOVE_MAGIC) {
        fs->movesect = 0;       /* No longer the note's */
        return;
    }
    st_dword(b + 4, clst);
    move_put(b + MOVE_NEW, djn);
    move_put(b + MOVE_OLD, djo);
    st_dword(b + MOVE_SUM, move_sum(b));
    disk_write(fs->drv, b, fs->movesect, 1);    /* A medium that refuses it refuses the rename next */
}

/* The chain the entry in place `b` names, 0 where none is in use there. */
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
            || dp->dir[XDIR_Type] != ET_FILEDIR) return 0;
        dp->blk_ofs = dp->dptr;
        if (load_xdir(dp) != FR_OK) return 0;
        dp->obj.attr = fs->dirbuf[XDIR_Attr] & AM_MASK;
        return ld_dword(fs->dirbuf + XDIR_FstClus);
    }
#endif
    if (dir_sdi(dp, ld_dword(b + 20)) != FR_OK || move_window(fs, dp->sect) != FR_OK
        || dp->dir[DIR_Name] == 0 || dp->dir[DIR_Name] == DDEM || dp->dir[DIR_Name] == '.'
        || (dp->dir[DIR_Attr] & AM_VOL)) return 0;
    dp->blk_ofs = ld_dword(b + 16);
    dp->obj.attr = dp->dir[DIR_Attr] & AM_MASK;
    return ld_clust(fs, dp->dir);
}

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
/  cut is finished. A sector with no note in it, or that does not read, takes an
/  empty one; a note cut in half fails its sum, and its rename had not begun. */
FRESULT f_settle (
    FATFS *fs,
    DWORD sect
)
{
    FRESULT res;
    DIR djo, djn;
    DWORD clst;
    BYTE *b = fs->movebuf;
    DEF_NAMBUF

    res = find_volume(fs, FA_WRITE);
    if (res == FR_OK) {
        INIT_NAMBUF(fs);
        if (disk_read(fs->drv, b, sect, 1) != RES_OK || ld_dword(b) != MOVE_MAGIC) {
            memset(b, 0, SS(fs));
            st_dword(b, MOVE_MAGIC);
            if (disk_write(fs->drv, b, sect, 1) != RES_OK) res = FR_DISK_ERR;
        } else if ((clst = ld_dword(b + 4)) >= 2 && ld_dword(b + MOVE_SUM) == move_sum(b)
                   && move_at(fs, &djn, b + MOVE_NEW) == clst
                   && move_at(fs, &djo, b + MOVE_OLD) == clst) {
            if ((djo.obj.attr & AM_DIR) && djo.obj.sclust != djn.obj.sclust
                && !(FF_FS_EXFAT && fs->fs_type == FS_EXFAT)) {
                res = move_window(fs, clst2sect(fs, clst));     /* The folder's .. */
                if (res == FR_OK && fs->win[SZDIRE + 1] == '.') {
                    st_clust(fs, fs->win + SZDIRE, djn.obj.sclust);
                    fs->wflag = 1;
                }
            }
            if (res == FR_OK) res = dir_remove(&djo);
            if (res == FR_OK) res = sync_fs(fs);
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
     "    DWORD   winsect;        /* Current sector appearing in the win[] */\n" % MARKER),
    ("lib/oofatfs/ff.h", "api",
     "FRESULT f_rename (FATFS *fs, const TCHAR* path_old, const TCHAR* path_new);",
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
     "    fs->movesect = 0;\n"),
    ("lib/oofatfs/ff.c", "exfat",
     "/* Start of critical section where an interruption can cause a cross-link */\n"
     "                        res = store_xdir(&djn);\n",
     "                        move_note(fs, &djo, &djn, ld_dword(buf + XDIR_FstClus));\n"
     "/* Start of critical section where an interruption can cause a cross-link */\n"
     "                        res = store_xdir(&djn);\n"),
    ("lib/oofatfs/ff.c", "fat",
     "                        dir = djn.dir;                  /* Copy directory entry of the object except name */\n",
     "                        move_note(fs, &djo, &djn, ld_clust(fs, buf));\n"
     "                        dir = djn.dir;                  /* Copy directory entry of the object except name */\n"),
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
