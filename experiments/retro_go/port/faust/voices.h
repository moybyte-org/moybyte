// SPDX-License-Identifier: GPL-2.0-or-later
// Partly Supafaust's, Copyright Mednafen Team.
//
// The sound chips run late (after Supafaust's dsp.inc and apu.cpp, which
// includes this). The sound CPU only counts its cycles; the timers catch up
// when it reads or writes something of theirs, the DSP when it reads what that
// writes, when a log is full, and at a frame's end. What the DSP owes is then
// nearly all whole samples, and those it makes a voice at a time.
//
// What the sound CPU writes while the DSP is behind is logged with its cycle:
// the registers with their new value, memory with its old one, since both read
// that. Catching up, each write is made at the sample that first sees it, the
// memory's having been taken back; what the DSP reads nowhere is forgotten.

// Given: the cycles handed to the sound CPU so far (spc700.inc).
static uint32 DspAt, TimersAt;  // those the DSP and the timers have done

enum : unsigned { LOG = 256, BLOCK = 64 };
static struct { uint32 at; uint16 where; uint8 other, when, num; } Log[LOG];
static unsigned Logged;

// Pages a read looks at twice: the boot ROM's, and those of an echo buffer the
// DSP writes. And all of the echo's, which the DSP reads whatever it writes.
static uint8 EchoPage[256];
static uint16 EchoFrom;
static uint32 EchoSize;
static bool EchoMoves;          // the registers have another buffer than the DSP

static void MarkPages()
{
 const bool writes = !HGS.EchoWriteDisable || !(Regs[GRA_FLG] & 0x20);
 const unsigned base[3] = { HGS.EchoBase, HGS.Latch_ESA * 256u, Regs[GRA_ESA] * 256u };
 const unsigned size[4] = { HGS.EchoOffset + 4u, HGS.EchoBound, (HGS.Latch_EDL & 0xFu) << 11, (Regs[GRA_EDL] & 0xFu) << 11 };
 EchoSize = 4;
 for(unsigned s : size) if(s > EchoSize) EchoSize = s;
 memset(EchoPage, 0, sizeof(EchoPage));
 for(unsigned b : base)
  for(unsigned p = 0; p < (EchoSize + 255) >> 8; p++) EchoPage[(uint8)((b >> 8) + p)] = 1;
 if(writes) memcpy(Twice, EchoPage, sizeof(Twice));
 else memset(Twice, 0, sizeof(Twice));
 if(Control & 0x80) Twice[0xff] = 1;
 Twice[0] |= 2;                 // the registers' page
 SPC_CPU.Remap();
 EchoFrom = base[0];
 EchoMoves = base[0] != base[2] || base[1] != base[2] || (size[1] != size[3] && HGS.EchoOffset) || size[2] != size[3]
             || !HGS.EchoWriteDisable != !(Regs[GRA_FLG] & 0x20);
}

static void Ticks(unsigned which, unsigned n)
{
 if(!n || !(Control & (1U << which))) return;
 const unsigned period = TTARGET[which] ? TTARGET[which] : 256;
 unsigned left = (uint8)(TTARGET[which] - TCOUNT[which]);
 if(!left) left = 256;
 if(n < left) { TCOUNT[which] += n; return; }
 n -= left;
 TOUT[which] = (TOUT[which] + 1 + n / period) & 0xF;
 TCOUNT[which] = n % period;
}

static void TimersRun(uint32 now)
{
 const uint32 from = TimersAt & 31, to = from + (now - TimersAt);
 TimersAt = now;
 Ticks(2, ((to + 15) >> 4) - ((from + 15) >> 4));
 const unsigned n = ((to + 31) >> 5) - ((from + 31) >> 5);
 if(n < T01PreDiv) { T01PreDiv -= n; return; }
 const unsigned k = 1 + ((n - T01PreDiv) >> 2);
 T01PreDiv += 4 * k - n;
 Ticks(0, k);
 Ticks(1, k);
}

// How long timers read empty at `now` stay so.
static uint32 TimersEmptyFor(const uint32 now, const unsigned which)
{
 uint32 most = ~0U;
 TimersRun(now);
 for(unsigned t = 0; t < 3; t++)
 {
  if(!(which & Control & (1U << t))) continue;
  const uint32 ticks = (uint8)(TTARGET[t] - TCOUNT[t] - 1);
  const uint32 n = t == 2 ? (-now & 15) + 16 * ticks : (-now & 31) + 32 * (T01PreDiv - 1) + 128 * ticks;
  if(TOUT[t]) return 0;
  if(n < most) most = n;
 }
 return most;
}

// ---- Whole samples ----
//
// A sample here is from the DSP's cycle 26 to the next 26: the one place where
// voices 1 to 7 have nothing under way, and voice 0 only what it reads first.
// Of a register written in it the DSP sees the one value or the other (the
// cycles of a sample, below), so the latches are the registers' from its start.

static uint16 Rates[BLOCK];                     // the rate counter at each sample
static int16 Noise[BLOCK];
static int16 Made[BLOCK];                       // a voice's samples, and until it has made its own the voice before's
static int32 Sums[2][BLOCK], EchoSums[2][BLOCK];        // left and right
static int16 Echo[2][8 + BLOCK];                // the echo as it was read

static INLINE int32 Clamp16(int32 v)
{
#ifdef __XTENSA__
 __asm__("clamps %0, %1, 15" : "=a"(v) : "a"(v));
 return v;
#else
 return v < -32768 ? -32768 : v > 32767 ? 32767 : v;
#endif
}

static INLINE int32 Clamp15(int32 v)
{
#ifdef __XTENSA__
 __asm__("clamps %0, %1, 14" : "=a"(v) : "a"(v));
 return v;
#else
 return v < -16384 ? -16384 : v > 16383 ? 16383 : v;
#endif
}

static INLINE void Decode(DSP_Voice* v)
{
 const unsigned filter = (v->BRR_Header >> 2) & 0x3;
 unsigned shift = (v->BRR_Header >> 4) & 0xF;
 uint32 brrd = (v->BRR_Data[0] << 8) | v->BRR_Data[1];
 int16* const out = &v->RB[v->RB_Pos];
 int32 older = out[10], old = out[11];

 if(shift > 12)
 {
  brrd &= 0x8888;
  brrd |= brrd >> 1;
  brrd |= brrd >> 2;
  shift = 12;
 }
 const int32 w0 = weights[filter][0], w1 = weights[filter][1];
 brrd <<= 16;
 for(unsigned i = 0; i < 4; i++)
 {
  int32 s = ((int32)(brrd & 0xF0000000) >> (16 - shift)) >> 13;
  brrd <<= 4;
  if(filter) s = Clamp16(s + ((older * w0) >> 6) + ((old * w1) >> 6));
  s = sign_15_to_s16(s);
  out[i] = out[12 + i] = s;
  older = old;
  old = s;
 }
 v->RB_Pos = v->RB_Pos == 8 ? 0 : v->RB_Pos + 4;
}

