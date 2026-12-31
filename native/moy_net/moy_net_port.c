// The links' platform (moy_net.h): the clock, sleep and memory under them,
// and the HTTP listener's sockets -- lwip on a board, POSIX on the host, the
// unix port and the browser's build.
//
// Everything here depends on the platform, so a compile that is neither (the
// esp32 port's second compile of a usermod, which does not see ESP_PLATFORM)
// defines nothing, and the link takes the board's from the component's copy.
// The pure halves (moy_http.c, moy_webhost.c) call these and never test a
// platform themselves.

#include "moy_cold.h"

#if defined(__unix__) || defined(__APPLE__) || defined(__EMSCRIPTEN__)
#define MOY_NET_POSIX 1
#ifndef _DEFAULT_SOURCE
#define _DEFAULT_SOURCE             // clock_gettime and nanosleep under -std=c99
#endif
#else
#define MOY_NET_POSIX 0
#endif

#include "moy_platform.h"

#include <stdio.h>
#include <string.h>

#include "moy_codec.h"
#include "moy_kmem.h"
#include "moy_mem.h"
#include "moy_net.h"
#include "moy_ota.h"

// -- the platform -----------------------------------------------------------------

#if defined(ESP_PLATFORM)
uint64_t moy_net_ms64(void) {
    return moy_now_ms();
}

void moy_net_sleep_ms(uint32_t ms) {
    vTaskDelay(moy_ticks_by(ms ? ms : 1));
}

// PSRAM.
void *moy_net_alloc(size_t n) {
    return moy_kalloc(n, MOY_LIFE_KEPT, MOY_KMEM_PSRAM | MOY_KMEM_INTERNAL_OK | MOY_KMEM_ZERO);
}

// A table kept for the board's life from its first use (the decoded keys,
// the web sign-in's state): the region whatever its size.
void *moy_net_alloc_lasting(size_t n) {
    return moy_kalloc(n, MOY_LIFE_BOARD, MOY_KMEM_PSRAM | MOY_KMEM_INTERNAL_OK | MOY_KMEM_ZERO);
}

// An open WebSocket's: over when it closes.
void *moy_net_alloc_run(size_t n) {
    return moy_kalloc(n, MOY_LIFE_RUN, MOY_KMEM_PSRAM | MOY_KMEM_INTERNAL_OK | MOY_KMEM_ZERO);
}

void *moy_net_alloc_body(size_t n) {
    void *p = moy_kalloc(n, MOY_LIFE_KEPT, MOY_KMEM_PSRAM | MOY_KMEM_ZERO);
    if (p == NULL) {
        (void)moy_mem_post(n, n);
        p = moy_net_alloc(n);
    }
    return p;
}

void moy_net_free(void *p) {
    moy_kfree(p);
}

#include "mbedtls/sha256.h"

void moy_net_sha256(const void *p, size_t n, uint8_t out[32]) {
    mbedtls_sha256(p, n, out, 0);
}
#elif MOY_NET_POSIX
#include <malloc.h>
#include <stdlib.h>
#include <time.h>

// What the host's tests move the clock by, so a window can run out in one
// (modulo 2^64: a skew back is its two's complement).
uint64_t moy_net_ms_skew;

uint64_t moy_net_ms64(void) {
    return moy_now_ms() + moy_net_ms_skew;
}

void moy_net_sleep_ms(uint32_t ms) {
    struct timespec t = {(time_t)(ms / 1000u), (long)(ms % 1000u) * 1000000L};
    nanosleep(&t, NULL);
}

// The bytes the module's allocator has out, for the host's tests to read.
uint64_t moy_net_host_out;

static void *counted(void *p) {
    __atomic_add_fetch(&moy_net_host_out, malloc_usable_size(p), __ATOMIC_RELAXED);
    return p;
}

void *moy_net_alloc(size_t n) {
    return counted(moy_kalloc(n ? n : 1, MOY_LIFE_KEPT, MOY_KMEM_ZERO));
}

void *moy_net_alloc_lasting(size_t n) {
    return counted(moy_kalloc(n ? n : 1, MOY_LIFE_BOARD, MOY_KMEM_ZERO));
}

void *moy_net_alloc_run(size_t n) {
    return counted(moy_kalloc(n ? n : 1, MOY_LIFE_RUN, MOY_KMEM_ZERO));
}

void *moy_net_alloc_body(size_t n) {
    return moy_net_alloc(n);
}

void moy_net_free(void *p) {
    __atomic_sub_fetch(&moy_net_host_out, malloc_usable_size(p), __ATOMIC_RELAXED);
    moy_kfree(p);
}

void moy_net_sha256(const void *p, size_t n, uint8_t out[32]) {
    moy_sha256_t h;
    moy_sha256_init(&h);
    moy_sha256_update(&h, p, n);
    moy_sha256_final(&h, out);
}

// The machine's own clock, which its system keeps.
int moy_clock_state(int64_t *at) {
    if (at != NULL) {
        *at = (int64_t)time(NULL);
    }
    return MOY_CLOCK_SYNCED;
}

int moy_clock_server(const char *name) {
    return name != NULL && strlen(name) > MOY_CLOCK_SERVER_MAX ? -1 : 0;
}
#endif

// -- the clock a certificate's dates are read against ---------------------------

#if defined(ESP_PLATFORM) || MOY_NET_POSIX
#include <stdlib.h>

uint32_t moy_net_ms(void) {
    return (uint32_t)moy_net_ms64();
}

// THE NETWORK'S GATE (moy_net.h): the station's where the image has one.
#pragma weak moy_net_online

static int offline(void) {
    return moy_net_online != NULL && !moy_net_online();
}

int moy_net_open(void) {
    return !offline();
}

static _Thread_local const volatile int *s_unwanted;

void moy_conn_until(const volatile int *unwanted) {
    s_unwanted = unwanted;
}

// Whether a wait begun at `t0` on this task is over.
static inline int out_of_time(uint32_t t0) {
    return moy_net_ms() - t0 >= MOY_HTTPC_IO_MS || (s_unwanted != NULL && *s_unwanted);
}

int moy_net_await(uint32_t *since) {
    if (!offline()) {
        return 1;
    }
    uint32_t now = moy_net_ms() | 1u;
    if (*since == 0) {
        *since = now;
    }
    return now - *since < MOY_NET_DIAL_MS ? 0 : -MOY_NET_ENET;
}

static int trusted(int64_t floor, int64_t answer) {
    return answer != 0 && answer >= floor && answer - floor <= MOY_CLOCK_LEAP_MAX;
}

int64_t moy_clock_cert_time(int64_t now, int64_t floor, int64_t answer) {
    if (trusted(floor, answer)) {
        return now >= floor ? now : floor;
    }
    return answer == 0 && now >= floor ? now : floor;
}

int moy_clock_future_counts(int64_t now, int64_t floor, int64_t answer) {
    return trusted(floor, answer) || (answer == 0 && now >= floor);
}

int64_t moy_clock_civil(int year, int month, int day, int hour, int min, int sec) {
    // Days from 1970-01-01 (the civil-from-days inverse).
    int m = month - 1;
    int yy = year - (m < 2), era = (yy >= 0 ? yy : yy - 399) / 400, yoe = yy - era * 400;
    int doy = (153 * (m + (m < 2 ? 10 : -2)) + 2) / 5 + day - 1;
    int64_t days = (int64_t)era * 146097 + (int64_t)yoe * 365 + yoe / 4 - yoe / 100 + doy
                   - 719468;
    return days * 86400 + (int64_t)hour * 3600 + (int64_t)min * 60 + sec;
}

int64_t moy_clock_build_day(void) {
    static const char mon[] = "JanFebMarAprMayJunJulAugSepOctNovDec";
    const char *d = __DATE__;                   // "Mmm dd yyyy"
    int m = 0;
    while (m < 12 && strncmp(mon + 3 * m, d, 3) != 0) {
        m++;
    }
    int day = (d[4] == ' ' ? 0 : d[4] - '0') * 10 + (d[5] - '0');
    // __DATE__ is the build machine's local date, up to a day ahead of UTC's.
    return moy_clock_civil(atoi(d + 7), m + 1, day, 0, 0, 0) - 86400;
}
#endif

// -- the listener -----------------------------------------------------------------

#if defined(ESP_PLATFORM) || MOY_NET_POSIX
#include <errno.h>
#include <fcntl.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <netinet/in.h>
#include <unistd.h>
#if defined(ESP_PLATFORM)
#include "lwip/sockets.h"
#else
#include <sys/select.h>
#endif

#ifndef MSG_NOSIGNAL
#define MSG_NOSIGNAL 0
#endif

