/* SPDX-License-Identifier: BSD-3-Clause
 * The device's members and methods are MAME's, Copyright Juergen Buchmueller.
 *
 * MAME's Z80 device as its z80.cpp defines it, on port/mame/emu.h's CPU: its
 * registers are Z80_Regs (port/cpu/z80.h), and nothing in it is
 * virtual, so what no caller here reaches (the NSC800, the debugger's) is
 * dropped by the compiler. */
#include "z80daisy.h"

#define m_pc m_regs.pc
#define m_sp m_regs.sp
#define m_af m_regs.af
#define m_bc m_regs.bc
#define m_de m_regs.de
#define m_hl m_regs.hl
#define m_ix m_regs.ix
#define m_iy m_regs.iy
#define m_wz m_regs.wz
#define m_af2 m_regs.af2
#define m_bc2 m_regs.bc2
#define m_de2 m_regs.de2
#define m_hl2 m_regs.hl2
#define m_r m_regs.r
#define m_r2 m_regs.r2
#define m_iff1 m_regs.iff1
#define m_iff2 m_regs.iff2
#define m_halt m_regs.halt
#define m_im m_regs.im
#define m_i m_regs.i
#define m_nmi_state m_regs.nmi_state
#define m_nmi_pending m_regs.nmi_pending
#define m_irq_state m_regs.irq_state
#define m_after_ei m_regs.after_ei

/* The 256 functions of a table of opcodes. */
#define ROW(p, h) \
    void p##_##h##0(); void p##_##h##1(); void p##_##h##2(); void p##_##h##3(); \
    void p##_##h##4(); void p##_##h##5(); void p##_##h##6(); void p##_##h##7(); \
    void p##_##h##8(); void p##_##h##9(); void p##_##h##a(); void p##_##h##b(); \
    void p##_##h##c(); void p##_##h##d(); void p##_##h##e(); void p##_##h##f();
#define TABLE(p) \
    ROW(p, 0) ROW(p, 1) ROW(p, 2) ROW(p, 3) ROW(p, 4) ROW(p, 5) ROW(p, 6) ROW(p, 7) \
    ROW(p, 8) ROW(p, 9) ROW(p, a) ROW(p, b) ROW(p, c) ROW(p, d) ROW(p, e) ROW(p, f)

struct z80_device : cpu_device {
    z80_device(const machine_config &mconfig, const char *tag, device_t *owner, UINT32 clock);
    z80_device(const machine_config &mconfig, device_type type, const char *name, const char *tag,
               device_t *owner, UINT32 clock, const char *shortname, const char *source);

    Z80_Regs m_regs;
    PAIR m_prvpc;
    int m_wait_state, m_busrq_state;
    UINT8 m_after_ldair, m_rtemp;
    UINT32 m_ea;
    int m_icount;
    const UINT8 *m_cc_op, *m_cc_cb, *m_cc_ed, *m_cc_xy, *m_cc_xycb, *m_cc_ex;
    program_space *m_program, *m_decrypted_opcodes;
    direct_read_data *m_direct, *m_decrypted_opcodes_direct;
    io_space *m_io;
    z80_daisy_chain m_daisy;
    address_space_config m_program_config, m_decrypted_opcodes_config, m_io_config;
    devcb_line m_irqack_cb, m_refresh_cb;
    device_irq_acknowledge_delegate m_irq_callback;

    void device_start();
    void device_reset();
    void execute_run();
    void execute_set_input(int inputnum, int state);
    void take_interrupt();
    void take_nmi();
    void run(int cycles);               /* port/moy_z80.cpp's, and port/gen_z80.cpp's: */
    int step();
    void run_op(unsigned op), run_dd(unsigned op), run_fd(unsigned op);

    void z80_set_cycle_tables(const UINT8 *op, const UINT8 *cb, const UINT8 *ed, const UINT8 *xy,
                              const UINT8 *xycb, const UINT8 *ex);
    const address_space_config *memory_space_config(address_spacenum spacenum) const;
    void state_import(const device_state_entry &entry);
    void state_export(const device_state_entry &entry);
    void state_string_export(const device_state_entry &entry, std::string &str) const;
    offs_t disasm_disassemble(char *buffer, offs_t pc, const UINT8 *oprom, const UINT8 *opram,
                              UINT32 options);