// An envelope, and the rate it waits on. `fresh` is that it has to be worked
// out at the next sample whatever the rate counter says.
struct Envelope
{
 int32 level;
 uint32 mask, compare;
 uint8 phase, adsr1, adsr2, gain;
 bool bending, fresh;

 INLINE bool Waits(unsigned rate) const { return !fresh && (rate & mask) != compare; }
 INLINE void Release()
 {
  level -= 8;
  bending = (level & 0x7FF) < 0x600;
  if(level < 0) level = 0;
 }
 void Step(unsigned rate);
};

// Nothing changes from here to the rate's next tick, once this has been made
// with neither a tick nor a new phase.
NO_INLINE void Envelope::Step(const unsigned counter)
{
 unsigned rate = 0;
 int32 delta = 0, env = level, sustain;
 const uint8 was = phase;

 if(adsr1 & 0x80)
 {
  sustain = adsr2 >> 5;
  if(phase == ADSR_PHASE_ATTACK)
  {
   rate = ((adsr1 & 0xF) << 1) + 1;
   delta = rate == 0x1F ? 1024 : 32;
  }
  else
  {
   rate = phase == ADSR_PHASE_DECAY ? ((adsr1 >> 3) & 0xE) | 0x10 : adsr2 & 0x1F;
   delta = ~((level - 1) >> 8);
  }
 }
 else
 {
  sustain = gain >> 5;
  if(gain & 0x80)
  {
   rate = gain & 0x1F;
   switch((gain >> 5) & 0x3)
   {
    case 0: delta = -32; break;
    case 1: delta = ~((level - 1) >> 8); break;
    case 2: delta = 32; break;
    case 3: delta = bending ? 32 : 8; break;
   }
  }
  else env = (gain & 0x7F) << 4;
 }
 mask = RateMasks[rate];
 compare = RateCompares[rate];
 const bool tick = (counter & mask) == compare;
 if(tick) env += delta;
 if(phase == ADSR_PHASE_DECAY && (env >> 8) == sustain) phase = ADSR_PHASE_SUSTAIN;
 if(phase == ADSR_PHASE_ATTACK && env > 0x7FF) phase = ADSR_PHASE_DECAY;
 fresh = tick || phase != was;
 bending = (env & 0x7FF) < 0x600;
 level = env < 0 ? 0 : env > 0x7FF ? 0x7FF : env;
}

static int16 Imp[256][4];       // the four weights of each step between two samples

static void VoicesInit()
{
 for(unsigned i = 0; i < 256; i++)
 {
  Imp[i][0] = ResampHalfImp[255 - i];
  Imp[i][1] = ResampHalfImp[511 - i];
  Imp[i][2] = ResampHalfImp[256 + i];
  Imp[i][3] = ResampHalfImp[i];
 }
}

// What a voice plays at `at`, of the samples it has decoded.
static INLINE int32 Between(const int16* const rb, const unsigned at)
{
 const int16* const rbp = &rb[at >> 12];
 const int16* const imp = Imp[(at >> 4) & 0xFF];
 int32 s = ((rbp[0] * imp[0]) >> 11) + ((rbp[1] * imp[1]) >> 11) + ((rbp[2] * imp[2]) >> 11);
 s = sign_15_to_s16(s) + ((rbp[3] * imp[3]) >> 11);
 return Clamp15(s);
}

static INLINE void Block(DSP_Voice* v)
{
 v->BRR_Header = APURAM[v->BRR_Addr];
 v->BRR_Data[0] = APURAM[(uint16)(v->BRR_Addr + 1 + v->BRR_Offs)];
}

static void Jump(DSP_Voice* v, const unsigned entry)
{
 const uint32 dir = (HGS.Latch_DIR << 8) + (v->Latch_SRCN << 2) + entry;
 v->BRR_Addr = APURAM[dir & 0xFFFF] | APURAM[(dir + 1) & 0xFFFF] << 8;
 v->BRR_Offs = 0;
}

// Four more samples; true: the last of what it plays, or of its loop.
static bool More(DSP_Voice* v)
{
 v->BRR_Data[1] = APURAM[(uint16)(v->BRR_Addr + 2 + v->BRR_Offs)];
 v->BRR_Offs = (v->BRR_Offs + 2) & 0x6;
 Decode(v);
 if(v->BRR_Offs) return false;
 v->BRR_Addr += 9;
 return v->LoopReload = v->BRR_Header & 0x01;
}

// A voice with nothing but its envelope's rate and the end of what it has
// decoded to look out for: from sample i to the one its rate ticks at, that
// too, or to where that is over.
struct Steady { unsigned i, at; bool ended; };
static MDFN_HOT NO_INLINE void Play(DSP_Voice* const v, Steady& run, const unsigned n, const bool more, const unsigned pitch,
                                    const int32 level, const uint32 mask, const uint32 compare)
{
 unsigned at = run.at;
 const int16* rb = &v->RB[v->RB_Pos];
 int16* out = &Made[run.i];
 int16* const end = &Made[n];
 const uint16* rate = &Rates[run.i];

 for(;;)
 {
  *out++ = ((Between(rb, at) * level) >> 10) & ~1;
  const uint32 now = *rate++;
  if(MDFN_UNLIKELY(at & 0x4000))
  {
   at &= 0x3FFF;
   run.ended |= More(v);
   if(out != end || more)
   {
    if(v->LoopReload) { Jump(v, 2); v->LoopReload = false; }
    Block(v);
   }
   rb = &v->RB[v->RB_Pos];
   at += pitch;
   if((now & mask) == compare || out == end || (v->BRR_Header & 0x3) == 0x01) break;
   continue;
  }
  at += pitch;
  if((now & mask) == compare || out == end) break;
 }
 run.i = out - Made;
 run.at = at;
}

// Whether the voices so far have the same in the echo as in the sound, or
// nothing there; or it has its own sums.
enum : uint8 { NOTHING, ALIKE, NO_ECHO, APART };
static uint8 Echoed;
static bool EchoKept;           // it goes to memory; else its last sample is enough

static INLINE void Add(int32* sum, const int16* in, const int16* const end, const int32 left, const int32 right)
{
 enum { RIGHT = &EchoSums[1][0] - &EchoSums[0][0] };
 for(; in != end; in++, sum++)
 {
  const int32 s = *in, l = sum[0] + ((s * left) >> 7), r = sum[RIGHT] + ((s * right) >> 7);
  sum[0] = Clamp16(l);
  sum[RIGHT] = Clamp16(r);
 }
}

