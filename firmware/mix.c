/* Rainy Studio V10: a mix of effect layers, computed by the keyboard itself.
 * Every effect mirrors its class in fx.py: begin() is the part of render() that
 * runs once per frame, pixel() the part that runs per key.
 *
 * A mix is either stored: it sits in the flash and plays without the PC. Or it
 * is live: the program put it into RAM, keeps it going and sends the levels of
 * sound and load. That takes a packet or two instead of 14 for every frame,
 * which is all the 2.4 GHz link can carry. Afterwards the stored one returns.
 *
 * V9 keeps five stored mixes. Keys with the codes 0x7E40.. switch between them,
 * and the light can go out by itself when nobody types on battery.
 *
 * Runs in the stock main loop, called from the effect dispatcher. Each call
 * works for a fraction of a millisecond and returns, so the key scan and the
 * radio keep their pace. Much shorter turns do not pay: the code runs from the
 * flash, and the first key of a turn waits some 200 us for the cache. All state sits above the stock BSS and is guarded by
 * two magic words: after a cold start or a sleep that lost RAM it is rebuilt
 * from flash. */
typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;
typedef struct { float r, g, b; } rgb;

#define N 81
#define COLS 17
#define ROWS 6
#define CELLS (ROWS * COLS)
#define WIDTH 16.4f
#define HEIGHT 6.27f
#define MIDX 8.2f
#define MIDY 3.135f
#define TAU 6.2831853f
#define NONE 255

#define TIMER (*(volatile u32 *)0x80140200)   /* 16 MHz */
#define SECOND 16000000u
#define SETTINGS ((volatile u8 *)0x80874)     /* [1] effect, [2] brightness */
#define PRESSED ((volatile u8 *)0x81bac)      /* debounced, [column], bit = row */
#define KEY_OF ((const u8 *)0x2001aa8c)       /* row * 16 + column -> LED */
#define FRAME_TICKS (SECOND / 30)
#define SLICE_TICKS 6400u                     /* 400 us of work per call */
#define US 16u

#define SECTOR 0x90000u
#define SLOTS 5
#define SLOT(n) (SECTOR + (n) * 4096u)        /* the first one is the only one of V8 */
#define CONFIG SLOT(SLOTS)
#define OFF 255
#define CABLE (*(volatile u8 *)0x80140320 >> 3 & 1)    /* the pin op 30 reports */
#define FIRST_DIGIT 16                        /* LED of the key 1 */
#define PAGE 256u
#define MAGIC 0x374d5952u                     /* RYM7 */
#define LAYERS 6
#define BLOB (4 + LAYERS * 48 + 3 * N)

extern int flash_read(u32 address, u32 length, void *data);
extern int flash_write(u32 address, u32 length, const void *data);
extern int flash_erase(u32 address);

enum { SOLID, GRADIENT, HELIX, SHALLOWS, RAINBOW, BREATH, AURORA, PLASMA, SPIRAL, RADAR, SCANNER,
       HEART, STROBE, POLICE, FIRE, MATRIX, RIPPLES, STARS, CONFETTI, COMETS, FIREWORKS, LAVA,
       BOUNCE, SNAKE, LIFE, GLITCH, SPLIT_BEAM, SPLASH, TRAIL, CROSS, HEATMAP, TYPING,
       EQUALIZER, BASS, LOUDNESS, LOAD,
       GARLAND, CITY, HYPERJUMP, STAINED_GLASS, INK, PENDULUMS, FIREFLIES, MUNCHER, GRAVITY,    /* since V10 */
       LIGHTSHOW, BLACK_HOLE, KALEIDOSCOPE, SNOWFALL, EFFECTS };
enum { HEAR_BASS = 16, HEAR_LEVEL, CPU, MEMORY, INPUTS };    /* after the 16 bands */

typedef struct {
    u8 fx, blend, opacity, colours;
    u16 p[7];           /* in the order of the effect's params in fx.py */
    u8 stops[18];
    u8 mask[11];
    u8 speed;
} Layer;

typedef struct {
    u8 format, count, flags, reserved;   /* flags: 1 = hard flashes, 2 = drawing follows */
    Layer layer[LAYERS];
    u8 drawing[3 * N];
} Mix;

typedef struct { float x, y, vx, vy, life; u32 c; } Bit;   /* any moving thing */

#define FW 34
#define FH 7
typedef struct {
    u32 u;              /* effect clock, 1/65536 s. u * K wraps cleanly forever */
    u32 count, turn;
    float v[8];
    rgb buf[N];
    union {
        Bit bit[72];
        float heat[FH][FW];
        struct { float age[N]; u8 c[N]; } star;
        struct { float y[COLS], s[COLS]; u8 head[N]; } rain;
        struct { u8 body[40], len, food; float dead; } snake;
        struct { u8 age[CELLS]; u32 seen[8]; u32 gen; } life;
        float key[N];
        struct { float level[COLS], peak[COLS]; } eq;
        float hist[COLS];
        struct { Bit car[8]; u8 shade[N]; } city;
        struct { Bit flake[28]; float pile[COLS]; } snow;
    } a;
} State;

typedef struct {
    u8 active, mixon;
    u16 session, received, counter;
    u8 display[3 * N];
    u8 pad;
    u8 staging[3 * N];
    u8 pad2;
    u16 pos, span;
    u8 hold, fresh, live, wish;     /* wish: a mix key was pressed, code - 0x7E40 + 1 */
    u8 from[3 * N];
} Shared;
#define S ((volatile Shared *)0x82468)

/* off[0] = 0: switched off. off[1] = 0: ran for PROOF without trouble. A mix
 * that never got that far does not start again after a power cycle, so a bad
 * one cannot lock the keyboard. */
typedef struct { u32 magic, crc; u16 length; u8 mode, format; u8 off[4]; } Header;
#define PROOF (5 * SECOND)
enum { NEXT = SLOTS + 1, TOGGLE };      /* wishes after the slots */

/* What was chosen, in a sector of its own: records are appended, so choosing a
 * mix costs 8 bytes and the sector is erased once in 512 changes.
 *
 * The power may go in the middle of a write or an erase. What is left then looks like
 * somebody else's data, so each side vouches for the other: a record with the slot
 * CLAIM names the slots that are ours (a bit each, in mode), and off[2] = 0 in the
 * header of a mix says that the config sector is. */
typedef struct { u8 tag, slot, mode, idle; u32 check; } Record;
#define TAG 0xa5
#define CLAIM 0xe0
#define TORN 4                          /* first records that may be torn in a new sector */
#define RECORDS (4096 / sizeof(Record))
extern const u32 mix_sum;               /* checksum of this build, see rainy.S */

static struct {
    u32 magic;
    u32 random, last, started, published, window, trial;
    u32 crc;
    u16 length;
    u8 mode, enabled, saved, error, run, keep, shown, busy;
    u8 at, layer, frames, fps, presses, pending;
    u8 proved, ready;
    u8 live, hold, dim;     /* a live mix, its patience in seconds, brightness in % */
    u8 input[INPUTS];
    u32 alive, heard;       /* last word from the program, last levels */
    u32 slice;
    u32 second, calls, spent, longest;      /* measured by mix_dispatch */
    u8 slot, prior, idle, taken;            /* chosen mix, the one before "off", minutes, a key overruled the program */
    u8 first, flag, sound, dirty;           /* mode and off[0] of the loaded header; config sector is ours; to be written */
    u8 mark, dark;                          /* digit to light up + 1; the light is out */
    u16 next;                               /* free record */
    u32 changed, marked, quiet, looked, written;
    u8 claims, tries;                       /* slots that are ours; failed writes of a choice */
    u16 seen[3];            /* a second's calls, ms in them, longest in us */
    u8 press[16], queue[16], matrix[16];
    float dt;
    rgb acc;
    Mix mix __attribute__((aligned(4)));
    u8 upload[28 * 20] __attribute__((aligned(4)));
    u32 received;
    u16 token;
    float cx[N], ang[N], rad[N], maxr;
    u8 row[N];
    State state[LAYERS];
    u8 back[3 * N];
    u32 tail;
} M __attribute__((section(".mix")));

#include "keys.h"

void *memset(void *d, int c, __SIZE_TYPE__ n) {
    volatile u8 *p = d;
    while (n--) *p++ = c;
    return d;
}
void *memcpy(void *d, const void *s, __SIZE_TYPE__ n) {
    volatile u8 *p = d;
    const u8 *q = s;
    while (n--) *p++ = *q++;
    return d;
}

/* ---- maths ------------------------------------------------------------- */
#define fabsf __builtin_fabsf
#define sqrtf __builtin_sqrtf
#define maxf __builtin_fmaxf
#define minf __builtin_fminf

static int near(float x) {          /* round to nearest */
    int n;
    __asm__("fcvt.w.s %0, %1, rne" : "=r"(n) : "f"(x));
    return n;
}
static float frac(float x) {        /* 0..1, also for negative x */
    int n;
    __asm__("fcvt.w.s %0, %1, rdn" : "=r"(n) : "f"(x));
    return x - (float)n;
}
static __attribute__((noinline)) float st(float x) {         /* sine, x in turns */
    x -= (float)near(x);
    if (x > 0.25f) x = 0.5f - x;
    else if (x < -0.25f) x = -0.5f - x;
    float z = x * x;
    return x * (6.2831853f + z * (-41.341702f + z * (81.605249f + z * (-76.705860f + z * 42.058694f))));
}
static float ct(float x) { return st(x + 0.25f); }
#define R(x) ((x) * (1.0f / TAU))   /* radians to turns */

static __attribute__((noinline)) float expo(float x) {
    if (x < -16.0f) return 0;
    int n = near(x * 1.4426950f);
    x -= (float)n * 0.69314718f;
    float y = 1 + x * (1 + x * (0.5f + x * (0.16666667f + x * (0.041666667f + x * 0.0083333f))));
    union { u32 i; float f; } k = { (u32)(n + 127) << 23 };
    return y * k.f;
}
static float bell(float d, float w) { d /= w; return expo(-d * d); }
static float decay(float tau) { return expo(-M.dt / maxf(1e-3f, tau)); }

static float turn_of(float y, float x) {     /* atan2 in turns */
    float ax = fabsf(x), ay = fabsf(y);
    float q = minf(ax, ay) / maxf(maxf(ax, ay), 1e-9f), z = q * q;
    float a = q * (0.99997726f + z * (-0.33262347f + z * (0.19354346f
              + z * (-0.11643287f + z * (0.05265332f + z * -0.01172120f)))));
    if (ay > ax) a = TAU / 4 - a;
    if (x < 0) a = TAU / 2 - a;
    return R(y < 0 ? -a : a);
}

static u32 rnd(void) {
    u32 x = M.random;
    x ^= x << 13; x ^= x >> 17; x ^= x << 5;
    return M.random = x;
}
static float uni(void) { return (float)(rnd() >> 8) * (1.0f / 16777216.0f); }
static __attribute__((noinline)) float between(float a, float b) { return a + (b - a) * uni(); }
static u32 below(u32 n) { return (rnd() >> 8) % n; }