static void timeout(int fd, int opt, uint32_t ms) {
    struct timeval tv = {(long)(ms / 1000u), (long)(ms % 1000u) * 1000L};
    setsockopt(fd, SOL_SOCKET, opt, &tv, sizeof(tv));
}

int moy_http_listen(uint16_t port) {
    int fd = socket(AF_INET, SOCK_STREAM, 0);
    if (fd < 0) {
        return -errno;
    }
    int one = 1;
    setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &one, sizeof(one));
    struct sockaddr_in a;
    memset(&a, 0, sizeof(a));
    a.sin_family = AF_INET;
    a.sin_port = htons(port);
    a.sin_addr.s_addr = htonl(INADDR_ANY);
    if (bind(fd, (struct sockaddr *)&a, sizeof(a)) != 0
        || listen(fd, MOY_HTTP_BACKLOG) != 0) {
        int e = errno;
        close(fd);
        return -(e ? e : 1);
    }
    fcntl(fd, F_SETFL, fcntl(fd, F_GETFL, 0) | O_NONBLOCK);
    return fd;
}

int moy_http_accept(int lfd, uint32_t *peer) {
    struct sockaddr_in a;
    socklen_t an = sizeof(a);
    memset(&a, 0, sizeof(a));
    int fd = accept(lfd, (struct sockaddr *)&a, &an);
    if (fd < 0) {
        return -1;
    }
    *peer = a.sin_family == AF_INET ? a.sin_addr.s_addr : 0u;
    fcntl(fd, F_SETFL, fcntl(fd, F_GETFL, 0) & ~O_NONBLOCK);
    timeout(fd, SO_RCVTIMEO, MOY_HTTP_RECV_MS);
    timeout(fd, SO_SNDTIMEO, MOY_HTTP_SEND_MS);
    #ifdef SO_NOSIGPIPE
    int one = 1;
    setsockopt(fd, SOL_SOCKET, SO_NOSIGPIPE, &one, sizeof(one));
    #endif
    return fd;
}

uint16_t moy_http_peer_port(int fd) {
    struct sockaddr_in a;
    socklen_t an = sizeof(a);
    memset(&a, 0, sizeof(a));
    if (getpeername(fd, (struct sockaddr *)&a, &an) != 0 || a.sin_family != AF_INET) {
        return 0;
    }
    return ntohs(a.sin_port);
}

// Whether a connection ends where it began, on this console: 127.0.0.1, our
// own address, or a name of either. A host test's servers all are, so there
// the test says when it counts.
#if !defined(ESP_PLATFORM)
uint8_t moy_conn_host_mine;
#endif
static bool fd_mine(int fd) {
    #if !defined(ESP_PLATFORM)
    if (!moy_conn_host_mine) {
        return false;
    }
    #endif
    struct sockaddr_in us = {0}, them = {0};
    socklen_t n = sizeof us, m = sizeof them;
    return getsockname(fd, (struct sockaddr *)&us, &n) == 0 && getpeername(fd, (struct sockaddr *)&them, &m) == 0
           && us.sin_family == AF_INET && us.sin_addr.s_addr == them.sin_addr.s_addr;
}

// The wait before the next recv: what is left to `end` (moy_net_ms), at most
// MOY_HTTP_RECV_MS; 0 once it has passed.
static uint32_t recv_wait(int fd, uint32_t end) {
    uint32_t left = end - moy_net_ms();
    if ((int32_t)left <= 0) {
        return 0;
    }
    left = left < MOY_HTTP_RECV_MS ? left : MOY_HTTP_RECV_MS;
    timeout(fd, SO_RCVTIMEO, left);
    return left;
}

int moy_http_recv(int fd, char *buf, size_t cap, moy_http_req_t *r,
                  size_t *got) {
    size_t n = 0;
    int head = MOY_HTTP_PARTIAL;
    memset(r, 0, sizeof(*r));
    uint32_t start = moy_net_ms();
    while (n < cap) {
        if (!recv_wait(fd, start + (head == MOY_HTTP_OK ? MOY_HTTP_BODY_MS : MOY_HTTP_RECV_MS))) {
            break;
        }
        ssize_t k = recv(fd, buf + n, cap - n < 1460u ? cap - n : 1460u, 0);
        if (k <= 0) {
            break;                  // the peer closed, timed out or failed
        }
        n += (size_t)k;
        if (head != MOY_HTTP_OK) {
            head = moy_http_parse(buf, n, r);
            if (head == MOY_HTTP_BAD) {
                break;
            }
        }
        if (head == MOY_HTTP_OK && n - r->head_end >= r->clen) {
            break;
        }
    }
    *got = n;
    if (head != MOY_HTTP_OK) {
        head = moy_http_parse(buf, n, r);
    }
    return head == MOY_HTTP_OK ? MOY_HTTP_OK : MOY_HTTP_BAD;
}

size_t moy_http_recv_more(int fd, char *buf, size_t n, size_t cap) {
    uint32_t end = moy_net_ms() + MOY_HTTP_BODY_MS;
    while (n < cap && recv_wait(fd, end)) {
        ssize_t k = recv(fd, buf + n, cap - n < 1460u ? cap - n : 1460u, 0);
        if (k <= 0) {
            break;                  // the peer closed, timed out or failed
        }
        n += (size_t)k;
    }
    return n;
}

int moy_http_send(int fd, const void *p, size_t n) {
    const char *c = p;
    while (n > 0) {
        ssize_t k = send(fd, c, n, MSG_NOSIGNAL);
        if (k <= 0) {
            return -1;
        }
        c += k;
        n -= (size_t)k;
    }
    return 0;
}

void moy_http_close(int fd) {
    if (fd >= 0) {
        close(fd);
    }
}

int moy_udp_listen(uint16_t port) {
    int fd = socket(AF_INET, SOCK_DGRAM, 0);
    if (fd < 0) {
        return -errno;
    }
    int one = 1;
    setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &one, sizeof(one));
    struct sockaddr_in a;
    memset(&a, 0, sizeof(a));
    a.sin_family = AF_INET;
    a.sin_port = htons(port);
    a.sin_addr.s_addr = htonl(INADDR_ANY);
    if (bind(fd, (struct sockaddr *)&a, sizeof(a)) != 0) {
        int e = errno;
        close(fd);
        return -(e ? e : 1);
    }
    fcntl(fd, F_SETFL, fcntl(fd, F_GETFL, 0) | O_NONBLOCK);
    return fd;
}

uint16_t moy_udp_port(int fd) {
    struct sockaddr_in a;
    socklen_t len = sizeof(a);
    if (getsockname(fd, (struct sockaddr *)&a, &len) != 0) {
        return 0;
    }
    return ntohs(a.sin_port);
}

int moy_udp_recv(int fd, void *buf, size_t cap, uint8_t from[MOY_UDP_ADDR]) {
    struct sockaddr_in a;
    socklen_t len = sizeof(a);
    ssize_t k = recvfrom(fd, buf, cap, 0, (struct sockaddr *)&a, &len);
    if (k <= 0) {
        return 0;
    }
    memcpy(from, &a, sizeof(a) < MOY_UDP_ADDR ? sizeof(a) : MOY_UDP_ADDR);
    return (int)k;
}

int moy_udp_send(int fd, const void *buf, size_t n, const uint8_t to[MOY_UDP_ADDR]) {
    struct sockaddr_in a;
    memset(&a, 0, sizeof(a));
    memcpy(&a, to, sizeof(a) < MOY_UDP_ADDR ? sizeof(a) : MOY_UDP_ADDR);
    return sendto(fd, buf, n, 0, (struct sockaddr *)&a, sizeof(a)) == (ssize_t)n ? 0 : -1;
}

// Whether fd or, where it is one, fd `b` has bytes within `ms`.
static int readable(int a, int b, uint32_t ms) {
    fd_set r;
    FD_ZERO(&r);
    if (a >= 0) {
        FD_SET(a, &r);
    }
    if (b >= 0) {
        FD_SET(b, &r);
    }
    struct timeval tv = {(long)(ms / 1000u), (long)(ms % 1000u) * 1000L};
    return select((a > b ? a : b) + 1, &r, NULL, NULL, &tv) != 0;
}

// THE WAKE is a UDP socket of the loopback's, connected to itself: lwIP's
// select() waits on sockets alone, and a second task's send() to one is safe.
int moy_wake_open(void) {
    struct sockaddr_in a;
    socklen_t an = sizeof a;
    memset(&a, 0, sizeof a);
    a.sin_family = AF_INET;
    a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    int fd = socket(AF_INET, SOCK_DGRAM, 0);
    if (fd < 0) {
        return -errno;
    }
    if (bind(fd, (struct sockaddr *)&a, sizeof a) != 0
        || getsockname(fd, (struct sockaddr *)&a, &an) != 0
        || connect(fd, (struct sockaddr *)&a, sizeof a) != 0) {
        int e = errno;
        close(fd);
        return -(e ? e : 1);
    }
    fcntl(fd, F_SETFL, fcntl(fd, F_GETFL, 0) | O_NONBLOCK);
    return fd;
}

