// The P4's vector unit (PIE, v1.x encodings) for vec.c, as words: the module
// toolchain's -march names no extension of the unit, and a v3 P4 encodes the
// same instructions otherwise. The state is vec.c's state_t.
// The unit's state from `in`, the form called with its base and step, the state after to `out`.
__attribute__((naked)) static void vec_go(const state_t *in, state_t *out, const void *form) {
    __asm__(
        ".word 0xff010113\n"  // addi sp,sp,-16
        ".word 0x00112623\n"  // sw ra,12(sp)
        ".word 0x00812423\n"  // sw s0,8(sp)
        ".word 0x00058413\n"  // mv s0,a1
        ".word 0x00050793\n"  // mv a5,a0
        ".word 0x00060713\n"  // mv a4,a2
        ".word 0x0d852583\n"  // lw a1,216(a0)
        ".word 0x90b1805f\n"  // esp.movx.w.sar a1
        ".word 0x0dc52583\n"  // lw a1,220(a0)
        ".word 0x98b1805f\n"  // esp.movx.w.sar.bytes a1
        ".word 0x0e052583\n"  // lw a1,224(a0)
        ".word 0x94d1805f\n"  // esp.movx.w.fft.bit.width a1
        ".word 0x0e452583\n"  // lw a1,228(a0)
        ".word 0x90d1805f\n"  // esp.movx.w.cfg a1
        ".word 0x0203a23b\n"  // esp.vld.128.ip q0,a5,16
        ".word 0x0203a63b\n"  // esp.vld.128.ip q1,a5,16
        ".word 0x0203aa3b\n"  // esp.vld.128.ip q2,a5,16
        ".word 0x0203ae3b\n"  // esp.vld.128.ip q3,a5,16
        ".word 0x0203b23b\n"  // esp.vld.128.ip q4,a5,16
        ".word 0x0203b63b\n"  // esp.vld.128.ip q5,a5,16
        ".word 0x0203ba3b\n"  // esp.vld.128.ip q6,a5,16
        ".word 0x0203be3b\n"  // esp.vld.128.ip q7,a5,16
        ".word 0x2003c23b\n"  // esp.ld.qacc.l.l.128.ip a5,16
        ".word 0x0003c23b\n"  // esp.ld.qacc.l.h.128.ip a5,16
        ".word 0x6003c23b\n"  // esp.ld.qacc.h.l.128.ip a5,16
        ".word 0x4003c23b\n"  // esp.ld.qacc.h.h.128.ip a5,16
        ".word 0x2003c53b\n"  // esp.ld.ua.state.ip a5,16
        ".word 0x2003c73b\n"  // esp.ld.xacc.ip a5,8
        ".word 0x0ec52583\n"  // lw a1,236(a0)
        ".word 0x0e852503\n"  // lw a0,232(a0)
        ".word 0x000700e7\n"  // jalr a4
        ".word 0x0ea42423\n"  // sw a0,232(s0)
        ".word 0x00040793\n"  // mv a5,s0
        ".word 0x8203a23b\n"  // esp.vst.128.ip q0,a5,16
        ".word 0x8203a63b\n"  // esp.vst.128.ip q1,a5,16
        ".word 0x8203aa3b\n"  // esp.vst.128.ip q2,a5,16
        ".word 0x8203ae3b\n"  // esp.vst.128.ip q3,a5,16
        ".word 0x8203b23b\n"  // esp.vst.128.ip q4,a5,16
        ".word 0x8203b63b\n"  // esp.vst.128.ip q5,a5,16
        ".word 0x8203ba3b\n"  // esp.vst.128.ip q6,a5,16
        ".word 0x8203be3b\n"  // esp.vst.128.ip q7,a5,16
        ".word 0xa003c23b\n"  // esp.st.qacc.l.l.128.ip a5,16
        ".word 0x8003c23b\n"  // esp.st.qacc.l.h.128.ip a5,16
        ".word 0xe003c23b\n"  // esp.st.qacc.h.l.128.ip a5,16
        ".word 0xc003c23b\n"  // esp.st.qacc.h.h.128.ip a5,16
        ".word 0xa003c53b\n"  // esp.st.ua.state.ip a5,16
        ".word 0x2003c5bb\n"  // esp.st.u.xacc.ip a5,8
        ".word 0x80b001df\n"  // esp.movx.r.sar a1
        ".word 0x0cb42c23\n"  // sw a1,216(s0)
        ".word 0x88b001df\n"  // esp.movx.r.sar.bytes a1
        ".word 0x0cb42e23\n"  // sw a1,220(s0)
        ".word 0x84d001df\n"  // esp.movx.r.fft.bit.width a1
        ".word 0x0eb42023\n"  // sw a1,224(s0)
        ".word 0x80d001df\n"  // esp.movx.r.cfg a1
        ".word 0x0eb42223\n"  // sw a1,228(s0)
        ".word 0x00c12083\n"  // lw ra,12(sp)
        ".word 0x00812403\n"  // lw s0,8(sp)
        ".word 0x01010113\n"  // addi sp,sp,16
        ".word 0x00008067\n"  // ret
    );
}