/* ---- colours ------------------------------------------------------------ */
#define RGB(r, g, b) ((rgb){(float)(r), (float)(g), (float)(b)})
static rgb mul(rgb c, float k) { return (rgb){c.r * k, c.g * k, c.b * k}; }
static rgb add(rgb a, rgb b) { return (rgb){a.r + b.r, a.g + b.g, a.b + b.b}; }
static rgb brighter(rgb a, rgb b) { return (rgb){maxf(a.r, b.r), maxf(a.g, b.g), maxf(a.b, b.b)}; }
static rgb mix(rgb a, rgb b, float f) {
    return (rgb){a.r + (b.r - a.r) * f, a.g + (b.g - a.g) * f, a.b + (b.b - a.b) * f};
}
static __attribute__((noinline)) rgb stop(const Layer *l, u32 i) {
    const u8 *c = l->stops + 3 * (i % l->colours);
    return RGB(c[0], c[1], c[2]);
}
static __attribute__((noinline)) rgb blend_stops(const Layer *l, float pos) {
    int i = (int)pos;
    return mix(stop(l, i), stop(l, i + 1), pos - (float)i);
}
static rgb cyc(const Layer *l, float p) { return blend_stops(l, frac(p) * (float)l->colours); }
static __attribute__((noinline)) rgb line(const Layer *l, float p) {
    p = minf(1, maxf(0, p));
    if (p >= 1) return stop(l, l->colours - 1);
    return blend_stops(l, p * (float)(l->colours - 1));
}
static rgb hsv(float h, float s, float v) {
    h = frac(h) * 6;
    int i = (int)h;
    float f = h - (float)i;
    v *= 255;
    float p = v * (1 - s), q = v * (1 - s * f), t = v * (1 - s * (1 - f));
    switch (i) {
    case 0: return (rgb){v, t, p};
    case 1: return (rgb){q, v, p};
    case 2: return (rgb){p, v, t};
    case 3: return (rgb){p, q, v};
    case 4: return (rgb){t, p, v};
    case 6: return (rgb){v, t, p};
    }
    return (rgb){v, p, q};
}

/* ---- geometry ------------------------------------------------------------ */
#define CX(i) M.cx[i]
#define NX(i) (M.cx[i] * (1 / WIDTH))
#define ROW(i) M.row[i]
static float CY(int i) { return M.row[i] ? (float)M.row[i] + 0.77f : 0.5f; }
#define NY(i) (CY(i) * (1 / HEIGHT))
static float dist(int i, float x, float y, float ky) {
    float dx = CX(i) - x, dy = (CY(i) - y) * ky;
    return sqrtf(dx * dx + dy * dy);
}

/* Phase of the layer clock at K cycles per second, 0..1 */
#define K(k) ((u32)((k) * 65536.0 + 0.5))
#define KR(k) K((k) / 6.283185307179586)
static float clock(const State *s, u32 k) { return (float)(s->u * k) * (1.0f / 4294967296.0f); }
#define T(k) clock(s, K(k))
#define TR(k) clock(s, KR(k))
#define P(i) ((float)l->p[i])

static float input(int n) { return (float)M.input[n] * (1 / 255.0f); }
/* Height of the key's row, 0 at the bottom. */
static float height(int i) { return ((float)(ROWS - M.row[i]) - 0.5f) * (1.0f / ROWS); }

static float heartbeat(float f) {
    f = frac(f);
    return minf(1, bell(minf(f, 1 - f), 0.06f) + 0.65f * bell(f - 0.24f, 0.07f));
}

static void fade(State *s, float k) {
    for (int i = 0; i < N; i++) s->buf[i] = mul(s->buf[i], k);
}

static rgb pick(State *s, const Layer *l, int i) {
    u32 n = s->count++;
    switch (l->p[0]) {
    case 0: return stop(l, n);
    case 1: return stop(l, below(l->colours));
    case 2: return hsv((float)(n % 200) * 0.085f, 1, 1);
    }
    return line(l, NX(i));
}

/* Moving things live in a.bit; life <= 0 marks a free place. */
static Bit *spawn(State *s, int from, int to) {
    for (int i = from; i < to; i++)
        if (s->a.bit[i].life <= 0) return &s->a.bit[i];
    return 0;
}
/* Room for a new press light: a free place, else the oldest one. */
static Bit *press_bit(State *s, int limit) {
    Bit *b = spawn(s, 0, limit);
    if (!b) {
        b = s->a.bit;
        for (int i = 1; i < limit; i++)
            if (s->a.bit[i].x > b->x) b = &s->a.bit[i];
    }
    return b;
}
#define EACH(b, limit) for (Bit *b = s->a.bit; b < s->a.bit + (limit); b++) if (b->life > 0)

/* ---- snake and life ------------------------------------------------------- */
static u8 step_cell(int cell, int d) {
    int r = cell / COLS, c = cell % COLS;
    if (d == 0) c++; else if (d == 1) r++; else if (d == 2) c--; else r--;
    if (r < 0 || r >= ROWS || c < 0 || c >= COLS) return NONE;
    cell = r * COLS + c;
    return cell_key[cell] == NONE ? NONE : cell;
}
static int in_snake(State *s, int cell, int length) {
    for (int i = 0; i < length; i++) if (s->a.snake.body[i] == cell) return 1;
    return 0;
}
static u8 free_cell(State *s) {
    for (;;) {      /* the snake covers less than half of the cells */
        u8 c = below(CELLS);
        if (cell_key[c] != NONE && !in_snake(s, c, s->a.snake.len)) return c;
    }
}
static void snake_reset(State *s) {
    s->a.snake.len = 0;
    s->a.snake.body[0] = free_cell(s);
    s->a.snake.len = 1;
    s->a.snake.food = free_cell(s);
    s->a.snake.dead = 0;
}
static void snake_move(State *s) {
    u8 prev[CELLS], queue[CELLS];
    u8 *body = s->a.snake.body, len = s->a.snake.len, head = body[0], next = NONE;
    int a = 0, b = 1;
    memset(prev, NONE, CELLS);
    prev[head] = head;
    queue[0] = head;
    while (a < b && prev[s->a.snake.food] == NONE) {
        u8 cur = queue[a++];
        for (int d = 0; d < 4; d++) {
            u8 n = step_cell(cur, d);
            if (n != NONE && prev[n] == NONE && !in_snake(s, n, len - 1)) {
                prev[n] = cur;
                queue[b++] = n;
            }
        }
    }
    if (prev[s->a.snake.food] != NONE) {
        next = s->a.snake.food;
        while (prev[next] != head) next = prev[next];
    } else {
        int d = below(4);
        for (int i = 0; i < 4 && next == NONE; i++) {
            next = step_cell(head, (d + i) & 3);
            if (next != NONE && in_snake(s, next, len)) next = NONE;
        }
    }
    if (next == NONE || len > 36) {
        s->a.snake.dead = 1;
        return;
    }
    for (int i = len; i > 0; i--) body[i] = body[i - 1];
    body[0] = next;
    if (next == s->a.snake.food) {
        s->a.snake.len = len + 1;
        s->a.snake.food = free_cell(s);
    }
}
static void life_reset(State *s, float fill) {
    for (int i = 0; i < CELLS; i++)
        s->a.life.age[i] = cell_key[i] != NONE && uni() < fill ? 0 : NONE;
    memset(s->a.life.seen, 0, sizeof s->a.life.seen);
    s->a.life.gen = 0;
}
static void life_step(State *s, float fill) {
    u8 next[CELLS], any = 0;
    u32 hash = 2166136261u;
    for (int i = 0; i < CELLS; i++) {
        int r = i / COLS, c = i % COLS, n = 0;
        for (int y = r - 1; y <= r + 1; y++)
            for (int x = c - 1; x <= c + 1; x++)
                if (y >= 0 && y < ROWS && x >= 0 && x < COLS && (y != r || x != c))
                    n += s->a.life.age[y * COLS + x] != NONE;
        u8 old = s->a.life.age[i];
        next[i] = NONE;
        if (cell_key[i] != NONE && (n == 3 || (n == 2 && old != NONE))) {
            next[i] = old == NONE ? 0 : old < 200 ? old + 1 : old;
            hash = (hash ^ i) * 16777619u;
            any = 1;
        }
    }
    u32 gen = ++s->a.life.gen;
    for (int i = 0; i < 8; i++) if (s->a.life.seen[i] == hash) any = 0;
    if (!any || gen > 160) {
        life_reset(s, fill);
        return;
    }
    s->a.life.seen[gen & 7] = hash;
    memcpy(s->a.life.age, next, CELLS);
}

/* ---- helpers of the effects since V10 ------------------------------------ */
static float clamp(float f) { return minf(1, maxf(0, f)); }
/* The clock at a frequency known only now. */
static float phase(const State *s, float f) { return clock(s, (u32)(f * 65536 + 0.5f)); }
static float golden(u32 n) { return frac((float)n * 0.618034f); }
static float plastic(u32 n) { return frac((float)n * 0.754878f); }

/* Place of a key on one wire that runs to and fro through the rows. */
static int wire(int i) {
    int r = ROW(i);
    return r & 1 ? row_end[r - 1] + row_end[r] - 1 - i : i;
}

/* wander() in fx.py: slow loops that never quite repeat. */
static __attribute__((noinline)) void wander(const State *s, int n, float *x, float *y) {
    float a = golden(n), b = plastic(n), d = frac((float)n * 0.56984f);
    *x = MIDX + 5.2f * st(phase(s, 0.03f + 0.03f * a) + b) + 2.6f * st(phase(s, 0.07f + 0.04f * d) + a);
    *y = MIDY + 1.8f * st(phase(s, 0.05f + 0.04f * b) + d) + st(phase(s, 0.11f + 0.05f * a) + b);
}

/* Lights and panes keep their colour in vx, vy and life. */
static void dye(Bit *b, rgb c) { b->vx = c.r; b->vy = c.g; b->life = c.b; }
static rgb dyed(const Bit *b) { return (rgb){b->vx, b->vy, b->life}; }
static rgb lights(const State *s, int i, int count, float width, rgb c) {
    float k = 1 / (width * width);
    for (const Bit *b = s->a.bit; b < s->a.bit + count; b++) {
        float dx = CX(i) - b->x, dy = CY(i) - b->y, d = (dx * dx + dy * dy) * k;
        if (d < 9) c = brighter(c, mul(dyed(b), expo(-d)));
    }
    return c;
}

static void new_star(Bit *b, float way) {   /* x = way, y = speed, vx vy = direction */
    float a = uni(), x = 2 * ct(a), y = st(a), k = 1 / sqrtf(x * x + y * y);
    *b = (Bit){way, between(0.6f, 1.4f), x * k, y * k, 1, rnd() >> 8};
}

static const u8 floors[COLS] = {3, 3, 5, 5, 4, 2, 2, 4, 4, 5, 3, 3, 1, 4, 4, 5, 5};
static int window(int i) {
    int floor = ROWS - 1 - ROW(i);
    return floor > 0 && floor <= floors[(int)CX(i)];
}
static u8 tenant(const Layer *l) { return uni() < 0.15f + 0.075f * P(1) ? below(l->colours) : NONE; }

/* ---- effects --------------------------------------------------------------- */
static void targets(State *s) {
    for (int i = 0; i < 4; i++) s->a.snake.body[i] = below(N);
}