void moy_wake_give(int wake) {
    send(wake, "", 1, 0);               // one that finds no room finds one waiting
}

void moy_wake_close(int wake) {
    close(wake);
}
#endif

// -- the board's pins (the Zero: MOY_NET_GPIO_ROUTE over its gpio lease row) -------

#if defined(ESP_PLATFORM) && defined(MOY_NET_GPIO_ROUTE) && defined(MOY_LEASE_GPIO_PINS)
#include "driver/gpio.h"

static const uint8_t s_gpio_pins[] = { MOY_LEASE_GPIO_PINS };
#define GPIO_N ((int)sizeof(s_gpio_pins))
static uint8_t s_gpio_mode[GPIO_N];     // 0 untouched, 1 input, 2 output

static int gpio_slot(int pin) {
    for (int i = 0; i < GPIO_N; i++) {
        if (s_gpio_pins[i] == pin) {
            return i;
        }
    }
    return -1;
}

int moy_gpio_pins(const uint8_t **pins) {
    *pins = s_gpio_pins;
    return GPIO_N;
}

int moy_gpio_drive(int pin, int level) {
    int i = gpio_slot(pin);
    if (i < 0) {
        return -1;
    }
    if (s_gpio_mode[i] != 2) {
        gpio_reset_pin((gpio_num_t)pin);
        // Input too, so a read of a driven pin answers its level without
        // reconfiguring it.
        if (gpio_set_direction((gpio_num_t)pin, GPIO_MODE_INPUT_OUTPUT) != ESP_OK) {
            return -1;
        }
        s_gpio_mode[i] = 2;
    }
    return gpio_set_level((gpio_num_t)pin, level ? 1 : 0) == ESP_OK ? 0 : -1;
}

void moy_gpio_reset(int pin) {
    int i = gpio_slot(pin);
    if (i >= 0) {
        s_gpio_mode[i] = 0;
    }
}

int moy_gpio_sense(int pin) {
    int i = gpio_slot(pin);
    if (i < 0) {
        return -1;
    }
    if (s_gpio_mode[i] == 0) {
        gpio_reset_pin((gpio_num_t)pin);
        gpio_set_direction((gpio_num_t)pin, GPIO_MODE_INPUT);
        gpio_set_pull_mode((gpio_num_t)pin, GPIO_PULLUP_ONLY);
        s_gpio_mode[i] = 1;
    }
    return gpio_get_level((gpio_num_t)pin) ? 1 : 0;
}
#endif

// -- the client's connection and the slot -------------------------------------------

#if defined(ESP_PLATFORM)
#include <netdb.h>
#include <stdbool.h>
#include <stdlib.h>
#include "esp_flash.h"
#include "esp_flash_partitions.h"
#include "esp_image_format.h"
#include "esp_ota_ops.h"
#include "esp_partition.h"
#include "mbedtls/net_sockets.h"
#include "mbedtls/platform_time.h"
#include "mbedtls/ssl.h"
#include "moy_seal.h"
#include "moy_nvs.h"
#if defined(MBEDTLS_SSL_PROTO_TLS1_3) || defined(MBEDTLS_USE_PSA_CRYPTO)
#include "psa/crypto.h"
#endif
#if defined(CONFIG_MBEDTLS_CERTIFICATE_BUNDLE)
#include "esp_crt_bundle.h"
// The bundle's own check, which esp_crt_bundle_attach installs and the
// image's verify callback below wraps.
extern int esp_crt_verify_callback(void *buf, mbedtls_x509_crt *crt, int depth,
                                   uint32_t *flags);
#endif

// The kernel's task watchdog, fed while the frame loop has it armed: a
// connect or a read that waits is the console waiting on purpose.
#include "moy_kernel.h"
#pragma weak moy_kernel_watchdog
#pragma weak moy_kernel_feed
#pragma weak moy_kernel_watch_off
#pragma weak moy_kernel_watch_on

static void tick(void) {
    static uint32_t last;
    uint32_t t, g, f, now = moy_net_ms();
    if (moy_kernel_feed != NULL && moy_kernel_watchdog != NULL && now - last >= 500u
        && moy_kernel_watchdog(&t, &g, &f, false)) {
        last = now;
        moy_kernel_feed();
    }
}

#define CONN_WAIT_MS 500            // one socket wait; a tick between two

typedef struct {
    int fd;
    uint8_t tls;
    uint8_t now;                    // moy_conn_read_now's look: a record's missing bytes are not waited for
    mbedtls_ssl_context ssl;
    mbedtls_ssl_config conf;
    int64_t seen;                   // the verified leaf's start date, Unix time
} conn_t;

static int rng(void *ctx, unsigned char *out, size_t n) {
    (void)ctx;
    moy_seal_random(out, n);
    return 0;
}

int moy_conn_verifies(void) {
    #if defined(CONFIG_MBEDTLS_CERTIFICATE_BUNDLE)
    return 1;
    #else
    return 0;
    #endif
}

#if defined(CONFIG_MBEDTLS_CERTIFICATE_BUNDLE)
// A certificate's dates read the clock by moy_net.h's rule
// (moy_clock_cert_time): NTP's answer while it sits between the floor and
// MOY_CLOCK_LEAP_MAX past it, else the floor. Before NTP answers a board's
// clock is the uptime, so it reads as the floor: a certificate that expired
// before the floor is refused, and one issued after it is not held to its
// start date (the usual case for 90-day certificates).
//
// THE FLOOR is the newest of the day this image was built and SEEN: the
// newest start date of a leaf certificate whose handshake verified, kept in
// NVS. A CA signed that date, so the time was past it when the board saw it,
// and the floor follows the real time to within a certificate's age; NVS is
// written only when SEEN rises by a day or more.
#pragma weak moy_clock_state

#define CLOCK_WAIT_MS 3000          // a first answer a handshake waits for
#define SEEN_NS "moy_net"
#define SEEN_KEY "cert_seen"
#define SEEN_STEP 86400

// mbedTLS takes newlib for a C library without gmtime_r and calls gmtime,
// which makes each task that checks a certificate a struct tm of its own and
// keeps it while the task lives: 36 bytes that lay between a handshake's
// buffers and parted the free run they leave (a P4's largest block 191,700
// bytes for 203,448, 2026-12-31).
struct tm *__wrap_mbedtls_platform_gmtime_r(const mbedtls_time_t *tt, struct tm *tm);
struct tm *__wrap_mbedtls_platform_gmtime_r(const mbedtls_time_t *tt, struct tm *tm) {
    return gmtime_r(tt, tm);
}

static mbedtls_time_t (*s_clock)(mbedtls_time_t *);
static int64_t s_floor, s_seen, s_seen_kept;

static int64_t answer(void) {
    int64_t at = 0;
    if (moy_clock_state == NULL || moy_clock_state(&at) != MOY_CLOCK_SYNCED) {
        return 0;
    }
    return at;
}

void moy_net_clock_load(void) {
    nvs_handle_t h;
    int64_t t = 0;
    if (moy_nvs_open(SEEN_NS, NVS_READONLY, &h) == ESP_OK) {
        if (nvs_get_i64(h, SEEN_KEY, &t) != ESP_OK) {
            t = 0;
        }
        nvs_close(h);
    }
    s_seen_kept = t;
    int64_t b = moy_clock_build_day();
    s_floor = t > b ? t : b;
}

static void seen_raise(int64_t t) {
    if (t <= s_floor) {
        return;
    }
    s_floor = s_seen = t;
}

// Kept by whichever verified handshake runs on an internal stack, which
// moy_fetch's worker has not (moy_nvs.h).
static void seen_keep(void) {
    int64_t t = s_seen;
    nvs_handle_t h;
    if (t - s_seen_kept < SEEN_STEP) {
        return;
    }
    if (moy_nvs_here() && moy_nvs_open(SEEN_NS, NVS_READWRITE, &h) == ESP_OK) {
        if (nvs_set_i64(h, SEEN_KEY, t) == ESP_OK && nvs_commit(h) == ESP_OK) {
            s_seen_kept = t;
        }
        nvs_close(h);
    }
}

