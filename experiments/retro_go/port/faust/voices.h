// SPDX-License-Identifier: GPL-2.0-or-later
// Partly Supafaust's, Copyright Mednafen Team.
//
// The sound chips run late (after Supafaust's dsp.inc and apu.cpp, which
// includes this). The sound CPU only counts its cycles; the DSP and the timers
// catch up when it reads or writes something of theirs, and at a frame's end.
// Most of what the DSP owes is then whole samples with no register changed in
// them, and those it makes a voice at a time.
//
// Memory is shared, so what the sound CPU writes while the DSP is behind is
// logged with its old value. If the DSP reads or writes there in the time it
// owes, those writes are taken back and made again each at its cycle.

// Given: the cycles handed to the sound CPU so far (spc700.inc).
static uint32 DspAt, TimersAt;  // those the DSP and the timers have done

enum : unsigned { LOG = 256, BLOCK = 64 };
static struct { uint32 at; uint16 where; uint8 other; } Log[LOG];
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
// With no register written, the latches are the registers' from its start on.

static uint16 Rates[BLOCK];                     // the rate counter at each sample
static int16 Noise[BLOCK], Before[BLOCK];       // the noise, and the voice before's samples
static int32 Sums[4][BLOCK + 1];                // left, right and the echo's; first the sample before's
static int16 Echo[2][8 + BLOCK];                // the echo as it was read

