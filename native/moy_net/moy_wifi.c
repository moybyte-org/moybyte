// The WiFi driver (moy_net.h). Its credential rules are moy_net.h's, inline:
// the port compiles a usermod into the elf and into main, and a file whose
// content is a board define must define nothing else.

#include "moy_cold.h"
#include "moy_kmem.h"
#include "moy_netpool.h"
#include "moy_rxref.h"

#include <string.h>

#include "moy_net.h"
#include "moy_lease.h"
#include "moy_fetch.h"
#include "moy_sock.h"
#include "moy_link.h"
#include "moy_ota.h"

#if defined(MOY_NET_WIFI) && MOY_NET_WIFI

#include <sys/time.h>
#include <time.h>

#include "esp_attr.h"
#include "aes/esp_aes.h"
#include "esp_crypto_lock.h"
#include "esp_event.h"
#include "esp_heap_caps.h"
#include "esp_mac.h"
#include "esp_timer.h"
#include "esp_netif.h"
#include "esp_netif_sntp.h"
#include "esp_sntp.h"
#include "esp_wifi.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "lwip/sys.h"
#include "moy_nvs.h"
#include "soc/soc_caps.h"
#if SOC_WIFI_SUPPORTED
#include "esp_phy_init.h"
#include "esp_private/wifi_os_adapter.h"
#endif
#if __has_include("moy_input.h")
#include "moy_input.h"
#define WIFI_EVENTS 1
#endif
#if __has_include("mdns.h") && defined(MOY_NET_MDNS) && MOY_NET_MDNS
#include "mdns.h"
#define HAVE_MDNS 1
#else
#define HAVE_MDNS 0
#endif

#include "moy_house.h"
#include "moy_kernel.h"
#include "moy_log.h"
#pragma weak moy_kernel_watch_off
#pragma weak moy_kernel_watch_on
void moy_play_watch_hold(bool on);      // moy_play.h
#pragma weak moy_play_watch_hold
void moy_c6_reserve(void);              // moy_c6.h
#pragma weak moy_c6_reserve

// The driver's life (docs/history/kernel_survival_2026-10.md section 6.1): one
// station, brought up the first time a holder of the spine's lease asks and
// stopped when the last lets go. Its state is written by the event task's
// handlers and read by anyone, a word at a time under the latch.
static portMUX_TYPE s_latch = portMUX_INITIALIZER_UNLOCKED;
static struct {                         // moy_wifi_state_t's, whose ssid is s_join.asked
    uint8_t driver, on, connected, reason;
    uint8_t named;                      // a network was asked for since the station's start
    uint32_t ip;
} s_st;
static esp_netif_t *s_netif;
static moy_wifi_join_t s_join;          // what is asked for, and the network it is on
static esp_timer_handle_t s_retry;      // the next attempt after a loss
static volatile uint8_t s_backoff;      // retries past the eager time (moy_wifi_pause)
static moy_wifi_near_t s_near;          // which access point the next attempt goes to (moy_net.h)
static volatile uint32_t s_since;       // moy_net_ms() at the ask, or at the loss of an address
// What the log is owed (moy_net.h's moy_wifi_lost_line): written by retry, on
// the timer task, whose stack has the room the event task's has not.
enum { LOST_NONE, LOST_NEW, LOST_SAID };
static volatile uint8_t s_lost;
static volatile uint8_t s_lost_why;     // the loss's own reason; each retry's follows in s_st
static volatile int8_t s_rssi;          // the signal at the loss, 0 for none
static volatile uint32_t s_said;        // the last line's ms past s_since
static volatile uint8_t s_stall;        // the timer ends the association: an attempt's deadline, or a network to leave
static volatile uint8_t s_keep;         // an address came: keep the network
static volatile uint8_t s_scan;         // SCAN_IDLE, _ASKING, _RUNNING or _DONE
static uint32_t s_scan_ms;              // since when it is asked for, or runs
static uint32_t s_ask_ms;               // the last ask of the driver
static volatile uint8_t s_scan_again;   // scans the driver ended unfinished, asked again
static volatile uint8_t s_scan_cut;     // the last one asked ended unfinished too
static uint8_t s_txp_set;                // the started driver holds the board's cap
static uint8_t s_txp_capped;             // ...and was asked for it this boot

// A scan the driver refused (a station still starting or associating) is
// asked again every SCAN_ASK_MS until MOY_WIFI_SCAN_MS has passed. One the
// driver ends unfinished (SCAN_DONE's status: a connect of its own took the
// radio, as a P4's C6 slave rejoining its stored network does at its start,
// ending the first scan at once with no records) is asked again, up to
// SCAN_AGAIN times; the last one's cut is kept (s_scan_cut), so its empty
// records are not read as no networks.
enum { SCAN_IDLE, SCAN_ASKING, SCAN_RUNNING, SCAN_DONE };
#define SCAN_ASK_MS 250u
#define SCAN_AGAIN 3u

// A lost or failed association is retried after a pause (moy_net.h's
// moy_wifi_pause), never from the event itself: an immediate esp_wifi_connect() lands on
// the attempt a fresh connect has just started -- on the P4 the event crosses
// to the C6 after that connect -- and the two leave the station associating
// with nothing (reason 8, ASSOC_LEAVE, and no further event). Through the C6
// the leave a connect's own disconnect causes can also end the attempt that
// follows it, so a leave is retried like any loss; an attempt that has
// already got its address is left alone.
//
// Each attempt also has a deadline, STALL_MS: an attempt that reached neither
// an address nor a disconnect by then is the station associating with
// nothing, which no event would ever end -- every later stream and request
// failed until a reboot. It is ended with a disconnect, whose event retries
// it after the backoff; the backoff is armed here too, in case that event
// never comes either. A network that was not asked for (moy_net.h, THE JOIN)
// is left the same way, at once.
#define STALL_MS 15000u

static void connect_now(void);
static esp_netif_t *s_ap;           // the provisioning access point (moy_wifi_ap)

static void schedule_retry(void) {
    if (s_retry == NULL) {
        return;
    }
    uint32_t since = moy_net_ms() - s_since;
    uint32_t pause = moy_wifi_pause(since, s_backoff);
    if (since >= MOY_WIFI_EAGER_MS && s_backoff < UINT8_MAX) {
        s_backoff++;
    }
    s_stall = 0;
    esp_timer_stop(s_retry);
    esp_timer_start_once(s_retry, (uint64_t)pause * 1000u);
}

// The semaphore the WiFi driver keeps for the task that calls it, made at the
// task's first call and kept for the task's life.
static void thread_lock(void) {
    #if SOC_WIFI_SUPPORTED
    (void)g_wifi_osi_funcs._wifi_thread_semphr_get();
    #endif
}

