// The Mega Drive module's 68000: Musashi (Karl Stenerud's, MIT; .musashi/,
// fetch.sh) behind the interface clownmdemu asks its own CPU for
// (clown68000.h), which is all the core knows of it. The core's own, which
// is not compiled, leaves a faulting instruction by longjmp, and a module
// has no setjmp (the SDK's C library, and wasm without exceptions).
//
// The bus is the core's: a word at a time, by the word's index, with the
// cycles this call has run when it is asked, and a flag it sets to end the
// call. A level the bus changes is seen one instruction later, as the
// core's own CPU sees it, and its interrupt taken there and then, before the
// call ends: the core may raise another before the next one, and the console
// would take the acknowledgement of this level as that one's.
#include <stddef.h>

#include "libraries/clown68000/source/interpreter/clown68000.h"
#include "bus-common.h"
#include "gen_bus.h"
#include "m68k.h"
#include "gen_m68kconf.h"

#define P_68K 1
#ifdef GEN_PROF
int gen_prof(int part);                 // gen.c: a --prof build's timer
#else
#define gen_prof(part) (part)
#endif

static const Clown68000_ReadWriteCallbacks *g_bus;
static Clown68000_State *g_cpu;         // the console's 68000: the first one reset
static cc_u32f g_before;                // this call's cycles before the slice that runs
static cc_bool g_end;                   // the bus ended the call
static int g_level, g_raised;
int m68k_take_irq(unsigned int level);   // musashi.patch
unsigned int g_gen_touched;              // gen_m68kconf.h

static const ClownMDEmu *emu_of(void) {
    return ((const CPUCallbackUserData *)g_bus->user_data)->clownmdemu;
}

static cc_u16f bus_read(unsigned int address, cc_bool high, cc_bool low) {
    g_gen_touched++;
    cc_u16f word = g_bus->read_callback(g_bus->user_data, (address >> 1) & 0x7FFFFF, high, low,
                                        g_before + (cc_u32f)m68k_cycles_run(), &g_end);
    gen_bus_map(emu_of());
    if (g_end) {
        m68k_end_timeslice();
    }
    return word;
}

static void bus_write(unsigned int address, cc_bool high, cc_bool low, cc_u16f word) {
    g_gen_touched++;
    g_bus->write_callback(g_bus->user_data, (address >> 1) & 0x7FFFFF, high, low,
                          g_before + (cc_u32f)m68k_cycles_run(), &g_end, word);
    gen_bus_map(emu_of());
    if (g_end) {
        m68k_end_timeslice();
    }
}

// THE DIRECT PATH (gen_bus.h). A GEN_PLAIN_68K build has none: every access
// is the core's bus, the reference check_gen.py holds this one to.
#ifndef GEN_PLAIN_68K
#define direct(address) gen_bus_word(address)
#define direct_ram(address) ((address) >> 21 == 7u ? g_gen_bus.ram + ((address) / 2 & 0x7FFFu) : NULL)
#else
#define direct(address) ((const cc_u16l *)NULL)
#define direct_ram(address) ((cc_u16l *)NULL)
#endif

// The block a word of 24 bits' address lies in, or NULL: most of what is read.
#ifndef GEN_PLAIN_68K
#define block_of(address) g_gen_bus.block[(address) / GEN_BLOCK]
#else
#define block_of(address) ((const cc_u16l *)NULL)
#endif

static __attribute__((noinline)) cc_u16f read_other(unsigned int address, cc_bool high, cc_bool low) {
    const cc_u16l *word = direct(address);
    return word != NULL ? *word : bus_read(address, high, low);
}

unsigned int m68k_read_memory_8(unsigned int address) {
    const cc_u16l *block = block_of(address);
    if (block != NULL) {
        return *((const cc_u8l *)block + (address % GEN_BLOCK ^ 1u));   // a word's high byte is the even one
    }
    cc_bool odd = (address & 1u) != 0;
    return (read_other(address, !odd, odd) >> (odd ? 0 : 8)) & 0xFFu;
}

unsigned int m68k_read_memory_16(unsigned int address) {
    const cc_u16l *block = block_of(address);
    return block != NULL ? block[address % GEN_BLOCK / 2] : read_other(address, cc_true, cc_true) & 0xFFFFu;
}

unsigned int m68k_read_memory_32(unsigned int address) {
    unsigned int high = m68k_read_memory_16(address);
    return high << 16 | m68k_read_memory_16(address + 2);
}