static MDFN_HOT NO_INLINE void Mix(const unsigned from, const unsigned to, const unsigned n, const bool echoes, const int32 left, const int32 right)
{
 if(Echoed == NOTHING) Echoed = echoes ? ALIKE : NO_ECHO;
 else if(Echoed != APART && (Echoed == ALIKE) != echoes)
 {
  for(unsigned lr = 0; lr < 2; lr++)
   if(Echoed == ALIKE) memcpy(EchoSums[lr], Sums[lr], n * sizeof(int32));
   else memset(EchoSums[lr], 0, n * sizeof(int32));
  Echoed = APART;
 }
 Add(&Sums[0][from], &Made[from], &Made[to], left, right);
 if(Echoed == APART && echoes)
 {
  const unsigned first = EchoKept || from >= n - 1 ? from : n - 1;
  if(first < to) Add(&EchoSums[0][first], &Made[first], &Made[to], left, right);
 }
}

// One voice from sample i to n of the block's `all`. `odd` is that a key is
// pressed or let go in it, and it is then of one sample.
static MDFN_HOT void Voice(const unsigned num, unsigned i, const unsigned n, const unsigned all, const bool odd)
{
 const unsigned start = i;
 DSP_Voice* const v = &Voices[num];
 const uint8* const reg = &Regs[num << 4];
 const unsigned bit = 1U << num;
 const unsigned base = reg[VRO_PITCHL] | (reg[VRO_PITCHH] & 0x3F) << 8;
 const bool bent = HGS.Latch_PMON & bit & ~1U, noisy = HGS.Latch_NON & bit, follows = HGS.Latch_PMON & bit << 1;
 const bool reset = Regs[GRA_FLG] & 0x80;
 const bool pressed = odd && (HGS.Latch_IKON & bit), off = reset || (HGS.Latch_KOFF & bit);

 Envelope e = { v->ADSRLevel, 0, 0, v->ADSRPhase, v->Latch_ADSR1, reg[VRO_ADSR2], reg[VRO_GAIN], v->ADSRBentFastNext, true };
 unsigned at = v->Phase, fill = v->RB_In, pitch = v->Pitch;
 bool ended = false;

 auto fetch = [&]() __attribute__((always_inline))
 {
  if(num != 1 || i != start) v->Latch_SRCN = reg[VRO_SRCN];
  if(v->StartReload) { Jump(v, 0); v->StartReload = false; }
  else if(v->LoopReload) { Jump(v, 2); v->LoopReload = false; }
  if(e.adsr1 != reg[VRO_ADSR1]) { e.adsr1 = reg[VRO_ADSR1]; e.fresh = true; }
  pitch = base;
  if(bent) pitch += ((Made[i] >> 5) * (int32)pitch) >> 10;
  Block(v);
 };
 if(num) fetch();
 v->Latch_SRCN = reg[VRO_SRCN];         // what voice 1 has from its second sample on

 // As the chip goes about it: while a key's press is under way, and for the
 // sample voice 0 has read the registers for.
 while(i < n && (odd || fill != 12 || (!num && i == start)))
 {
  const int32 sample = e.level ? (((noisy ? Noise[i] : Between(&v->RB[v->RB_Pos], at)) * e.level) >> 10) & ~1 : 0;
  if((v->BRR_Header & 0x3) == 0x01) { e.level = 0; e.phase = ADSR_PHASE_RELEASE; }
  if(pressed)
  {
   if(!HGS.KPollCycle) { e.phase = ADSR_PHASE_ATTACK; e.level = 0; e.bending = true; }
  }
  else
  {
   if((fill & 0xF) == 12)
   {
    if(e.phase == ADSR_PHASE_RELEASE) e.Release();
    else if(!e.Waits(Rates[i])) e.Step(Rates[i]);
   }
   if(off)
   {
    e.phase = ADSR_PHASE_RELEASE;
    if(reset) e.level = 0;
   }
  }
  Made[i] = sample;

  const bool full = fill == 12;
  if(at & 0x4000) { at &= 0x3FFF; fill -= 4; }
  if(fill == 28) fill = 12;
  if(fill != 12)
  {
   ended |= More(v);
   fill += 4;
  }
  if(pressed)
  {
   if(!HGS.KPollCycle)
   {
    at = 0;
    v->RB_Pos = 0;
    fill = 12;
    v->StartReload = true;
    v->LoopReload = ended = false;
   }
   else fill = 16;
  }
  else if(full && fill == 12)
  {
   at += pitch;
   if(at > 0x7FFF) at = 0x7FFF;
  }
  if(++i < n || !num) fetch();
 }

 // On through what it plays: nothing but a decoded block's end, the
 // envelope's rate and the voice before change anything.
 auto step = [&]() __attribute__((always_inline))
 {
  if(at & 0x4000)
  {
   at &= 0x3FFF;
   ended |= More(v);
   if(i + 1 < n || !num)
   {
    if(v->LoopReload) { Jump(v, 2); v->LoopReload = false; }
    Block(v);
   }
  }
  at += pitch;
  if(at > 0x7FFF) at = 0x7FFF;
  i++;
  if(bent && i < n) pitch = base + (((Made[i] >> 5) * (int32)base) >> 10);
 };
 const bool steady = !(bent | noisy | off);
 while(i < n && (e.level || e.phase != ADSR_PHASE_RELEASE))
 {
  const bool last = (v->BRR_Header & 0x3) == 0x01;
  if(MDFN_LIKELY(steady && !last && e.phase != ADSR_PHASE_RELEASE))
  {
   Steady run = { i, at, false };
   Play(v, run, n, !num, pitch, e.level, e.fresh ? 0 : e.mask, e.fresh ? 0 : e.compare);
   i = run.i;
   at = run.at;
   ended |= run.ended;
   if(e.fresh || !e.Waits(Rates[i - 1])) e.Step(Rates[i - 1]);
   continue;
  }
  const int32 sample = (((noisy ? Noise[i] : Between(&v->RB[v->RB_Pos], at)) * e.level) >> 10) & ~1;
  if(last) { e.level = 0; e.phase = ADSR_PHASE_RELEASE; }
  if(e.phase == ADSR_PHASE_RELEASE) e.Release();
  else if(MDFN_UNLIKELY(!e.Waits(Rates[i]))) e.Step(Rates[i]);
  if(off)
  {
   e.phase = ADSR_PHASE_RELEASE;
   if(reset) e.level = 0;
  }
  Made[i] = sample;
  step();
 }
 const unsigned heard = i;
 if(i < n)
 {
  // Silent from here on
  e.bending = false;
  while(i < n) step();
  if(follows) memset(&Made[heard], 0, (n - heard) * sizeof(int16));
 }
 if(heard != start) Mix(start, heard, all, HGS.Latch_EON & bit, (int8)reg[VRO_VOLL], (int8)reg[VRO_VOLR]);
 const int32 sample = heard == n ? Made[n - 1] : 0;

 if(pressed && !HGS.KPollCycle) Regs[GRA_ENDX] &= ~bit;
 else if(ended) Regs[GRA_ENDX] |= bit;
 HGS.Pending_ENDX = Regs[GRA_ENDX];
 v->Pending_OUTX = Regs[num << 4 | VRO_OUTX] = sample >> 8;
 v->Pending_ENVX = Regs[num << 4 | VRO_ENVX] = e.level >> 4;
 v->CurSample = sample;
 v->ADSRLevel = e.level;
 v->ADSRPhase = e.phase;
 v->ADSRBentFastNext = e.bending;
 v->Phase = at;
 v->RB_In = fill;
 v->Latch_SRCN = reg[VRO_SRCN];
 v->Latch_ADSR1 = e.adsr1;
 v->Pitch = pitch;
}