// The next attempt's way to its network into `c` (moy_net.h, WHICH ACCESS POINT).
static void near(wifi_sta_config_t *c) {
    int match = 0;
    #if defined(MOY_NET_LINK) && MOY_NET_LINK
    moy_link_stats_t l;
    moy_link_stats(&l);
    match = l.up;
    #endif
    portENTER_CRITICAL(&s_latch);
    int sweep = moy_wifi_near_sweeps(&s_near, match);
    c->scan_method = sweep ? WIFI_ALL_CHANNEL_SCAN : WIFI_FAST_SCAN;
    c->sort_method = WIFI_CONNECT_AP_BY_SIGNAL;
    c->bssid_set = !sweep;
    c->channel = sweep ? 0 : s_near.ch;
    memset(c->bssid, 0, sizeof c->bssid);
    if (!sweep) {
        memcpy(c->bssid, s_near.ap, sizeof c->bssid);
    }
    portEXIT_CRITICAL(&s_latch);
}

// A retry's way, over the configuration the ask gave the driver, set only
// where it differs: a P4's C6 given one while it joins leaves that join for it.
static void near_again(void) {
    wifi_config_t c;
    if (esp_wifi_get_config(WIFI_IF_STA, &c) == ESP_OK) {
        wifi_sta_config_t was = c.sta;
        near(&c.sta);
        if (c.sta.scan_method != was.scan_method || c.sta.channel != was.channel
            || memcmp(c.sta.bssid, was.bssid, sizeof was.bssid) != 0) {
            esp_wifi_set_config(WIFI_IF_STA, &c);
        }
        memset(&was, 0, sizeof was);
    }
    memset(&c, 0, sizeof c);            // it holds the password
}

static void say_line(uint32_t since, int why) {
    char b[80];
    int n = moy_wifi_lost_line(b, sizeof(b), since, why, s_rssi);
    moy_log_write(MOY_LOG_WARNING, MOY_LOG_KERNEL, b, (size_t)n);
}

static void say(void) {
    uint32_t since = moy_net_ms() - s_since;
    if (s_lost == LOST_NEW) {
        s_lost = LOST_SAID;
        say_line(0, s_lost_why);
    }
    if (s_st.connected) {
        if (s_lost != LOST_NONE) {
            s_lost = LOST_NONE;
            moy_log_say(MOY_LOG_WARNING, MOY_LOG_KERNEL, "Wi-Fi back after %u s",
                        (unsigned)(since / 1000u));
        }
    } else if (s_join.want && moy_wifi_say_due(since, s_said)) {
        s_said = since;
        s_lost = LOST_SAID;
        say_line(since, s_st.reason);
    }
}

// On ESP-IDF's timer task. moy_wifi_reserve runs it once at boot, nothing
// wanted yet, for that task's semaphores: the driver's, and lwIP's, which the
// http pool's reaper would make at its first idle connection's close
// (moy_net_port.c), in the middle of whatever a page holds by then.
static void retry(void *arg) {
    (void)arg;
    thread_lock();
    (void)sys_thread_sem_get();
    say();
    if (s_st.connected) {
        return;
    }
    if (s_stall) {
        s_stall = 0;
        moy_wifi_near_stalled(&s_near);
        esp_wifi_disconnect();
        if (s_join.want) {
            schedule_retry();
        }
    } else if (s_join.want) {
        near_again();
        connect_now();
    }
}

// One attempt, at the board's cap (moy_net.h, the station's transmit power),
// its deadline armed; a refused ask is retried after the backoff. A driver
// never asked for less is at its own maximum, full power, and is not asked.
static void connect_now(void) {
    if (MOY_WIFI_TXP_CAP < MOY_WIFI_TXP_FULL && !s_txp_set
        && esp_wifi_set_max_tx_power((int8_t)MOY_WIFI_TXP_CAP) == ESP_OK) {
        s_txp_set = s_txp_capped = 1;
    }
    if (esp_wifi_connect() != ESP_OK) {
        schedule_retry();
        return;
    }
    if (s_retry != NULL) {
        s_stall = 1;
        esp_timer_stop(s_retry);
        esp_timer_start_once(s_retry, (uint64_t)STALL_MS * 1000u);
    }
}

// The wall clock (moy_net.h): NTP asked from the first address a raise of
// the station gets to the radio going down, for whichever holder raised it.
// The answer's mark lives in RTC memory beside the time the chip's RTC keeps,
// so it holds across the VM's soft reset and the chip's software reset, and a
// power-on finds the time behind the mark (or the mark gone) and reads
// unsynced.
//
// The board's system clock counts from 2000, MicroPython's epoch on the esp32
// port: its `time` module reads it so, and the TLS clock the VM installs
// (mbedtls_time) adds CLOCK_EPOCH back. NTP answers in Unix time, so the
// answer is set CLOCK_EPOCH seconds back (sntp_sync_time below).
#define CLOCK_MARK 0x4d4f5943u              // "MOYC"
#define CLOCK_EPOCH MOY_NET_CLOCK_EPOCH     // 1970-01-01 to 2000-01-01 (moy_net.h)
#define CLOCK_ASK_MS 15000u                 // a first answer is still awaited

typedef struct {
    uint32_t mark;
    int64_t at;                             // Unix time of the last answer
} clock_rtc_t;

RTC_NOINIT_ATTR static clock_rtc_t s_clk;
static volatile uint8_t s_ntp;              // the SNTP client is running
static uint32_t s_ntp_ms;                   // since when, esp_timer's ms
static char *s_server;                      // a set server's name, or NULL

static int clock_synced(void) {
    return s_clk.mark == CLOCK_MARK && (int64_t)time(NULL) + CLOCK_EPOCH >= s_clk.at;
}

int moy_clock_state(int64_t *at) {
    int ok = clock_synced();
    if (at != NULL) {
        *at = ok ? s_clk.at : 0;
    }
    if (ok) {
        return MOY_CLOCK_SYNCED;
    }
    uint32_t ms = (uint32_t)(moy_now_us() / 1000);
    return s_ntp && s_st.connected && ms - s_ntp_ms < CLOCK_ASK_MS ? MOY_CLOCK_ASKING
                                                                  : MOY_CLOCK_UNSYNCED;
}

int moy_clock_server(const char *name) {
    size_t n = name != NULL ? strlen(name) : 0;
    if (n > MOY_CLOCK_SERVER_MAX) {
        return -1;
    }
    if (n == 0) {
        if (s_server != NULL) {
            s_server[0] = '\0';
        }
        return 0;
    }
    if (s_server == NULL) {
        s_server = moy_kalloc(MOY_CLOCK_SERVER_MAX + 1, MOY_LIFE_KEPT, MOY_KMEM_PSRAM);
        if (s_server == NULL) {
            return -1;
        }
    }
    memcpy(s_server, name, n + 1u);
    return 0;
}