// The station is up for this handshake, so a request NTP has out is waited
// for, briefly: its answer is what makes the dates exact.
static void await_clock(void) {
    if (moy_clock_state == NULL) {
        return;
    }
    uint32_t t0 = moy_net_ms();
    while (moy_clock_state(NULL) == MOY_CLOCK_ASKING && moy_net_ms() - t0 < CLOCK_WAIT_MS) {
        moy_net_sleep_ms(50);
        tick();
    }
}

static mbedtls_time_t tls_now(mbedtls_time_t *t) {
    mbedtls_time_t n = s_clock != NULL ? s_clock(NULL) : 0;
    n = (mbedtls_time_t)moy_clock_cert_time(n, s_floor, answer());
    if (t != NULL) {
        *t = n;
    }
    return n;
}

// Each certificate of the chain, the leaf last (depth 0): a leaf that checks
// leaves its start date for the handshake's end to raise the floor by.
static int verify(void *ctx, mbedtls_x509_crt *crt, int depth, uint32_t *flags) {
    conn_t *c = ctx;
    mbedtls_time_t n = s_clock != NULL ? s_clock(NULL) : 0;
    if (!moy_clock_future_counts(n, s_floor, answer())) {
        *flags &= ~(uint32_t)MBEDTLS_X509_BADCERT_FUTURE;
    }
    int r = esp_crt_verify_callback(NULL, crt, depth, flags);
    if (depth == 0 && r == 0 && *flags == 0) {
        const mbedtls_x509_time *f = &crt->valid_from;
        c->seen = moy_clock_civil(f->year, f->mon, f->day, f->hour, f->min, f->sec);
    }
    return r;
}

static int verify_setup(conn_t *c) {
    await_clock();
    if (mbedtls_time != tls_now) {
        s_clock = mbedtls_time;
        mbedtls_platform_set_time(tls_now);
    }
    if (esp_crt_bundle_attach(&c->conf) != ESP_OK) {
        return -1;
    }
    mbedtls_ssl_conf_authmode(&c->conf, MBEDTLS_SSL_VERIFY_REQUIRED);
    mbedtls_ssl_conf_verify(&c->conf, verify, c);
    return 0;
}
#endif

static int bio_send(void *ctx, const unsigned char *b, size_t n) {
    int k = send(((conn_t *)ctx)->fd, b, n, 0);
    if (k < 0) {
        return errno == EAGAIN || errno == EWOULDBLOCK ? MBEDTLS_ERR_SSL_WANT_WRITE
               : MBEDTLS_ERR_NET_SEND_FAILED;
    }
    return k;
}

static int bio_recv(void *ctx, unsigned char *b, size_t n) {
    conn_t *c = ctx;
    int k = recv(c->fd, b, n, c->now ? MSG_DONTWAIT : 0);
    if (k < 0) {
        return errno == EAGAIN || errno == EWOULDBLOCK ? MBEDTLS_ERR_SSL_WANT_READ
               : MBEDTLS_ERR_NET_RECV_FAILED;
    }
    return k;
}

static void conn_free(conn_t *c) {
    if (c->tls) {
        mbedtls_ssl_free(&c->ssl);
        mbedtls_ssl_config_free(&c->conf);
    }
    if (c->fd >= 0) {
        close(c->fd);
    }
    moy_net_free(c);
}

int moy_conn_open(const char *host, uint16_t port, int tls, void **out) {
    *out = NULL;
    if (offline()) {
        return -MOY_NET_ENET;
    }
    if (tls == MOY_CONN_TLS && !moy_conn_verifies()) {
        return -MOY_HTTPC_ETLS;
    }
    char ps[8];
    snprintf(ps, sizeof(ps), "%u", (unsigned)port);
    struct addrinfo hints, *ai = NULL;
    memset(&hints, 0, sizeof(hints));
    hints.ai_family = AF_INET;
    hints.ai_socktype = SOCK_STREAM;
    // lwIP gives a server that does not answer about 7 s and asks up to
    // three, in one call: past the watchdog's 15 s.
    bool off = moy_kernel_watch_off != NULL && moy_kernel_watch_off();
    int found = getaddrinfo(host, ps, &hints, &ai);
    if (off) {
        moy_kernel_watch_on();
    }
    if (found != 0 || ai == NULL) {
        return -EHOSTUNREACH;
    }
    conn_t *c = moy_net_alloc(sizeof(conn_t));
    if (c == NULL) {
        freeaddrinfo(ai);
        return -ENOMEM;
    }
    c->fd = socket(ai->ai_family, ai->ai_socktype, ai->ai_protocol);
    if (c->fd < 0) {
        freeaddrinfo(ai);
        moy_net_free(c);
        return -ENOMEM;
    }
    // The connect without blocking, waited out in ticks.
    fcntl(c->fd, F_SETFL, fcntl(c->fd, F_GETFL, 0) | O_NONBLOCK);
    int rc = connect(c->fd, ai->ai_addr, ai->ai_addrlen);
    freeaddrinfo(ai);
    if (rc != 0 && errno != EINPROGRESS) {
        rc = -errno;
        conn_free(c);
        return rc;
    }
    if (rc != 0) {
        uint32_t t0 = moy_net_ms();
        for (;;) {
            fd_set w;
            FD_ZERO(&w);
            FD_SET(c->fd, &w);
            struct timeval tv = {0, CONN_WAIT_MS * 1000};
            int k = select(c->fd + 1, NULL, &w, NULL, &tv);
            tick();
            if (k > 0) {
                int err = 0;
                socklen_t len = sizeof(err);
                getsockopt(c->fd, SOL_SOCKET, SO_ERROR, &err, &len);
                if (err != 0) {
                    conn_free(c);
                    return -err;
                }
                break;
            }
            if (k < 0 || out_of_time(t0)) {
                conn_free(c);
                return -ETIMEDOUT;
            }
        }
    }
    fcntl(c->fd, F_SETFL, fcntl(c->fd, F_GETFL, 0) & ~O_NONBLOCK);
    timeout(c->fd, SO_RCVTIMEO, CONN_WAIT_MS);
    timeout(c->fd, SO_SNDTIMEO, MOY_HTTPC_IO_MS);
    if (tls == MOY_CONN_PLAIN) {
        *out = c;
        return 0;
    }
    #if defined(MBEDTLS_SSL_PROTO_TLS1_3) || defined(MBEDTLS_USE_PSA_CRYPTO)
    psa_crypto_init();
    #endif
    c->tls = 1;
    c->now = 0;
    c->seen = 0;
    mbedtls_ssl_init(&c->ssl);
    mbedtls_ssl_config_init(&c->conf);
    rc = mbedtls_ssl_config_defaults(&c->conf, MBEDTLS_SSL_IS_CLIENT,
                                     MBEDTLS_SSL_TRANSPORT_STREAM, MBEDTLS_SSL_PRESET_DEFAULT);
    if (rc == 0) {
        if (tls == MOY_CONN_TLS_SIGNED) {
            // The updater's: no certificate is verified, the manifest's
            // signature decides what installs (moy_ota.h).
            mbedtls_ssl_conf_authmode(&c->conf, MBEDTLS_SSL_VERIFY_NONE);
        }
        #if defined(CONFIG_MBEDTLS_CERTIFICATE_BUNDLE)
        else if (verify_setup(c) != 0) {
            rc = -1;
        }
        #endif
    }
    if (rc == 0) {
        mbedtls_ssl_conf_rng(&c->conf, rng, NULL);
        rc = mbedtls_ssl_setup(&c->ssl, &c->conf);
    }
    if (rc == 0) {
        rc = mbedtls_ssl_set_hostname(&c->ssl, host);
    }
    if (rc != 0) {
        conn_free(c);
        return -ENOMEM;
    }
    mbedtls_ssl_set_bio(&c->ssl, c, bio_send, bio_recv, NULL);
    uint32_t t0 = moy_net_ms();
    while ((rc = mbedtls_ssl_handshake(&c->ssl)) != 0) {
        tick();
        if ((rc != MBEDTLS_ERR_SSL_WANT_READ && rc != MBEDTLS_ERR_SSL_WANT_WRITE)
            || out_of_time(t0)) {
            conn_free(c);
            return rc == MBEDTLS_ERR_SSL_WANT_READ ? -ETIMEDOUT
                   : rc == MBEDTLS_ERR_X509_CERT_VERIFY_FAILED
                     || rc == MBEDTLS_ERR_X509_FATAL_ERROR ? -MOY_HTTPC_ECERT
                   : -ECONNABORTED;
        }
    }
    #if defined(CONFIG_MBEDTLS_CERTIFICATE_BUNDLE)
    if (c->seen != 0 && mbedtls_ssl_get_verify_result(&c->ssl) == 0) {
        seen_raise(c->seen);
        seen_keep();
    }
    #endif
    *out = c;
    return 0;
}