// The unit's state as this thread finds it, to `out`.
__attribute__((naked)) static void vec_snap(state_t *out) {
    __asm__(
        ".word 0xff010113\n"  // addi sp,sp,-16
        ".word 0x00112623\n"  // sw ra,12(sp)
        ".word 0x00812423\n"  // sw s0,8(sp)
        ".word 0x00050413\n"  // mv s0,a0
        ".word 0x0ea42423\n"  // sw a0,232(s0)
        ".word 0x00040793\n"  // mv a5,s0
        ".word 0x8203a23b\n"  // esp.vst.128.ip q0,a5,16
        ".word 0x8203a63b\n"  // esp.vst.128.ip q1,a5,16
        ".word 0x8203aa3b\n"  // esp.vst.128.ip q2,a5,16
        ".word 0x8203ae3b\n"  // esp.vst.128.ip q3,a5,16
        ".word 0x8203b23b\n"  // esp.vst.128.ip q4,a5,16
        ".word 0x8203b63b\n"  // esp.vst.128.ip q5,a5,16
        ".word 0x8203ba3b\n"  // esp.vst.128.ip q6,a5,16
        ".word 0x8203be3b\n"  // esp.vst.128.ip q7,a5,16
        ".word 0xa003c23b\n"  // esp.st.qacc.l.l.128.ip a5,16
        ".word 0x8003c23b\n"  // esp.st.qacc.l.h.128.ip a5,16
        ".word 0xe003c23b\n"  // esp.st.qacc.h.l.128.ip a5,16
        ".word 0xc003c23b\n"  // esp.st.qacc.h.h.128.ip a5,16
        ".word 0xa003c53b\n"  // esp.st.ua.state.ip a5,16
        ".word 0x2003c5bb\n"  // esp.st.u.xacc.ip a5,8
        ".word 0x80b001df\n"  // esp.movx.r.sar a1
        ".word 0x0cb42c23\n"  // sw a1,216(s0)
        ".word 0x88b001df\n"  // esp.movx.r.sar.bytes a1
        ".word 0x0cb42e23\n"  // sw a1,220(s0)
        ".word 0x84d001df\n"  // esp.movx.r.fft.bit.width a1
        ".word 0x0eb42023\n"  // sw a1,224(s0)
        ".word 0x80d001df\n"  // esp.movx.r.cfg a1
        ".word 0x0eb42223\n"  // sw a1,228(s0)
        ".word 0x00c12083\n"  // lw ra,12(sp)
        ".word 0x00812403\n"  // lw s0,8(sp)
        ".word 0x01010113\n"  // addi sp,sp,16
        ".word 0x00008067\n"  // ret
    );
}