static void reset(State *s, const Layer *l) {
    memset(s, 0, sizeof *s);
    switch (l->fx) {
    case RADAR: targets(s); break;
    case MATRIX:
        for (int c = 0; c < COLS; c++) {
            s->a.rain.y[c] = between(-12, 0);
            s->a.rain.s[c] = between(0.6f, 1.4f);
        }
        break;
    case STARS: for (int i = 0; i < N; i++) s->a.star.age[i] = -1; break;
    case LAVA:
        for (int i = 0; i < 8; i++) {
            Bit *b = &s->a.bit[i];
            b->vx = uni(); b->vy = uni();
            ((u32 *)&b->life)[0] = (u32)(between(0.2f, 0.6f) * (65536 / TAU));
            b->c = (u32)(between(0.25f, 0.7f) * (65536 / TAU));
        }
        break;
    case SNAKE: snake_reset(s); break;
    case LIFE: life_reset(s, 0.35f); break;
    case CITY: for (int i = 0; i < N; i++) s->a.city.shade[i] = tenant(l); break;
    case HYPERJUMP: for (int i = 0; i < 24; i++) new_star(&s->a.bit[i], uni()); break;
    case BLACK_HOLE:
        for (int i = 0; i < 10; i++) {
            s->a.bit[i].x = between(2, M.maxr + 2);
            s->a.bit[i].y = uni();
        }
        break;
    }
}

