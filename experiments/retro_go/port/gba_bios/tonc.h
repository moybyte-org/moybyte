// What the open BIOS's source (.gpsp/bios/source) takes of libtonc.
#include <stdbool.h>
#include <stdint.h>

typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
typedef int8_t s8;
typedef int16_t s16;
typedef int32_t s32;
typedef volatile uint8_t vu8;
typedef volatile uint16_t vu16;

#define REG_IME (*(vu16 *)0x04000208)