// The kernel's alarms keep their wall time across a step (moy_evq.h, TIMERS),
// where the image takes moy_kernel.
#include "moy_evq.h"
#pragma weak moy_evq_clock
#pragma weak moy_board_rtc_set

// lwIP's SNTP client sets the clock through this (ESP-IDF's is weak): the
// answer, Unix time, on the board's epoch, and the mark; the step told to the
// kernel's alarms.
void sntp_sync_time(struct timeval *tv) {
    struct timeval t = {tv->tv_sec - CLOCK_EPOCH, tv->tv_usec};
    struct timeval was;
    gettimeofday(&was, NULL);
    settimeofday(&t, NULL);
    if (moy_evq_clock != NULL) {
        moy_evq_clock(((int64_t)t.tv_sec - was.tv_sec) * 1000
                      + ((int64_t)t.tv_usec - was.tv_usec) / 1000);
    }
    sntp_set_sync_status(SNTP_SYNC_STATUS_COMPLETED);
    s_clk.at = (int64_t)tv->tv_sec;
    s_clk.mark = CLOCK_MARK;
    if (moy_board_rtc_set != NULL) {
        moy_board_rtc_set((int64_t)tv->tv_sec);
    }
}

void moy_clock_restore(int64_t unix_s) {
    struct timeval t = {(time_t)(unix_s - CLOCK_EPOCH), 0};
    settimeofday(&t, NULL);
    s_clk.at = unix_s;
    s_clk.mark = CLOCK_MARK;
}

static void ntp_start(void) {
    if (s_ntp) {
        return;
    }
    esp_sntp_config_t c = ESP_NETIF_SNTP_DEFAULT_CONFIG(
        s_server != NULL && s_server[0] ? s_server : MOY_CLOCK_SERVER);
    c.wait_for_sync = false;
    if (esp_netif_sntp_init(&c) == ESP_OK) {
        s_ntp_ms = (uint32_t)(moy_now_us() / 1000);
        s_ntp = 1;
    }
}

static void ntp_stop(void) {
    if (s_ntp) {
        s_ntp = 0;
        esp_netif_sntp_deinit();
    }
}

// The station's address coming and going, as the kernel table's NET up and
// down (moy_input_radio), where the image takes moy_input.
static void radio(bool up, uint32_t why) {
    #ifdef WIFI_EVENTS
    moy_input_radio(moy_input_kernel(), MOY_EV_NET, up, why, NULL);
    #else
    (void)up;
    (void)why;
    #endif
}

// moy_wifi_reserve's own event, past ESP-IDF's: the event task makes its lock.
#define EVENT_LOCKS 0x4D4F

static void on_wifi(void *arg, esp_event_base_t base, int32_t id, void *data) {
    if (base == WIFI_EVENT && id == EVENT_LOCKS) {
        thread_lock();
    } else if (base == WIFI_EVENT && id == WIFI_EVENT_STA_START) {
        s_st.on = 1;
    } else if (base == WIFI_EVENT && id == WIFI_EVENT_STA_STOP) {
        s_st.on = 0;
        s_st.connected = 0;
        moy_wifi_join_lost(&s_join);
        s_scan = SCAN_IDLE;
        radio(false, 0);
    } else if (base == WIFI_EVENT && id == WIFI_EVENT_SCAN_DONE) {
        const wifi_event_sta_scan_done_t *d = data;
        if (s_scan == SCAN_RUNNING) {
            if (d != NULL && d->status != 0 && s_scan_again < SCAN_AGAIN) {
                s_scan_again++;
                s_scan = SCAN_ASKING;
            } else {
                s_scan_cut = d != NULL && d->status != 0;
                s_scan = SCAN_DONE;
            }
        }
    } else if (base == WIFI_EVENT && id == WIFI_EVENT_STA_CONNECTED) {
        const wifi_event_sta_connected_t *c = data;
        portENTER_CRITICAL(&s_latch);
        int right = moy_wifi_join_on(&s_join, c->ssid, c->ssid_len);
        if (right) {
            moy_wifi_near_joined(&s_near, c->bssid, c->channel, moy_net_ms());
        }
        portEXIT_CRITICAL(&s_latch);
        if (!right && s_retry != NULL) {
            s_stall = 1;
            esp_timer_stop(s_retry);
            esp_timer_start_once(s_retry, 0);
        }
    } else if (base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED) {
        const wifi_event_sta_disconnected_t *d = data;
        portENTER_CRITICAL(&s_latch);
        moy_wifi_join_lost(&s_join);
        if (d != NULL && d->ssid_len == strlen(s_join.asked)
            && memcmp(d->ssid, s_join.asked, d->ssid_len) == 0) {
            moy_wifi_near_lost(&s_near, s_st.connected, d->reason, d->bssid);
        }
        if (s_st.connected) {
            s_since = moy_net_ms();
            if (s_join.want) {
                s_rssi = d != NULL && d->rssi > -127 && d->rssi < 0 ? d->rssi : 0;
                s_lost_why = d ? d->reason : 0;
                s_said = 0;
                s_lost = LOST_NEW;
            }
        }
        s_st.connected = 0;
        s_st.ip = 0;
        s_st.reason = d ? d->reason : 0;
        portEXIT_CRITICAL(&s_latch);
        radio(false, d ? d->reason : 0);
        if (s_join.want) {
            schedule_retry();
        }
    } else if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) {
        const ip_event_got_ip_t *g = data;
        portENTER_CRITICAL(&s_latch);
        int right = moy_wifi_join_right(&s_join);
        if (right) {
            s_st.ip = g ? g->ip_info.ip.addr : 0;
            s_st.connected = 1;
            s_st.reason = 0;
        }
        portEXIT_CRITICAL(&s_latch);
        if (!right) {
            return;
        }
        s_backoff = 0;
        s_keep = 1;
        if (s_stall && s_retry != NULL) {
            s_stall = 0;
            esp_timer_stop(s_retry);
        }
        if (s_lost != LOST_NONE && s_retry != NULL) {
            esp_timer_stop(s_retry);
            esp_timer_start_once(s_retry, 0);       // the return's line
        }
        ntp_start();
        radio(true, 0);
    }
}

