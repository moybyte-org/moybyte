// edge: a table in each data section, read by addresses formed one entry
// before it and one past its end, which lie in a neighbouring section or in
// none. "NAME 0 0" is a table whose two addresses kept their distance.
#include <stdio.h>

#define ROWS 5
typedef struct { char s[96]; } row_t;

static row_t zeroed[ROWS];
static row_t filled[ROWS] = {{"d1"}, {"d2"}, {"d3"}, {"d4"}, {"d5"}};
static const row_t fixed[ROWS] = {{"r1"}, {"r2"}, {"r3"}, {"r4"}, {"r5"}};
static const char *const names[ROWS] = {"p1", "p2", "p3", "p4", "p5"};

#define TABLE(t) \
    __attribute__((noinline)) static const char *t##_before(void) { return (const char *)t - sizeof t[0]; } \
    __attribute__((noinline)) static const char *t##_end(void) { return (const char *)t + sizeof t; }
TABLE(zeroed) TABLE(filled) TABLE(fixed) TABLE(names)

#define SAY(t) \
    printf(#t " %d %d\n", (int)(t##_before() + sizeof t[0] - (const char *)&t[first]), \
           (int)(t##_end() - (const char *)&t[first + ROWS]))

int main(void) {
    volatile int first = 0;
    for (int i = 0; i < ROWS; i++) {
        zeroed[i].s[0] = (char)('a' + i);
    }
    SAY(zeroed);
    SAY(filled);
    SAY(fixed);
    SAY(names);
    for (int r = 1; r <= ROWS; r++) {
        printf("%c%s%s%s", zeroed[r - 1].s[0], filled[r - 1].s, fixed[r - 1].s, names[r - 1]);
    }
    printf("\n");
    return 0;
}
