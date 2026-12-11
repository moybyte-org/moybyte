/* Every numeric operation a wasm module can carry that a chip's backend may
 * lower through a library call or a constant in data: f32 and f64 arithmetic,
 * rounding, min/max, sqrt, the conversions between every float and integer
 * width, and i64 multiply, shift, division and bit counts. An XIP module may
 * carry no text relocation, so tools/wasm_module.py's XIP_RUNTIME_OPS must
 * route each of these that would leave one through the runtime instead;
 * tests/test_wasm_module.py compiles this for every chip with the tree's
 * flags. Built freestanding with -fno-builtin: each __builtin_ below is the
 * wasm instruction itself. */

typedef unsigned int u32;
typedef unsigned long long u64;

volatile float f32s[8];
volatile double f64s[8];
volatile int i32s[8];
volatile long long i64s[8];

__attribute__((export_name("f32ops"))) float f32ops(float a, float b)
{
    float r = a + b - a * b;
    r += a / b;
    r += __builtin_sqrtf(a);
    r += __builtin_floorf(a) + __builtin_ceilf(b);
    r += __builtin_truncf(a) + __builtin_rintf(b);
    r += __builtin_copysignf(a, b) + __builtin_fabsf(b);
    r += 1.5f + 3.1415927f;
    f32s[0] = r;
    return r < a ? r : a;
}

__attribute__((export_name("f64ops"))) double f64ops(double a, double b)
{
    double r = a + b - a * b;
    r += a / b;
    r += __builtin_sqrt(a);
    r += __builtin_floor(a) + __builtin_ceil(b);
    r += __builtin_trunc(a) + __builtin_rint(b);
    r += __builtin_copysign(a, b) + __builtin_fabs(b);
    r += 1.5 + 3.141592653589793;
    f64s[0] = r;
    return r < a ? r : a;
}

/* min and max each in a function of its own: beside each other in one sum
 * the compiler folds them away. */
__attribute__((export_name("f32min"))) float f32min(float a, float b)
{
    return __builtin_wasm_min_f32(a, b);
}

__attribute__((export_name("f32max"))) float f32max(float a, float b)
{
    return __builtin_wasm_max_f32(a, b);
}

__attribute__((export_name("f64min"))) double f64min(double a, double b)
{
    return __builtin_wasm_min_f64(a, b);
}

__attribute__((export_name("f64max"))) double f64max(double a, double b)
{
    return __builtin_wasm_max_f64(a, b);
}

__attribute__((export_name("convert"))) int convert(float f, double d, int i, long long l)
{
    f32s[1] = (float)i + (float)(u32)i + (float)l + (float)(u64)l + (float)d;
    f64s[1] = (double)i + (double)(u32)i + (double)l + (double)(u64)l + (double)f;
    i32s[1] = (int)f + (int)(u32)f + (int)d + (int)(u32)d;
    i64s[1] = (long long)f + (long long)(u64)f + (long long)d + (long long)(u64)d;
    return i32s[1];
}

__attribute__((export_name("intops"))) long long intops(long long a, long long b, int x, int y)
{
    long long r = a * b + (a << (b & 63)) + (a >> (b & 63)) + (long long)((u64)a >> (b & 63));
    r += (a | b) + (a & b);
    r += a / b + a % b + (long long)((u64)a / (u64)b) + (long long)((u64)a % (u64)b);
    r += __builtin_clzll((u64)a | 1) + __builtin_ctzll((u64)b | 1) + __builtin_popcountll((u64)a);
    r += x / y + x % y + (int)((u32)x / (u32)y) + (int)((u32)x % (u32)y);
    r += __builtin_clz((u32)x | 1) + __builtin_ctz((u32)y | 1) + __builtin_popcount((u32)x);
    r += 0x12345678 + x * 0x7fffabcd;
    i64s[2] = r;
    return r;
}