#if M68K_SEPARATE_READS
unsigned int m68k_read_immediate_16(unsigned int address) {
    const cc_u16l *word = direct(address);
    return word != NULL ? *word : bus_read(address, cc_true, cc_true) & 0xFFFFu;
}

unsigned int m68k_read_immediate_32(unsigned int address) {
    unsigned int high = m68k_read_immediate_16(address);
    return high << 16 | m68k_read_immediate_16(address + 2);
}

unsigned int m68k_read_pcrelative_8(unsigned int address) {
    return m68k_read_memory_8(address);
}

unsigned int m68k_read_pcrelative_16(unsigned int address) {
    return m68k_read_memory_16(address);
}

unsigned int m68k_read_pcrelative_32(unsigned int address) {
    return m68k_read_memory_32(address);
}
#endif

void m68k_write_memory_8(unsigned int address, unsigned int value) {
    cc_bool odd = (address & 1u) != 0;
    cc_u16l *word = direct_ram(address);
    value &= 0xFFu;
    if (word != NULL) {
        value = odd ? (*word & 0xFF00u) | value : (*word & 0xFFu) | value << 8;
        if (value != *word) {
            g_gen_touched++;
            *word = (cc_u16l)value;
        }
        return;
    }
    bus_write(address, !odd, odd, (cc_u16f)(value | value << 8));
}

void m68k_write_memory_16(unsigned int address, unsigned int value) {
    cc_u16l *word = direct_ram(address);
    if (word != NULL) {
        if ((cc_u16l)value != *word) {
            g_gen_touched++;
            *word = (cc_u16l)value;
        }
        return;
    }
    bus_write(address, cc_true, cc_true, (cc_u16f)(value & 0xFFFFu));
}

void m68k_write_memory_32(unsigned int address, unsigned int value) {
    m68k_write_memory_16(address, value >> 16);
    m68k_write_memory_16(address + 2, value);
}

gen_bus_t g_gen_bus;

#ifndef GEN_PLAIN_68K
void m68k_code_window(const unsigned short *code, unsigned int at, unsigned int bytes);     // musashi.patch
// A word of code outside the window: the window moves to it, where it has one.
unsigned int m68k_code_fetch_16(unsigned int pc) {
    unsigned int address = pc & 0xFFFFFFu, w = address / GEN_WINDOW;
    const cc_u16l *word = direct(address);
    if (word == NULL) {
        return bus_read(address, cc_true, cc_true) & 0xFFFFu;
    }
    if (address < 0x400000u && gen_paged) {
        gen_page_code((g_gen_bus.banks[w] * GEN_WINDOW + address % GEN_WINDOW) / GEN_PAGE);
        m68k_code_window(word - address % GEN_BLOCK / 2, pc - address % GEN_BLOCK, GEN_BLOCK);
    } else if (address < 0x400000u) {
        m68k_code_window(g_gen_bus.words[w], pc - address % GEN_WINDOW, g_gen_bus.bytes[w]);
    } else {
        m68k_code_window(g_gen_bus.ram, pc & ~0xFFFFu, 0x10000);
    }
    return *word;
}
#else
#define m68k_code_window(code, at, bytes)
#endif

void gen_bus_remap(const ClownMDEmu *emu) {
    cc_u32f rom = emu->cartridge_buffer_length * 2;
    memcpy(g_gen_bus.banks, emu->state.cartridge_bankswitch, sizeof g_gen_bus.banks);
    g_gen_bus.save = emu->state.external_ram.mapped_in;
    g_gen_bus.in = emu->state.cartridge_inserted;
    g_gen_bus.ram = (cc_u16l *)emu->state.m68k.ram;
    m68k_code_window(NULL, 0, 0);
    for (unsigned int w = 0; w < 8; w++) {
        cc_u32f from = g_gen_bus.banks[w] * (cc_u32f)GEN_WINDOW;
        cc_bool ours = g_gen_bus.in && from < rom && !(w >= 4 && g_gen_bus.save);
        g_gen_bus.words[w] = ours && !gen_paged ? emu->cartridge_buffer + from / 2 : NULL;
        g_gen_bus.bytes[w] = !ours ? 0 : rom - from < GEN_WINDOW ? (cc_u32l)(rom - from) : GEN_WINDOW;
        for (unsigned int b = 0; b < GEN_WINDOW / GEN_BLOCK; b++) {
            g_gen_bus.block[w * (GEN_WINDOW / GEN_BLOCK) + b] =
                !gen_paged && (b + 1) * GEN_BLOCK <= g_gen_bus.bytes[w] ? g_gen_bus.words[w] + b * GEN_BLOCK / 2 : NULL;
        }
    }
    for (unsigned int at = 0xE00000u; at < 0x1000000u; at += GEN_BLOCK) {
        g_gen_bus.block[at / GEN_BLOCK] = g_gen_bus.ram + (at & 0xFFFFu) / 2;
    }
}