static void begin(State *s, const Layer *l) {
    float dt = M.dt, speed = (float)l->speed * 0.2f, ds = dt * speed;
    float *v = s->v;
    s->u += (u32)(ds * 65536 + 0.5f);
    switch (l->fx) {
    case GRADIENT: case RAINBOW: {
        float a = P(2) * (1 / 360.0f);
        v[0] = ct(a); v[1] = st(a);
        v[2] = l->fx == GRADIENT ? T(0.22) : T(0.2);
        v[3] = l->fx == GRADIENT ? T(0.132) : T(0.1);
        if (l->p[l->fx == GRADIENT ? 4 : 5]) { v[2] = -v[2]; v[3] = -v[3]; }
        v[4] = T(0.35);
        break;
    }
    case HELIX: v[0] = T(0.32); if (!l->p[3]) v[0] = -v[0]; v[1] = T(0.09); break;
    case SHALLOWS: v[0] = TR(0.9); v[1] = TR(1); v[2] = TR(0.7); v[3] = TR(0.5); break;
    case BREATH: {
        float f = T(0.35), k;
        if (l->p[0] == 0) k = 0.5f + 0.5f * st(f);
        else if (l->p[0] == 1) k = heartbeat(f);
        else k = f < 0.5f;
        v[0] = 1 - P(2) * 0.01f * (1 - k);
        break;
    }
    case AURORA:
        v[0] = TR(0.7); v[1] = TR(1.1); v[2] = TR(0.5); v[3] = TR(3.1); v[4] = T(0.05); v[5] = TR(0.3);
        break;
    case PLASMA:
        v[0] = TR(1); v[1] = TR(1.2); v[2] = TR(0.7); v[3] = T(0.05);
        v[4] = MIDX + 4 * st(TR(0.3)); v[5] = MIDY + 1.5f * ct(TR(0.37));
        break;
    case SPIRAL: v[0] = T(0.25); if (l->p[3]) v[0] = -v[0]; break;
    case RADAR: {
        float f = TR(1.6);
        if (f < v[0]) targets(s);
        v[0] = f;
        break;
    }
    case SCANNER: {
        float f = v[0] = 0.5f - 0.5f * ct(TR(1.4));
        v[1] = decay(0.02f + P(3) * 0.07f);
        v[2] = 1 / (0.02f + 0.025f * P(2) * (l->p[0] ? 2.2f : 1.0f));
        rgb c = line(l, f);
        v[3] = c.r; v[4] = c.g; v[5] = c.b;
        break;
    }
    case HEART: v[0] = frac(v[0] + dt * P(0) * (1 / 60.0f)); break;
    case STROBE: v[0] += dt * P(0); if (v[0] >= 60) v[0] -= 60; break;
    case POLICE: {
        float f = T(0.6);
        s->turn = f < 0.1f || (f >= 0.15f && f < 0.25f) ? 1 :
                  (f >= 0.5f && f < 0.6f) || (f >= 0.65f && f < 0.75f) ? 2 : 0;
        v[0] = TR(2);
        break;
    }
    case FIRE: {
        float cool = 0.26f - P(1) * 0.02f;
        for (v[0] += 18 * ds; v[0] >= 1; v[0] -= 1) {
            float (*h)[FW] = s->a.heat;
            for (int x = 0; x < FW; x++)
                h[FH - 1][x] = uni() < 0.65f ? between(0.55f, 1) : h[FH - 1][x] * 0.6f;
            for (int y = 0; y < FH - 1; y++) {
                float *b = h[y + 1], *under = y + 2 < FH ? h[y + 2] : b;
                for (int x = 0; x < FW; x++)
                    h[y][x] = maxf(0, (b[x ? x - 1 : FW - 1] + 2 * b[x] + b[x + 1 < FW ? x + 1 : 0] + under[x]) * 0.2f
                                      - cool * between(0.4f, 1.2f));
            }
        }
        break;
    }
    case MATRIX:
        fade(s, decay(0.08f + P(2) * 0.1f));
        memset(s->a.rain.head, 0, N);
        for (int c = 0; c < COLS; c++) {
            float y = s->a.rain.y[c] += ds * s->a.rain.s[c] * 7;
            if (y > ROWS + 1) {
                s->a.rain.y[c] = -between(0, 26 - 2.2f * P(1));
                s->a.rain.s[c] = between(0.6f, 1.4f);
            } else if (y > -1 && y < ROWS) {
                u8 key = cell_key[(int)y * COLS + c];
                if (key != NONE) {
                    s->buf[key] = stop(l, 0);
                    s->a.rain.head[key] = 1;
                }
            }
        }
        break;
    case RIPPLES: {
        v[0] = 1.5f + P(2) * 0.9f;
        if (uni() < P(1) * 0.35f * ds) {
            Bit *b = spawn(s, 0, 24);
            if (b) *b = (Bit){between(0, WIDTH), between(0, HEIGHT), 0, 0, 1, below(l->colours)};
        }
        EACH(b, 24) if ((b->vx += 5 * ds) >= v[0]) b->life = 0;
        break;
    }
    case STARS: v[0] = P(1) * 0.04f * ds; v[1] = ds * 0.6f; break;
    case CONFETTI:
        fade(s, decay(0.9f / speed));
        for (int n = 0; n < 8; n++)
            if (uni() < P(1) * 1.6f * ds)
                s->buf[below(N)] = l->p[2] ? hsv(uni(), 1, 1) : stop(l, below(l->colours));
        break;
    case COMETS: {
        float a = P(2) * (1 / 360.0f), vx = ct(a), vy = st(a);
        int alive = 0;
        EACH(b, 24) alive = 1;
        if (uni() < P(1) * 0.5f * ds || !alive) {
            float lane = between(-9, 9);
            Bit *b = spawn(s, 0, 24);
            if (b) *b = (Bit){MIDX - vx * 11 - vy * lane, MIDY - vy * 11 + vx * lane, 0, 0, 1, below(l->colours)};
        }
        fade(s, decay(0.05f + P(3) * 0.06f));
        EACH(b, 24) {
            b->x += vx * 11 * ds;
            b->y += vy * 11 * ds;
            if (fabsf(b->x - MIDX) >= 13 || fabsf(b->y - MIDY) >= 13) b->life = 0;
        }
        break;
    }
    case FIREWORKS: {       /* rockets in places 0..7, sparks after them */
        int alive = 0;
        EACH(b, 72) alive = 1;
        if (uni() < P(1) * 0.22f * ds || !alive) {
            Bit *b = spawn(s, 0, 8);
            if (b) *b = (Bit){between(2, WIDTH - 2), HEIGHT + 0.5f, 0, between(0.3f, 2.6f), 1, below(l->colours)};
        }
        fade(s, decay(0.04f + P(2) * 0.05f));
        EACH(r, 8) if ((r->y -= 9 * ds) <= r->vy) {
            r->life = 0;
            for (int k = 0; k < 14; k++) {
                Bit *b = spawn(s, 8, 72);
                float a = (float)k / 14 + R(between(-0.1f, 0.1f)), f = between(3.5f, 6);
                if (b) *b = (Bit){r->x, r->y, ct(a) * f, st(a) * f * 0.7f, 1, r->c};
            }
        }
        for (Bit *b = s->a.bit + 8; b < s->a.bit + 72; b++) if (b->life > 0) {
            b->x += b->vx * ds;
            b->y += b->vy * ds;
            b->vy += 6 * ds;
            b->life -= 0.9f * ds;
        }
        break;
    }
    case LAVA:
        v[0] = 0.7f + P(2) * 0.22f;
        v[0] *= v[0];
        for (int i = 0; i < l->p[1]; i++) {
            Bit *b = &s->a.bit[i];
            b->x = MIDX + (WIDTH / 2 - 1) * st(clock(s, *(u32 *)&b->life) + b->vx);
            b->y = MIDY + (HEIGHT / 2 - 0.5f) * st(clock(s, b->c) + b->vy);
        }
        break;
    case BOUNCE:
        v[0] = 0.42f + 0.09f * P(2);
        for (int n = 0; n < l->p[1]; n++) {
            Bit *b = &s->a.bit[n];
            float share = (float)n / P(1);
            float phase = frac(clock(s, K(0.82) + n * K(0.049)) + (float)n * 0.37f);
            float path = 2 * frac(clock(s, K(0.095) + n * K(0.0065)) + share);
            b->x = 0.6f + (WIDTH - 1.2f) * (1 - fabsf(path - 1));
            b->y = HEIGHT - 0.5f - (HEIGHT - 1.2f) * 4 * phase * (1 - phase);
            b->vx = expo(-phase * 11);
            s->buf[n] = cyc(l, share + T(0.05));
        }
        break;
    case SNAKE:
        v[1] = frac(v[1] + R(9) * dt);
        if (s->a.snake.dead > 0) {
            if ((s->a.snake.dead -= dt) <= 0) snake_reset(s);
            v[0] = 0;
        } else {
            for (v[0] += 7 * ds; v[0] >= 1; v[0] -= 1)
                if (s->a.snake.dead <= 0) snake_move(s);
        }
        break;
    case LIFE:
        for (v[0] += 3 * ds; v[0] >= 1; v[0] -= 1) life_step(s, 0.15f + P(1) * 0.045f);
        v[1] = 1 - decay(0.12f);
        break;
    case GLITCH:
        if (uni() < P(1) * 2.2f * ds) {
            Bit *b = spawn(s, 0, 20);
            float x = between(0, WIDTH - 2);
            u32 r = below(ROWS);
            if (b) *b = (Bit){x, x + between(1, 6), (float)r, (float)(r + 1 + below(2)), between(0.05f, 0.25f), below(l->colours)};
        }
        EACH(b, 20) b->life -= dt;
        v[0] = T(9.0 / 7) < 1 / 7.0f ? 0.3f : 0;
        break;
    case SPLIT_BEAM:
        v[0] = 1.5f + P(1) * 0.85f;
        EACH(b, 24) if ((b->x += 12 * ds) > WIDTH + v[0]) b->life = 0;
        for (int n = 0; n < M.presses; n++) *press_bit(s, 24) = (Bit){0, 0, 0, 0, 1, M.press[n]};
        break;
    case SPLASH: case CROSS: {  /* x = distance covered, y vx vy = colour */
        int cross = l->fx == CROSS;
        for (int n = 0; n < M.presses; n++) {
            rgb c = pick(s, l, M.press[n]);
            *press_bit(s, 24) = (Bit){0, c.r, c.g, c.b, 1, M.press[n]};
        }
        v[0] = cross ? 18 : 1.5f + P(2) * 1.2f;
        EACH(b, 24) if ((b->x += (cross ? 12 : 9) * ds) >= v[0]) b->life = 0;
        break;
    }
    case TRAIL:
        fade(s, decay(0.1f + P(1) * 0.3f));
        for (int n = 0; n < M.presses; n++) s->buf[M.press[n]] = pick(s, l, M.press[n]);
        break;
    case HEATMAP: {
        float k = decay(2.5f * (float)(1 << l->p[0])), top = 4;
        for (int n = 0; n < M.presses; n++) s->a.key[M.press[n]] += 1;
        for (int i = 0; i < N; i++) top = maxf(top, s->a.key[i] *= k);
        v[0] = 1 / top;
        break;
    }
    case TYPING:
        v[1] += (float)M.presses * 0.04f;
        v[0] += (v[1] - v[0]) * (1 - decay(0.15f));
        if (v[0] >= 1) { v[0] -= 1; v[1] -= 1; }
        fade(s, decay(0.35f));
        if (l->p[1]) for (int n = 0; n < M.presses; n++) s->buf[M.press[n]] = RGB(255, 255, 255);
        break;
    case EQUALIZER: {
        float k = decay(0.18f);
        for (int n = 0; n < COLS; n++) {
            float f = minf(1, input(n * 16 / COLS) * (0.5f + P(1) * 0.15f));
            float *level = &s->a.eq.level[n], *peak = &s->a.eq.peak[n];
            *level = f > *level ? f : *level * k;
            *peak = maxf(*level, *peak - dt * 0.6f);
        }
        break;
    }
    case BASS: {        /* v: average, level, 1 = waits for silence, brightness */
        float f = minf(1, input(HEAR_BASS) * (0.5f + P(0) * 0.15f)), bg = P(2) * 0.01f;
        v[0] += (f - v[0]) * (1 - decay(0.6f));
        if (f > v[0] * 1.35f + 0.08f && v[2] == 0) {
            s->count++;
            v[2] = 1;
            Bit *b = spawn(s, 0, 16);
            if (b) *b = (Bit){0, 0, 0, 0, 1, 0};
        }
        if (f < v[0] * 1.1f) v[2] = 0;
        v[1] = f > v[1] ? f : v[1] * decay(0.15f);
        EACH(b, 16) {
            if (b->x < M.maxr + 2) b->x += dt * 14;
            else b->life = 0;
        }
        v[3] = bg + (1 - bg) * v[1] * sqrtf(v[1]);
        break;
    }
    case LOUDNESS:
        v[0] = maxf(v[0], minf(1, input(HEAR_LEVEL) * (0.5f + P(1) * 0.15f)));
        for (v[1] += 12 * ds; v[1] >= 1; v[1] -= 1) {
            for (int n = 1; n < COLS; n++) s->a.hist[n - 1] = s->a.hist[n];
            s->a.hist[COLS - 1] = v[0];
            v[0] = 0;
        }
        break;
    case LOAD:
        v[0] += (input(CPU) - v[0]) * (1 - decay(0.2051f));     /* 15% in 1/30 s */
        v[1] = input(MEMORY);
        break;
    case GARLAND:
        v[0] = l->p[0] == 0 ? T(0.9) : l->p[0] == 1 ? T(0.3) : 2 * st(T(0.5));
        v[1] = clock(s, K(0.8) / l->colours) * (float)l->colours;
        break;
    case CITY:
        v[0] = ds * 0.15f;
        v[1] = 1 - decay(0.25f);
        if (uni() < P(2) * 0.14f * ds) {
            Bit *b = spawn(s, 0, 8);
            float d = rnd() & 256 ? 1 : -1;
            if (b) *b = (Bit){d > 0 ? -2.5f : WIDTH + 2.5f, 0, d, between(3.5f, 6.5f), 1, 0};
        }
        EACH(b, 8) {
            b->x += b->vx * b->vy * ds;
            if (b->x <= -3 || b->x >= WIDTH + 3) b->life = 0;
        }
        break;
    case HYPERJUMP:
        for (int n = 0; n < 4 + 2 * l->p[1]; n++) {
            Bit *b = &s->a.bit[n];
            if ((b->x += 0.45f * ds * b->y) >= 1) new_star(b, 0);
        }
        v[0] = 0.06f + 0.03f * P(2);
        break;
    case STAINED_GLASS:
        for (int n = 0; n < l->p[1]; n++) {
            Bit *b = &s->a.bit[n];
            float f = golden(n), g = plastic(n);
            b->x = MIDX + 7.6f * st(phase(s, 0.04f + 0.025f * f) + g);
            b->y = MIDY + 2.9f * st(phase(s, 0.06f + 0.03f * g) + f);
            dye(b, mul(stop(l, n), 0.72f + 0.28f * st(T(0.11) + (float)n * 0.37f)));
        }
        v[0] = l->p[2] ? 1 / (P(2) * 0.13f) : 0;
        break;
    case INK: {     /* vx = age, vy = 1 / radius, life = strength */
        int alive = 0;
        EACH(b, 12) alive = 1;
        if (uni() < P(1) * 0.2f * ds || !alive) {
            Bit *b = spawn(s, 0, 12);
            if (b) *b = (Bit){between(0, WIDTH), between(0, HEIGHT), 0, 0, 1, below(l->colours)};
        }
        EACH(b, 12) {
            float age = b->vx += 0.14f * ds;
            b->vy = 1 / (0.5f + (0.9f + 0.35f * P(2)) * sqrtf(age));
            b->life = age < 1 ? minf(1, age * 10) * (1 - age * age) : 0;
        }
        v[0] = TR(0.7); v[1] = TR(0.5);
        break;
    }
    case PENDULUMS:
        for (int n = 0; n < COLS; n++)
            s->a.hist[n] = MIDY + 2.6f * st(clock(s, K(1 / 3.0) + (n * l->p[3] * 65536u + 150) / 300));
        v[0] = decay(0.02f + 0.05f * P(2));
        v[1] = 0.45f + 0.07f * P(1);
        break;
    case FIREFLIES: {
        float apart = 1 - clamp(1.8f * st(T(0.03)) - 0.4f);
        for (int n = 0; n < l->p[1]; n++) {
            Bit *b = &s->a.bit[n];
            float f = 0.5f + 0.5f * st(T(0.4) + golden(n) * apart);
            wander(s, n, &b->x, &b->y);
            dye(b, mul(stop(l, n), 0.08f + 0.92f * f * f));
        }
        break;
    }
    case MUNCHER: {     /* v: steps, his place, 1 = he hunts. A ghost: x = place */
        static const u8 ghost[4][3] = {{255, 30, 30}, {255, 90, 200}, {0, 220, 255}, {255, 140, 20}};
        if ((v[0] += 9 * ds) >= 2 * N + 5) v[0] -= 2 * N + 5;
        float back = v[0] - (N + 2);
        int hunt = back >= 0;
        v[1] = hunt ? N + 1 - back : v[0] - 1;
        v[2] = (float)hunt;
        for (int g = 0; g < l->p[1]; g++) {
            Bit *b = &s->a.bit[g];
            b->x = v[1] - 4 - 2.5f * (float)g;
            dye(b, RGB(ghost[g][0], ghost[g][1], ghost[g][2]));
            if (!hunt) continue;
            b->x = N - 3 - 2.5f * (float)g - 0.55f * back;
            dye(b, (int)back & 1 ? RGB(40, 70, 255) : RGB(170, 190, 255));
            if (v[1] <= b->x + 0.5f) b->x = -9;         /* eaten */
        }
        break;
    }
    case GRAVITY: {     /* v: time left, pull */
        fade(s, decay(0.3f));
        for (int n = 0; n < M.presses; n++) {
            s->turn = M.press[n];
            s->buf[s->turn] = RGB(255, 255, 255);
            v[0] = 0.4f + 0.25f * P(2);
        }
        v[0] = maxf(0, v[0] - dt);
        if (v[0] > 0) v[1] += (1 - v[1]) * (1 - decay(0.12f));
        else v[1] *= decay(0.6f);
        for (int n = 0; n < 20; n++) {
            Bit *b = &s->a.bit[n];
            float gx, gy;
            wander(s, n, &gx, &gy);
            if (!s->count) { b->x = gx; b->y = gy; }
            float f = clock(s, K(0.5) + (n & 3) * K(0.12)) + (float)n * 0.618034f;
            float r = 0.9f + 0.55f * (float)(n % 3), k = 1 - decay(0.1f + 0.04f * (float)(n % 5));
            gx += (CX(s->turn) + r * ct(f) - gx) * v[1];
            gy += (CY(s->turn) + 0.8f * r * st(f) - gy) * v[1];
            b->x += (gx - b->x) * k;
            b->y += (gy - b->y) * k;
            dye(b, mul(stop(l, n), 0.55f + 0.45f * v[1]));
        }
        s->count = 1;
        break;
    }
    case LIGHTSHOW: {   /* v: averages of low, middle, high; turn: bits of those that wait for silence */
        static const float reach[3] = {3.4f, 2.1f, 1.1f};
        float gain = 0.5f + P(0) * 0.15f, k = 1 - decay(0.5f), heard[3] = {input(HEAR_BASS), 0, 0};
        EACH(b, 24) b->life -= dt / (0.12f + 0.09f * P(2));
        for (int n = 0; n < 5; n++) {
            heard[1] += input(5 + n) * 0.2f;
            heard[2] += input(11 + n) * 0.2f;
        }
        for (int f = 0; f < 3; f++) {
            float h = minf(1, heard[f] * gain), r = reach[f] * (0.5f + 0.1f * P(1));
            v[f] += (h - v[f]) * k;
            if (!(s->turn >> f & 1) && h > v[f] * 1.25f + 0.06f) {
                u32 n = ++s->count & 0xffff;
                s->turn |= 1u << f;
                Bit *b = spawn(s, 0, 24);
                if (b) *b = (Bit){WIDTH * golden(n), HEIGHT * plastic(n), 1 / (r * r), 0, 1, f};
            } else if (h < v[f] * 1.05f) {
                s->turn &= ~(1u << f);
            }
        }
        break;
    }
    case BLACK_HOLE:    /* a lump: x = distance, y = angle, vx vy = place */
        v[0] = 0.7f + 0.15f * P(1);
        v[1] = T(0.35);
        for (int n = 0; n < l->p[3]; n++) {
            Bit *b = &s->a.bit[n];
            b->x -= ds * (0.8f + 4 / (b->x + 0.5f));
            b->y = frac(b->y - ds * 1.2f / (b->x + 0.5f));
            if (b->x < v[0]) {
                b->x = between(M.maxr, M.maxr + 3);
                b->y = uni();
            }
            b->vx = b->x * ct(b->y);
            b->vy = b->x * st(b->y);
        }
        break;
    case KALEIDOSCOPE:
        v[0] = l->p[3] ? T(0.15) : 0;
        v[1] = 1.1f / (0.6f + 0.28f * P(2));
        v[2] = TR(0.9); v[3] = TR(0.7); v[4] = TR(0.5); v[5] = TR(0.6); v[6] = T(0.04);
        break;
    case SNOWFALL: {    /* vx = speed, vy = sway */
        float top = 0.35f * P(2), old[COLS], *pile = s->a.snow.pile;
        if (uni() < P(1) * 1.1f * ds) {
            Bit *b = spawn(s, 0, 28);
            if (b) *b = (Bit){between(0, WIDTH), -0.5f, between(1.3f, 2.4f), uni(), 1, 0};
        }
        EACH(b, 28) {
            b->x += ds * (0.22f * P(3) + 0.5f * st(T(0.4) + b->vy));
            if (b->x >= WIDTH) b->x -= WIDTH;
            if (b->x < 0) b->x += WIDTH;
            b->y += ds * b->vx;
            float *under = &pile[(int)b->x];
            if (b->y >= HEIGHT - 0.3f - *under) {
                b->life = 0;
                *under = minf(top, *under + 0.3f);
            }
        }
        memcpy(old, pile, sizeof old);
        for (int n = 0; n < COLS; n++) {
            float h = old[n], sides = old[n ? n - 1 : 0] + old[n < COLS - 1 ? n + 1 : n];
            pile[n] = minf(top, maxf(0, h + ds * (0.25f * sides - 0.5f * h - 0.045f * (0.3f + h))));
        }
        break;
    }
    }
}

