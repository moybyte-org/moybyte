/* MAME's Z80 daisy chain, the peripherals that hand an interrupt on: a Master
 * System has none. */
#ifndef MOY_Z80DAISY_H
#define MOY_Z80DAISY_H
struct z80_daisy_config {};
struct z80_daisy_chain {
    static bool present() { return false; }
    static int call_ack_device() { return 0xff; }
    static void call_reti_device() {}
    static int update_irq_state() { return CLEAR_LINE; }
    static void reset() {}
    static void init(cpu_device *, const z80_daisy_config *) {}
};
#endif