// THE CRYPTO ENGINES' LOCKS. ESP-IDF makes each lock of the chip's crypto
// engines (a mutex) at its first use and keeps it for good, so the first TLS
// handshake (the secure door's, an https fetch's) would make it wherever the
// heap stood then, in the middle of a session's free run. Taken once here,
// with the station's lasting blocks, each lock is made beside them.
static void crypto_locks(void) {
    #ifdef SOC_MPI_SUPPORTED
    esp_crypto_mpi_lock_acquire();
    esp_crypto_mpi_lock_release();
    #endif
    #if defined(SOC_SHA_SUPPORTED) || defined(SOC_AES_SUPPORTED)
    esp_crypto_sha_aes_lock_acquire();
    esp_crypto_sha_aes_lock_release();
    #endif
    #ifdef SOC_ECC_SUPPORTED
    esp_crypto_ecc_lock_acquire();
    esp_crypto_ecc_lock_release();
    #endif
    #ifdef SOC_AES_SUPPORTED
    // One block through the AES engine makes its interrupt and the DMA
    // channels it shares with SHA, which a network's handshake would make.
    esp_aes_context aes;
    uint8_t key[16] = {0}, iv[16] = {0}, block[16] = {0};
    esp_aes_init(&aes);
    esp_aes_setkey(&aes, key, 128);
    esp_aes_crypt_cbc(&aes, ESP_AES_ENCRYPT, sizeof block, iv, block, block);
    esp_aes_free(&aes);
    #endif
}

// The driver keeps nothing in flash (WIFI_STORAGE_RAM; the known networks are
// moy_net.h's), so it opens no NVS handles, small PSRAM blocks it would hold
// for as long as it is up.
static wifi_init_config_t driver_config(void) {
    wifi_init_config_t cfg = WIFI_INIT_CONFIG_DEFAULT();
    cfg.nvs_enable = 0;
    return cfg;
}

// THE RADIO'S OWN LOCKS, the same way, on a chip whose radio is its own: the
// PHY's and the modem power domain's, each taken and given once with nothing
// running (the domain is up a few microseconds, the RF never); the driver's,
// its API lock and the one its start takes, which it makes at its first
// initialising and keeps past its end, so it is initialised and ended here,
// never started, and the supplicant with it; ESP-NOW's, which it keeps past
// its end the same way (the matches' link); and the semaphore it keeps for
// each task that calls it: this one, the event task (the handlers) and the
// timer task (retry, moy_wifi_reserve). Together 0.7 KiB, but made at the first start and the
// first failed join they parted the internal heap's free run for good.
static void radio_locks(void) {
    #if SOC_WIFI_SUPPORTED
    #ifdef MOY_NETPOOL
    moy_netpool_wifi();
    #endif
    esp_wifi_bt_power_domain_on();
    esp_wifi_bt_power_domain_off();
    esp_phy_modem_init(PHY_MODEM_WIFI);
    esp_phy_modem_deinit(PHY_MODEM_WIFI);
    wifi_init_config_t cfg = driver_config();
    if (esp_wifi_init(&cfg) == ESP_OK) {
        #if defined(MOY_NET_LINK) && MOY_NET_LINK && defined(MOY_HAS_PSRAM)
        moy_link_prime();
        #endif
        esp_wifi_deinit();
    }
    thread_lock();
    esp_event_post(WIFI_EVENT, EVENT_LOCKS, NULL, 0, portMAX_DELAY);
    #endif
}

// The station's lasting blocks: lwIP and its task, the event loop, the
// interface, its handlers, its retry timer, the crypto engines' and the
// radio's locks, lwIP's semaphore for this task, the received packets'
// references and the updater's state. Made
// once a boot, by the kernel before the VM's first area (moy_kernel_reserve),
// so no first radio start, join or request puts them in the middle of the
// internal heap's free run for good (the Guition S3's largest block went from
// 54 to 31 KiB, #389). Nothing here starts the radio: the driver is
// initialised again at each first start after a stop that ended it (driver,
// driver_end), which makes them where the boot could not.
int moy_wifi_reserve(void) {
    if (s_netif != NULL) {
        return ESP_OK;
    }
    crypto_locks();
    moy_ota_reserve();
    (void)moy_net_reap_ready();
    moy_rxref_reserve();
    if (moy_c6_reserve != NULL) {
        moy_c6_reserve();
    }
    esp_err_t e = esp_netif_init();
    if (e != ESP_OK && e != ESP_ERR_INVALID_STATE) {
        return e;
    }
    e = esp_event_loop_create_default();
    if (e != ESP_OK && e != ESP_ERR_INVALID_STATE) {
        return e;
    }
    esp_event_handler_instance_register(WIFI_EVENT, ESP_EVENT_ANY_ID, on_wifi, NULL, NULL);
    esp_event_handler_instance_register(IP_EVENT, IP_EVENT_STA_GOT_IP, on_wifi, NULL, NULL);
    s_netif = esp_netif_create_default_wifi_sta();
    const esp_timer_create_args_t ta = {.callback = retry, .name = "moy_wifi"};
    esp_timer_create(&ta, &s_retry);
    (void)sys_thread_sem_get();         // lwIP's, for this task's socket calls
    radio_locks();
    esp_timer_start_once(s_retry, 0);   // and for the timer task's
    return ESP_OK;
}

// THE SRAM BUDGET (native/moy_play/moy_play.h): on a chip whose radio is its
// own, the driver's start takes its receive buffers, task and queues out of
// the internal heap, and a start that would take it under the board's floor
// is refused (ESP_ERR_NO_MEM, as a failed start answers) and the person told.
// Through a companion radio that memory is the companion's.
//
// A refused start waits while somebody holds the station: moy_wifi_frame asks
// again each second, as a refused Bluetooth's does (moy_ble_task.c), so what a
// person switched on beside a game is up once the game is gone.
static bool s_waits;                    // refused for memory, held still
static uint32_t s_asked_ms;             // the last time moy_wifi_frame looked, or a start was asked
static volatile bool s_dial_owed;       // asked on a stack in PSRAM, which may not read the kept network
#define START_AGAIN_MS 1000u

#pragma weak moy_sram_start
#pragma weak moy_sram_free
bool moy_sram_start(uint8_t row, uint32_t free_, const char *what, const char *help, bool waits,
                    bool *told);
uint32_t moy_sram_free(void);

static bool sram_refused(void) {
    #if SOC_WIFI_SUPPORTED
    // Bluetooth off keeps its memory until the restart (moy_ble.h).
    static bool told;
    s_waits = moy_sram_start != NULL && moy_sram_free != NULL
              && !moy_sram_start(1u /* MOY_SRAM_RADIO */, moy_sram_free(), "Wi-Fi",
                                 "Close an app, and it starts by itself. If it doesn't, "
                                 "turn Bluetooth off and restart.",
                                 true, &told);
    s_asked_ms = moy_net_ms();
    return s_waits;
    #else
    return false;
    #endif
}