static INLINE int32 Clamp16(int32 v)
{
 return v < -32768 ? -32768 : v > 32767 ? 32767 : v;    // an instruction on an ESP32-S3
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
 return s < -16384 ? -16384 : s > 16383 ? 16383 : s;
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
// decoded to look out for: from sample i on, to where that is over.
struct Steady { unsigned i, at; int32 sample; bool ended; };
template<bool echoes>
static MDFN_HOT NO_INLINE void Play(DSP_Voice* const v, Steady& run, const unsigned n, const bool more, const unsigned pitch,
                                    const int32 level, const uint32 mask, const uint32 compare, const int32 left, const int32 right)
{
 unsigned i = run.i, at = run.at;
 int32 sample = run.sample;
 const int16* rb = &v->RB[v->RB_Pos];
 int32* sum = &Sums[0][i + 1];
 const uint16* rate = &Rates[i];
 enum { NEXT = BLOCK + 1 };

 while(i < n && (*rate++ & mask) != compare)
 {
  sample = ((Between(rb, at) * level) >> 10) & ~1;
  const int32 l = (sample * left) >> 7, r = (sample * right) >> 7;
  sum[0] = Clamp16(sum[0] + l);
  sum[NEXT] = Clamp16(sum[NEXT] + r);
  if(echoes)
  {
   sum[2 * NEXT] = Clamp16(sum[2 * NEXT] + l);
   sum[3 * NEXT] = Clamp16(sum[3 * NEXT] + r);
  }
  sum++;
  i++;
  if(at & 0x4000)
  {
   at &= 0x3FFF;
   run.ended |= More(v);
   if(i < n || more)
   {
    if(v->LoopReload) { Jump(v, 2); v->LoopReload = false; }
    Block(v);
   }
   rb = &v->RB[v->RB_Pos];
   at += pitch;
   if((v->BRR_Header & 0x3) == 0x01) break;
  }
  else at += pitch;
 }
 run.i = i;
 run.at = at;
 run.sample = sample;
}

// One voice over n samples. `odd` is that a key is pressed or let go in it,
// and n is then 1.
static MDFN_HOT void Voice(const unsigned num, const unsigned n, const bool odd)
{
 DSP_Voice* const v = &Voices[num];
 const uint8* const reg = &Regs[num << 4];
 const unsigned bit = 1U << num;
 const unsigned base = reg[VRO_PITCHL] | (reg[VRO_PITCHH] & 0x3F) << 8;
 const bool bent = HGS.Latch_PMON & bit & ~1U, noisy = HGS.Latch_NON & bit, follows = HGS.Latch_PMON & bit << 1;
 const bool echoes = HGS.Latch_EON & bit, reset = Regs[GRA_FLG] & 0x80;
 const bool pressed = odd && (HGS.Latch_IKON & bit), off = reset || (HGS.Latch_KOFF & bit);
 const int32 left = (int8)reg[VRO_VOLL], right = (int8)reg[VRO_VOLR];

 Envelope e = { v->ADSRLevel, 0, 0, v->ADSRPhase, v->Latch_ADSR1, reg[VRO_ADSR2], reg[VRO_GAIN], v->ADSRBentFastNext, true };
 int32 sample = v->CurSample;
 unsigned at = v->Phase, fill = v->RB_In, pitch = v->Pitch, i = 0;
 bool ended = false;

 auto fetch = [&]() __attribute__((always_inline))
 {
  if(num != 1 || i) v->Latch_SRCN = reg[VRO_SRCN];
  if(v->StartReload) { Jump(v, 0); v->StartReload = false; }
  else if(v->LoopReload) { Jump(v, 2); v->LoopReload = false; }
  if(e.adsr1 != reg[VRO_ADSR1]) { e.adsr1 = reg[VRO_ADSR1]; e.fresh = true; }
  pitch = base;
  if(bent) pitch += ((Before[i] >> 5) * (int32)pitch) >> 10;
  Block(v);
 };
 auto mix = [&]() __attribute__((always_inline))
 {
  const int32 l = (sample * left) >> 7, r = (sample * right) >> 7;
  Sums[0][i + 1] = Clamp16(Sums[0][i + 1] + l);
  Sums[1][i + 1] = Clamp16(Sums[1][i + 1] + r);
  if(!echoes) return;
  Sums[2][i + 1] = Clamp16(Sums[2][i + 1] + l);
  Sums[3][i + 1] = Clamp16(Sums[3][i + 1] + r);
 };

 if(num) fetch();

 // As the chip goes about it: while a key's press is under way, and for the
 // sample voice 0 has read the registers for.
 while(i < n && (odd || fill != 12 || !(num | i)))
 {
  sample = e.level ? (((noisy ? Noise[i] : Between(&v->RB[v->RB_Pos], at)) * e.level) >> 10) & ~1 : 0;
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
  mix();
  if(follows) Before[i] = sample;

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
  if(bent && i < n) pitch = base + (((Before[i] >> 5) * (int32)base) >> 10);
 };
 const bool steady = !(bent | noisy | follows | off);
 while(i < n && (e.level || e.phase != ADSR_PHASE_RELEASE))
 {
  if(steady && e.phase != ADSR_PHASE_RELEASE && !e.fresh && (v->BRR_Header & 0x3) != 0x01)
  {
   Steady run = { i, at, sample, false };
   (echoes ? Play<true> : Play<false>)(v, run, n, !num, pitch, e.level, e.mask, e.compare, left, right);
   i = run.i;
   at = run.at;
   sample = run.sample;
   ended |= run.ended;
   if(i == n) break;
  }
  sample = (((noisy ? Noise[i] : Between(&v->RB[v->RB_Pos], at)) * e.level) >> 10) & ~1;
  if((v->BRR_Header & 0x3) == 0x01) { e.level = 0; e.phase = ADSR_PHASE_RELEASE; }
  if(e.phase == ADSR_PHASE_RELEASE) e.Release();
  else if(MDFN_UNLIKELY(!e.Waits(Rates[i]))) e.Step(Rates[i]);
  if(off)
  {
   e.phase = ADSR_PHASE_RELEASE;
   if(reset) e.level = 0;
  }
  mix();
  if(follows) Before[i] = sample;
  step();
 }
 if(i < n)
 {
  // Silent from here on
  if(follows) memset(&Before[i], 0, (n - i) * sizeof(int16));
  sample = 0;
  e.bending = false;
  while(i < n) step();
 }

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

// What a sample starts with: the one before goes out, and its echo to memory.
// `hear` is whether anything takes the echo read last.
static INLINE void Out(const unsigned i, const bool hear)
{
 int32 l = 0, r = 0;
 const int32 firl = HGS.EchoFIROut[0], firr = HGS.EchoFIROut[1];
 if(!(Regs[GRA_FLG] & 0x40))
 {
  l = Clamp16((Sums[0][i] * (int8)Regs[GRA_MVOLL]) >> 7);
  r = Clamp16((Sums[1][i] * (int8)Regs[GRA_MVOLR]) >> 7);
  if(hear)
  {
   l = Clamp16(l + Clamp16((firl * (int8)Regs[GRA_EVOLL]) >> 7));
   r = Clamp16(r + Clamp16((firr * (int8)Regs[GRA_EVOLR]) >> 7));
  }
 }
 OutputL = l;
 (&ResampBuf[0].BufPudding()->f)[OutputBufPos] = (int32)((uint32)l << 8);
 (&ResampBuf[1].BufPudding()->f)[OutputBufPos] = (int32)((uint32)r << 8);
 OutputBufPos = (OutputBufPos + 1) & 1023;

 if(!HGS.EchoWriteDisable)
 {
  uint8* const to = &APURAM[(uint16)(HGS.EchoBase + HGS.EchoOffset)];
  l = Clamp16(Sums[2][i] + Clamp16((firl * (int8)Regs[GRA_EFB]) >> 7));
  r = Clamp16(Sums[3][i] + Clamp16((firr * (int8)Regs[GRA_EFB]) >> 7));
  MDFN_en16lsb<false>(to, l & ~1);
  MDFN_en16lsb<false>(to + 2, r & ~1);
 }
 HGS.EchoBase = Regs[GRA_ESA] << 8;
 if(!HGS.EchoOffset) HGS.EchoBound = (Regs[GRA_EDL] & 0xF) << 11;
 HGS.EchoOffset += 4;
 if(HGS.EchoOffset >= HGS.EchoBound) HGS.EchoOffset = 0;
}

static INLINE int32 Fir(const int16* in)
{
 int32 a = 0;
 for(unsigned i = 0; i < 7; i++) a += ((int8)HGS.Latch_FIR[i] * in[i]) >> 7;
 return Clamp16((int16)a + (((int8)HGS.Latch_FIR[7] * in[7]) >> 7)) & ~1;
}

static INLINE void Listen(const unsigned i, const bool hear)
{
 const uint8* const from = &APURAM[(uint16)(HGS.EchoBase + HGS.EchoOffset)];
 Echo[0][8 + i] = (int16)MDFN_de16lsb<false>(from) & ~1;
 Echo[1][8 + i] = (int16)MDFN_de16lsb<false>(from + 2) & ~1;
 if(!hear) return;
 HGS.EchoFIROut[0] = Fir(&Echo[0][1 + i]);
 HGS.EchoFIROut[1] = Fir(&Echo[1][1 + i]);
}

static MDFN_HOT void Samples(const unsigned n, const bool odd)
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

 const bool hear = Regs[GRA_EVOLL] | Regs[GRA_EVOLR] | (HGS.EchoWriteDisable ? 0 : Regs[GRA_EFB]);
 Sums[0][0] = HGS.Accum[0]; Sums[1][0] = HGS.Accum[1];
 Sums[2][0] = HGS.EchoAccum[0]; Sums[3][0] = HGS.EchoAccum[1];
 for(unsigned lr = 0; lr < 2; lr++)
  for(unsigned i = 0; i < 8; i++) Echo[lr][i] = HGS.EchoFIRBuf[lr][(HGS.EchoFIRBufPos + i) & 7];
 for(unsigned i = 0; i < 8; i++) HGS.Latch_FIR[i] = Regs[i << 4 | GRA_FIR0];

 // One sample goes in the chip's order; in more, no voice reads where the
 // echo writes.
 if(n == 1) Out(0, true);
 for(unsigned k = 0; k < 4; k++) memset(&Sums[k][1], 0, n * sizeof(int32));
 for(unsigned num = 0; num < 8; num++)
  Voice(num, n, odd);
 for(unsigned i = 0; i < n; i++)
 {
  const bool last = i + 1 == n;
  if(n > 1) Out(i, hear);
  Listen(i, hear || last);
 }
 HGS.Accum[0] = Sums[0][n]; HGS.Accum[1] = Sums[1][n];
 HGS.EchoAccum[0] = Sums[2][n]; HGS.EchoAccum[1] = Sums[3][n];
 for(unsigned lr = 0; lr < 2; lr++)
  for(unsigned i = 0; i < 8; i++) HGS.EchoFIRBuf[lr][(HGS.EchoFIRBufPos + n + i) & 7] = Echo[lr][n + i];
 HGS.EchoFIRBufPos = (HGS.EchoFIRBufPos + n) & 7;
}

// ---- Catching up ----

struct Range { uint16 from, size; };
static Range Reach[8 * 13 + 64];        // what the voices may read
static unsigned Reaches;
static Range Entry[8 * 4];      // the directory's entries of it, and the size of what each leads to
static unsigned Entries;

static void Reached(unsigned n)
{
 const unsigned bent = HGS.Latch_PMON | Regs[GRA_PMON], keyed = HGS.IKON | HGS.Latch_IKON;
 Reaches = Entries = 0;
 for(unsigned num = 0; num < 8; num++)
 {
  const DSP_Voice* const v = &Voices[num];
  const uint8* const reg = &Regs[num << 4];
  unsigned pitch = reg[VRO_PITCHL] | (reg[VRO_PITCHH] & 0x3F) << 8;
  if(v->Pitch > pitch) pitch = v->Pitch;
  if(bent >> num & 1) pitch *= 2;
  if(pitch > 0x4000) pitch = 0x4000;
  // The fours of samples it decodes at the most, and so the blocks it reads.
  const bool starts = v->StartReload || (keyed >> num & 1);
  const unsigned fours = ((v->Phase + n * pitch) >> 14) + (v->RB_In != 12 || starts ? 4 : 0);
  const unsigned size = fours ? 9 * (((v->BRR_Offs >> 1) + fours) / 4 + 1) : 2 + v->BRR_Offs;
  Reach[Reaches++] = { v->BRR_Addr, (uint16)size };
  if(size <= 9 && !starts && !v->LoopReload) continue;
  for(unsigned d = 0; d < 2; d++)
  {
   if(d && HGS.Latch_DIR == Regs[GRA_DIR]) break;
   for(unsigned s = 0; s < 2; s++)
   {
    if(s && v->Latch_SRCN == reg[VRO_SRCN]) break;
    const uint16 at = ((d ? Regs[GRA_DIR] : HGS.Latch_DIR) << 8) + ((s ? reg[VRO_SRCN] : v->Latch_SRCN) << 2);
    Reach[Reaches++] = { at, 4 };
    Entry[Entries++] = { at, (uint16)size };
    for(unsigned k = 0; k < 4; k += 2)
     Reach[Reaches++] = { (uint16)(APURAM[(uint16)(at + k)] | APURAM[(uint16)(at + k + 1)] << 8), (uint16)size };
   }
  }
 }
}

// Whether a voice may read where the echo is written.
static bool Crosses()
{
 for(unsigned r = 0; r < Reaches; r++)
  for(unsigned p = Reach[r].from >> 8, last = (Reach[r].from + Reach[r].size - 1) >> 8; p <= last; p++)
   if(Twice[(uint8)p] & 1) return true;
 return false;
}

// The log less the writes the DSP cannot tell from their having been there all
// along; false: too many for that.
static bool Sift()
{
 uint8 page[256];
 memcpy(page, EchoPage, sizeof(page));
 // An entry of the directory that was written has led elsewhere before.
 for(unsigned e = 0; e < Entries; e++)
 {
  const uint16 from = Entry[e].from;
  uint8 b[4];
  bool was = false;
  for(unsigned k = 0; k < e; k++) was |= Entry[k].from == from && Entry[k].size >= Entry[e].size;
  if(was) continue;
  for(unsigned k = 0; k < 4; k++) b[k] = APURAM[(uint16)(from + k)];
  for(unsigned i = Logged; i--; )
  {
   const unsigned k = (uint16)(Log[i].where - from);
   if(MDFN_LIKELY(k >= 4)) continue;
   if(Reaches == sizeof(Reach) / sizeof(Reach[0])) return false;
   b[k] = Log[i].other;
   Reach[Reaches++] = { (uint16)(b[k & 2] | b[k | 1] << 8), Entry[e].size };
  }
 }
 for(unsigned r = 0; r < Reaches; r++)
  for(unsigned p = Reach[r].from >> 8, last = (Reach[r].from + Reach[r].size - 1) >> 8; p <= last; p++) page[(uint8)p] |= 2;
 unsigned n = 0;
 for(unsigned i = 0; i < Logged; i++)
 {
  const uint16 at = Log[i].where;
  const uint8 is = page[at >> 8];
  if(MDFN_LIKELY(!is)) continue;
  bool told = (is & 1) && (EchoMoves || (uint16)(at - EchoFrom) < EchoSize);
  if(is & 2) for(unsigned r = 0; r < Reaches && !told; r++) told = (uint16)(at - Reach[r].from) < Reach[r].size;
  if(told) Log[n++] = Log[i];
 }
 Logged = n;
 return true;
}

static void DspTo(const uint32 to, const bool single)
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
 while(DspAt != to) DSP_Cycle(DspAt++ & 31);
}