static INLINE int32 Fir(const int16* in, const int8* c)
{
 int32 a = 0;
 for(unsigned i = 0; i < 7; i++) a += (c[i] * in[i]) >> 7;
 return Clamp16((int16)a + ((c[7] * in[7]) >> 7)) & ~1;
}

static MDFN_HOT void Part(unsigned num, unsigned n, bool odd);

static MDFN_HOT NO_INLINE void Samples(const unsigned n, const bool odd)
{
 // What the first cycles latch
 HGS.Latch_PMON = Regs[GRA_PMON];
 HGS.Latch_NON = Regs[GRA_NON];
 HGS.Latch_EON = Regs[GRA_EON];
 HGS.Latch_DIR = Regs[GRA_DIR];
 HGS.Latch_EDL = Regs[GRA_EDL];
 HGS.Latch_ESA = Regs[GRA_ESA];
 HGS.EchoWriteDisable = Regs[GRA_FLG] & 0x20;
 if(HGS.KPollCycle)
 {
  HGS.IKON &= ~HGS.Latch_IKON;
  HGS.Latch_KOFF = Regs[GRA_KOFF];
  HGS.Latch_IKON = HGS.IKON;
 }
 HGS.KPollCycle ^= n & 1;
 for(unsigned i = 0; i < n; i++)
 {
  ClockRC();
  if(CheckRC(Regs[GRA_FLG] & 0x1F))
   HGS.NoiseVal = (HGS.NoiseVal >> 1) | (((HGS.NoiseVal << 14) ^ (HGS.NoiseVal << 13)) & 0x4000);
  Rates[i] = HGS.RateCounter;
  Noise[i] = sign_15_to_s16(HGS.NoiseVal);
 }
 EchoKept = !HGS.EchoWriteDisable;
 Echoed = NOTHING;
 memset(Sums[0], 0, n * sizeof(int32));
 memset(Sums[1], 0, n * sizeof(int32));

 // One sample goes in the chip's order, its echo's writes before its voices'
 // reads; in more, no voice reads where the echo writes.
 int32 accum[2] = { HGS.Accum[0], HGS.Accum[1] }, echo[2] = { HGS.EchoAccum[0], HGS.EchoAccum[1] };
 int8 fir[8];
 for(unsigned i = 0; i < 8; i++) fir[i] = HGS.Latch_FIR[i] = Regs[i << 4 | GRA_FIR0];
 const int32 evoll = (int8)Regs[GRA_EVOLL], evolr = (int8)Regs[GRA_EVOLR], efb = (int8)Regs[GRA_EFB];
 const bool hear = evoll | evolr | (EchoKept ? efb : 0);

 // What a sample starts with: the one before goes out, and its echo to memory.
 auto out = [&]() __attribute__((always_inline))
 {
  int32 l = 0, r = 0;
  const int32 firl = HGS.EchoFIROut[0], firr = HGS.EchoFIROut[1];
  if(!(Regs[GRA_FLG] & 0x40))
  {
   l = Clamp16((accum[0] * (int8)Regs[GRA_MVOLL]) >> 7);
   r = Clamp16((accum[1] * (int8)Regs[GRA_MVOLR]) >> 7);
   if(hear)
   {
    l = Clamp16(l + Clamp16((firl * evoll) >> 7));
    r = Clamp16(r + Clamp16((firr * evolr) >> 7));
   }
  }
  OutputL = l;
  (&ResampBuf[0].BufPudding()->f)[OutputBufPos] = (int32)((uint32)l << 8);
  (&ResampBuf[1].BufPudding()->f)[OutputBufPos] = (int32)((uint32)r << 8);
  OutputBufPos = (OutputBufPos + 1) & 1023;

  if(EchoKept)
  {
   uint8* const to = &APURAM[(uint16)(HGS.EchoBase + HGS.EchoOffset)];
   l = echo[0];
   r = echo[1];
   if(efb)
   {
    l = Clamp16(l + Clamp16((firl * efb) >> 7));
    r = Clamp16(r + Clamp16((firr * efb) >> 7));
   }
   MDFN_en16lsb<false>(to, l & ~1);
   MDFN_en16lsb<false>(to + 2, r & ~1);
  }
  HGS.EchoBase = Regs[GRA_ESA] << 8;
  if(!HGS.EchoOffset) HGS.EchoBound = (Regs[GRA_EDL] & 0xF) << 11;
  HGS.EchoOffset += 4;
  if(HGS.EchoOffset >= HGS.EchoBound) HGS.EchoOffset = 0;
 };
 if(n == 1) out();
 for(unsigned num = 0; num < 8; num++)
  Part(num, n, odd);

 static const int32 none[BLOCK] = { 0 };
 const int32* const echol = Echoed == APART ? EchoSums[0] : Echoed == ALIKE ? Sums[0] : none;
 const int32* const echor = Echoed == APART ? EchoSums[1] : Echoed == ALIKE ? Sums[1] : none;
 int16* const inl = Echo[0];
 int16* const inr = Echo[1];
 for(unsigned i = 0; i < 8; i++)
 {
  inl[i] = HGS.EchoFIRBuf[0][(HGS.EchoFIRBufPos + i) & 7];
  inr[i] = HGS.EchoFIRBuf[1][(HGS.EchoFIRBufPos + i) & 7];
 }
 for(unsigned i = 0; i < n; i++)
 {
  if(n > 1) out();
  accum[0] = Sums[0][i];
  accum[1] = Sums[1][i];
  echo[0] = echol[i];
  echo[1] = echor[i];
  if(!hear && i + 8 < n) continue;      // only the last are kept
  const uint8* const from = &APURAM[(uint16)(HGS.EchoBase + HGS.EchoOffset)];
  inl[8 + i] = (int16)MDFN_de16lsb<false>(from) & ~1;
  inr[8 + i] = (int16)MDFN_de16lsb<false>(from + 2) & ~1;
  if(!hear && i + 1 != n) continue;
  HGS.EchoFIROut[0] = Fir(&inl[1 + i], fir);
  HGS.EchoFIROut[1] = Fir(&inr[1 + i], fir);
 }
 HGS.Accum[0] = accum[0]; HGS.Accum[1] = accum[1];
 HGS.EchoAccum[0] = echo[0]; HGS.EchoAccum[1] = echo[1];
 for(unsigned lr = 0; lr < 2; lr++)
  for(unsigned i = 0; i < 8; i++) HGS.EchoFIRBuf[lr][(HGS.EchoFIRBufPos + n + i) & 7] = Echo[lr][n + i];
 HGS.EchoFIRBufPos = (HGS.EchoFIRBufPos + n) & 7;
}