static int driver(void) {
    if (s_st.driver) {
        return ESP_OK;
    }
    if (sram_refused()) {
        return ESP_ERR_NO_MEM;
    }
    esp_err_t e = moy_wifi_reserve();
    if (e != ESP_OK) {
        return e;
    }
    wifi_init_config_t cfg = driver_config();
    e = esp_wifi_init(&cfg);
    if (e != ESP_OK) {
        return e;
    }
    esp_wifi_set_storage(WIFI_STORAGE_RAM);
    e = esp_wifi_set_mode(WIFI_MODE_STA);
    if (e == ESP_OK) {
        s_st.driver = 1;
    }
    return e;
}

// The stopped station's driver ended, on a chip whose radio is its own (the
// S3s, SOC_WIFI_SUPPORTED): its receive buffers, its task and its queues are
// about 40 KB of internal SRAM, which the desk has back from here. A link
// riding the radio, or the access point beside it, keeps it. Through a
// companion radio (the P4s' C6) that memory is the companion's, and the
// driver stays initialised. So does it while the fetch worker or an open WebSocket's task lives: a
// connection it still holds (a request closed mid-flight, one kept in the
// pool) frees its receive buffers into the driver when it closes, and a
// driver ended under it panics the board (LoadProhibited in wifi_free, the
// CoreS3 on Get Carts' Cancel, #352). The end is then owed: the kernel's
// frame (moy_wifi_frame) pays it once the worker ended with the station off,
// as does moy_wifi_state on a board without that frame.
static uint8_t s_end_owed;

static void driver_end(void) {
    #if SOC_WIFI_SUPPORTED
    s_end_owed = 0;
    if (!s_st.driver || s_ap != NULL) {
        return;
    }
    if (moy_fetch_worker_live() || moy_sock_live()) {
        s_end_owed = 1;
        return;
    }
    #if defined(MOY_NET_LINK) && MOY_NET_LINK
    moy_link_stats_t l;
    moy_link_stats(&l);
    if (l.up) {
        return;
    }
    #endif
    if (esp_wifi_deinit() == ESP_OK) {
        s_st.driver = 0;
    }
    #endif
}

static void keep_now(void);

// The station's power save: none, unless the idle ladder rests it. Every
// interactive path rides this station (the terminal, the web console, the
// live socket, a match's radio), and modem sleep holds a frame meant for
// the station until the next beacon it wakes for: a page's round trip to a
// Zero measured a median of ~100 ms with it and ~9 ms without (#256).
// ESP-IDF's default, WIFI_PS_MIN_MODEM, was never a decision here.
static bool s_rest;

static wifi_ps_type_t ps_mode(void) {
    return s_rest ? WIFI_PS_MIN_MODEM : WIFI_PS_NONE;
}

int moy_wifi_on(void) {
    int e = driver();
    if (e != ESP_OK) {
        return e;
    }
    e = esp_wifi_start();
    if (e == ESP_OK) {
        s_st.on = 1;
        esp_wifi_set_ps(ps_mode());
        #if defined(MOY_NET_LINK) && MOY_NET_LINK && !defined(MOY_HAS_PSRAM)
        moy_link_prime();       // the consoles' is made at the boot (radio_locks)
        #endif
        s_txp_set = 0;          // not known across a stop: the next attempt asks
    }
    return e;
}

void moy_wifi_rest(bool rest) {
    s_rest = rest;
    if (s_st.driver && s_st.on) {
        esp_wifi_set_ps(ps_mode());
    }
}

void moy_wifi_off(void) {
    if (!s_st.driver) {
        return;
    }
    if (s_keep) {
        keep_now();                 // the driver's end takes the network with it
        s_keep = 0;
    }
    s_join.want = 0;
    if (s_retry != NULL) {
        esp_timer_stop(s_retry);
    }
    ntp_stop();
    s_scan = SCAN_IDLE;
    esp_wifi_disconnect();
    esp_wifi_stop();
    portENTER_CRITICAL(&s_latch);
    s_st.on = 0;
    s_st.connected = 0;
    s_st.ip = 0;
    s_st.named = 0;
    portEXIT_CRITICAL(&s_latch);
    radio(false, 0);
    driver_end();
}

// Each driver call is a round trip to the C6 on a P4, so a connect asks only
// for what the station's state needs: a start when it is down, a disconnect
// when it is associating or associated. A companion radio may be either with
// nothing asked, on the last network it was given (s_given): an ask for that
// one lets its join run, and any other ends it.
#if !SOC_WIFI_SUPPORTED
static wifi_sta_config_t s_given;
#endif

int moy_wifi_connect(const char *ssid, const char *password) {
    int e = s_st.on ? ESP_OK : moy_wifi_on();
    if (e != ESP_OK) {
        return e;
    }
    wifi_config_t c;
    memset(&c, 0, sizeof(c));
    size_t n = strlen(ssid), p = strlen(password);
    if (n == 0 || n > sizeof(c.sta.ssid) || p >= sizeof(c.sta.password)) {
        return ESP_ERR_INVALID_ARG;
    }
    memcpy(c.sta.ssid, ssid, n);
    memcpy(c.sta.password, password, p);
    #if SOC_WIFI_SUPPORTED
    int busy = s_join.want || s_st.connected || s_join.on[0] != '\0';
    #else
    int busy = s_join.want || s_st.connected
               || memcmp(s_given.ssid, c.sta.ssid, sizeof s_given.ssid) != 0
               || memcmp(s_given.password, c.sta.password, sizeof s_given.password) != 0;
    #endif
    s_join.want = 0;
    s_backoff = 0;
    s_since = moy_net_ms();
    s_lost = LOST_NONE;
    s_rssi = 0;
    s_said = 0;
    moy_wifi_near_ask(&s_near, strcmp(s_join.asked, ssid) == 0, s_since);
    near(&c.sta);
    if (s_retry != NULL) {
        esp_timer_stop(s_retry);
    }
    if (busy) {
        esp_wifi_disconnect();
        // The old network's address goes now, not at its disconnect event:
        // a caller waiting for this network to answer must not read the
        // last one's.
        portENTER_CRITICAL(&s_latch);
        s_st.connected = 0;
        s_st.ip = 0;
        portEXIT_CRITICAL(&s_latch);
    }
    e = esp_wifi_set_config(WIFI_IF_STA, &c);
    if (e != ESP_OK) {
        return e;
    }
    #if !SOC_WIFI_SUPPORTED
    s_given = c.sta;
    #endif
    portENTER_CRITICAL(&s_latch);
    s_st.named = 1;
    s_st.reason = 0;                    // a refusal from here on is this attempt's
    moy_wifi_join_ask(&s_join, ssid, busy);
    portEXIT_CRITICAL(&s_latch);
    // A connect asked while the radio is still starting (through the C6 on a
    // P4, right after the lease brought it up) is refused; the backoff asks
    // again, as it does after a loss.
    connect_now();
    return ESP_OK;
}

