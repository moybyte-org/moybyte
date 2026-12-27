// moy_l2: the L2 cache line a P4's start has, in bytes. The image is linked
// for 512 KB of cache, whose line is 128 bytes and is what ESP-IDF's config
// names; each start sets 256 KB of 64-byte lines (moy_l2.c), and what aligns a
// buffer for the PPA, the GDMA or a cache write-back goes by this one.
#ifndef MOY_L2_H
#define MOY_L2_H

#define MOY_L2_LINE 64

#endif // MOY_L2_H