static rgb pixel(State *s, const Layer *l, int i) {
    const float *v = s->v;
    float x = NX(i), y = CY(i), cx = CX(i);
    rgb c = {0, 0, 0};
    switch (l->fx) {
    case SOLID: return stop(l, 0);
    case GRADIENT: {
        float dx = cx - 8.2f, dy = y - 3.15f, scale = P(3) * 0.5f;
        float proj = (dx * v[0] + dy * v[1]) * (1 / 16.4f) + 0.5f;
        switch (l->p[0]) {
        case 0: return cyc(l, proj * scale - v[2]);
        case 1: return line(l, 0.5f + 0.5f * st(proj * scale - v[2]));
        case 2: return cyc(l, sqrtf(dx * dx + dy * dy) * (1 / 9.0f) * scale - v[2]);
        case 3: return cyc(l, v[3]);
        case 4: {
            float phase = frac((float)i * 0.6180339f), k = maxf(0, st(v[4] + phase));
            k *= k * k;
            return mul(cyc(l, phase + proj * 0.3f), 0.12f + 0.88f * k * k);
        }
        }
        return scale > 1 ? cyc(l, proj * scale) : line(l, proj * scale);
    }
    case HELIX: {
        float w = 0.3f + P(1) * 0.09f, phase = x * P(2) + v[0];
        float off = (MIDY - 0.6f) * st(phase), depth = 0.23f * ct(phase), hue = x * 0.45f + v[1];
        return brighter(mul(cyc(l, hue), bell(y - MIDY - off, w) * (0.77f + depth)),
                        mul(cyc(l, hue + 0.5f), bell(y - MIDY + off, w) * (0.77f - depth)));
    }
    case SHALLOWS: {
        float k = 2.6f / (1.3f + P(1) * 0.5f);
        float X = R(cx * k), Y = R(y * k);
        float a = st(X + v[0] + R(1.4f) * ct(0.9f * Y - v[1]));
        float b = st(Y - v[2] + R(1.2f) * ct(X + v[3]));
        float glow = minf(1, 0.14f + (0.18f + P(2) * 0.045f) * (expo(-5 * a * a) + expo(-5 * b * b)));
        return mul(line(l, glow), 0.24f + 0.76f * glow);
    }
    case RAINBOW: {
        float k = P(3) * 0.2f, r = M.rad[i] / M.maxr, h;
        switch (l->p[0]) {
        case 0: h = ((cx - MIDX) * v[0] + (y - MIDY) * 1.25f * v[1]) * (1 / WIDTH) * k - v[2]; break;
        case 1: h = r * k - v[2]; break;
        case 2: h = M.ang[i] + r * k * 0.5f - v[2]; break;
        default: h = -v[3];
        }
        return hsv(h, P(4) * 0.01f, 1);
    }
    case BREATH: {
        const u8 *d = M.mix.drawing + 3 * i;
        return mul(RGB(d[0], d[1], d[2]), v[0]);
    }
    case AURORA: {
        float k = P(1) * 0.2f, w = 0.012f * P(2);
        float one = NY(i) - (0.48f + 0.22f * st(x * R(3.1f) * k + v[0]) + 0.12f * st(x * R(7.3f) * k - v[1] + R(1.7f)));
        float two = NY(i) - (0.55f + 0.25f * st(x * R(2.3f) * k - v[2] + R(2.4f)));
        float b = expo(-one * one / w) + 0.6f * expo(-two * two / (w * 1.6f));
        c = cyc(l, x * 0.6f + v[4] + 0.3f * st(v[5] + x * R(2)));
        return add(mul(c, minf(1, b) * (0.75f + 0.25f * st(x * R(23) + v[3]))), mul(stop(l, 0), P(3) * 0.01f));
    }
    case PLASMA: {
        float f = 8 / P(1), X = R(cx / (2.2f * f)), Y = R(y / (1.4f * f));
        float sum = st(X + v[0]) + st(Y * 1.3f - v[1]) + st((X + Y) * 0.7f + v[2])
                    + st(R(dist(i, v[4], v[5], 1) / f) + v[0]);
        return cyc(l, sum * 0.125f + v[3]);
    }
    case SPIRAL: return cyc(l, M.ang[i] * P(1) + M.rad[i] * P(2) * 0.04f - v[0]);
    case RADAR: {
        float d = frac(v[0] - M.ang[i]) * TAU, r = M.rad[i];
        c = mul(line(l, r / M.maxr), expo(-d * 6 / P(1)));
        if (l->p[2] && fabsf(2.6f * frac(r * (1 / 2.6f)) - 1.3f) < 0.3f) c = add(c, mul(stop(l, 0), 0.07f));
        if (l->p[3]) for (int n = 0; n < 4; n++)
            if (s->a.snake.body[n] == i) c = brighter(c, mul(RGB(255, 255, 255), expo(-d * 0.9f)));
        return c;
    }
    case SCANNER: {
        float head = maxf(0, 1 - fabsf((l->p[0] ? NY(i) : x) - v[0]) * v[2]);
        return s->buf[i] = brighter(mul(s->buf[i], v[1]), mul((rgb){v[3], v[4], v[5]}, head));
    }
    case HEART: {
        float r = M.rad[i], bg = P(2) * 0.01f;
        return mul(line(l, r / M.maxr), bg + (1 - bg) * heartbeat(v[0] - (l->p[1] ? r * 0.035f : 0)));
    }
    case STROBE:
        if (frac(v[0]) < P(1) * 0.01f) c = stop(l, l->p[2] ? (u32)v[0] : 0);
        return c;
    case POLICE: {
        int side = l->p[0] == 0 ? x < 0.5f : l->p[0] == 1 ? !(ROW(i) & 1) : frac(M.ang[i] + v[0]) < 0.5f;
        if (s->turn == (side ? 1 : 2)) c = stop(l, side ? 0 : 1);
        return c;
    }
    case FIRE: {
        float h = 0;
        float left = cx - (float)key_w8[i] * 0.0625f;
        int a = (int)(left * 2 + 0.01f), b = (int)((left + (float)key_w8[i] * 0.125f) * 2 + 0.01f);
        for (int n = a; n < FW && (n < b || n == a); n++) h = maxf(h, s->a.heat[ROW(i)][n]);
        return mul(line(l, h * 1.15f), minf(1, h * 2.2f));
    }
    case MATRIX: return s->a.rain.head[i] ? stop(l, l->colours - 1) : s->buf[i];
    case RIPPLES:
        c = mul(stop(l, 0), P(3) * 0.01f);
        EACH(b, 24) {
            float k = bell(dist(i, b->x, b->y, 1.1f) - b->vx, 0.6f) * (1 - b->vx / v[0]);
            if (k > 0.01f) c = add(c, mul(stop(l, b->c), k));
        }
        return c;
    case STARS: {
        float *age = &s->a.star.age[i];
        c = mul(stop(l, l->colours - 1), P(2) * 0.01f);
        if (*age < 0) {
            if (uni() < v[0]) { *age = 0; s->a.star.c[i] = below(l->colours); }
        } else if ((*age += v[1]) >= 1) {
            *age = -1;
        } else {
            float b = st(*age * 0.5f);
            c = brighter(c, mul(stop(l, s->a.star.c[i]), b * b));
        }
        return c;
    }
    case COMETS:
        EACH(b, 24) {
            float d = dist(i, b->x, b->y, 1) * (1 / 0.9f);
            if (d < 1) s->buf[i] = brighter(s->buf[i], mul(stop(l, b->c), 1 - d));
        }
        return s->buf[i];
    case FIREWORKS:
        EACH(b, 72) {
            int rocket = b < s->a.bit + 8;
            float d = dist(i, b->x, b->y, 1) * (rocket ? 1 / 0.7f : 1 / 0.75f);
            if (d < 1) s->buf[i] = brighter(s->buf[i], mul(rocket ? RGB(255, 200, 140) : stop(l, b->c), (1 - d) * b->life));
        }
        return s->buf[i];
    case LAVA: {
        float f = 0;
        for (int n = 0; n < l->p[1]; n++) {
            float dx = cx - s->a.bit[n].x, dy = (y - s->a.bit[n].y) * 1.3f;
            f += v[0] / (dx * dx + dy * dy + 0.05f);
        }
        if (f >= 1) return line(l, (f - 1) * 0.4f);
        return mul(stop(l, 0), maxf(P(3) * 0.01f, f * f * f * 0.5f));
    }
    case BOUNCE:
        for (int n = 0; n < l->p[1]; n++) {
            const Bit *b = &s->a.bit[n];
            float glow = bell(dist(i, b->x, b->y, 1), v[0]);
            if (ROW(i) == ROWS - 1) glow = maxf(glow, b->vx * bell(cx - b->x, 2.5f));
            c = brighter(c, mul(s->buf[n], glow));
        }
        return c;
    case SNAKE: {
        int len = s->a.snake.len;
        float dead = s->a.snake.dead;
        for (int n = len - 1; n >= 0; n--) if (cell_key[s->a.snake.body[n]] == i) {
            if (dead > 0) c = mul(RGB(255, 60, 60), (int)(dead * 8) & 1 ? 1 : 0.2f);
            else c = len > 1 ? line(l, (float)n / (float)(len - 1)) : stop(l, 0);
        }
        if (dead <= 0 && cell_key[s->a.snake.food] == i)
            c = mul(l->p[1] == 0 ? RGB(255, 40, 70) : l->p[1] == 1 ? RGB(255, 210, 60) : RGB(255, 255, 255),
                    0.55f + 0.45f * st(v[1]));
        return c;
    }
    case LIFE: {
        int age = -1;
        for (int n = ROW(i) * COLS; n < (ROW(i) + 1) * COLS; n++)
            if (cell_key[n] == i && s->a.life.age[n] != NONE && s->a.life.age[n] > age) age = s->a.life.age[n];
        if (age >= 0) c = line(l, (float)age * 0.125f);
        return s->buf[i] = mix(s->buf[i], c, v[1]);
    }
    case GLITCH:
        c = mul(cyc(l, x + (ROW(i) & 1 ? v[0] : 0)), P(2) * 0.01f);
        EACH(b, 20) if (cx >= b->x && cx <= b->y && ROW(i) >= (int)b->vx && ROW(i) < (int)b->vy) c = stop(l, b->c);
        return c;
    case SPLIT_BEAM:
        c = mul(line(l, x), P(2) * 0.01f);
        EACH(b, 24) if (ROW(i) == ROW(b->c)) {
            float behind = b->x - fabsf(cx - CX(b->c));
            if (behind > -1 && behind < v[0]) {
                float f = maxf(0, behind / v[0]);
                c = brighter(c, mul(line(l, f), minf(1, 1 + behind) * (1 - f)));
            }
        }
        return c;
    case SPLASH: case CROSS: {
        int cross = l->fx == CROSS;
        c = mul(cross ? line(l, x) : cyc(l, x + T(0.05)), P(cross ? 2 : 3) * 0.01f);
        EACH(b, 24) {
            int o = b->c;
            float d = b->x, k = 1 - d / v[0];
            if (!cross) k *= bell(dist(i, CX(o), CY(o), 1.1f) - d, 0.7f);
            else if (ROW(i) == ROW(o)) k *= bell(fabsf(cx - CX(o)) - d, 0.8f);
            else if (fabsf(cx - CX(o)) < 0.65f) k *= bell(fabsf(y - CY(o)) - d * 0.6f, 0.6f);
            else continue;
            if (cross || k > 0.01f) c = brighter(c, mul((rgb){b->y, b->vx, b->vy}, k));
        }
        return c;
    }
    case TRAIL: return brighter(s->buf[i], mul(line(l, x), P(2) * 0.01f));
    case HEATMAP: {
        float f = s->a.key[i] * v[0];
        if (f > 0.02f) return mul(line(l, f), 0.35f + 0.65f * f);
        return l->p[1] ? mul(stop(l, 0), 0.18f) : c;
    }
    case TYPING: return brighter(hsv(x * P(0) * 0.2f - v[0], P(2) * 0.01f, 0.85f), s->buf[i]);
    case EQUALIZER: {
        int n = (int)cx;
        float h = height(i), peak = s->a.eq.peak[n];
        if (l->p[0] == 1) h = fabsf(2 * h - 1);
        c = line(l, l->p[0] == 2 ? (float)n * (1.0f / (COLS - 1)) : h);
        if (h < s->a.eq.level[n]) return c;
        if (l->p[2] && l->p[0] != 1 && fabsf(h - peak) < 0.5f / ROWS && peak > 0.05f) return RGB(255, 255, 255);
        return mul(c, P(3) * 0.01f);
    }
    case BASS: {
        float k = v[3];
        if (l->p[1]) EACH(b, 16) k = maxf(k, bell(M.rad[i] - b->x, 1));
        return mul(stop(l, s->count), minf(1, k));
    }
    case LOUDNESS: {
        float h = height(i);
        return h < s->a.hist[(int)cx] ? line(l, h) : c;
    }
    case LOAD: {
        float bg = P(1) * 0.01f;
        if (l->p[0]) return mul(line(l, v[0]), height(i) < v[0] ? 1 : bg);
        if (ROW(i) > 1) return mul(line(l, v[0]), bg);
        float f = v[ROW(i)], k = (float)(i - 15 * ROW(i)) * (1 / 15.0f), lit = maxf(0, minf(1, (f - k) * 15));
        return add(mul(line(l, k), lit), mul(line(l, f), bg * (1 - lit)));
    }
    case GARLAND: {
        int n = wire(i), k = l->colours;
        float bg = P(3) * 0.01f, b;
        if (n % l->p[2]) return c;
        n /= l->p[2];
        switch (l->p[0]) {
        case 0: b = 0.5f + 0.5f * st((float)(n % 3) * (1 / 3.0f) - v[0]); b *= b; break;
        case 1: b = 0.5f + 0.5f * st(v[0] + (float)n * 0.6180339f); break;
        case 2: b = clamp(0.5f + (n & 1 ? -v[0] : v[0])); break;
        default:
            b = v[1] - (float)(n % k);
            if (b < 0) b += (float)k;
            b = maxf(0, 1 - minf(b, (float)k - b));
        }
        return mul(stop(l, n), bg + (1 - bg) * b);
    }
    case CITY: {
        if (window(i)) {
            u8 *shade = &s->a.city.shade[i];
            if (uni() < v[0]) *shade = tenant(l);
            if (*shade != NONE) c = stop(l, *shade);
            return s->buf[i] = mix(s->buf[i], c, v[1]);
        }
        c = mul(RGB(40, 70, 255), P(3) * 0.01f);
        if (ROW(i) == ROWS - 1) EACH(b, 8) {
            float ahead = (cx - b->x) * b->vx, beam = ahead > 0 ? maxf(0, 1 - ahead * 0.4f) * 0.25f : 0;
            c = brighter(c, mul(RGB(255, 240, 200), maxf(beam, bell(ahead, 0.7f))));
            c = brighter(c, mul(RGB(255, 20, 10), 0.8f * bell(ahead + 1.4f, 0.6f)));
        }
        return c;
    }
    case HYPERJUMP: {
        float dx = cx - MIDX, dy = (y - MIDY) * 1.25f;
        for (const Bit *b = s->a.bit; b < s->a.bit + 4 + 2 * l->p[1]; b++) {
            float along = dx * b->vx + dy * b->vy, off = fabsf(dx * b->vy - dy * b->vx);
            float way = b->x, head = 10.5f * way * way, tail = maxf(0, way - v[0]);
            tail *= 10.5f * tail;
            if (off >= 0.75f || along <= tail - 0.5f || along >= head + 0.5f) continue;
            float k = minf(1, way * 2.5f) * minf(1, 1.6f * (1 - off * (1 / 0.75f))) * minf(1, head + 0.5f - along);
            k *= 0.25f + 0.75f * clamp((along - tail) / (head - tail + 0.01f));
            c = brighter(c, mul(stop(l, b->c), k));
        }
        return c;
    }
    case STAINED_GLASS: {
        float one = 1e9f, two = 1e9f;       /* the nearest two, squared */
        const Bit *pane = s->a.bit;
        for (const Bit *b = pane; b < s->a.bit + l->p[1]; b++) {
            float dx = cx - b->x, dy = (y - b->y) * 1.2f, d = dx * dx + dy * dy;
            if (d < one) { two = one; one = d; pane = b; }
            else if (d < two) two = d;
        }
        return mul(dyed(pane), v[0] > 0 ? 0.08f + 0.92f * minf(1, (sqrtf(two) - sqrtf(one)) * v[0]) : 1);
    }
    case INK: {
        float X = cx + 0.8f * st(R(y * 0.9f) + v[0]), Y = y + 0.5f * st(R(cx * 0.55f) - v[1]), sum = 0;
        EACH(b, 12) {
            float dx = (X - b->x) * b->vy, dy = (Y - b->y) * b->vy, k = b->life * expo(-dx * dx - dy * dy);
            c = add(c, mul(stop(l, b->c), k));
            sum += k;
        }
        return add(mul(stop(l, l->colours - 1), P(3) * 0.01f), mul(c, 1 / maxf(1, sum)));
    }
    case PENDULUMS: {
        int n = (int)cx;
        c = mul(line(l, (float)n * (1.0f / (COLS - 1))), bell(y - s->a.hist[n], v[1]));
        return s->buf[i] = brighter(mul(s->buf[i], v[0]), c);
    }
    case FIREFLIES:
        return lights(s, i, l->p[1], 0.55f + 0.09f * P(2), mul(stop(l, l->colours - 1), P(3) * 0.01f));
    case MUNCHER: {
        int n = wire(i), hunt = v[2] > 0;
        if ((float)n > v[1] + 0.5f)
            c = mul(stop(l, l->colours - 1), n == N - 1 && !hunt ? 0.6f + 0.4f * st(v[0] * 0.25f) : P(2) * 0.01f);
        for (const Bit *b = s->a.bit; b < s->a.bit + l->p[1]; b++)
            c = brighter(c, mul(dyed(b), maxf(0, 1 - fabsf((float)n - b->x))));
        return brighter(c, mul(stop(l, 0), (0.75f + 0.25f * st(v[0] * 0.5f)) * maxf(0, 1 - fabsf((float)n - v[1]))));
    }
    case GRAVITY:
        return lights(s, i, l->p[1], 0.5f + 0.08f * P(3), brighter(s->buf[i], mul(line(l, x), P(4) * 0.01f)));
    case LIGHTSHOW:
        c = mul(line(l, x), P(3) * 0.01f);
        EACH(b, 24) {
            float dx = cx - b->x, dy = y - b->y, d = (dx * dx + dy * dy) * b->vx;
            if (d < 9) c = add(c, mul(stop(l, b->c), b->life * expo(-d)));
        }
        return c;
    case BLACK_HOLE: {
        float r = M.rad[i], hole = v[0], edge = clamp((r - hole + 0.3f) * (1 / 0.6f));
        float dx = cx - MIDX, dy = (y - MIDY) * 1.25f;
        float arm = 0.5f + 0.5f * st(M.ang[i] * P(2) + 0.018f * r * r + v[1]);
        arm = maxf((0.12f + 0.88f * arm * arm) * (1 - 0.75f * r / M.maxr), bell(r - hole - 0.5f, 0.45f));
        c = mul(line(l, (r - hole) / (M.maxr - hole)), arm * edge);
        for (const Bit *b = s->a.bit; b < s->a.bit + l->p[3]; b++) {
            float ax = dx - b->vx, ay = dy - b->vy, d = (ax * ax + ay * ay) * (1 / 0.36f);
            if (d < 9) c = brighter(c, mul(RGB(255, 255, 255), expo(-d) * edge));
        }
        return c;
    }
    case KALEIDOSCOPE: {
        float a = frac(M.ang[i] * P(1) + v[0]), r = M.rad[i] * v[1];
        a = 2 * minf(a, 1 - a);
        float f = st(R(1.6f * r) - v[2]) + st(R(2.4f * a + 0.7f * r) + v[3]) + st(R(3.6f * a - r) - v[4]);
        return mul(cyc(l, f * (1 / 7.0f) + v[6]), 0.53f + 0.47f * st(R(1.4f * f) + v[5]));
    }
    case SNOWFALL:
        c = mix(mul(stop(l, l->colours - 1), P(4) * 0.01f), stop(l, 1),
                clamp(s->a.snow.pile[(int)cx] - (float)(ROWS - 1 - ROW(i))));
        EACH(b, 28) {
            float dx = 1 - fabsf(cx - b->x) * (1 / 0.75f), dy = 1 - fabsf(y - b->y) * (1 / 0.85f);
            if (dx > 0 && dy > 0) c = brighter(c, mul(stop(l, 0), minf(1, 1.4f * dx * dy)));
        }
        return c;
    }
    return s->buf[i];       /* confetti */
}