void moy_wifi_disconnect(void) {
    s_join.want = 0;
    if (s_retry != NULL) {
        esp_timer_stop(s_retry);
    }
    if (s_st.driver) {
        esp_wifi_disconnect();
    }
}

// The network that last gave an address, kept in NVS (namespace "moy_wifi")
// so the recovery floor can reach the network with no VM and no store. It is
// written from the caller's task the first time the state is read after an
// address came, or as the station goes down unread, and only when it changed.
#define KEEP_NS "moy_wifi"
#define KEEP_KEY "net"

typedef struct {
    char ssid[33];
    char pass[65];
} kept_t;

static void keep_now(void) {
    if (!moy_nvs_here()) {
        return;                     // the shell's `ifconfig`: the console's next ask keeps it
    }
    s_keep = 0;
    wifi_config_t c;
    if (esp_wifi_get_config(WIFI_IF_STA, &c) != ESP_OK || c.sta.ssid[0] == '\0') {
        return;                     // a driver made anew has no network
    }
    kept_t k, old;
    memset(&k, 0, sizeof(k));
    memcpy(k.ssid, c.sta.ssid, sizeof(k.ssid) - 1u);
    memcpy(k.pass, c.sta.password, sizeof(k.pass) - 1u);
    nvs_handle_t h;
    if (moy_nvs_open(KEEP_NS, NVS_READWRITE, &h) != ESP_OK) {
        return;
    }
    size_t n = sizeof(old);
    if (nvs_get_blob(h, KEEP_KEY, &old, &n) != ESP_OK || n != sizeof(old)
        || memcmp(&old, &k, sizeof(k)) != 0) {
        nvs_set_blob(h, KEEP_KEY, &k, sizeof(k));
        nvs_commit(h);
    }
    nvs_close(h);
}

// The provisioning access point (the Zero's first run): open, beside the
// station, which stays up for the setup form's scans. Its address in `*ip`
// (network order); 0, or an ESP error.
int moy_wifi_ap(const char *ssid, uint32_t *ip) {
    int e = driver();
    if (e != ESP_OK) {
        return e;
    }
    *ip = 0;
    if (ssid[0] == '\0') {
        return esp_wifi_set_mode(WIFI_MODE_STA);    // the access point ends, the station stays
    }
    if (s_ap == NULL) {
        s_ap = esp_netif_create_default_wifi_ap();
    }
    e = esp_wifi_set_mode(WIFI_MODE_APSTA);
    if (e != ESP_OK) {
        return e;
    }
    wifi_config_t c;
    memset(&c, 0, sizeof(c));
    size_t n = strlen(ssid);
    if (n == 0 || n > sizeof(c.ap.ssid)) {
        return ESP_ERR_INVALID_ARG;
    }
    memcpy(c.ap.ssid, ssid, n);
    c.ap.ssid_len = (uint8_t)n;
    c.ap.authmode = WIFI_AUTH_OPEN;
    c.ap.max_connection = 4;
    c.ap.channel = 1;
    e = esp_wifi_set_config(WIFI_IF_AP, &c);
    if (e == ESP_OK) {
        e = moy_wifi_on();
    }
    esp_netif_ip_info_t info;
    *ip = 0;
    if (e == ESP_OK && esp_netif_get_ip_info(s_ap, &info) == ESP_OK) {
        *ip = info.ip.addr;
    }
    return e;
}

int moy_wifi_ap_mac(uint8_t mac[6]) {
    int e = driver();
    return e != ESP_OK ? e : esp_wifi_get_mac(WIFI_IF_AP, mac);
}

// The name the board answers to on the network (`<host>.local`), with its
// web console as an http service, where the board takes the responder
// (MOY_NET_MDNS: the headless Zero, found by name, and every console while
// its SSH server serves). An empty name ends the responder: its task's
// control block and records are internal SRAM, and its stack too on a board
// without moybyte_patch_mdns_psram. 0, an ESP error, or
// ESP_ERR_NOT_SUPPORTED in an image without it.
#if HAVE_MDNS
// The responder's holders: it runs while there is one.
#define MDNS_NAME 1u
#define MDNS_HOUSE 2u
#define MDNS_FIND 4u
static uint8_t s_mdns;

static int mdns_hold(uint8_t who) {
    int e = ESP_OK;
    moy_lease_lock();
    if (s_mdns == 0u) {
        e = mdns_init();
    }
    if (e == ESP_OK) {
        s_mdns |= who;
    }
    moy_lease_unlock();
    return e;
}

static void mdns_let(uint8_t who) {
    moy_lease_lock();
    if (s_mdns == who) {
        mdns_free();
    }
    s_mdns &= (uint8_t)~who;
    moy_lease_unlock();
}
#endif

int moy_wifi_mdns(const char *host) {
    #if HAVE_MDNS
    if (host[0] == '\0') {
        if (s_mdns & MDNS_NAME) {
            mdns_service_remove("_http", "_tcp");
            mdns_let(MDNS_NAME);
        }
        return 0;
    }
    if (!(s_mdns & MDNS_NAME)) {
        int e = mdns_hold(MDNS_NAME);
        if (e != ESP_OK) {
            return e;
        }
        mdns_service_add(NULL, "_http", "_tcp", 80, NULL, 0);
    }
    return mdns_hostname_set(host);
    #else
    (void)host;
    return ESP_ERR_NOT_SUPPORTED;
    #endif
}

// The console as a device to add (moy_house.h's page), under `is`'s name:
// NULL ends it.
void moy_wifi_mdns_house(const moy_house_is_t *is) {
    #if HAVE_MDNS
    if (is == NULL) {
        if (s_mdns & MDNS_HOUSE) {
            mdns_service_remove("_esphomelib", "_tcp");
            mdns_let(MDNS_HOUSE);
        }
        return;
    }
    if ((s_mdns & MDNS_HOUSE) || mdns_hold(MDNS_HOUSE) != ESP_OK) {
        return;
    }
    if (!(s_mdns & MDNS_NAME)) {
        mdns_hostname_set(is->name);
    }
    mdns_txt_item_t txt[] = {
        { "mac", is->mac }, { "friendly_name", is->title }, { "version", is->version },
        { "api_encryption", "Noise_NNpsk0_25519_ChaChaPoly_SHA256" },
    };
    mdns_service_add(is->name, "_esphomelib", "_tcp", MOY_HOUSE_PORT, txt, sizeof txt / sizeof txt[0]);
    #else
    (void)is;
    #endif
}