    void illegal_1();
    void illegal_2();
    TABLE(op) TABLE(cb) TABLE(dd) TABLE(ed) TABLE(fd) TABLE(xycb)

    void halt(); void leave_halt();
    UINT8 in(UINT16 port); void out(UINT16 port, UINT8 value);
    UINT8 rm(UINT16 addr); void rm16(UINT16 addr, PAIR &r);
    void wm(UINT16 addr, UINT8 value); void wm16(UINT16 addr, PAIR &r);
    UINT8 rop(); UINT8 arg(); UINT16 arg16();
    void eax(); void eay();
    void pop(PAIR &r); void push(PAIR &r);
    void jp(void); void jp_cond(bool cond);
    void jr(); void jr_cond(bool cond, UINT8 opcode);
    void call(); void call_cond(bool cond, UINT8 opcode); void ret_cond(bool cond, UINT8 opcode);
    void retn(); void reti(); void rst(UINT16 addr); void ei();
    void ld_r_a(); void ld_a_r(); void ld_i_a(); void ld_a_i();
    UINT8 inc(UINT8 value); UINT8 dec(UINT8 value);
    void rlca(); void rrca(); void rla(); void rra(); void rrd(); void rld();
    void add_a(UINT8 value); void adc_a(UINT8 value); void sub(UINT8 value); void sbc_a(UINT8 value);
    void and_a(UINT8 value); void or_a(UINT8 value); void xor_a(UINT8 value); void cp(UINT8 value);
    void neg(); void daa();
    void ex_af(); void ex_de_hl(); void exx(); void ex_sp(PAIR &r);
    void add16(PAIR &dr, PAIR &sr); void adc_hl(PAIR &r); void sbc_hl(PAIR &r);
    UINT8 rlc(UINT8 value); UINT8 rrc(UINT8 value); UINT8 rl(UINT8 value); UINT8 rr(UINT8 value);
    UINT8 sla(UINT8 value); UINT8 sra(UINT8 value); UINT8 sll(UINT8 value); UINT8 srl(UINT8 value);
    void bit(int bit, UINT8 value); void bit_hl(int bit, UINT8 value); void bit_xy(int bit, UINT8 value);
    UINT8 res(int bit, UINT8 value); UINT8 set(int bit, UINT8 value);
    void ldi(); void cpi(); void ini(); void outi(); void ldd(); void cpd(); void ind(); void outd();
    void ldir(); void cpir(); void inir(); void otir(); void lddr(); void cpdr(); void indr(); void otdr();
};
#undef ROW
#undef TABLE

/* The register file's names and the inputs, which MAME's debugger and
 * drivers use. */
enum {
    Z80_PC, Z80_SP, Z80_A, Z80_B, Z80_C, Z80_D, Z80_E, Z80_H, Z80_L, Z80_AF, Z80_BC, Z80_DE, Z80_HL,
    Z80_IX, Z80_IY, Z80_AF2, Z80_BC2, Z80_DE2, Z80_HL2, Z80_R, Z80_I, Z80_IM, Z80_IFF1, Z80_IFF2,
    Z80_HALT, Z80_WZ,
};
enum {
    NSC800_RSTA = INPUT_LINE_IRQ0 + 1, NSC800_RSTB, NSC800_RSTC,
    Z80_INPUT_LINE_WAIT, Z80_INPUT_LINE_BUSRQ,
};

extern const device_type Z80;

/* The NSC800, a Z80 with three more interrupt inputs, which z80.cpp has too. */
extern const device_type NSC800;
struct nsc800_device : z80_device {
    nsc800_device(const machine_config &mconfig, const char *tag, device_t *owner, UINT32 clock);
    UINT8 m_nsc800_irq_state[4];
    void device_start();
    void device_reset();
    void execute_run();
    void execute_set_input(int inputnum, int state);
    void take_interrupt_nsc800();
};
