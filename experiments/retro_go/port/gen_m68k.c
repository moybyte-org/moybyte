// The Mega Drive module's 68000: Musashi (Karl Stenerud's, MIT; .musashi/,
// fetch.sh) behind the interface clownmdemu asks its own CPU for
// (clown68000.h), which is all the core knows of it. The core's own, which
// is not compiled, leaves a faulting instruction by longjmp, and a module
// has no setjmp (the SDK's C library, and wasm without exceptions).
//
// The bus is the core's: a word at a time, by the word's index, with the
// cycles this call has run when it is asked, and a flag it sets to end the
// call. A level the bus changes is seen one instruction later, as the
// core's own CPU sees it.
#include <stddef.h>

#include "libraries/clown68000/source/interpreter/clown68000.h"
#include "m68k.h"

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

static cc_u16f bus_read(unsigned int address, cc_bool high, cc_bool low) {
    cc_u16f word = g_bus->read_callback(g_bus->user_data, (address >> 1) & 0x7FFFFF, high, low,
                                        g_before + (cc_u32f)m68k_cycles_run(), &g_end);
    if (g_end) {
        m68k_end_timeslice();
    }
    return word;
}

static void bus_write(unsigned int address, cc_bool high, cc_bool low, cc_u16f word) {
    g_bus->write_callback(g_bus->user_data, (address >> 1) & 0x7FFFFF, high, low,
                          g_before + (cc_u32f)m68k_cycles_run(), &g_end, word);
    if (g_end) {
        m68k_end_timeslice();
    }
}

unsigned int m68k_read_memory_8(unsigned int address) {
    cc_bool odd = (address & 1u) != 0;
    return (bus_read(address, !odd, odd) >> (odd ? 0 : 8)) & 0xFFu;
}

unsigned int m68k_read_memory_16(unsigned int address) {
    return bus_read(address, cc_true, cc_true) & 0xFFFFu;
}

unsigned int m68k_read_memory_32(unsigned int address) {
    unsigned int high = m68k_read_memory_16(address);
    return high << 16 | m68k_read_memory_16(address + 2);
}

void m68k_write_memory_8(unsigned int address, unsigned int value) {
    cc_bool odd = (address & 1u) != 0;
    value &= 0xFFu;
    bus_write(address, !odd, odd, (cc_u16f)(value | value << 8));
}

void m68k_write_memory_16(unsigned int address, unsigned int value) {
    bus_write(address, cc_true, cc_true, (cc_u16f)(value & 0xFFFFu));
}

void m68k_write_memory_32(unsigned int address, unsigned int value) {
    m68k_write_memory_16(address, value >> 16);
    m68k_write_memory_16(address + 2, value);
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
    g_before = 0;
    g_end = cc_false;
    m68k_pulse_reset();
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
    int was = gen_prof(P_68K);
    g_bus = callbacks;
    g_before = 0;
    g_end = cc_false;
    while (g_before < cycles_to_do && !g_end) {
        if (g_raised) {
            int level = g_level;
            g_raised = 0;
            g_before += (cc_u32f)m68k_execute(1);       // one instruction more at the level before
            m68k_set_irq((unsigned int)level);
            continue;
        }
        g_before += (cc_u32f)m68k_execute((int)(cycles_to_do - g_before));
    }
    gen_prof(was);
    return g_before;
}