/* ---- layers ------------------------------------------------------------------ */
static float over(float a, float b, int mode, float k) {
    b = minf(255, maxf(0, b));
    switch (mode) {
    case 1: b = minf(255, a + b); break;
    case 2: b = a + b - a * b * (1 / 255.0f); break;
    case 3: b = maxf(a, b); break;
    case 4: b = a * b * (1 / 255.0f); break;
    }
    return a + (b - a) * k;
}

static u8 shown_at(int i, u32 part) {
    int a = S->from[i], b = S->display[i];
    return a + ((b - a) * (int)part >> 8);
}
static void publish(u32 now) {
    u32 part = 256, pos = S->pos, span = S->span;
    if (pos < span) part = (pos << 8) / span;
    if (M.mark && !M.live) {                /* the digit of the mix just chosen */
        u8 *led = M.back + 3 * (FIRST_DIGIT + M.mark - 1);
        u8 c = led[0] + led[1] + led[2] > 380 ? 0 : 255;
        if (now - M.marked < SECOND) led[0] = led[1] = led[2] = c;
        else M.mark = 0;
    }
    for (int i = 0; i < 3 * N; i++) {
        S->from[i] = shown_at(i, part);
        S->display[i] = M.back[i];
    }
    /* Glide over the time the frame took: LED draws come at 83 Hz. */
    span = (now - M.published + SECOND / 166) / (SECOND / 83);
    M.published = now;
    S->pos = 0;
    S->span = !M.shown || (M.mix.flags & 1) ? 0 : span < 1 ? 1 : span > 16 ? 16 : span;
    M.shown = 1;
    M.frames++;
    if (now - M.window >= SECOND) {
        M.fps = now - M.window < 2 * SECOND ? M.frames : 0;
        M.window = now;
        M.frames = 0;
    }
}