// ---- Catching up: the cycles of a sample ----
//
// What the sound CPU writes takes effect at a cycle, but the DSP reads each
// register, and a voice its memory, at one or two cycles of a sample: from
// there on a write is as good as one at the next sample's start, and before it
// as one at this one's. So writes wait in the logs, and whole samples lie
// between nearly all of them.

enum : uint8 { EXACT, NOW, NEXT, UNSEEN };      // the sample a write belongs to
static INLINE unsigned OrderOf(uint32 at) { return (at - 26) & 31; }

// Where in a sample a voice does what (dsp.inc's V1 to V9, DSP_Cycle).
static INLINE unsigned V1At(unsigned k) { return k > 1 ? 3 * k - 1 : 23 + 3 * k; }
static INLINE unsigned V2At(unsigned k) { return k ? 3 + 3 * k : 27; }
static INLINE unsigned V4At(unsigned k) { return 5 + 3 * k; }
static INLINE unsigned V7At(unsigned k) { return 8 + 3 * k; }

// Where the DSP reads each register; or not at one place, and it is brought up
// to a write of those.
enum : uint8 { NOT_ONE = 0xFF };
static uint8 ReadOrder[0x80];
static uint8 Shown[0x80];       // the registers as the sound CPU wrote them

enum : unsigned { WROTE = 64 };
static struct { uint32 at; uint8 reg, val; } Wrote[WROTE];
static unsigned Writes;

static void OrdersInit()
{
 static const uint8 globals[8] = { 0, 1, 0, 1, 4, 4, NOT_ONE, 31 };        // MVOL, EVOL, KON, KOFF, FLG, ENDX
 static const uint8 others[8] = { 0, 31, 1, 2, 2, 2, NOT_ONE, NOT_ONE };   // EFB, PMON, NON, EON, DIR, ESA, EDL
 static const uint8 firs[8] = { 28, 29, 29, 30, 30, 30, 31, 31 };
 memset(ReadOrder, 31, sizeof(ReadOrder));
 for(unsigned k = 0; k < 8; k++)
 {
  uint8* const r = &ReadOrder[k << 4];
  r[VRO_VOLL] = V4At(k);
  r[VRO_VOLR] = V4At(k) + 1;
  r[VRO_PITCHL] = V2At(k);
  r[VRO_PITCHH] = V2At(k) + 1;
  r[VRO_SRCN] = V1At(k);
  r[VRO_ADSR1] = V2At(k);
  r[VRO_ADSR2] = r[VRO_GAIN] = k ? V2At(k) + 1 : 4;
  r[VRO_ENVX] = r[VRO_OUTX] = NOT_ONE;
  r[GRA_MVOLL] = globals[k];
  r[GRA_EFB] = others[k];
  r[GRA_FIR0] = firs[k];
 }
}

// What the voices may read, and how far each gets.
struct Range { uint16 from, size; uint8 num; bool entry, sure; };       // sure: whatever ends it is allowed for
enum : unsigned { REACH = 176, ENTRY = 40 };
static Range Reach[REACH];
static unsigned Reaches;
static struct { uint16 at; uint8 num; } Entry[ENTRY];   // the directory's entries of it
static unsigned Entries;
static struct { uint32 phase, pitch; uint16 size, before; uint8 more, offs; } Pace[8];   // before: the bytes read before it jumps

// The bytes from where a voice is that it may read in n samples: the fours of
// samples it decodes at the most, and so the blocks.
static INLINE unsigned Reading(unsigned num, unsigned n)
{
 const unsigned fours = ((Pace[num].phase + n * Pace[num].pitch) >> 14) + Pace[num].more;
 return fours ? 9 * ((Pace[num].offs + fours) / 4 + 1) : 2 + 2 * Pace[num].offs;
}

// The blocks a voice plays on through before one that ends what it plays, of
// the first `size` bytes; or all.
static INLINE unsigned Through(const DSP_Voice* v, unsigned size)
{
 unsigned at = 0;
 while(at < size && !(APURAM[(uint16)(v->BRR_Addr + at)] & 1)) at += 9;
 return at;
}

// False: more than there is room for. `doubt`: the voices whose blocks may have
// been others.
static SMALL NO_INLINE bool Reached(unsigned n, unsigned doubt)
{
 unsigned bent = HGS.Latch_PMON | Regs[GRA_PMON], keyed = HGS.IKON | HGS.Latch_IKON, dirs = 1;
 uint8 dir[4] = { HGS.Latch_DIR }, high[8], low = 0, more = 0;
 auto add = [](uint8* list, unsigned& have, uint8 v) { for(unsigned i = 0; i < have; i++) if(list[i] == v) return true;
                                                       if(have == 4) return false;
                                                       list[have++] = v; return true; };
 if(!add(dir, dirs, Regs[GRA_DIR])) return false;
 for(unsigned num = 0; num < 8; num++) high[num] = Regs[num << 4 | VRO_PITCHH] & 0x3F;
 for(unsigned i = 0; i < Writes; i++)
 {
  const unsigned reg = Wrote[i].reg, num = reg >> 4;
  const uint8 val = Wrote[i].val;
  if(reg == GRA_PMON) bent |= val;
  else if(reg == GRA_KON) keyed |= val;
  else if(reg == GRA_DIR) { if(!add(dir, dirs, val)) return false; }
  else if((reg & 0xF) == VRO_PITCHL) low |= 1U << num;
  else if((reg & 0xF) == VRO_PITCHH) { if((val & 0x3F) > high[num]) high[num] = val & 0x3F; }
  else if((reg & 0xF) == VRO_SRCN) more |= 1U << num;
 }
 Reaches = Entries = 0;
 for(unsigned num = 0; num < 8; num++)
 {
  const DSP_Voice* const v = &Voices[num];
  const uint8* const reg = &Regs[num << 4];
  unsigned pitch = high[num] << 8 | ((low >> num & 1) ? 0xFF : reg[VRO_PITCHL]);
  if(v->Pitch > pitch) pitch = v->Pitch;
  if(bent >> num & 1) pitch *= 2;
  if(pitch > 0x4000) pitch = 0x4000;
  const bool starts = v->StartReload || (keyed >> num & 1);
  Pace[num] = { v->Phase, pitch, 0, 0, (uint8)(v->RB_In != 12 || starts ? 4 : 0), (uint8)(v->BRR_Offs >> 1) };
  const uint16 size = Pace[num].size = Reading(num, n);
  if(Reaches > REACH - 16 * 3 - 1) return false;
  const unsigned before = starts || v->LoopReload || (doubt >> num & 1) ? 0 : Through(v, size) + 9;
  const bool ends = before < size;
  Reach[Reaches++] = { v->BRR_Addr, size, (uint8)num, false, ends };
  if(!ends) continue;
  Pace[num].before = before;
  const uint16 left = size - before;
  uint8 src[4] = { v->Latch_SRCN };
  unsigned srcs = 1;
  add(src, srcs, reg[VRO_SRCN]);
  if(more >> num & 1)
   for(unsigned i = 0; i < Writes; i++)
    if(Wrote[i].reg == (num << 4 | VRO_SRCN) && !add(src, srcs, Wrote[i].val)) return false;
  if(Entries + dirs * srcs > ENTRY) return false;
  for(unsigned d = 0; d < dirs; d++)
   for(unsigned s = 0; s < srcs; s++)
   {
    const uint16 at = (dir[d] << 8) + (src[s] << 2);
    Reach[Reaches++] = { at, 4, (uint8)num, true, true };
    Entry[Entries++] = { at, (uint8)num };
    for(unsigned k = starts ? 0 : 2; k < 4; k += 2)
     Reach[Reaches++] = { (uint16)(APURAM[(uint16)(at + k)] | APURAM[(uint16)(at + k + 1)] << 8), left, (uint8)num, false, true };
   }
 }
 return true;
}

