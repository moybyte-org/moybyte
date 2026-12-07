// A translation unit that waits on a card, a flash or a network, never on the
// CPU, and is on no frame's path: it builds at -Os on a board, where the image
// builds -O2 (sdkconfig PERF), because what it costs there is image bytes in
// both OTA slots and not time. Its FIRST include, so every function the unit
// defines takes the level, the inline ones its headers bring included.
//
// An in-source pragma because a usermod's sources compile in the port's own
// targets, which cmake source-file properties never reach (the #77 lesson;
// moy_lua's pragmas pin -O2 the same way). A board's compiler only: the host
// builds and the browser's (clang, -Os already) take their own levels.
//
// The units that include it: native/moy_store's and native/moy_net's
// (tests/test_native_cold.py holds the set). The shell and the SSH server get
// -Os as their own static libraries.

#ifndef MOY_COLD_H
#define MOY_COLD_H

#if (defined(__riscv) || defined(__XTENSA__)) && defined(__GNUC__) && !defined(__clang__)
#pragma GCC optimize("Os")
#endif

#endif