static void Swap(unsigned i)
{
 const uint8 now = APURAM[Log[i].where];
 APURAM[Log[i].where] = Log[i].other;
 Log[i].other = now;
}

static MDFN_HOT NO_INLINE void DspRun(const uint32 now)
{
 PART(PART_DSP);
 const unsigned n = (now - DspAt) >> 5;
 const bool writes = !HGS.EchoWriteDisable || !(Regs[GRA_FLG] & 0x20);
 bool single = writes;
 if(n > 1 && (Logged || writes))
 {
  Reached(n + 2);
  if(!Logged || Sift()) single = writes && Crosses();
 }
 for(unsigned i = Logged; i--; ) Swap(i);
 for(unsigned i = 0; i < Logged; i++)
 {
  DspTo(Log[i].at, single);
  Swap(i);
 }
 Logged = 0;
 DspTo(now, single);
 if(EchoMoves) MarkPages();
}

static INLINE void Store(const uint16 A, const uint8 V, const uint32 now)
{
 const uint8 was = APURAM[A];
 if(was == V) return;
 if(MDFN_UNLIKELY(Logged == LOG)) DspRun(now);
 else { Log[Logged].at = now; Log[Logged].where = A; Log[Logged++].other = was; }
 APURAM[A] = V;
 Doings++;
}

const uint8* APU_RAM(void) { return APURAM; }