// One attempt, at most a socket's CONN_WAIT_MS: -MOY_HTTPC_EAGAIN for nothing yet.
static int read_once(conn_t *c, void *p, size_t n) {
    if (!c->tls) {
        int k = recv(c->fd, p, n, 0);
        return k >= 0 ? k : errno == EAGAIN || errno == EWOULDBLOCK ? -MOY_HTTPC_EAGAIN : -errno;
    }
    int k = mbedtls_ssl_read(&c->ssl, p, n);
    if (k >= 0 || k == MBEDTLS_ERR_SSL_PEER_CLOSE_NOTIFY) {
        return k >= 0 ? k : 0;
    }
    if (k != MBEDTLS_ERR_SSL_WANT_READ && k != MBEDTLS_ERR_SSL_WANT_WRITE
        #ifdef MBEDTLS_ERR_SSL_RECEIVED_NEW_SESSION_TICKET
        && k != MBEDTLS_ERR_SSL_RECEIVED_NEW_SESSION_TICKET
        #endif
        ) {
        return k == MBEDTLS_ERR_NET_RECV_FAILED ? -ECONNRESET : -EIO;
    }
    return -MOY_HTTPC_EAGAIN;
}

int moy_conn_read(void *conn, void *p, size_t n) {
    uint32_t t0 = moy_net_ms();
    for (;;) {
        int k = read_once(conn, p, n);
        if (k != -MOY_HTTPC_EAGAIN) {
            return k;
        }
        tick();
        if (out_of_time(t0)) {
            return -ETIMEDOUT;
        }
    }
}

int moy_conn_read_wait(void *conn, void *p, size_t n, uint32_t ms) {
    conn_t *c = conn;
    if (c->tls && mbedtls_ssl_get_bytes_avail(&c->ssl) > 0) {
        return moy_conn_read(conn, p, n);
    }
    fd_set r;
    FD_ZERO(&r);
    FD_SET(c->fd, &r);
    struct timeval tv = {(long)(ms / 1000u), (long)(ms % 1000u) * 1000L};
    int k = select(c->fd + 1, &r, NULL, NULL, &tv);
    if (k == 0) {
        return -MOY_HTTPC_EAGAIN;
    }
    if (k < 0) {
        return -errno;
    }
    if (c->tls) {
        return moy_conn_read(conn, p, n);   // a record's bytes have begun to arrive
    }
    k = recv(c->fd, p, n, 0);
    if (k >= 0) {
        return k;
    }
    return errno == EAGAIN || errno == EWOULDBLOCK ? -MOY_HTTPC_EAGAIN : -errno;
}

static int buffered(const conn_t *c) {
    return c->tls && mbedtls_ssl_get_bytes_avail(&c->ssl) > 0;
}

int moy_conn_read_now(void *conn, void *p, size_t n) {
    conn_t *c = conn;
    if (!buffered(c) && !readable(c->fd, -1, 0)) {
        return -MOY_HTTPC_EAGAIN;
    }
    c->now = 1;
    int k = read_once(c, p, n);
    c->now = 0;
    return k;
}

uint32_t moy_conn_here(void *conn) {
    struct sockaddr_in a = {0};
    socklen_t n = sizeof a;
    return getsockname(((conn_t *)conn)->fd, (struct sockaddr *)&a, &n) == 0 ? a.sin_addr.s_addr : 0u;
}

bool moy_conn_mine(void *conn) {
    return fd_mine(((conn_t *)conn)->fd);
}

void moy_conn_wait(void *conn, int wake, uint32_t ms) {
    char b[4];
    if (conn == NULL || !buffered(conn)) {
        readable(conn != NULL ? ((conn_t *)conn)->fd : -1, wake, ms);
    }
    while (recv(wake, b, sizeof b, 0) > 0) {
    }
}

int moy_conn_write(void *conn, const void *p, size_t n) {
    conn_t *c = conn;
    const unsigned char *b = p;
    uint32_t t0 = moy_net_ms();
    while (n > 0) {
        int k = c->tls ? mbedtls_ssl_write(&c->ssl, b, n) : send(c->fd, b, n, 0);
        if (k > 0) {
            b += k;
            n -= (size_t)k;
            continue;
        }
        if (c->tls && k != MBEDTLS_ERR_SSL_WANT_READ && k != MBEDTLS_ERR_SSL_WANT_WRITE) {
            return -EIO;
        }
        if (!c->tls && k < 0 && errno != EAGAIN && errno != EWOULDBLOCK) {
            return -errno;
        }
        tick();
        if (out_of_time(t0)) {
            return -ETIMEDOUT;
        }
    }
    return 0;
}

void moy_conn_close(void *conn) {
    if (conn != NULL) {
        conn_free(conn);
    }
}

int moy_conn_from(int fd, void **conn) {
    conn_t *c = moy_net_alloc(sizeof(conn_t));
    if (c == NULL) {
        close(fd);
        return -ENOMEM;
    }
    c->fd = fd;
    *conn = c;
    return 0;
}

int moy_conn_alive(void *conn) {
    conn_t *c = conn;
    if (offline() || (c->tls && mbedtls_ssl_get_bytes_avail(&c->ssl) > 0)) {
        return 0;
    }
    fd_set r;
    FD_ZERO(&r);
    FD_SET(c->fd, &r);
    struct timeval tv = {0, 0};
    return select(c->fd + 1, &r, NULL, NULL, &tv) == 0;
}

// The pool's reaper: one timer, whose callback runs on the esp_timer task.
// Made at the boot (moy_wifi_reserve), where its block splits no free run, or
// at its first arming, under the pool's lock.
#include "esp_timer.h"
static esp_timer_handle_t s_reap;

static void reap(void *arg) {
    (void)arg;
    moy_httpc_pool_reap();
}

int moy_net_reap_ready(void) {
    if (s_reap == NULL) {
        const esp_timer_create_args_t a = {.callback = reap, .name = "moy_httpc"};
        if (esp_timer_create(&a, &s_reap) != ESP_OK) {
            s_reap = NULL;
        }
    }
    return s_reap != NULL;
}

void moy_net_reap_after(uint32_t ms) {
    if (!moy_net_reap_ready()) {
        return;
    }
    esp_timer_stop(s_reap);
    esp_timer_start_once(s_reap, (uint64_t)ms * 1000u);
}

// The inactive app slot, written as the copied-image path always has: each
// 4 KB sector erased as the write first reaches it, the image checked whole
// at close, and the bootloader pointed at it only by moy_slot_boot.
static const esp_partition_t *s_slot;
static uint32_t s_slot_off, s_slot_erased;
static uint8_t s_slot_closed;

int moy_slot_open(uint32_t size, uint32_t *cap) {
    s_slot = moy_slot_exists() ? esp_ota_get_next_update_partition(NULL) : NULL;
    s_slot_off = 0;
    s_slot_erased = 0;
    s_slot_closed = 0;
    if (s_slot == NULL) {
        *cap = 0;
        return -ENODEV;
    }
    *cap = s_slot->size;
    return size > s_slot->size ? -EFBIG : 0;
}

int moy_slot_write(const void *p, size_t n) {
    if (s_slot == NULL || s_slot_closed) {
        return -EBADF;
    }
    if (n > s_slot->size - s_slot_off) {
        return -ENOSPC;
    }
    uint32_t end = s_slot_off + (uint32_t)n;
    if (end > s_slot_erased) {
        uint32_t to = (end + 4095u) & ~4095u;          // whole 4 KB sectors
        if (esp_partition_erase_range(s_slot, s_slot_erased, to - s_slot_erased) != ESP_OK) {
            return -EIO;
        }
        s_slot_erased = to;
    }
    if (esp_partition_write(s_slot, s_slot_off, p, n) != ESP_OK) {
        return -EIO;
    }
    s_slot_off = end;
    tick();
    return 0;
}

int moy_slot_close(void) {
    if (s_slot == NULL) {
        return -EBADF;
    }
    esp_partition_pos_t pos = {.offset = s_slot->address, .size = s_slot->size};
    esp_image_metadata_t meta;
    if (esp_image_verify(ESP_IMAGE_VERIFY_SILENT, &pos, &meta) != ESP_OK) {
        s_slot = NULL;
        return -EINVAL;
    }
    s_slot_closed = 1;
    return 0;
}

int moy_slot_boot(char *label, size_t cap) {
    if (s_slot == NULL || !s_slot_closed) {
        return -EBADF;
    }
    esp_err_t e = esp_ota_set_boot_partition(s_slot);
    if (e != ESP_OK) {
        return -EIO;
    }
    snprintf(label, cap, "%s", s_slot->label);
    s_slot = NULL;
    return 0;
}