// Whether a voice may read where the echo is written.
static bool Crosses()
{
 for(unsigned r = 0; r < Reaches; r++)
  for(unsigned p = Reach[r].from >> 8, last = (Reach[r].from + Reach[r].size - 1) >> 8; p <= last; p++)
   if(Twice[(uint8)p] & 1) return true;
 return false;
}

// The log's first `ends` writes less those the DSP cannot tell from their
// having been there all along, and all after them, each with its sample and
// whose it is; false: too many for that. Where a voice's blocks' first bytes
// are among them, that goes to `doubt`, and the log stays.
static SMALL NO_INLINE bool Sift(unsigned& ends, unsigned& doubt)
{
 const unsigned was = doubt;
 // An entry of the directory that was written has led elsewhere before.
 for(unsigned e = 0; e < Entries; e++)
 {
  const uint16 from = Entry[e].at;
  uint8 b[4];
  bool was = false;
  for(unsigned k = 0; k < e; k++) was |= Entry[k].at == from && Entry[k].num == Entry[e].num;
  if(was) continue;
  for(unsigned k = 0; k < 4; k++) b[k] = APURAM[(uint16)(from + k)];
  for(unsigned i = Logged; i--; )
  {
   const unsigned k = (uint16)(Log[i].where - from);
   if(MDFN_LIKELY(k >= 4)) continue;
   if(Reaches == REACH) return false;
   b[k] = Log[i].other;
   Reach[Reaches++] = { (uint16)(b[k & 2] | b[k | 1] << 8), (uint16)(Pace[Entry[e].num].size - Pace[Entry[e].num].before), Entry[e].num, false, true };
  }
 }
 // The 64 bytes round each that is read, a bit each
 uint8 near[128];
 memset(near, 0, sizeof(near));
 for(unsigned r = 0; r < Reaches; r++)
  for(unsigned p = Reach[r].from >> 6, last = (Reach[r].from + Reach[r].size - 1) >> 6; p <= last; p++) near[p >> 3 & 127] |= 1U << (p & 7);
 uint8 kept[LOG];
 unsigned n = 0, head = 0;
 for(unsigned i = 0; i < Logged; i++)
 {
  const uint16 at = Log[i].where;
  const bool read = near[at >> 9] >> (at >> 6 & 7) & 1, goes = i < ends;
  if(MDFN_LIKELY(!(read | EchoPage[at >> 8]) && goes)) continue;
  const unsigned order = OrderOf(Log[i].at), within = ((Log[i].at - DspAt) >> 5) + 2;
  unsigned whose = 0, reads = 0;       // who read it before, and who does at all
  bool now = true, next = true;
  if(EchoPage[at >> 8] && (EchoMoves || (uint16)(at - EchoFrom) < EchoSize)) { whose = 0x100; now = order <= 3; next = order > 29; }
  if(read) for(unsigned r = 0; r < Reaches; r++)
  {
   const unsigned in = (uint16)(at - Reach[r].from), num = Reach[r].num;
   if(MDFN_LIKELY(in >= Reach[r].size)) continue;
   reads |= 1U << num;
   if(!Reach[r].entry && in + (Reach[r].from == Voices[num].BRR_Addr ? 0 : Pace[num].before) >= Reading(num, within)) continue;     // not by then
   whose |= 1U << num;
   if(!Reach[r].entry && !Reach[r].sure && in % 9 == 0) doubt |= 1U << num;
   const unsigned first = Reach[r].entry ? V2At(num) : V4At(num) - (num ? 1 : 0), last = Reach[r].entry ? first : num ? first + 1 : 31;
   now &= order <= first;
   next &= order > last;
  }
  if(!whose && goes) continue;
  Log[i].when = !whose ? UNSEEN : now ? NOW : next ? NEXT : EXACT;
  Log[i].num = 0xFF;
  if(whose && whose < 0x100 && !(reads & (reads - 1))) for(Log[i].num = 0; whose >>= 1; ) Log[i].num++;
  kept[n++] = i;
  head += goes;
 }
 if(doubt != was) return true;
 for(unsigned i = 0; i < n; i++) Log[i] = Log[kept[i]];
 ends = head;
 Logged = n;
 return true;
}

// All of that, for the n samples owed: again for the voices whose blocks may
// have been others.
static bool Look(const unsigned n, unsigned& ends)
{
 for(unsigned doubt = 0; ; )
 {
  if(!Reached(n + 2, doubt)) return false;
  const unsigned was = doubt;
  if(!Logged) return true;
  if(!Sift(ends, doubt)) return false;
  if(doubt == was) return true;
 }
}

static INLINE void Swap(unsigned i)
{
 const uint8 now = APURAM[Log[i].where];
 APURAM[Log[i].where] = Log[i].other;
 Log[i].other = now;
}

static INLINE void Set(const uint8 reg, const uint8 val)
{
 if(reg == GRA_KON) HGS.IKON = val;
 if(reg == GRA_ENDX) HGS.Pending_ENDX = Regs[GRA_ENDX] = 0;
 else Regs[reg] = val;
}

// What is written of one voice alone is done in that voice's turn, at its
// sample: the others' go on as one.
enum : uint8 { RAM = 0xFF, NONE = 0xFF };
enum : unsigned { DUES = 96 };
static struct { uint32 at; uint8 what, val, next; } Due[DUES];  // a register and its value, or RAM and its place in the log
static unsigned Dues;
static uint8 DueFirst[8] = { NONE, NONE, NONE, NONE, NONE, NONE, NONE, NONE }, DueLast[8];

