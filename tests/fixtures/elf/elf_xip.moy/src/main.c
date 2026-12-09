// xip: a driver-like module that runs in place from flash
// (native/moy_elf/moy_xip.h): a counter in its data, a constant table, a
// table of its own functions, a constructor, a buffer past s11's near reach,
// and the kernel's rows. `main` answers one verb a run, so the state a run
// leaves is the next run's while the module stays started.
#include <stdint.h>
#include <string.h>
#include <unistd.h>
#include <moybyte/os.h>

static int counter;                         // near data: addi s11
int total = 5;                              // initialised data
static uint8_t ring[3000];                  // far: its tail through the GOT
static const uint16_t steps[8] = {1, 2, 4, 8, 16, 32, 64, 128};
static int dbl(int x) { return 2 * x; }
static int inc(int x) { return x + 1; }
static int (*const ops[2])(int) = {dbl, inc};   // pointers fixed at the start
static const char *const words[3] = {"zero", "one", "two"};
static int made;

__attribute__((constructor)) static void make(void) {
    made = 42;
}

static void say(const char *s) {
    write(1, s, strlen(s));
}

static void num(int v) {
    char b[12];
    int i = sizeof b;
    b[--i] = 0;
    unsigned u = v < 0 ? -(unsigned)v : (unsigned)v;
    do {
        b[--i] = (char)('0' + u % 10);
        u /= 10;
    } while (u);
    if (v < 0) {
        b[--i] = '-';
    }
    say(b + i);
}

int main(int argc, char **argv) {
    const char *verb = argc > 1 ? argv[1] : "show";
    if (strcmp(verb, "bump") == 0) {
        int i = argc > 2 ? argv[2][0] - '0' : 0;
        counter += steps[i & 7];
        total = ops[i & 1](total);
        ring[sizeof ring - 1 - (i & 7)] += 1;
        moy_log(1, words[counter % 3]);     // into the kernel, a string in flash
    }
    say("counter ");
    num(counter);
    say(" total ");
    num(total);
    say(" ring ");
    num(ring[sizeof ring - 1]);
    say(" made ");
    num(made);
    say("\n");
    return counter;
}