static void work(u32 now) {
    int count = M.mix.count;
    if (!M.busy) {
        u32 spent = now - M.started;
        if (spent < FRAME_TICKS) return;
        M.dt = minf(0.1f, (float)spent * (1.0f / SECOND));
        M.started = now;
        /* No sound for a moment: silence. The load only changes slowly. */
        if (now - M.heard > SECOND / 2) memset(M.input, 0, CPU);
        M.presses = M.pending;
        memcpy(M.press, M.queue, sizeof M.press);
        M.pending = 0;
        M.busy = 1;
        M.at = M.layer = 0;
    }
    while (M.busy == 1 && M.layer < count) {
        begin(&M.state[M.layer], &M.mix.layer[M.layer]);
        M.layer++;
        if (TIMER - now >= M.slice) return;
    }
    if (M.busy == 1) {
        M.busy = 2;
        M.layer = 0;
        M.acc = (rgb){0, 0, 0};
    }
    u32 start = TIMER;
    do {
        int i = M.at;
        const Layer *l = &M.mix.layer[M.layer];
        if (l->mask[i >> 3] >> (i & 7) & 1) {
            rgb c = pixel(&M.state[M.layer], l, i);
            float k = (float)l->opacity * 0.01f;
            M.acc.r = over(M.acc.r, c.r, l->blend, k);
            M.acc.g = over(M.acc.g, c.g, l->blend, k);
            M.acc.b = over(M.acc.b, c.b, l->blend, k);
        }
        if (++M.layer >= count) {
            rgb c = mul(M.acc, M.live ? (float)M.dim * 0.01f : 1);
            M.back[3 * i] = (u8)(int)c.r;
            M.back[3 * i + 1] = (u8)(int)c.g;
            M.back[3 * i + 2] = (u8)(int)c.b;
            M.acc = (rgb){0, 0, 0};
            M.layer = 0;
            if (++M.at >= N) {
                M.busy = 0;
                publish(now);
                return;
            }
        }
    } while (TIMER - start < M.slice);
}

/* ---- storage ------------------------------------------------------------------ */
static __attribute__((noinline)) u32 crc32_more(u32 c, const u8 *d, u32 n) {
    while (n--) {
        c ^= *d++;
        for (int k = 0; k < 8; k++) c = c >> 1 ^ (c & 1 ? 0xedb88320u : 0);
    }
    return c;
}
static u32 crc32(const u8 *d, u32 n) { return ~crc32_more(~0u, d, n); }

static int clear_byte(u32 addr) {       /* flash bits can go to 0 without an erase */
    u8 zero[4] = {0, 0, 0, 0};
    flash_write(addr, 1, zero);
    zero[0] = 0xff;
    flash_read(addr, 1, zero);
    return zero[0] == 0;
}

/* The app limits parameters, but a mix is never trusted blindly. */
static int valid(const Mix *m, u32 length) {
    if (length < sizeof(u32) + sizeof(Layer) || m->format != 1 || !m->count || m->count > LAYERS) return 0;
    if (m->reserved || (m->flags & ~3u)) return 0;
    if (length != ((m->flags & 2) ? BLOB : 4 + m->count * sizeof(Layer))) return 0;
    for (int i = 0; i < m->count; i++) {
        const Layer *l = &m->layer[i];
        if (l->fx >= EFFECTS || l->blend > 4 || l->opacity > 100 || !l->colours || l->colours > 6
                || !l->speed || l->speed > 10) return 0;
        if ((l->mask[10] & 0xfe) || (l->fx == BREATH && !(m->flags & 2))) return 0;
        for (int n = 0; n < 7; n++)
            if (l->p[n] < minima[l->fx * 7 + n] || l->p[n] > limits[l->fx][n]) return 0;
        if ((l->fx == LAVA || l->fx == BOUNCE) && (!l->p[1] || l->p[1] > 8)) return 0;
        if ((l->fx == PLASMA || l->fx == RADAR) && !l->p[1]) return 0;
        if (l->fx == HEATMAP && l->p[0] > 10) return 0;
    }
    return 1;
}

/* Is there one of our mixes in the slot? Leaves everything as it is. */
static int filled(u32 n, Header *h) {
    memset(h, 0, sizeof *h);
    if (n >= SLOTS) return 0;
    flash_read(SLOT(n), sizeof *h, h);
    return h->magic == MAGIC && h->format == 1 && h->length >= 52 && h->length <= BLOB;
}

static int load(u32 n) {
    Header h;
    M.saved = M.length = M.proved = 0;
    if (!filled(n, &h)) return 0;
    flash_read(SLOT(n) + PAGE, h.length, &M.mix);
    if (crc32((u8 *)&M.mix, h.length) != h.crc || !valid(&M.mix, h.length)) {
        M.error = 1;
        return 0;
    }
    M.crc = h.crc;
    M.length = h.length;
    M.first = h.mode;
    M.flag = h.off[0];
    M.saved = 1;
    M.proved = h.off[1] == 0;
    return 1;
}

/* The stored mix as it was written? Only what passed valid() ever gets there. */
static int intact(u32 n, Header *h) {
    if (!filled(n, h)) return 0;
    u32 c = ~0u;
    u8 part[32];
    for (u32 at = 0; at < h->length; at += sizeof part) {
        u32 size = h->length - at < sizeof part ? h->length - at : sizeof part;
        flash_read(SLOT(n) + PAGE + at, size, part);
        c = crc32_more(c, part, size);
    }
    return ~c == h->crc;
}

static int blank(u32 sector) {
    u32 part[8];
    for (u32 at = 0; at < 4096; at += sizeof part) {
        memset(part, 0, sizeof part);
        flash_read(sector + at, sizeof part, part);
        for (u32 i = 0; i < 8; i++) if (part[i] != ~0u) return 0;
    }
    return 1;
}

static u32 seal(const Record *r) { return crc32((const u8 *)r, 4) ^ MAGIC; }

/* A stored mix that vouches for the config sector. set: make one do so. */
static int vouched(int set) {
    Header h;
    int free = -1;
    for (u32 n = 0; n < SLOTS; n++) {
        if (!filled(n, &h)) continue;
        if (!h.off[2]) return 1;
        free = n;
    }
    return set && free >= 0 && clear_byte(SLOT(free) + __builtin_offsetof(Header, off) + 2);
}

/* The last sound record wins. Returns 0 when there is none. */
static int recall(Record *best) {
    int found = 0, torn = 1;
    M.sound = 1;
    M.next = 0;
    for (u32 at = 0; at < RECORDS; at++) {
        Record *r = (Record *)M.upload + at % (PAGE / sizeof(Record));
        if (at % (PAGE / sizeof(Record)) == 0) {
            memset(M.upload, 0, PAGE);
            flash_read(CONFIG + at * sizeof(Record), PAGE, M.upload);
        }
        if (*(u32 *)r == ~0u && r->check == ~0u) continue;
        /* A torn write has only cleared bits, and the records leave no gaps. */
        if ((r->tag & TAG) != TAG || at != M.next || at >= TORN) torn = 0;
        M.next = at + 1;
        if (r->tag != TAG || r->check != seal(r)) continue;
        if (r->slot == CLAIM) M.claims |= r->mode;
        else if (r->idle <= 60 && (r->slot < SLOTS || r->slot == OFF)) memcpy(best, r, sizeof *r);
        else continue;
        found |= r->slot == CLAIM ? 1 : 2;
    }
    if (!found && M.next && !torn) {
        /* Not one sound record: an erase that was cut short, or somebody else's data. */
        if (vouched(0)) M.next = RECORDS;
        else M.sound = 0;                   /* never touched */
    }
    return found & 2;
}

static int append(Record r);

static int wipe(void) {
    vouched(1);
    M.written = 0;
    flash_erase(CONFIG);
    /* Do not append over an incompletely erased page: next time once more. */
    if (!blank(CONFIG)) return 0;
    M.next = 0;
    return !M.claims || append((Record){TAG, CLAIM, M.claims, 0, 0});
}

static int append(Record r) {
    Record check = {0};
    if (!M.sound || (M.next >= RECORDS && !wipe())) return 0;
    r.check = seal(&r);
    u32 addr = CONFIG + M.next++ * sizeof r;
    flash_write(addr, sizeof r, &r);
    flash_read(addr, sizeof check, &check);
    return *(u32 *)&r == *(u32 *)&check && r.check == check.check;
}

static int remember(void) {
    Record r = {TAG, M.slot, M.mode, M.idle, 0};
    M.dirty = 0;
    if (!M.sound) return 0;
    if (*(u32 *)&r == M.written) return 1;
    if (!append(r)) return 0;
    M.written = *(u32 *)&r;
    return 1;
}

static void save(void) {
    u32 at_slot = SLOT(M.slot);
    u8 bit = 1 << M.slot;
    Header h, was;
    M.error = 2;
    M.saved = M.proved = 0;
    M.received = 0;
    /* Only a blank sector or our own one is ever erased. */
    if (!filled(M.slot, &was) && !(M.claims & bit) && !blank(at_slot)) return;
    if (!(M.claims & bit)) {
        M.claims |= bit;
        if (!append((Record){TAG, CLAIM, M.claims, 0, 0})) M.claims &= ~bit;
    }
    h.magic = MAGIC;
    h.crc = M.crc;
    h.length = M.length;
    h.mode = M.mode;
    h.format = 1;
    h.off[0] = h.off[1] = h.off[2] = h.off[3] = 0xff;
    flash_erase(at_slot);
    /* The trial flag stays unset until playback succeeds. */
    flash_write(at_slot, sizeof h, &h);
    memset(&was, 0, sizeof was);
    flash_read(at_slot, sizeof was, &was);
    for (u32 i = 0; i < sizeof h; i++) if (((u8 *)&was)[i] != ((u8 *)&h)[i]) return;
    for (u32 at = 0; at < M.length; at += PAGE) {
        u32 n = M.length - at;
        flash_write(at_slot + PAGE + at, n > PAGE ? PAGE : n, (u8 *)&M.mix + at);
    }
    if (!intact(M.slot, &was)) return;
    M.error = 0;
    M.saved = 1;
}

/* The program is gone or shows something else. The stored mix comes back. */
static void end_live(void) {
    u8 was = M.enabled, error = M.error;
    M.keep = M.run && M.shown;
    M.live = M.run = S->live = 0;
    M.slice = SLICE_TICKS;
    M.error = 0;
    load(M.slot);
    M.enabled = was && M.saved;     /* also one that has not proved itself yet */
    if (!M.error || (M.error == 3 && was)) M.error = error;
}

static void ready(void) {
    if (M.magic == MAGIC && M.tail == (MAGIC ^ mix_sum)) return;
    memset(&M, 0, sizeof M);
    memset((void *)S, 0, 768);
    M.magic = MAGIC;
    M.tail = MAGIC ^ mix_sum;
    M.slice = SLICE_TICKS;
    M.slot = OFF;
    Record r;
    if (recall(&r)) {
        M.written = *(u32 *)&r;
        M.idle = r.idle;
        M.mode = r.mode;
        if (load(r.slot)) M.slot = r.slot;
    } else if (load(0)) {                   /* a mix of V7 or V8 */
        M.mode = M.first;
        if (M.flag == 0xff) M.slot = 0;
    }
    M.enabled = M.slot != OFF && M.proved;
    if (M.slot != OFF && !M.proved) M.error = 3;
    M.prior = M.slot == OFF ? 0 : M.slot;
}