void moy_slot_abort(void) {
    s_slot = NULL;
    s_slot_closed = 0;
}

int moy_slot_exists(void) {
    // One app slot wraps to itself: ESP-IDF's next slot is then the running one.
    const esp_partition_t *next = esp_ota_get_next_update_partition(NULL);
    return next != NULL && next != esp_ota_get_running_partition();
}

// THE INSTALLER (moy_ota.h): the factory app, when it is native/moy_installer
// and the board has no second slot. Its version string says which sources it
// reads ("moyinst1 card net"), so what the OS offers is what the installed
// installer speaks, whatever image it was cabled with.
static const esp_partition_t *factory_part(void) {
    if (moy_slot_exists()) {
        return NULL;
    }
    return esp_partition_find_first(ESP_PARTITION_TYPE_APP, ESP_PARTITION_SUBTYPE_APP_FACTORY,
                                    NULL);
}

// Whether the partition holds a whole image: checked once a boot, and again
// after the OS writes it (-1: not yet checked).
static int8_t s_inst_whole = -1;

static int part_verifies(const esp_partition_t *f) {
    esp_partition_pos_t pos = {.offset = f->address, .size = f->size};
    esp_image_metadata_t meta;
    return esp_image_verify(ESP_IMAGE_VERIFY_SILENT, &pos, &meta) == ESP_OK;
}

static const esp_partition_t *installer_part(esp_app_desc_t *desc) {
    const esp_partition_t *f = factory_part();
    if (f == NULL || esp_ota_get_partition_description(f, desc) != ESP_OK
        || strcmp(desc->project_name, "moy_installer") != 0
        || strncmp(desc->version, "moyinst1", 8) != 0) {
        return NULL;
    }
    if (s_inst_whole < 0) {
        s_inst_whole = (int8_t)part_verifies(f);
    }
    return s_inst_whole ? f : NULL;
}

int moy_installer_speaks(void) {
    esp_app_desc_t d;
    return installer_part(&d) == NULL ? 0 : moy_installer_speaks_of(d.version);
}

// THE INSTALLER'S UPDATE (moy_ota.h): the first sector erased at open and
// written last, from `s_inst_head`.
#define INST_HEAD 4096u
static const esp_partition_t *s_inst;
static uint8_t *s_inst_head;
static uint32_t s_inst_off, s_inst_erased;

uint32_t moy_inst_room(void) {
    const esp_partition_t *f = factory_part();
    return f != NULL ? f->size : 0;
}

void *moy_inst_hold(size_t n) {
    return moy_kalloc(n, MOY_LIFE_RUN, MOY_KMEM_PSRAM);
}

int moy_inst_open(uint32_t size, uint32_t *cap) {
    moy_inst_abort();
    const esp_partition_t *f = factory_part();
    *cap = f != NULL ? f->size : 0;
    if (f == NULL) {
        return -ENODEV;
    }
    if (size > f->size) {
        return -EFBIG;
    }
    if (s_inst_head == NULL) {
        s_inst_head = moy_net_alloc(INST_HEAD);
        if (s_inst_head == NULL) {
            return -ENOMEM;
        }
    }
    s_inst_whole = 0;
    if (esp_partition_erase_range(f, 0, INST_HEAD) != ESP_OK) {
        return -EIO;
    }
    memset(s_inst_head, 0xff, INST_HEAD);
    s_inst = f;
    s_inst_off = 0;
    s_inst_erased = INST_HEAD;
    return 0;
}

int moy_inst_write(const void *p, size_t n) {
    if (s_inst == NULL) {
        return -EBADF;
    }
    if (n > s_inst->size - s_inst_off) {
        return -ENOSPC;
    }
    const uint8_t *b = p;
    if (s_inst_off < INST_HEAD) {
        size_t k = INST_HEAD - s_inst_off < n ? INST_HEAD - s_inst_off : n;
        memcpy(s_inst_head + s_inst_off, b, k);
        s_inst_off += (uint32_t)k;
        b += k;
        n -= k;
    }
    if (n == 0) {
        return 0;
    }
    uint32_t end = s_inst_off + (uint32_t)n;
    if (end > s_inst_erased) {
        uint32_t to = (end + 4095u) & ~4095u;
        if (esp_partition_erase_range(s_inst, s_inst_erased, to - s_inst_erased) != ESP_OK) {
            return -EIO;
        }
        s_inst_erased = to;
    }
    if (esp_partition_write(s_inst, s_inst_off, b, n) != ESP_OK) {
        return -EIO;
    }
    s_inst_off = end;
    tick();
    return 0;
}

int moy_inst_close(const char *speaks) {
    const esp_partition_t *f = s_inst;
    if (f == NULL) {
        return -EBADF;
    }
    s_inst = NULL;
    uint32_t head = s_inst_off < INST_HEAD ? s_inst_off : INST_HEAD;
    esp_app_desc_t d;
    int rc = esp_partition_write(f, 0, s_inst_head, head) == ESP_OK ? 0 : -EIO;
    if (rc == 0 && !part_verifies(f)) {
        rc = -EINVAL;
    }
    if (rc == 0 && (esp_ota_get_partition_description(f, &d) != ESP_OK
                    || strcmp(d.project_name, "moy_installer") != 0
                    || strncmp(d.version, speaks, sizeof(d.version)) != 0)) {
        rc = -EBADMSG;
    }
    if (rc != 0) {
        esp_partition_erase_range(f, 0, INST_HEAD);
        s_inst_whole = 0;
        return rc;
    }
    s_inst_whole = 1;
    return 0;
}

void moy_inst_abort(void) {
    s_inst = NULL;                  // its first sector was erased at open
}

int moy_installer_current(uint32_t size, const char *sha_hex) {
    const esp_partition_t *f = factory_part();
    uint8_t want[32], got[32];
    if (f == NULL || size == 0 || size > f->size || sha_hex == NULL
        || !moy_hex_decode(sha_hex, strlen(sha_hex), want, 32)) {
        return 0;
    }
    uint8_t *buf = moy_net_alloc(INST_HEAD);
    if (buf == NULL) {
        return 0;
    }
    moy_sha256_t sha;
    moy_sha256_init(&sha);
    int ok = 1;
    for (uint32_t at = 0; at < size && ok; at += INST_HEAD) {
        uint32_t k = size - at < INST_HEAD ? size - at : INST_HEAD;
        ok = esp_partition_read(f, at, buf, k) == ESP_OK;
        moy_sha256_update(&sha, buf, k);
    }
    moy_net_free(buf);
    moy_sha256_final(&sha, got);
    return ok && memcmp(got, want, 32) == 0;
}

int moy_installer_boot(const char *manifest, size_t n) {
    esp_app_desc_t d;
    const esp_partition_t *f = installer_part(&d);
    if (f == NULL) {
        return -ENODEV;
    }
    esp_partition_pos_t pos = {.offset = f->address, .size = f->size};
    esp_image_metadata_t meta;
    if (esp_image_verify(ESP_IMAGE_VERIFY_SILENT, &pos, &meta) != ESP_OK) {
        return -EINVAL;
    }
    nvs_handle_t h;
    if (moy_nvs_open(MOY_INSTALLER_NVS, NVS_READWRITE, &h) != ESP_OK) {
        return -EIO;
    }
    esp_err_t e = manifest != NULL ? nvs_set_blob(h, MOY_INSTALLER_WANT, manifest, n)
                                   : nvs_erase_key(h, MOY_INSTALLER_WANT);
    if (e == ESP_ERR_NVS_NOT_FOUND) {
        e = ESP_OK;
    }
    if (e == ESP_OK) {
        e = nvs_commit(h);
    }
    nvs_close(h);
    if (e != ESP_OK) {
        return -EIO;
    }
    return esp_ota_set_boot_partition(f) == ESP_OK ? 0 : -EIO;
}

void moy_installer_forget(void) {
    nvs_handle_t h;
    if (moy_nvs_open(MOY_INSTALLER_NVS, NVS_READWRITE, &h) != ESP_OK) {
        return;
    }
    if (nvs_erase_key(h, MOY_INSTALLER_WANT) == ESP_OK) {
        nvs_commit(h);
    }
    nvs_close(h);
}

int moy_table_read(uint32_t at, void *p, size_t n) {
    if (at + n > ESP_PARTITION_TABLE_MAX_LEN) {
        return -EINVAL;
    }
    return esp_flash_read(NULL, p, ESP_PARTITION_TABLE_OFFSET + at, n) == ESP_OK ? 0 : -EIO;
}

#if __has_include("moy_code.h")
#include "moy_code.h"
#else
bool moy_code_exists(void);
#endif
#pragma weak moy_code_exists