static void Owe(unsigned num, uint32 at, uint8 what, uint8 val)
{
 Due[Dues] = { at, what, val, NONE };
 if(DueFirst[num] == NONE) DueFirst[num] = Dues;
 else Due[DueLast[num]].next = Dues;
 DueLast[num] = Dues++;
}

static INLINE void Pay(unsigned num)
{
 const auto& d = Due[DueFirst[num]];
 if(d.what == RAM) Swap(d.val);
 else Regs[d.what] = d.val;
 DueFirst[num] = d.next;
}

static MDFN_HOT void Part(const unsigned num, const unsigned n, const bool odd)
{
 unsigned i = 0;
 while(MDFN_UNLIKELY(DueFirst[num] != NONE))
 {
  const unsigned to = (Due[DueFirst[num]].at - DspAt) >> 5;
  if(to >= n) break;
  if(to > i) Voice(num, i, to, n, odd);
  i = to;
  Pay(num);
 }
 Voice(num, i, n, n, odd);
}

static SMALL NO_INLINE void DspTo(const uint32 to, const bool single)
{
 while(DspAt != to && (DspAt & 31) != 26) DSP_Cycle(DspAt++ & 31);
 while(to - DspAt >= 32)
 {
  const bool odd = HGS.IKON || HGS.Latch_IKON || HGS.Latch_KOFF != Regs[GRA_KOFF];
  unsigned n = (to - DspAt) >> 5;
  if(odd || single) n = 1;
  else if(n > BLOCK) n = BLOCK;
  Samples(n, odd);
  DspAt += 32 * n;
 }
 if(Dues)
 {
  bool all = true;
  for(unsigned num = 0; num < 8; num++)
  {
   while(DueFirst[num] != NONE && (int32)(Due[DueFirst[num]].at - DspAt) <= 0) Pay(num);
   all &= DueFirst[num] == NONE;
  }
  if(all) Dues = 0;
 }
 while(DspAt != to) DSP_Cycle(DspAt++ & 31);
}

static INLINE unsigned Sample(uint8 reg, unsigned order)
{
 if(reg == GRA_KON && order == 4) return EXACT;         // between its two reads
 return order <= ReadOrder[reg] ? NOW : NEXT;
}

static SMALL NO_INLINE void DspRun(const uint32 to)
{
 PART(PART_DSP);
 const unsigned n = (to - DspAt) >> 5;
 const bool writes = !HGS.EchoWriteDisable || !(Regs[GRA_FLG] & 0x20);
 bool single = writes, known = false;
 unsigned ends = Logged, regs = Writes;         // what is before `to`; the rest waits on
 while(ends && (int32)(Log[ends - 1].at - to) > 0) ends--;
 while(regs && (int32)(Wrote[regs - 1].at - to) > 0) regs--;
 if(n > 1 && (Logged || writes) && Look(n, ends))
 {
  known = true;
  single = writes && Crosses();
 }
 for(unsigned i = Logged; i--; )
 {
  if(!known) Log[i].when = EXACT;
  if(Log[i].when != UNSEEN) Swap(i);
 }
 for(unsigned a = 0, b = 0; a < ends || b < regs; )
 {
  // All that is written in one sample
  const uint32 first = b == regs || (a < ends && (int32)(Log[a].at - Wrote[b].at) <= 0) ? Log[a].at : Wrote[b].at;
  const uint32 from = first - OrderOf(first), end = from + 32;
  bool whole = (int32)(DspAt - from) <= 0 && (int32)(to - end) >= 0, now = false, next = false;
  unsigned a1 = a, b1 = b;
  uint8 seen = 0;       // the voices whose ends are before a write to ENDX
  for(; a1 < ends && Log[a1].at - from < 32; a1++) whole &= Log[a1].when != EXACT;
  for(; b1 < regs && Wrote[b1].at - from < 32; b1++) whole &= Sample(Wrote[b1].reg, OrderOf(Wrote[b1].at)) != EXACT;
  if(whole)
  {
   if(Dues + (a1 - a) + (b1 - b) > DUES) DspTo(from, single);
   for(const uint8 turn : { NOW, NEXT })        // each voice's in the order of their samples
   {
    const uint32 at = turn == NOW ? from : end;
    bool any = false;
    for(unsigned i = a; i < a1; i++)
    {
     if(Log[i].when != turn) continue;
     if(Log[i].num < 8) Owe(Log[i].num, at, RAM, i);
     else any = true;
    }
    for(unsigned i = b; i < b1; i++)
    {
     const uint8 reg = Wrote[i].reg;
     if(Sample(reg, OrderOf(Wrote[i].at)) != turn) continue;
     if(reg & 8) any = true;
     else Owe(reg >> 4, at, reg, Wrote[i].val);
    }
    (turn == NOW ? now : next) = any;
   }
   for(unsigned i = b; i < b1; i++)
   {
    const unsigned order = OrderOf(Wrote[i].at);
    if(Wrote[i].reg != GRA_ENDX) continue;
    now = true;
    for(unsigned k = 0; k < 8; k++) if(V4At(k) + 1 < order) { seen |= 1U << k; next = true; }
   }
   if(now | next) DspTo(from, single);
   if(now)
   {
    for(unsigned i = a; i < a1; i++) if(Log[i].num == 0xFF && Log[i].when == NOW) Swap(i);
    for(unsigned i = b; i < b1; i++)
     if((Wrote[i].reg & 8) && (Wrote[i].reg == GRA_ENDX || Sample(Wrote[i].reg, OrderOf(Wrote[i].at)) == NOW)) Set(Wrote[i].reg, Wrote[i].val);
   }
   if(next)
   {
    DspTo(end, single);
    for(unsigned i = a; i < a1; i++) if(Log[i].num == 0xFF && Log[i].when == NEXT) Swap(i);
    for(unsigned i = b; i < b1; i++)
     if((Wrote[i].reg & 8) && Wrote[i].reg != GRA_ENDX && Sample(Wrote[i].reg, OrderOf(Wrote[i].at)) == NEXT) Set(Wrote[i].reg, Wrote[i].val);
    HGS.Pending_ENDX = Regs[GRA_ENDX] &= ~seen;
   }
   a = a1;
   b = b1;
  }
  else while(a < a1 || b < b1)
  {
   if(b == b1 || (a < a1 && (int32)(Log[a].at - Wrote[b].at) <= 0)) { DspTo(Log[a].at, single); Swap(a++); }
   else { DspTo(Wrote[b].at, single); Set(Wrote[b].reg, Wrote[b].val); b++; }
  }
 }
 DspTo(to, single);
 for(unsigned i = ends; i < Logged; i++)
 {
  if(Log[i].when != UNSEEN) Swap(i);
  Log[i - ends] = Log[i];
 }
 for(unsigned i = regs; i < Writes; i++) Wrote[i - regs] = Wrote[i];
 Logged -= ends;
 Writes -= regs;
 if(EchoMoves) MarkPages();
}