/* Puts a stored mix on show. The picture before it stays until it is ready. */
static void restart(void) {
    if (M.run) M.keep = M.shown;
    M.run = 0;
}
static int choose(u32 n) {
    Header h;
    if (n == OFF) {
        M.slot = OFF;
        M.enabled = M.error = 0;
        if (!M.live) M.run = 0;
        return 1;
    }
    if (!intact(n, &h)) return 0;           /* and everything stays as it is */
    M.slot = M.prior = n;
    M.mode = SETTINGS[1];
    M.error = 0;
    M.enabled = 1;
    if (M.live) return 1;                   /* loaded when the program lets go */
    if (!load(n)) {
        M.slot = OFF;
        M.enabled = 0;
        restart();
        return 0;
    }
    restart();
    return 1;
}

/* A mix key. It overrules whatever the program shows. */
static void obey(u32 wish, u32 now) {
    Header h;
    u32 n = wish - 1;
    int own = !M.live && !S->active && M.enabled && SETTINGS[1] == M.mode;
    if (!SETTINGS[1] || !SETTINGS[2]) return;       /* the light is switched off */
    if (wish == TOGGLE) n = own ? OFF : M.prior;
    else if (wish == NEXT) {
        n = M.slot == OFF ? SLOTS - 1 : M.slot;
        for (int i = 0; i < SLOTS; i++) if (intact(n = (n + 1) % SLOTS, &h)) break;
    } else if (own && n == M.slot) n = OFF;         /* the same key again: stock effects */
    if (n != OFF && !intact(n, &h)) return;
    if (M.live || S->active) {
        M.taken = 1;
        S->active = S->fresh = 0;           /* also a frame that came this very moment */
        if (M.live) end_live();
    }
    if (!choose(n)) return;
    M.dirty = 1;
    M.tries = 0;
    M.changed = M.marked = now;
    M.mark = n == OFF ? 0 : n + 1;
}

static void geometry(void) {
    M.random = TIMER | 1;
    int i = 0;
    for (int r = 0; r < ROWS; r++)
        for (; i < row_end[r]; i++) {
            M.row[i] = r;
            M.cx[i] = (float)key_x40[i] * 0.025f;
            float dx = M.cx[i] - MIDX, dy = (CY(i) - MIDY) * 1.25f;
            M.rad[i] = sqrtf(dx * dx + dy * dy);
            M.ang[i] = turn_of(dy, dx);
            M.maxr = maxf(M.maxr, M.rad[i]);
        }
    M.ready = 1;
}

/* ---- entry points --------------------------------------------------------------- */
static void watch_keys(int listen) {
    for (int c = 0; c < 16; c++) {
        u8 now = PRESSED[c], new = now & ~M.matrix[c];
        M.matrix[c] = now;
        for (int r = 0; listen && new && r < ROWS; r++)
            if (new >> r & 1) {
                u8 key = KEY_OF[r * 16 + c];
                if (key < N && M.pending < sizeof M.queue) M.queue[M.pending++] = key;
            }
    }
}

static int turn(u32 now) {
    u8 mode = SETTINGS[1], level = SETTINGS[2];
    if (S->fresh) {
        S->fresh = 0;
        M.last = now;
        M.taken = 0;
    }
    if (S->active && S->hold && M.enabled && now - M.last > S->hold * SECOND) S->active = 0;
    if (M.live && (S->active || !S->live || now - M.alive > M.hold * SECOND)) end_live();
    if (S->active) {
        M.run = 0;
        M.keep = 1;
        S->mixon = 0;
        return mode && level;
    }
    if (!mode || !level || !(M.live || (M.enabled && mode == M.mode))) {
        M.run = M.keep = 0;
        S->mixon = 0;
        return 0;
    }
    watch_keys(M.run);
    if (!M.run) {
        if (!M.ready) geometry();
        M.trial = now;
        /* The picture before this mix stays until the first frame is ready. */
        M.shown = M.keep;
        M.run = 1;
        M.busy = M.pending = 0;
        M.started = now - FRAME_TICKS;
        M.published = M.window = now;
        M.frames = 0;
        for (int i = 0; i < M.mix.count; i++) reset(&M.state[i], &M.mix.layer[i]);
    }
    work(now);
    if (!M.live && !M.proved && M.saved && M.shown && now - M.trial > PROOF) {
        if (clear_byte(SLOT(M.slot) + __builtin_offsetof(Header, off) + 1)) M.proved = 1;
        else { M.error = 2; M.saved = 0; }
    }
    return S->mixon = M.shown;
}

/* Effect dispatcher. 1 = the frame in the shared state is to be drawn,
 * 0 = the stock effect runs, 2 = no light at all. */
int mix_dispatch(void) {
    ready();
    u32 now = TIMER;
    if (now - M.looked >= SECOND / 1000) {
        M.looked = now;
        for (int c = 0; c < 16; c++) if (PRESSED[c]) M.quiet = 0;
    }
    if (S->fresh || M.live || CABLE) M.quiet = 0;
    if (S->wish) {
        u32 wish = S->wish;
        S->wish = 0;
        M.quiet = 0;
        obey(wish, now);
    }
    /* A key pressed over and over writes once, when the choice has settled. */
    if (M.dirty && now - M.changed > 3 * SECOND) {
        if (remember()) {
            if (M.tries) M.error = 0;
        } else {
            M.error = 2;
            M.dirty = M.sound && ++M.tries < 3;     /* once more a little later */
            M.changed = now;
        }
    }
    int dark = M.idle && M.quiet >= M.idle * 60u && !(S->active && S->hold) && SETTINGS[1] && SETTINGS[2];
    if (M.dark && !dark) restart();
    M.dark = dark;
    int draw = dark ? 2 : turn(now);
    u32 spent = TIMER - now;
    M.calls++;
    M.spent += spent;
    if (spent > M.longest) M.longest = spent;
    if (now - M.second >= SECOND) {
        M.seen[0] = M.calls;
        M.seen[1] = M.spent / (1000 * US);
        M.seen[2] = M.longest / US;
        M.second = now;
        if (M.quiet < 60000) M.quiet++;
        M.calls = M.spent = M.longest = 0;
    }
    return draw;
}

/* A commit: are all blocks of the upload here and in order? */
static int complete(const u8 *p, u32 length, u32 crc) {
    u32 blocks = (length + 19) / 20;
    return (p[10] | p[11] << 8) == M.token && length && length <= BLOB && M.received == (1u << blocks) - 1
        && crc32(M.upload, length) == crc && valid((Mix *)M.upload, length);
}
static void take(u32 length, u32 crc) {
    memcpy(&M.mix, M.upload, length);
    M.length = length;
    M.crc = crc;
}

/* Tagged VIA packets. 0 = not ours, else the status byte of the reply. */
int mix_packet(u8 *p) {
    ready();
    u32 op = p[9];
    u16 token = p[10] | p[11] << 8;
    if (op < 31) return 0;
    u32 length = p[16] | p[17] << 8, crc = 0;
    for (int i = 0; i < 4; i++) crc |= (u32)p[12 + i] << 8 * i;
    if (op == 31) {
        p[12] = M.enabled | S->mixon << 1 | (M.length != 0) << 2 | M.saved << 3 | M.proved << 4 | M.live << 5;
        p[13] = M.error;
        p[14] = M.mode;
        p[15] = M.fps;
        for (int i = 0; i < 4; i++) p[16 + i] = M.crc >> 8 * i;
        p[20] = 10;
        memcpy(p + 21, M.seen, sizeof M.seen);
        p[27] = M.slot;
        p[28] = M.idle;
        p[29] = M.taken | M.dark << 1 | M.sound << 2;
        p[30] = 0;                              /* the part after the dot: V9.2 had a 2 here */
    } else if (op < 60) {
        if (op == 32 && token != M.token) {
            M.token = token;
            M.received = 0;
        }
        if (token != M.token) return 0xee;
        memcpy(M.upload + (op - 32) * 20, p + 12, 20);
        M.received |= 1u << (op - 32);
    } else if (op == 60) {
        /* Byte 18: the slot. A repeated commit whose answer was lost: nothing left to do. */
        if (p[18] >= SLOTS) return 0xee;
        if (!(!M.live && M.slot == p[18] && M.enabled && M.saved && M.length == length && M.crc == crc && M.mode == SETTINGS[1])) {
            if (!complete(p, length, crc)) return 0xee;
            take(length, crc);
            restart();
            M.live = S->live = 0;
            M.mode = SETTINGS[1];
            M.enabled = 1;
            M.taken = 0;
            M.slot = M.prior = p[18];
            save();
        }
        if (M.saved && !remember()) return 0xed;
    } else if (op == 61) {
        choose(OFF);
        M.taken = 0;
        if (!remember()) return 0xed;
    } else if (op == 62) {
        /* Live mix. Byte 18: seconds it plays on without a word from the
         * program, 19: brightness in %, 20: length of a turn in 20 us, 0 = as
         * built. Sent again it only keeps the mix going. */
        if (M.taken && !(p[21] & 1)) return 0xee;   /* a key was pressed; 21 = 1: started anew */
        M.taken = 0;
        if (!M.live || M.length != length || M.crc != crc) {
            if (!complete(p, length, crc)) return 0xee;
            /* The same effects with other settings run on without a jump. */
            const Mix *m = (const Mix *)M.upload;
            int same = M.live && m->count == M.mix.count;
            for (int i = 0; same && i < m->count; i++) same = m->layer[i].fx == M.mix.layer[i].fx;
            take(length, crc);
            if (!same) restart();
        }
        M.live = S->live = 1;
        S->active = 0;
        M.alive = TIMER;
        M.hold = p[18] < 200 ? p[18] : 200;
        M.dim = p[19] < 100 ? p[19] : 100;
        M.slice = p[20] ? p[20] * 20 * US : SLICE_TICKS;
    } else if (op == 63) {
        if (!M.live || !S->live || S->active) return 0xee;
        memcpy(M.input, p + 12, INPUTS);
        M.alive = M.heard = TIMER;
    } else if (op == 64) {                  /* what is in slot [12]? */
        Header h;
        u32 n = p[12];
        if (n >= SLOTS) return 0xee;
        int there = filled(n, &h);
        memset(p + 12, 0, 20);
        p[12] = n;
        p[13] = there | (there && h.off[1] == 0) << 1 | (n == M.slot && M.enabled) << 2;
        if (there) {
            p[14] = h.length;
            p[15] = h.length >> 8;
            memcpy(p + 16, &h.crc, 4);
        }
    } else if (op == 65) {                  /* play slot [12], 255 = none */
        if (!choose(p[12])) return 0xee;
        M.taken = 0;
        if (!remember()) return 0xed;
    } else if (op == 66) {                  /* 20 bytes of slot [12], block [13] */
        Header h;
        u32 n = p[12], at = p[13] * 20;
        if (!filled(n, &h) || at >= h.length) return 0xee;
        memset(p + 12, 0, 20);
        flash_read(SLOT(n) + PAGE + at, h.length - at < 20 ? h.length - at : 20, p + 12);
    } else if (op == 67) {                  /* minutes without typing until the light goes out */
        if (p[12] > 60) return 0xee;
        u8 previous = M.idle;
        M.idle = p[12];
        if (!remember()) {
            M.idle = previous;
            return 0xed;
        }
        M.quiet = 0;
    } else {
        return 0xee;
    }
    return 0x10 | S->active | S->live;
}
