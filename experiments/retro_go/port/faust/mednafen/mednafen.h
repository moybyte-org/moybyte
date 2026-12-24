// What the SNES core asks of Mednafen, for a console module: its types, and
// stand-ins for its settings, surfaces, streams and states.
#ifndef FAUST_MEDNAFEN_H
#define FAUST_MEDNAFEN_H
#include <mednafen/types.h>
#include <atomic>
namespace Mednafen {
struct PxFormat { static constexpr int opp = 2, Gprec = 6, Rshift = 11, Gshift = 5, Bshift = 0; static uint32 MakeColor(int, int, int) { return 0; } };
struct Px { PxFormat format;
  static constexpr int pitchinpix = 256; uint16 *pixels; template<typename T> T *pix() { return (T *)pixels; } };
struct MDFN_Rect { int32 x, y, w, h; };
struct EmulateSpecStruct { Px *surface; bool VideoFormatChanged; MDFN_Rect DisplayRect; int32 *LineWidths;
  static constexpr bool InterlaceOn = false, InterlaceField = false; int skip; double SoundRate; int16 *SoundBuf; int32 SoundBufSize; int64 MasterCycles; };
struct MDFNGI { int fb_width, fb_height, nominal_width, nominal_height, lcm_width, lcm_height; uint32 fps; int64 MasterClock; };
#define MDFN_MASTERCLOCK_FIXED(n) ((int64)((double)(n) * (1LL << 32)))
static INLINE void MDFN_printf(const char *, ...) {}
static INLINE void MDFN_MidSync(EmulateSpecStruct *, unsigned) {}
enum { MIDSYNC_FLAG_NONE, MIDSYNC_FLAG_UPDATE_INPUT };
static INLINE void MDFNMP_ApplyPeriodicCheats() {}
static INLINE void MDFNMP_AddRAM(uint32, uint32, uint8 *) {}
// A state is a walk over the core's variables, here to sum them.
struct StateMem { uint64 sum; };
struct SFORMAT { const char *name; void *data; uint32 size; uint8 type; uint32 repcount, repstride;
  enum class FORM : uint8 { GENERIC, CONFIG_VALIDATE, NVMEM, NVMEM_INIT }; };
template<typename IT> static INLINE SFORMAT SFB(IT *iv, uint32 n, uint32 total, size_t stride, const char *name) {
  typedef typename std::remove_all_extents<IT>::type T; return { name, (void *)iv, (uint32)(n * sizeof(IT)), (uint8)sizeof(T), total - 1, (uint32)stride }; }
template<typename IT> static INLINE SFORMAT SFBASE_(IT *iv, const char *name) { return SFB(iv, 1, 1, 0, name); }
template<typename IT> static INLINE SFORMAT SFBASE_(IT *iv, uint32 n, const char *name) { return SFB(iv, n, 1, 0, name); }
template<typename IT> static INLINE SFORMAT SFBASE_(IT *iv, uint32 n, SFORMAT::FORM, const char *name) { return SFB(iv, n, 1, 0, name); }
template<typename IT, typename R> static INLINE SFORMAT SFBASE_(IT *iv, uint32 total, size_t stride, R *, const char *name) { return SFB(iv, 1, total, stride, name); }
#define SFVARN(x, n) SFBASE_(&(x), n)
#define SF_PICK(_1,_2,_3,_4,N,...) N
#define SFVAR1(x) SFBASE_(&(x), #x)
#define SFVAR2(x, f) SFBASE_(&(x), 1u, f, #x)
#define SFVAR4(x, t, s, r) SFBASE_(&(x), (uint32)(t), (size_t)(s), r, #x)
#define SFVAR(...) SF_PICK(__VA_ARGS__, SFVAR4, SFVAR3, SFVAR2, SFVAR1)(__VA_ARGS__)
#define SFCONDVAR(c, x) ((c) ? SFVAR1(x) : SFORMAT{ #x, nullptr, 0, 0, 0, 0 })
#define SFPTR8N(p, n, ...) SFB((uint8 *)(p), (uint32)(n), 1, 0, "p")
#define SFPTR8(p, n) SFB((uint8 *)(p), (uint32)(n), 1, 0, "p")
#define SFPTR32N(p, n, name) SFB((uint32 *)(p), (uint32)(n), 1, 0, name)
#define SFPTR16(p, n) SFB((uint16 *)(p), (uint32)(n), 1, 0, "p")
#define SFPTR32(p, n) SFB((uint32 *)(p), (uint32)(n), 1, 0, "p")
#define SFPTRB(p, n) SFB((bool *)(p), (uint32)(n), 1, 0, "p")
#define SFEND SFORMAT{ nullptr, nullptr, 0, 0, 0, 0 }
bool MDFNSS_StateAction(StateMem *sm, unsigned load, bool data_only, SFORMAT *sf, const char *name, bool optional = false);
}
using namespace Mednafen;
#endif