// An address that offers `service`, another than `at` where there is one,
// into `at`. It waits for the answers.
void moy_wifi_mdns_find(const char *service, char *at, size_t n) {
    #if HAVE_MDNS
    mdns_result_t *all = NULL;
    char is[16];
    if (mdns_hold(MDNS_FIND) != ESP_OK) {
        return;
    }
    if (mdns_query_ptr(service, "_tcp", 2000, 4, &all) == ESP_OK) {
        for (const mdns_result_t *r = all; r != NULL; r = r->next) {
            const mdns_ip_addr_t *a = r->addr;
            while (a != NULL && a->addr.type != ESP_IPADDR_TYPE_V4) {
                a = a->next;
            }
            if (a != NULL) {
                snprintf(is, sizeof is, IPSTR, IP2STR(&a->addr.u_addr.ip4));
                if (strcmp(is, at) != 0) {
                    snprintf(at, n, "%s", is);
                    break;
                }
            }
        }
    }
    mdns_query_results_free(all);
    mdns_let(MDNS_FIND);
    #else
    (void)service, (void)at, (void)n;
    #endif
}

int moy_net_dialing(void) {
    return s_st.on && s_join.want && !s_st.connected;
}

int moy_net_link(uint32_t *ip) {
    portENTER_CRITICAL(&s_latch);
    int up = s_st.connected && s_st.ip != 0;
    *ip = s_st.ip;
    portEXIT_CRITICAL(&s_latch);
    return up;
}

// THE NETWORK'S GATE (moy_net.h): the station's link holds an address, so
// lwIP's task is up.
int moy_net_online(void) {
    uint32_t ip;
    return moy_net_link(&ip);
}

// THE BOOK (moy_net.h): the mask it last followed.
static uint32_t s_book;

// What keeps a station up with no row: the board's own station (the Zero's,
// MOY_NET_WIFI_OWN), the ESP-NOW link riding it, or the webhost serving on
// it until the next VM takes its "web" row back.
static int kept_up(void) {
    #if defined(MOY_NET_WIFI_OWN) && MOY_NET_WIFI_OWN
    return 1;
    #else
    #if defined(MOY_NET_LINK) && MOY_NET_LINK
    moy_link_stats_t l;
    moy_link_stats(&l);
    if (l.up) {
        return 1;
    }
    #endif
    moy_web_state_t w;
    moy_web_state(&w);
    return w.listening;
    #endif
}

void moy_wifi_book(uint32_t mask) {
    mask &= ~moy_lease_wifi_bit("kstop", 5);   // the kernel's kstop mark powers nothing
    uint32_t was = s_book;
    s_book = mask;
    if (mask != 0u && was == 0u) {
        if (!s_st.on) {
            moy_wifi_on();
        }
    } else if (mask == 0u) {
        moy_httpc_pool_flush();         // moy_ota.h's THE POOL: no kept connection outlives the leases
        if (s_st.on && !kept_up()) {
            moy_wifi_off();
        }
        return;
    }
    uint32_t dial = moy_lease_wifi_bit("http", 4) | moy_lease_wifi_bit("media", 5)
                    | moy_lease_wifi_bit("sh", 2) | moy_lease_wifi_bit("socket", 6)
                    | moy_lease_wifi_bit("house", 5);
    if ((mask & dial) && !(was & dial) && s_st.on && !s_join.want && !s_st.connected) {
        moy_wifi_connect_kept();
    }
}

int moy_wifi_waits(void) {
    return s_waits && s_book != 0u;
}

void moy_wifi_frame(void) {
    #ifdef MOY_NETPOOL
    moy_netpool_frame();
    #endif
    if (s_dial_owed) {
        moy_lease_lock();
        if (s_book != 0u && s_st.on && !s_join.want && !s_st.connected) {
            moy_wifi_connect_kept();
        }
        s_dial_owed = false;
        moy_lease_unlock();
    }
    if (!(s_waits || s_end_owed) || moy_net_ms() - s_asked_ms < START_AGAIN_MS) {
        return;
    }
    s_asked_ms = moy_net_ms();
    moy_lease_lock();                   // the book's, whose changes start the station too
    if (s_end_owed && !s_st.on) {
        driver_end();
    }
    if (s_book == 0u || s_st.on) {
        s_waits = false;
    } else if (s_waits && moy_wifi_on() == ESP_OK
               && (s_book & ~moy_lease_wifi_bit("link", 4)) != 0u) {
        moy_wifi_connect_kept();        // the holders' own dials met no radio
    }
    moy_lease_unlock();
}

int moy_wifi_shell_hold(int on) {
    #if defined(MOY_NET_WIFI_OWN) && MOY_NET_WIFI_OWN
    (void)on;
    return MOY_LEASE_OK;
    #else
    uint32_t mask;
    return on ? moy_lease_wifi_hold(MOY_LEASE_SHELL, "sh", 2, &mask)
              : moy_lease_wifi_release(MOY_LEASE_SHELL, "sh", 2, &mask);
    #endif
}

int moy_wifi_info(char ssid[33], uint32_t addr[4], uint8_t mac[6]) {
    moy_wifi_state_t st;
    moy_wifi_state(&st);
    memcpy(ssid, st.ssid, sizeof st.ssid);
    memset(addr, 0, 4 * sizeof addr[0]);
    memset(mac, 0, 6);
    esp_read_mac(mac, ESP_MAC_WIFI_STA);
    if (st.connected && s_netif != NULL) {
        esp_netif_ip_info_t ip;
        esp_netif_dns_info_t dns;
        addr[0] = st.ip;
        if (esp_netif_get_ip_info(s_netif, &ip) == ESP_OK) {
            addr[1] = ip.netmask.addr;
            addr[2] = ip.gw.addr;
        }
        if (esp_netif_get_dns_info(s_netif, ESP_NETIF_DNS_MAIN, &dns) == ESP_OK
            && dns.ip.type == ESP_IPADDR_TYPE_V4) {
            addr[3] = dns.ip.u_addr.ip4.addr;
        }
    }
    return !st.on ? MOY_WIFI_DOWN : st.connected ? MOY_WIFI_JOINED
           : s_join.want ? MOY_WIFI_JOINING : MOY_WIFI_IDLE;
}

int moy_wifi_link(void) {
    portENTER_CRITICAL(&s_latch);
    int on = s_st.on, up = s_st.connected, why = s_st.reason;
    portEXIT_CRITICAL(&s_latch);
    if (!on) {
        return MOY_WIFI_DOWN;
    }
    if (up) {
        return MOY_WIFI_JOINED;
    }
    if (!s_join.want) {
        return MOY_WIFI_IDLE;
    }
    return why ? MOY_WIFI_REFUSED : MOY_WIFI_JOINING;
}

static int kept_read(kept_t *k) {
    nvs_handle_t h;
    size_t n = sizeof(*k);
    if (moy_nvs_open(KEEP_NS, NVS_READONLY, &h) != ESP_OK) {
        return 0;
    }
    esp_err_t e = nvs_get_blob(h, KEEP_KEY, k, &n);
    nvs_close(h);
    if (e != ESP_OK || n != sizeof(*k) || k->ssid[0] == '\0') {
        return 0;
    }
    k->ssid[sizeof(k->ssid) - 1u] = '\0';
    k->pass[sizeof(k->pass) - 1u] = '\0';
    return 1;
}