// The form called with `base` in every register the unit can name, and those after it to x.
__attribute__((naked)) static void vec_word(const void *form, uint32_t base, uint32_t x[16]) {
    __asm__(
        ".word 0xfc010113\n"  // addi sp,sp,-64
        ".word 0x02112e23\n"  // sw ra,60(sp)
        ".word 0x02812c23\n"  // sw s0,56(sp)
        ".word 0x02912a23\n"  // sw s1,52(sp)
        ".word 0x01812823\n"  // sw s8,16(sp)
        ".word 0x01912a23\n"  // sw s9,20(sp)
        ".word 0x01a12c23\n"  // sw s10,24(sp)
        ".word 0x01b12e23\n"  // sw s11,28(sp)
        ".word 0x00c12023\n"  // sw a2,0(sp)
        ".word 0x00050293\n"  // mv t0,a0
        ".word 0x00058413\n"  // mv s0,a1
        ".word 0x00058493\n"  // mv s1,a1
        ".word 0x00058513\n"  // mv a0,a1
        ".word 0x00058613\n"  // mv a2,a1
        ".word 0x00058693\n"  // mv a3,a1
        ".word 0x00058713\n"  // mv a4,a1
        ".word 0x00058793\n"  // mv a5,a1
        ".word 0x00058c13\n"  // mv s8,a1
        ".word 0x00058c93\n"  // mv s9,a1
        ".word 0x00058d13\n"  // mv s10,a1
        ".word 0x00058d93\n"  // mv s11,a1
        ".word 0x00058e13\n"  // mv t3,a1
        ".word 0x00058e93\n"  // mv t4,a1
        ".word 0x00058f13\n"  // mv t5,a1
        ".word 0x00058f93\n"  // mv t6,a1
        ".word 0x000280e7\n"  // jalr t0
        ".word 0x00012283\n"  // lw t0,0(sp)
        ".word 0x0082a023\n"  // sw s0,0(t0)
        ".word 0x0092a223\n"  // sw s1,4(t0)
        ".word 0x00a2a423\n"  // sw a0,8(t0)
        ".word 0x00b2a623\n"  // sw a1,12(t0)
        ".word 0x00c2a823\n"  // sw a2,16(t0)
        ".word 0x00d2aa23\n"  // sw a3,20(t0)
        ".word 0x00e2ac23\n"  // sw a4,24(t0)
        ".word 0x00f2ae23\n"  // sw a5,28(t0)
        ".word 0x0382a023\n"  // sw s8,32(t0)
        ".word 0x0392a223\n"  // sw s9,36(t0)
        ".word 0x03a2a423\n"  // sw s10,40(t0)
        ".word 0x03b2a623\n"  // sw s11,44(t0)
        ".word 0x03c2a823\n"  // sw t3,48(t0)
        ".word 0x03d2aa23\n"  // sw t4,52(t0)
        ".word 0x03e2ac23\n"  // sw t5,56(t0)
        ".word 0x03f2ae23\n"  // sw t6,60(t0)
        ".word 0x01012c03\n"  // lw s8,16(sp)
        ".word 0x01412c83\n"  // lw s9,20(sp)
        ".word 0x01812d03\n"  // lw s10,24(sp)
        ".word 0x01c12d83\n"  // lw s11,28(sp)
        ".word 0x03c12083\n"  // lw ra,60(sp)
        ".word 0x03812403\n"  // lw s0,56(sp)
        ".word 0x03412483\n"  // lw s1,52(sp)
        ".word 0x04010113\n"  // addi sp,sp,64
        ".word 0x00008067\n"  // ret
    );
}

// The unit's counter `sel` to out[0].
__attribute__((naked)) static void vec_perf(uint32_t *out, uint32_t sel) {
    __asm__(
        ".word 0x00050793\n"  // mv a5,a0
        ".word 0x00058713\n"  // mv a4,a1
        ".word 0x8cd3015f\n"  // esp.movx.r.perf a0,a4
        ".word 0x00a7a023\n"  // sw a0,0(a5)
        ".word 0x00008067\n"  // ret
    );
}