const cc_u16l *gen_bus_page(unsigned int address) {
    const unsigned int w = address / GEN_WINDOW;
    return g_gen_bus.block[address / GEN_BLOCK] =
        gen_page((g_gen_bus.banks[w] * GEN_WINDOW + address % GEN_WINDOW) / GEN_PAGE);
}

void gen_bus_unmap(uint32_t page) {
    for (unsigned int w = 0; w < 8; w++) {
        uint32_t in = page - g_gen_bus.banks[w] * (GEN_WINDOW / GEN_PAGE);
        if (in < GEN_WINDOW / GEN_PAGE) {
            g_gen_bus.block[w * (GEN_WINDOW / GEN_BLOCK) + in] = NULL;
        }
    }
}

// What Musashi's later CPUs call, none of them here.
void m68040_fpu_op0(void) {
}

void m68040_fpu_op1(void) {
}

void m68881_mmu_ops(void) {
}

int gen_m68k_ack(int level) {
    (void)level;
    g_bus->interrupt_acknowledge_callback(g_bus->user_data);
    return (int)M68K_INT_ACK_AUTOVECTOR;
}

void Clown68000_SetErrorCallback(void (*error_callback)(void *user_data, const char *format, va_list arg),
                                 const void *user_data) {
    (void)error_callback, (void)user_data;
}

// A 68000 in a loop that only waits (musashi.patch) has no need to run: the
// cycles it was given are owed, and run before what may end the wait, which is
// an interrupt or a write of the Z80's into the work RAM, or once they are
// OWED_MOST. Under 0 it ran over.
#define OWED_MOST (1 << 24)
static int g_owed;
#ifdef M68K_TOUCHED
int m68k_waits(void);

void gen_m68k_catch_up(void) {
    if (g_owed > 0) {
        g_owed -= m68k_execute(g_owed);
    }
}
#else
#define m68k_waits() 0
void gen_m68k_catch_up(void) {
}
#endif

// The Mega CD's 68000 is a second one, which a cartridge never starts.
void Clown68000_Reset(Clown68000_State *state, const Clown68000_ReadWriteCallbacks *callbacks) {
    if (g_cpu == NULL) {
        g_cpu = state;
        m68k_init();
        m68k_set_cpu_type(M68K_CPU_TYPE_68000);
    }
    if (state != g_cpu) {
        return;
    }
    g_bus = callbacks;
    gen_bus_map(emu_of());
    g_before = 0;
    g_end = cc_false;
    m68k_pulse_reset();
    g_owed = 0;
    g_level = g_raised = 0;
    m68k_set_irq(0);
}

void Clown68000_Interrupt(Clown68000_State *state, cc_u16f level) {
    if (state != g_cpu) {
        return;
    }
    g_level = (int)level;
    g_raised = 1;
    m68k_end_timeslice();               // the call's loop takes it from here
}

cc_u32f Clown68000_DoCycles(Clown68000_State *state, const Clown68000_ReadWriteCallbacks *callbacks,
                            cc_u32f cycles_to_do) {
    if (state != g_cpu) {
        return cycles_to_do;
    }
    if (!g_raised && g_owed < OWED_MOST && m68k_waits()) {
        g_owed += (int)cycles_to_do;
        return cycles_to_do;
    }
    gen_m68k_catch_up();
    int was = gen_prof(P_68K);
    g_bus = callbacks;
    gen_bus_map(emu_of());
    g_before = (cc_u32f)-g_owed;                        // what it ran over as it caught up
    g_owed = 0;
    g_end = cc_false;
    while (g_before < cycles_to_do && !g_end) {
        if (g_raised) {
            int level = g_level;
            g_raised = 0;
            m68k_set_irq(0);                            // one instruction more, which takes none
            g_before += (cc_u32f)m68k_execute(1);
            g_before += (cc_u32f)m68k_take_irq((unsigned int)level);
            continue;
        }
        g_before += (cc_u32f)m68k_execute((int)(cycles_to_do - g_before));
    }
    gen_prof(was);
    return g_before;
}