int moy_store_area(void) {
    return moy_code_exists != NULL && moy_code_exists();
}

#elif MOY_NET_POSIX
#include <netdb.h>

// The host's connection: plain TCP; TLS is the boards'.
typedef struct {
    int fd;
} conn_t;

int moy_conn_verifies(void) {
    return 0;
}

int moy_conn_open(const char *host, uint16_t port, int tls, void **out) {
    *out = NULL;
    if (offline()) {
        return -MOY_NET_ENET;
    }
    if (tls != MOY_CONN_PLAIN) {
        return -EPROTONOSUPPORT;
    }
    char ps[8];
    snprintf(ps, sizeof(ps), "%u", (unsigned)port);
    struct addrinfo hints, *ai = NULL;
    memset(&hints, 0, sizeof(hints));
    hints.ai_family = AF_INET;
    hints.ai_socktype = SOCK_STREAM;
    if (getaddrinfo(host, ps, &hints, &ai) != 0 || ai == NULL) {
        return -EHOSTUNREACH;
    }
    conn_t *c = moy_net_alloc(sizeof(conn_t));
    c->fd = socket(ai->ai_family, ai->ai_socktype, ai->ai_protocol);
    int rc = c->fd < 0 ? -errno : connect(c->fd, ai->ai_addr, ai->ai_addrlen) != 0 ? -errno : 0;
    freeaddrinfo(ai);
    if (rc != 0) {
        if (c->fd >= 0) {
            close(c->fd);
        }
        moy_net_free(c);
        return rc;
    }
    timeout(c->fd, SO_RCVTIMEO, 50);    // a look at the time between
    timeout(c->fd, SO_SNDTIMEO, MOY_HTTPC_IO_MS);
    *out = c;
    return 0;
}

int moy_conn_read(void *conn, void *p, size_t n) {
    uint32_t t0 = moy_net_ms();
    for (;;) {
        ssize_t k = recv(((conn_t *)conn)->fd, p, n, 0);
        if (k >= 0) {
            return (int)k;
        }
        if (errno != EAGAIN && errno != EWOULDBLOCK) {
            return -errno;
        }
        if (out_of_time(t0)) {
            return -ETIMEDOUT;
        }
    }
}

int moy_conn_read_wait(void *conn, void *p, size_t n, uint32_t ms) {
    int fd = ((conn_t *)conn)->fd;
    fd_set r;
    FD_ZERO(&r);
    FD_SET(fd, &r);
    struct timeval tv = {(long)(ms / 1000u), (long)(ms % 1000u) * 1000L};
    int k = select(fd + 1, &r, NULL, NULL, &tv);
    if (k == 0) {
        return -MOY_HTTPC_EAGAIN;
    }
    if (k < 0) {
        return -errno;
    }
    return moy_conn_read(conn, p, n);
}

int moy_conn_read_now(void *conn, void *p, size_t n) {
    return moy_conn_read_wait(conn, p, n, 0);
}

int moy_conn_write(void *conn, const void *p, size_t n) {
    return moy_http_send(((conn_t *)conn)->fd, p, n) == 0 ? 0 : -EPIPE;
}

void moy_conn_close(void *conn) {
    if (conn != NULL) {
        close(((conn_t *)conn)->fd);
        moy_net_free(conn);
    }
}

int moy_conn_from(int fd, void **conn) {
    conn_t *c = moy_net_alloc(sizeof(conn_t));
    c->fd = fd;
    *conn = c;
    return 0;
}

uint32_t moy_conn_here(void *conn) {
    struct sockaddr_in a = {0};
    socklen_t n = sizeof a;
    return getsockname(((conn_t *)conn)->fd, (struct sockaddr *)&a, &n) == 0 ? a.sin_addr.s_addr : 0u;
}

bool moy_conn_mine(void *conn) {
    return fd_mine(((conn_t *)conn)->fd);
}

void moy_conn_wait(void *conn, int wake, uint32_t ms) {
    char b[4];
    readable(conn != NULL ? ((conn_t *)conn)->fd : -1, wake, ms);
    while (recv(wake, b, sizeof b, 0) > 0) {
    }
}

int moy_conn_alive(void *conn) {
    int fd = ((conn_t *)conn)->fd;
    if (offline()) {
        return 0;
    }
    fd_set r;
    FD_ZERO(&r);
    FD_SET(fd, &r);
    struct timeval tv = {0, 0};
    return select(fd + 1, &r, NULL, NULL, &tv) == 0;
}

void moy_net_reap_after(uint32_t ms) {
    (void)ms;
}

// The host's slot: memory the tests read back, `moy_slot_host_cap` bytes,
// checked at close as a board's is in its first byte alone. A write past
// `moy_slot_host_room` bytes fails ENOSPC as a flash that will not take them.
uint32_t moy_slot_host_cap = 4u << 20;
uint32_t moy_slot_host_room = 0xffffffffu;
uint8_t *moy_slot_host_data;
uint32_t moy_slot_host_n;
char moy_slot_host_booted[16];
static int s_open, s_closed;

int moy_slot_open(uint32_t size, uint32_t *cap) {
    *cap = moy_slot_host_cap;
    if (!moy_slot_exists()) {
        return -ENODEV;
    }
    moy_kfree(moy_slot_host_data);
    moy_slot_host_data = moy_kalloc(moy_slot_host_cap ? moy_slot_host_cap : 1, MOY_LIFE_KEPT, MOY_KMEM_LIBC);
    moy_slot_host_n = 0;
    s_open = 1;
    s_closed = 0;
    return size > moy_slot_host_cap ? -EFBIG : 0;
}

int moy_slot_write(const void *p, size_t n) {
    if (!s_open || s_closed) {
        return -EBADF;
    }
    if (n > moy_slot_host_cap - moy_slot_host_n
        || moy_slot_host_n + n > moy_slot_host_room) {
        return -ENOSPC;
    }
    memcpy(moy_slot_host_data + moy_slot_host_n, p, n);
    moy_slot_host_n += (uint32_t)n;
    return 0;
}

int moy_slot_close(void) {
    if (!s_open || moy_slot_host_n == 0 || moy_slot_host_data[0] != 0xE9) {
        s_open = 0;
        return -EINVAL;
    }
    s_closed = 1;
    return 0;
}

int moy_slot_boot(char *label, size_t cap) {
    if (!s_open || !s_closed) {
        return -EBADF;
    }
    snprintf(moy_slot_host_booted, sizeof(moy_slot_host_booted), "ota_1");
    snprintf(label, cap, "%s", moy_slot_host_booted);
    s_open = 0;
    return 0;
}

void moy_slot_abort(void) {
    s_open = 0;
    s_closed = 0;
}

// A host with a slot of 0 bytes has none (a one-slot board's), its
// partition table is `moy_table_host_n` bytes the tests write (0: none), and
// its store has a code area where they set `moy_store_host_area`.
uint8_t moy_table_host[MOY_OTA_TABLE_MAX];
uint32_t moy_table_host_n;
uint32_t moy_store_host_area;

int moy_slot_exists(void) {
    return moy_slot_host_cap != 0;
}

// The host's installer: what the tests set `moy_installer_host` to speak,
// and the request it was last handed (`moy_installer_host_want`, its length,
// -1 for none).
int moy_installer_host;
char moy_installer_host_want[MOY_OTA_MANIFEST_MAX];
int moy_installer_host_n = -1;

int moy_installer_speaks(void) {
    return moy_slot_exists() ? 0 : moy_installer_host;
}

// The host's installer partition: `moy_inst_host_cap` bytes (0: none), what
// the OS last wrote into it (`moy_inst_host_data`, `moy_inst_host_n` bytes),
// its first 4 KB kept aside until the close as a board's are. A whole image
// is one whose app description (at 0x20, as an ESP image's first segment
// carries it) names moy_installer and the version string the close asks for;
// it then speaks what that string says.
uint32_t moy_inst_host_cap = 1310720u;
uint8_t *moy_inst_host_data;
uint32_t moy_inst_host_n;
int moy_inst_host_holds = 1;        // 0: no memory for an image held whole
static uint8_t s_ih_head[4096];
static int s_ih_open;

uint32_t moy_inst_room(void) {
    return moy_slot_exists() ? 0 : moy_inst_host_cap;
}

void *moy_inst_hold(size_t n) {
    return moy_inst_host_holds ? moy_net_alloc(n) : NULL;
}