// Every instruction that reads or writes memory, base a0, step a1, index q5:
// F(word, stores, indexed, name).
#define VEC_FORMS(F) \
    F(0x7389633b, 0, 0, "esp.vcmulas.s16.qacc.h.ld.ip") \
    F(0x7331207f, 0, 0, "esp.vcmulas.s16.qacc.h.ld.xp") \
    F(0x7189633b, 0, 0, "esp.vcmulas.s16.qacc.l.ld.ip") \
    F(0x7131207f, 0, 0, "esp.vcmulas.s16.qacc.l.ld.xp") \
    F(0x7289633b, 0, 0, "esp.vcmulas.s8.qacc.h.ld.ip") \
    F(0x7231207f, 0, 0, "esp.vcmulas.s8.qacc.h.ld.xp") \
    F(0x7089633b, 0, 0, "esp.vcmulas.s8.qacc.l.ld.ip") \
    F(0x7031207f, 0, 0, "esp.vcmulas.s8.qacc.l.ld.xp") \
    F(0x72c162bb, 0, 0, "esp.vmulas.s16.qacc.ld.ip") \
    F(0x723922ff, 0, 0, "esp.vmulas.s16.qacc.ld.xp") \
    F(0x73c162bb, 1, 0, "esp.vmulas.s16.qacc.st.ip") \
    F(0x733922ff, 1, 0, "esp.vmulas.s16.qacc.st.xp") \
    F(0x70c162bb, 0, 0, "esp.vmulas.s16.xacc.ld.ip") \
    F(0x703922ff, 0, 0, "esp.vmulas.s16.xacc.ld.xp") \
    F(0x71c162bb, 1, 0, "esp.vmulas.s16.xacc.st.ip") \
    F(0x713922ff, 1, 0, "esp.vmulas.s16.xacc.st.xp") \
    F(0x724162bb, 0, 0, "esp.vmulas.s8.qacc.ld.ip") \
    F(0x723122ff, 0, 0, "esp.vmulas.s8.qacc.ld.xp") \
    F(0x734162bb, 1, 0, "esp.vmulas.s8.qacc.st.ip") \
    F(0x733122ff, 1, 0, "esp.vmulas.s8.qacc.st.xp") \
    F(0x704162bb, 0, 0, "esp.vmulas.s8.xacc.ld.ip") \
    F(0x703122ff, 0, 0, "esp.vmulas.s8.xacc.ld.xp") \
    F(0x714162bb, 1, 0, "esp.vmulas.s8.xacc.st.ip") \
    F(0x713122ff, 1, 0, "esp.vmulas.s8.xacc.st.xp") \
    F(0x728162bb, 0, 0, "esp.vmulas.u16.qacc.ld.ip") \
    F(0x723920ff, 0, 0, "esp.vmulas.u16.qacc.ld.xp") \
    F(0x738162bb, 1, 0, "esp.vmulas.u16.qacc.st.ip") \
    F(0x733920ff, 1, 0, "esp.vmulas.u16.qacc.st.xp") \
    F(0x708162bb, 0, 0, "esp.vmulas.u16.xacc.ld.ip") \
    F(0x703920ff, 0, 0, "esp.vmulas.u16.xacc.ld.xp") \
    F(0x718162bb, 1, 0, "esp.vmulas.u16.xacc.st.ip") \
    F(0x713920ff, 1, 0, "esp.vmulas.u16.xacc.st.xp") \
    F(0x720162bb, 0, 0, "esp.vmulas.u8.qacc.ld.ip") \
    F(0x723120ff, 0, 0, "esp.vmulas.u8.qacc.ld.xp") \
    F(0x730162bb, 1, 0, "esp.vmulas.u8.qacc.st.ip") \
    F(0x733120ff, 1, 0, "esp.vmulas.u8.qacc.st.xp") \
    F(0x700162bb, 0, 0, "esp.vmulas.u8.xacc.ld.ip") \
    F(0x703120ff, 0, 0, "esp.vmulas.u8.xacc.ld.xp") \
    F(0x710162bb, 1, 0, "esp.vmulas.u8.xacc.st.ip") \
    F(0x713120ff, 1, 0, "esp.vmulas.u8.xacc.st.xp") \
    F(0x706161bb, 0, 0, "esp.vmulas.s16.qacc.ldbc.incp") \
    F(0x702161bb, 0, 0, "esp.vmulas.s8.qacc.ldbc.incp") \
    F(0x704161bb, 0, 0, "esp.vmulas.u16.qacc.ldbc.incp") \
    F(0x700161bb, 0, 0, "esp.vmulas.u8.qacc.ldbc.incp") \
    F(0x738163bb, 0, 0, "esp.vsmulas.s16.qacc.ld.incp") \
    F(0x718163bb, 0, 0, "esp.vsmulas.s8.qacc.ld.incp") \
    F(0x728163bb, 0, 0, "esp.vsmulas.u16.qacc.ld.incp") \
    F(0x708163bb, 0, 0, "esp.vsmulas.u8.qacc.ld.incp") \
    F(0x70c140bf, 0, 0, "esp.cmul.s16.ld.incp") \
    F(0x72c140bf, 1, 0, "esp.cmul.s16.st.incp") \
    F(0x704140bf, 0, 0, "esp.cmul.s8.ld.incp") \
    F(0x724140bf, 1, 0, "esp.cmul.s8.st.incp") \
    F(0x708140bf, 0, 0, "esp.cmul.u16.ld.incp") \
    F(0x728140bf, 1, 0, "esp.cmul.u16.st.incp") \
    F(0x700140bf, 0, 0, "esp.cmul.u8.ld.incp") \
    F(0x720140bf, 1, 0, "esp.cmul.u8.st.incp") \
    F(0x7129603b, 0, 0, "esp.vadd.s16.ld.incp") \
    F(0x7329603b, 1, 0, "esp.vadd.s16.st.incp") \
    F(0x7121613b, 0, 0, "esp.vadd.s32.ld.incp") \
    F(0x7321613b, 1, 0, "esp.vadd.s32.st.incp") \
    F(0x7029603b, 0, 0, "esp.vadd.s8.ld.incp") \
    F(0x7229603b, 1, 0, "esp.vadd.s8.st.incp") \
    F(0x7121603b, 0, 0, "esp.vadd.u16.ld.incp") \
    F(0x7321603b, 1, 0, "esp.vadd.u16.st.incp") \
    F(0x7021613b, 0, 0, "esp.vadd.u32.ld.incp") \
    F(0x7221613b, 1, 0, "esp.vadd.u32.st.incp") \
    F(0x7021603b, 0, 0, "esp.vadd.u8.ld.incp") \
    F(0x7221603b, 1, 0, "esp.vadd.u8.st.incp") \
    F(0x706940bf, 0, 0, "esp.vmax.s16.ld.incp") \
    F(0x70e940bf, 1, 0, "esp.vmax.s16.st.incp") \
    F(0x705940bf, 0, 0, "esp.vmax.s32.ld.incp") \
    F(0x70d940bf, 1, 0, "esp.vmax.s32.st.incp") \
    F(0x702940bf, 0, 0, "esp.vmax.s8.ld.incp") \
    F(0x70a940bf, 1, 0, "esp.vmax.s8.st.incp") \
    F(0x704940bf, 0, 0, "esp.vmax.u16.ld.incp") \
    F(0x70c940bf, 1, 0, "esp.vmax.u16.st.incp") \
    F(0x701940bf, 0, 0, "esp.vmax.u32.ld.incp") \
    F(0x709940bf, 1, 0, "esp.vmax.u32.st.incp") \
    F(0x700940bf, 0, 0, "esp.vmax.u8.ld.incp") \
    F(0x708940bf, 1, 0, "esp.vmax.u8.st.incp") \
    F(0x716940bf, 0, 0, "esp.vmin.s16.ld.incp") \
    F(0x71e940bf, 1, 0, "esp.vmin.s16.st.incp") \
    F(0x715940bf, 0, 0, "esp.vmin.s32.ld.incp") \
    F(0x71d940bf, 1, 0, "esp.vmin.s32.st.incp") \
    F(0x712940bf, 0, 0, "esp.vmin.s8.ld.incp") \
    F(0x71a940bf, 1, 0, "esp.vmin.s8.st.incp") \
    F(0x714940bf, 0, 0, "esp.vmin.u16.ld.incp") \
    F(0x71c940bf, 1, 0, "esp.vmin.u16.st.incp") \
    F(0x711940bf, 0, 0, "esp.vmin.u32.ld.incp") \
    F(0x719940bf, 1, 0, "esp.vmin.u32.st.incp") \
    F(0x710940bf, 0, 0, "esp.vmin.u8.ld.incp") \
    F(0x718940bf, 1, 0, "esp.vmin.u8.st.incp") \
    F(0x736940bf, 0, 0, "esp.vmul.s16.ld.incp") \
    F(0x73e940bf, 1, 0, "esp.vmul.s16.st.incp") \
    F(0x732940bf, 0, 0, "esp.vmul.s8.ld.incp") \
    F(0x73a940bf, 1, 0, "esp.vmul.s8.st.incp") \
    F(0x734940bf, 0, 0, "esp.vmul.u16.ld.incp") \
    F(0x73c940bf, 1, 0, "esp.vmul.u16.st.incp") \
    F(0x730940bf, 0, 0, "esp.vmul.u8.ld.incp") \
    F(0x738940bf, 1, 0, "esp.vmul.u8.st.incp") \
    F(0x71a9613b, 0, 0, "esp.vsub.s16.ld.incp") \
    F(0x73a9613b, 1, 0, "esp.vsub.s16.st.incp") \
    F(0x7121633b, 0, 0, "esp.vsub.s32.ld.incp") \
    F(0x7321633b, 1, 0, "esp.vsub.s32.st.incp") \
    F(0x70a9613b, 0, 0, "esp.vsub.s8.ld.incp") \
    F(0x72a9613b, 1, 0, "esp.vsub.s8.st.incp") \
    F(0x71a1613b, 0, 0, "esp.vsub.u16.ld.incp") \
    F(0x73a1613b, 1, 0, "esp.vsub.u16.st.incp") \
    F(0x7021633b, 0, 0, "esp.vsub.u32.ld.incp") \
    F(0x7221633b, 1, 0, "esp.vsub.u32.st.incp") \
    F(0x70a1613b, 0, 0, "esp.vsub.u8.ld.incp") \
    F(0x72a1613b, 1, 0, "esp.vsub.u8.st.incp") \
    F(0x712900fb, 0, 0, "esp.fft.ams.s16.ld.incp") \
    F(0x712920fb, 0, 0, "esp.fft.ams.s16.ld.incp.uaup") \
    F(0x712960fb, 0, 0, "esp.fft.ams.s16.ld.r32.decp") \
    F(0x713920bf, 1, 0, "esp.fft.ams.s16.st.incp") \
    F(0x703100bf, 0, 0, "esp.fft.cmul.s16.ld.xp") \
    F(0x703143ff, 1, 0, "esp.fft.cmul.s16.st.xp") \
    F(0x720160df, 1, 0, "esp.fft.r2bf.s16.st.incp") \
    F(0x0001203b, 1, 0, "esp.fft.vst.r32.decp") \
    F(0x0801223b, 0, 0, "esp.ld.128.usar.ip") \
    F(0x8031405f, 0, 0, "esp.ld.128.usar.xp") \
    F(0x2001473b, 0, 0, "esp.ld.xacc.ip") \
    F(0xe00142bb, 0, 0, "esp.ldqa.s16.128.ip") \
    F(0x1331535b, 0, 0, "esp.ldqa.s16.128.xp") \
    F(0x600142bb, 0, 0, "esp.ldqa.s8.128.ip") \
    F(0x1331515b, 0, 0, "esp.ldqa.s8.128.xp") \
    F(0xa00142bb, 0, 0, "esp.ldqa.u16.128.ip") \
    F(0x1331525b, 0, 0, "esp.ldqa.u16.128.xp") \
    F(0x200142bb, 0, 0, "esp.ldqa.u8.128.ip") \
    F(0x1331505b, 0, 0, "esp.ldqa.u8.128.xp") \
    F(0x8601223b, 0, 0, "esp.vldbc.16.ip") \
    F(0x9631405f, 0, 0, "esp.vldbc.16.xp") \
    F(0x0e01223b, 0, 0, "esp.vldbc.32.ip") \
    F(0x8e31405f, 0, 0, "esp.vldbc.32.xp") \
    F(0x0601223b, 0, 0, "esp.vldbc.8.ip") \
    F(0x8631405f, 0, 0, "esp.vldbc.8.xp") \
    F(0xc81140bb, 0, 0, "esp.vldext.s16.ip") \
    F(0xf03160df, 0, 0, "esp.vldext.s16.xp") \
    F(0x481140bb, 0, 0, "esp.vldext.s8.ip") \
    F(0x703160df, 0, 0, "esp.vldext.s8.xp") \
    F(0x881140bb, 0, 0, "esp.vldext.u16.ip") \
    F(0xb03160df, 0, 0, "esp.vldext.u16.xp") \
    F(0x081140bb, 0, 0, "esp.vldext.u8.ip") \
    F(0x303160df, 0, 0, "esp.vldext.u8.xp") \
    F(0x280140bb, 0, 0, "esp.vldhbc.16.incp") \
    F(0x4001423b, 0, 0, "esp.ld.qacc.h.h.128.ip") \
    F(0x6001423b, 0, 0, "esp.ld.qacc.h.l.128.ip") \
    F(0x0001423b, 0, 0, "esp.ld.qacc.l.h.128.ip") \
    F(0x2001423b, 0, 0, "esp.ld.qacc.l.l.128.ip") \
    F(0x2001453b, 0, 0, "esp.ld.ua.state.ip") \
    F(0x0189205f, 0, 1, "esp.ldxq.32") \
    F(0xc001423b, 1, 0, "esp.st.qacc.h.h.128.ip") \
    F(0xe001423b, 1, 0, "esp.st.qacc.h.l.128.ip") \
    F(0x8001423b, 1, 0, "esp.st.qacc.l.h.128.ip") \
    F(0xa001423b, 1, 0, "esp.st.qacc.l.l.128.ip") \
    F(0xa001453b, 1, 0, "esp.st.ua.state.ip") \
    F(0x8189205f, 1, 1, "esp.stxq.32") \
    F(0x0201223b, 0, 0, "esp.vld.128.ip") \
    F(0x8231405f, 0, 0, "esp.vld.128.xp") \
    F(0x4401223b, 0, 0, "esp.vld.h.64.ip") \
    F(0x8c31405f, 0, 0, "esp.vld.h.64.xp") \
    F(0x0401223b, 0, 0, "esp.vld.l.64.ip") \
    F(0x8431405f, 0, 0, "esp.vld.l.64.xp") \
    F(0x8201223b, 1, 0, "esp.vst.128.ip") \
    F(0x9231405f, 1, 0, "esp.vst.128.xp") \
    F(0xc401223b, 1, 0, "esp.vst.h.64.ip") \
    F(0x9c31405f, 1, 0, "esp.vst.h.64.xp") \
    F(0x8401223b, 1, 0, "esp.vst.l.64.ip") \
    F(0x9431405f, 1, 0, "esp.vst.l.64.xp") \
    F(0x1109233b, 0, 0, "esp.src.q.ld.ip") \
    F(0x1139003b, 0, 0, "esp.src.q.ld.xp") \
    F(0x1109405b, 1, 0, "esp.srcq.128.st.incp") \
    F(0xa00145bb, 1, 0, "esp.st.s.xacc.ip") \
    F(0x200145bb, 1, 0, "esp.st.u.xacc.ip")

// li a4, 3; esp.lp.count 0, a4: a hardware loop's register.
#define VEC_LOOP ".word 0x00300713\n" ".word 0x0007202b\n"