int moy_wifi_connect_kept(void) {
    kept_t k;
    if (!moy_nvs_here()) {
        s_dial_owed = true;
        return ESP_ERR_INVALID_STATE;
    }
    s_dial_owed = false;
    if (!kept_read(&k)) {
        return ESP_ERR_NOT_FOUND;
    }
    int e = moy_wifi_connect(k.ssid, k.pass);
    memset(&k, 0, sizeof(k));
    return e;
}

int moy_wifi_kept(void) {
    kept_t k;
    int kept = kept_read(&k);
    memset(&k, 0, sizeof(k));
    return kept;
}

void moy_wifi_keep(const char *ssid, const char *password) {
    kept_t k;
    nvs_handle_t h;
    memset(&k, 0, sizeof(k));
    if (strlen(ssid) >= sizeof(k.ssid) || strlen(password) >= sizeof(k.pass)
        || moy_nvs_open(KEEP_NS, NVS_READWRITE, &h) != ESP_OK) {
        return;
    }
    strcpy(k.ssid, ssid);
    strcpy(k.pass, password);
    nvs_set_blob(h, KEEP_KEY, &k, sizeof(k));
    nvs_commit(h);
    nvs_close(h);
    memset(&k, 0, sizeof(k));
}

void moy_wifi_forget_kept(const char *ssid) {
    kept_t k;
    nvs_handle_t h;
    size_t n = sizeof(k);
    if (moy_nvs_open(KEEP_NS, NVS_READWRITE, &h) != ESP_OK) {
        return;
    }
    if (nvs_get_blob(h, KEEP_KEY, &k, &n) == ESP_OK && n == sizeof(k)
        && strncmp(k.ssid, ssid, sizeof(k.ssid)) == 0) {
        nvs_erase_key(h, KEEP_KEY);
        nvs_commit(h);
    }
    memset(&k, 0, sizeof(k));
    nvs_close(h);
}

void moy_wifi_state(moy_wifi_state_t *out) {
    if (s_keep) {
        keep_now();
    }
    if (s_end_owed && !s_st.on) {
        driver_end();
    }
    portENTER_CRITICAL(&s_latch);
    *out = (moy_wifi_state_t){.driver = s_st.driver, .on = s_st.on, .connected = s_st.connected,
                              .reason = s_st.reason, .ip = s_st.ip};
    if (s_st.named) {
        memcpy(out->ssid, s_join.asked, sizeof out->ssid);
    }
    portEXIT_CRITICAL(&s_latch);
}

// A scan is started without blocking (through the C6 on a P4 a blocking one
// holds its caller for seconds) and its records are read once the driver's
// SCAN_DONE came.
int moy_wifi_scan_poll(moy_wifi_ap_t *out, int max) {
    if (!s_st.on) {
        s_scan = SCAN_IDLE;
        return MOY_WIFI_SCAN_OFF;
    }
    uint32_t ms = (uint32_t)(moy_now_us() / 1000);
    if (s_scan == SCAN_IDLE) {
        s_scan = SCAN_ASKING;
        s_scan_again = 0;
        s_scan_cut = 0;
        s_scan_ms = ms;
        s_ask_ms = ms - SCAN_ASK_MS;
    }
    if (s_scan == SCAN_ASKING) {
        if (ms - s_scan_ms >= MOY_WIFI_SCAN_MS) {
            s_scan = SCAN_IDLE;
            return MOY_WIFI_SCAN_BUSY;
        }
        if (ms - s_ask_ms >= SCAN_ASK_MS) {
            s_ask_ms = ms;
            s_scan = SCAN_RUNNING;      // first: its SCAN_DONE may come before the return
            if (esp_wifi_scan_start(NULL, false) == ESP_OK) {
                s_scan_ms = ms;
            } else {
                s_scan = SCAN_ASKING;
            }
        }
        return MOY_WIFI_SCANNING;
    }
    if (s_scan == SCAN_RUNNING) {
        if (ms - s_scan_ms < MOY_WIFI_SCAN_MS) {
            return MOY_WIFI_SCANNING;
        }
        esp_wifi_scan_stop();
        s_scan_cut = 1;
    }
    s_scan = SCAN_IDLE;
    uint16_t n = (uint16_t)max;
    wifi_ap_record_t *recs = moy_kalloc(sizeof(*recs) * (size_t)max, MOY_LIFE_BRIEF, MOY_KMEM_PSRAM);
    if (recs == NULL) {
        esp_wifi_clear_ap_list();
        return MOY_WIFI_SCAN_LOST;
    }
    if (esp_wifi_scan_get_ap_records(&n, recs) != ESP_OK) {
        moy_kfree(recs);
        return MOY_WIFI_SCAN_LOST;
    }
    for (int i = 0; i < n; i++) {
        memcpy(out[i].ssid, recs[i].ssid, sizeof(out[i].ssid));
        out[i].ssid[sizeof(out[i].ssid) - 1] = '\0';
        out[i].rssi = recs[i].rssi;
        out[i].auth = (uint8_t)recs[i].authmode;
    }
    moy_kfree(recs);
    return moy_wifi_scan_count(n, s_scan_cut);
}

// Waited for up to twice MOY_WIFI_SCAN_MS (the ask, then the scan), past the
// watchdog's timeout, so the wait is off it.
int moy_wifi_scan(moy_wifi_ap_t *out, int max) {
    int n;
    bool off = moy_kernel_watch_off != NULL && moy_kernel_watch_off();
    if (off && moy_play_watch_hold != NULL) {
        moy_play_watch_hold(true);      // nor is it the tick's that asked
    }
    while ((n = moy_wifi_scan_poll(out, max)) == MOY_WIFI_SCANNING) {
        vTaskDelay(pdMS_TO_TICKS(50));
    }
    if (off && moy_play_watch_hold != NULL) {
        moy_play_watch_hold(false);
    }
    if (off) {
        moy_kernel_watch_on();
    }
    return n;
}

int moy_wifi_mac(uint8_t mac[6]) {
    int e = driver();
    return e != ESP_OK ? e : esp_wifi_get_mac(WIFI_IF_STA, mac);
}

bool moy_wifi_txp_capped(void) {
    return s_txp_capped != 0;
}

int moy_wifi_ps(void) {
    if (!s_st.driver) {
        return -1;
    }
    wifi_ps_type_t ps;
    return esp_wifi_get_ps(&ps) == ESP_OK ? (int)ps : -1;
}

#endif