int moy_inst_open(uint32_t size, uint32_t *cap) {
    *cap = moy_slot_exists() ? 0 : moy_inst_host_cap;
    if (*cap == 0) {
        return -ENODEV;
    }
    if (size > *cap) {
        return -EFBIG;
    }
    moy_kfree(moy_inst_host_data);
    moy_inst_host_data = moy_kalloc(*cap, MOY_LIFE_KEPT, MOY_KMEM_LIBC);
    if (moy_inst_host_data == NULL) {
        return -ENOMEM;
    }
    memset(moy_inst_host_data, 0xff, *cap);
    moy_inst_host_n = 0;
    moy_installer_host = 0;         // its first sector erased: no installer
    s_ih_open = 1;
    return 0;
}

int moy_inst_write(const void *p, size_t n) {
    if (!s_ih_open) {
        return -EBADF;
    }
    if (n > moy_inst_host_cap - moy_inst_host_n) {
        return -ENOSPC;
    }
    for (size_t i = 0; i < n; i++) {
        uint32_t at = moy_inst_host_n + (uint32_t)i;
        if (at < sizeof(s_ih_head)) {
            s_ih_head[at] = ((const uint8_t *)p)[i];
        } else {
            moy_inst_host_data[at] = ((const uint8_t *)p)[i];
        }
    }
    moy_inst_host_n += (uint32_t)n;
    return 0;
}

int moy_inst_close(const char *speaks) {
    if (!s_ih_open) {
        return -EBADF;
    }
    s_ih_open = 0;
    uint32_t head = moy_inst_host_n < sizeof(s_ih_head) ? moy_inst_host_n : sizeof(s_ih_head);
    memcpy(moy_inst_host_data, s_ih_head, head);
    int rc = moy_installer_says(moy_inst_host_data, moy_inst_host_n, speaks);
    if (rc != 0) {
        memset(moy_inst_host_data, 0xff, head);
        return rc;
    }
    moy_installer_host = moy_installer_speaks_of(speaks);
    return 0;
}

void moy_inst_abort(void) {
    s_ih_open = 0;
}

int moy_installer_current(uint32_t size, const char *sha_hex) {
    uint8_t want[32], got[32];
    if (moy_inst_host_data == NULL || size == 0 || size > moy_inst_host_n || sha_hex == NULL
            || !moy_hex_decode(sha_hex, strlen(sha_hex), want, 32)) {
        return 0;
    }
    moy_sha256_t sha;
    moy_sha256_init(&sha);
    moy_sha256_update(&sha, moy_inst_host_data, size);
    moy_sha256_final(&sha, got);
    return memcmp(got, want, 32) == 0;
}

int moy_installer_boot(const char *manifest, size_t n) {
    if (moy_installer_speaks() == 0) {
        return -ENODEV;
    }
    if (manifest == NULL) {
        moy_installer_host_n = -1;
    } else if (n <= sizeof(moy_installer_host_want)) {
        memcpy(moy_installer_host_want, manifest, n);
        moy_installer_host_n = (int)n;
    } else {
        return -EFBIG;
    }
    return 0;
}

void moy_installer_forget(void) {
    moy_installer_host_n = -1;
}

int moy_table_read(uint32_t at, void *p, size_t n) {
    if (at + n > moy_table_host_n) {
        return -ENOENT;
    }
    memcpy(p, moy_table_host + at, n);
    return 0;
}

int moy_store_area(void) {
    return moy_store_host_area != 0;
}
#endif

// -- the shell's resolver and echo (moy_net.h: ping, nslookup) ---------------------

#if defined(ESP_PLATFORM)
#include "esp_netif.h"
#include "lwip/dns.h"
#include "lwip/icmp.h"
#include "lwip/inet_chksum.h"
#include "lwip/prot/ip4.h"

#define ECHO_DATA 56                    // an echo's payload, ping's default

// The resolver's one slot: the query out (0 none), its answer's state (0
// asked, 1 answered, minus an errno) and its address. lwIP answers on its
// own task, possibly long after the asker gave up, so the answer lands here
// and never in the asker's memory; one for an earlier query is dropped.
static struct {
    volatile uint32_t q, next;
    volatile int state;
    uint32_t ip;
} s_ask;

static void found(const char *name, const ip_addr_t *ip, void *arg) {
    (void)name;
    if ((uint32_t)(uintptr_t)arg != s_ask.q) {
        return;
    }
    if (ip != NULL && IP_IS_V4(ip)) {
        s_ask.ip = ip_2_ip4(ip)->addr;
        __atomic_store_n(&s_ask.state, 1, __ATOMIC_RELEASE);
    } else {
        __atomic_store_n(&s_ask.state, -ENOENT, __ATOMIC_RELEASE);
    }
}

typedef struct {
    const char *name;
    uint32_t q;
} ask_t;

// On lwIP's task (esp_netif_tcpip_exec), where its resolver may be called.
static esp_err_t ask_here(void *arg) {
    ask_t *a = arg;
    ip_addr_t ip;
    s_ask.q = a->q;
    s_ask.state = 0;
    #if LWIP_IPV4 && LWIP_IPV6
    err_t e = dns_gethostbyname_addrtype(a->name, &ip, found, (void *)(uintptr_t)a->q,
                                         LWIP_DNS_ADDRTYPE_IPV4);
    #else
    err_t e = dns_gethostbyname(a->name, &ip, found, (void *)(uintptr_t)a->q);
    #endif
    if (e == ERR_OK) {
        found(a->name, &ip, (void *)(uintptr_t)a->q);
    } else if (e != ERR_INPROGRESS) {
        s_ask.state = e == ERR_MEM ? -ENOMEM : -ENOENT;
    }
    return ESP_OK;
}

int moy_net_resolve(const char *name) {
    if (offline()) {
        return -MOY_NET_ENET;
    }
    ask_t a = { name, 0 };
    do {
        a.q = ++s_ask.next & 0x7fffffffu;
    } while (a.q == 0u);
    return esp_netif_tcpip_exec(ask_here, &a) == ESP_OK ? (int)a.q : -ENOMEM;
}

int moy_net_resolved(int q, uint32_t *ip) {
    int st = __atomic_load_n(&s_ask.state, __ATOMIC_ACQUIRE);
    uint32_t at = s_ask.ip;
    if (s_ask.q != (uint32_t)q) {
        return -EBUSY;
    }
    if (st == 1) {
        *ip = at;
    }
    return st;
}

int moy_net_echo_open(void) {
    if (offline()) {
        return -MOY_NET_ENET;
    }
    int fd = socket(AF_INET, SOCK_RAW, IPPROTO_ICMP);
    return fd >= 0 ? fd : -ENOMEM;
}

// An echo request, its payload zeros. The send is the socket's own: lwIP
// queues it on its task and returns.
int moy_net_echo_send(int fd, uint32_t ip, uint16_t id, uint16_t seq) {
    struct {
        struct icmp_echo_hdr h;
        uint8_t data[ECHO_DATA];
    } pkt;
    memset(&pkt, 0, sizeof pkt);
    ICMPH_TYPE_SET(&pkt.h, ICMP_ECHO);
    pkt.h.id = lwip_htons(id);
    pkt.h.seqno = lwip_htons(seq);
    pkt.h.chksum = inet_chksum(&pkt, sizeof pkt);
    struct sockaddr_in to = { .sin_family = AF_INET, .sin_addr.s_addr = ip };
    return sendto(fd, &pkt, sizeof pkt, 0, (struct sockaddr *)&to, sizeof to) == sizeof pkt
           ? 0 : -EIO;
}

// lwIP hands a raw socket the whole IPv4 packet, its header first: the
// sender and the TTL are there, and the ICMP message after it. Any other
// ICMP (another echo's reply, an unreachable) is passed over. Never waits
// (MSG_DONTWAIT): 0 once nothing is left, or the socket failed.
int moy_net_echo_recv(int fd, uint32_t ip, uint16_t id, uint16_t *seq, uint8_t *ttl) {
    uint8_t buf[IP_HLEN + sizeof(struct icmp_echo_hdr) + ECHO_DATA + 8];
    ssize_t n;
    while ((n = recv(fd, buf, sizeof buf, MSG_DONTWAIT)) >= 0) {
        const struct ip_hdr *iph = (const struct ip_hdr *)buf;
        size_t hl = (size_t)IPH_HL(iph) * 4u;
        const struct icmp_echo_hdr *h = (const struct icmp_echo_hdr *)(buf + hl);
        if ((size_t)n >= hl + sizeof *h && ICMPH_TYPE(h) == ICMP_ER
            && h->id == lwip_htons(id) && iph->src.addr == ip) {
            *seq = lwip_ntohs(h->seqno);
            *ttl = IPH_TTL(iph);
            return (int)((size_t)n - hl);
        }
    }
    return 0;
}

void moy_net_echo_close(int fd) {
    close(fd);
}
#endif
