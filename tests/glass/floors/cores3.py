"""The cores3's numbers: what its on-glass checks hold it to (tests/glass),
each with how it was measured. A check whose number a board has none of
runs without the bound, or says it cannot be made."""

# This board has no card, and its 6.4 MB store holds the owner's carts beside
# the seeds (Retro's cores alone 1.3 MB), so a whole pass's fixtures cannot
# all stay: a store with less than this many 4 KiB blocks free is given back
# before a test, as elecrow_p4.py's is and for its reason.
STORE_ROOM_BLOCKS = 160
