// The calendar calls Retro-Go makes (its clock, save names and log), which
// the SDK's C library has none of on a board: the time is UTC, and strftime
// writes the conversions Retro-Go asks for (%F %T %Y %m %d %H %M %S %%).
#include <stdio.h>
#include <string.h>
#include <time.h>

#include "moy_rg.h"

// The wall clock, but a match's, which stands at MOY_RG_MATCH_TIME (moy_rg.h;
// build.py links with --wrap=time).
time_t __real_time(time_t *t);

time_t __wrap_time(time_t *t) {
    if (!moy_rg_match()) {
        return __real_time(t);
    }
    if (t != NULL) {
        *t = MOY_RG_MATCH_TIME;
    }
    return MOY_RG_MATCH_TIME;
}

static struct tm g_tm;

// Howard Hinnant's civil_from_days.
struct tm *localtime(const time_t *t) {
    long long s = (long long)*t;
    long long days = s / 86400 - (s % 86400 < 0);
    long long sec = s - days * 86400;
    long long z = days + 719468;
    long long era = (z >= 0 ? z : z - 146096) / 146097;
    unsigned doe = (unsigned)(z - era * 146097);
    unsigned yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
    unsigned doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    unsigned mp = (5 * doy + 2) / 153;
    unsigned d = doy - (153 * mp + 2) / 5 + 1;
    unsigned m = mp < 10 ? mp + 3 : mp - 9;
    long long y = (long long)yoe + era * 400 + (m <= 2);
    memset(&g_tm, 0, sizeof g_tm);
    g_tm.tm_year = (int)(y - 1900);
    g_tm.tm_mon = (int)m - 1;
    g_tm.tm_mday = (int)d;
    g_tm.tm_hour = (int)(sec / 3600);
    g_tm.tm_min = (int)(sec / 60 % 60);
    g_tm.tm_sec = (int)(sec % 60);
    g_tm.tm_wday = (int)((days % 7 + 11) % 7);  // 1970-01-01 was a Thursday
    return &g_tm;
}

double difftime(time_t a, time_t b) {
    return (double)a - (double)b;
}

size_t strftime(char *out, size_t cap, const char *fmt, const struct tm *tm) {
    size_t n = 0;
    char part[32];
    for (; *fmt; fmt++) {
        const char *add = part;
        part[0] = *fmt;
        part[1] = 0;
        if (*fmt == '%' && fmt[1]) {
            switch (*++fmt) {
            case 'F':
                snprintf(part, sizeof part, "%04d-%02d-%02d", tm->tm_year + 1900, tm->tm_mon + 1,
                         tm->tm_mday);
                break;
            case 'T':
                snprintf(part, sizeof part, "%02d:%02d:%02d", tm->tm_hour, tm->tm_min, tm->tm_sec);
                break;
            case 'Y': snprintf(part, sizeof part, "%04d", tm->tm_year + 1900); break;
            case 'm': snprintf(part, sizeof part, "%02d", tm->tm_mon + 1); break;
            case 'd': snprintf(part, sizeof part, "%02d", tm->tm_mday); break;
            case 'H': snprintf(part, sizeof part, "%02d", tm->tm_hour); break;
            case 'M': snprintf(part, sizeof part, "%02d", tm->tm_min); break;
            case 'S': snprintf(part, sizeof part, "%02d", tm->tm_sec); break;
            default: part[0] = *fmt; break;
            }
        }
        size_t k = strlen(add);
        if (n + k >= cap) {
            return 0;
        }
        memcpy(out + n, add, k);
        n += k;
    }
    out[n] = 0;
    return n;
}

char *asctime(const struct tm *tm) {
    static const char *const day[] = {"Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"};
    static const char *const mon[] = {"Jan", "Feb", "Mar", "Apr", "May", "Jun",
                                      "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"};
    static char out[32];
    snprintf(out, sizeof out, "%s %s %2d %02d:%02d:%02d %d\n", day[tm->tm_wday % 7],
             mon[tm->tm_mon % 12], tm->tm_mday, tm->tm_hour, tm->tm_min, tm->tm_sec,
             tm->tm_year + 1900);
    return out;
}
