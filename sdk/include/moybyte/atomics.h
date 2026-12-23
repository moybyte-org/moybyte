// Atomics in a native module. An exchange, an add or a compare-and-swap
// (__atomic_*, __sync_*, _Atomic, std::atomic) is not atomic between the two
// cores of an ESP32-S3 on a word in external RAM, where a module's data and
// its heap are: two threads can both take a lock, or a count lose an add.
// Atomic loads and stores are whole there. So share with a pthread mutex, or
// give each word one thread that writes it. tools/elf_cart.py refuses an S3
// module that has the instruction, naming the functions it is in.
//
// A module it is no matter to says so, once, in any of its files: no word its
// atomics change is touched by two threads, or each is in internal RAM (a
// thread's stack is not).
#ifndef MOYBYTE_ATOMICS_H
#define MOYBYTE_ATOMICS_H

#define MOYBYTE_ATOMICS_NOT_SHARED \
    __asm__(".weak moybyte_atomics_not_shared\n.set moybyte_atomics_not_shared, 1")

#endif
