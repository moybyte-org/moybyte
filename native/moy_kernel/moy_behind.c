// moy_behind: services behind a game (moy_behind.h).

#include "moy_behind.h"

#include "moy_tasks.h"

#ifdef MOY_ON_BOARD
#if MOY_TASK_SVC_CORE == 1
#include "esp_timer.h"

#define SEATS 8                         // services at once; one past them stays above

static moy_mutex_t s_mx = MOY_MUTEX_INIT;
static struct {
    TaskHandle_t task;
    UBaseType_t above;                  // the priority it was made with
} s_seat[SEATS];
static int s_n;
static bool s_game;                     // the last frame was a game's
static int64_t s_began;                 // the game's frame that runs, 0 for none
static int64_t s_frames;                // what the games' frames before it took
static esp_timer_handle_t s_end;

static void place(bool behind) {
    for (int i = 0; i < SEATS; i++) {
        if (s_seat[i].task != NULL) {
            vTaskPrioritySet(s_seat[i].task, behind ? tskIDLE_PRIORITY : s_seat[i].above);
        }
    }
}

// The slice's end, on the timer's task: core 0, above everything here.
static void ended(void *arg) {
    (void)arg;
    moy_mutex_lock(&s_mx);
    if (s_game) {
        place(true);
    }
    moy_mutex_unlock(&s_mx);
}

bool moy_behind_ready(void) {
    if (s_end == NULL) {
        const esp_timer_create_args_t a = {.callback = ended, .name = "moy_behind"};
        if (esp_timer_create(&a, &s_end) != ESP_OK) {
            s_end = NULL;
        }
    }
    return s_end != NULL;
}

void moy_behind_join(void) {
    moy_mutex_lock(&s_mx);
    for (int i = 0; s_end != NULL && i < SEATS; i++) {
        if (s_seat[i].task == NULL) {
            s_seat[i].task = xTaskGetCurrentTaskHandle();
            s_seat[i].above = uxTaskPriorityGet(NULL);
            s_n++;
            if (s_game) {
                vTaskPrioritySet(NULL, tskIDLE_PRIORITY);
            }
            break;
        }
    }
    moy_mutex_unlock(&s_mx);
}

void moy_behind_leave(void *task) {
    TaskHandle_t t = task != NULL ? task : xTaskGetCurrentTaskHandle();
    moy_mutex_lock(&s_mx);
    for (int i = 0; i < SEATS; i++) {
        if (s_seat[i].task == t) {
            s_seat[i].task = NULL;
            s_n--;
            vTaskPrioritySet(t, s_seat[i].above);
        }
    }
    moy_mutex_unlock(&s_mx);
}

void moy_behind_begin(void) {
    if (s_game && s_n > 0) {
        moy_mutex_lock(&s_mx);
        s_began = s_began != 0 ? s_began : moy_now_us();    // one that never ended runs on
        moy_mutex_unlock(&s_mx);
    }
}

void moy_behind_frame(bool game, bool waits) {
    if (game == s_game && (!game || s_n == 0)) {
        return;
    }
    moy_mutex_lock(&s_mx);
    if (s_began != 0) {
        s_frames += moy_now_us() - s_began;
        s_began = 0;
    }
    if (game != s_game) {
        s_game = game;
        place(game);
    }
    bool due = false;
    for (int i = 0; game && !waits && i < SEATS; i++) {
        due |= s_seat[i].task != NULL && eTaskGetState(s_seat[i].task) == eReady;
    }
    if (due && !esp_timer_is_active(s_end) && esp_timer_start_once(s_end, MOY_BEHIND_US) == ESP_OK) {
        place(false);
    }
    moy_mutex_unlock(&s_mx);
}

bool moy_behind_stands(void) {
    TaskHandle_t me = xTaskGetCurrentTaskHandle();
    bool seated = false;
    for (int i = 0; s_game && i < SEATS; i++) {
        seated |= s_seat[i].task == me;
    }
    return seated;
}

int64_t moy_behind_now_us(void) {
    moy_mutex_lock(&s_mx);
    int64_t t = (s_began != 0 ? s_began : moy_now_us()) - s_frames;
    moy_mutex_unlock(&s_mx);
    return t;
}

#else

bool moy_behind_ready(void) {
    return true;
}

void moy_behind_join(void) {
}

void moy_behind_leave(void *task) {
    (void)task;
}

void moy_behind_begin(void) {
}

void moy_behind_frame(bool game, bool waits) {
    (void)game;
    (void)waits;
}

bool moy_behind_stands(void) {
    return false;
}

int64_t moy_behind_now_us(void) {
    return moy_now_us();
}

#endif
#endif // MOY_ON_BOARD