// Room in the log: what the DSP cannot tell goes, or it catches up.
static NO_INLINE void Full(const uint32 now)
{
 const unsigned n = (now - DspAt) >> 5;
 unsigned ends = Logged;
 if(n < 2 || !Look(n, ends) || Logged > LOG / 2) DspRun(now);
}

static INLINE void Store(const uint16 A, const uint8 V, const uint32 now)
{
 const uint8 was = APURAM[A];
 if(was == V) return;
 if(MDFN_UNLIKELY(Logged == LOG)) Full(now);
 Log[Logged].at = now;
 Log[Logged].where = A;
 Log[Logged++].other = was;
 APURAM[A] = V;
 Doings++;
}

// ---- What the sound CPU reads of it ----
//
// A driver asks for the voices' envelopes one after another, and for the ends
// again and again. A few samples on, one voice's envelope is told without the
// rest of the chip, and that no voice can have ended; the DSP catches up later.

enum : unsigned { AHEAD = 24 };         // samples: more are as well made

static bool Written(const uint16 at)
{
 for(unsigned i = 0; i < Logged; i++) if(Log[i].where == at) return true;
 return false;
}

// The envelope register of a voice n samples on from a whole one, or -1.
static SMALL NO_INLINE int32 EnvelopeIn(const unsigned num, const unsigned n)
{
 const DSP_Voice* const v = &Voices[num];
 const uint8* const reg = &Regs[num << 4];
 const unsigned bit = 1U << num;
 if(((HGS.IKON | HGS.Latch_IKON | HGS.Latch_PMON | Regs[GRA_PMON]) & bit) || v->RB_In != 12 || v->StartReload || v->LoopReload ||
    (Regs[GRA_FLG] & 0x80) || HGS.Latch_KOFF != Regs[GRA_KOFF]) return -1;
 for(unsigned i = 0; i < Writes; i++) if((Wrote[i].reg & 8) || (unsigned)(Wrote[i].reg >> 4) == num) return -1;

 Envelope e = { v->ADSRLevel, 0, 0, v->ADSRPhase, num ? reg[VRO_ADSR1] : v->Latch_ADSR1, reg[VRO_ADSR2], reg[VRO_GAIN], v->ADSRBentFastNext, true };
 const unsigned pitch = reg[VRO_PITCHL] | (reg[VRO_PITCHH] & 0x3F) << 8;
 const uint16 rate = HGS.RateCounter;
 unsigned at = v->Phase, offs = v->BRR_Offs, p = num ? pitch : v->Pitch;
 uint16 block = v->BRR_Addr;
 uint8 header = num ? APURAM[block] : v->BRR_Header;
 bool told = !Written(block);
 for(unsigned i = 0; i < n && told; i++)
 {
  ClockRC();
  if((header & 0x3) == 0x01) { e.level = 0; e.phase = ADSR_PHASE_RELEASE; }
  if(e.phase == ADSR_PHASE_RELEASE) e.Release();
  else if(!e.Waits(HGS.RateCounter)) e.Step(HGS.RateCounter);
  if(HGS.Latch_KOFF & bit) e.phase = ADSR_PHASE_RELEASE;
  if(!num && !i && e.adsr1 != reg[VRO_ADSR1]) { e.adsr1 = reg[VRO_ADSR1]; e.fresh = true; }
  if(at & 0x4000)
  {
   at &= 0x3FFF;
   offs = (offs + 2) & 0x6;
   if(!offs)
   {
    told = !(header & 1) && !Written(block += 9);
    header = APURAM[block];
   }
  }
  at += p;
  if(at > 0x7FFF) at = 0x7FFF;
  p = pitch;
 }
 HGS.RateCounter = rate;
 return told ? e.level >> 4 : -1;
}

// Whether none of the voices comes to the end of what it plays in n samples
// from a whole one, and of the first ones in one more: those before `order`.
static SMALL NO_INLINE bool NoneEnds(const unsigned n, const unsigned order)
{
 unsigned keyed = HGS.IKON | HGS.Latch_IKON, bent = HGS.Latch_PMON | Regs[GRA_PMON];
 for(unsigned i = 0; i < Writes; i++)
 {
  const unsigned reg = Wrote[i].reg;
  if(reg == GRA_ENDX || reg == GRA_KON || reg == GRA_PMON || (reg & 0xF) == VRO_PITCHL || (reg & 0xF) == VRO_PITCHH) return false;
 }
 if(keyed) return false;
 for(unsigned num = 0; num < 8; num++)
 {
  const DSP_Voice* const v = &Voices[num];
  const unsigned m = n + (V7At(num) < order);
  if(!m || (Regs[GRA_ENDX] >> num & 1)) continue;
  unsigned pitch = Regs[num << 4 | VRO_PITCHL] | (Regs[num << 4 | VRO_PITCHH] & 0x3F) << 8;
  if(v->Pitch > pitch) pitch = v->Pitch;
  if(bent >> num & 1) pitch *= 2;
  if(pitch > 0x4000) pitch = 0x4000;
  const unsigned fours = ((v->Phase + (m - 1) * pitch) >> 14) + (v->RB_In != 12 ? 4 : 0), blocks = ((v->BRR_Offs >> 1) + fours) >> 2;
  if(!blocks) continue;
  if(v->StartReload || v->LoopReload || (v->BRR_Header & 1)) return false;
  for(unsigned b = 0; b < blocks; b++)
  {
   const uint16 at = v->BRR_Addr + 9 * b;
   if((APURAM[at] & 1) || Written(at)) return false;
  }
 }
 return true;
}

// A register the DSP writes: as of whole samples where none can have changed
// it since.
static SMALL NO_INLINE uint8 Status(const unsigned A, const uint32 now)
{
 const unsigned order = OrderOf(now), num = A >> 4, own = A & 0xF;
 const uint32 from = now - order;
 if((int32)(DspAt - from) <= 0)
 {
  for(;;)
  {
   const unsigned n = (from - DspAt) >> 5;
   if((DspAt & 31) == 26 && n <= AHEAD)
   {
    if(A == GRA_ENDX && NoneEnds(n, order)) return Regs[A];
    if(own == VRO_ENVX)
    {
     const int32 env = EnvelopeIn(num, n + (order > V7At(num) + 2));
     if(env >= 0) return env;
    }
   }
   if(DspAt == from) break;
   DspRun(from);
  }
  if(own == VRO_OUTX && order <= V7At(num) + 1) return Regs[A];
 }
 DspRun(now);
 return Regs[A];
}

const uint8* APU_RAM(void) { return APURAM; }
