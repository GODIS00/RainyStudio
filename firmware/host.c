/* The effects of the keyboard, run on the PC for the preview. mix.c is the file of the
 * firmware as it is; build.rs swaps the few lines that name hardware. */
#define memset mix_memset
#define memcpy mix_memcpy
#include "mix_host.c"

const u32 mix_sum = 0;
int flash_read(u32 address, u32 length, void *data) { return 0; }
int flash_write(u32 address, u32 length, const void *data) { return 0; }
int flash_erase(u32 address) { return 0; }

/* All an engine remembers, so that several can take turns: what is given goes in, what was there
 * comes out. */
#define STATE (sizeof M + sizeof host_shared + sizeof host_now)
u32 host_size(void) { return STATE; }
void host_swap(u8 *state) {
    u8 *part[] = {(u8 *)&M, (u8 *)&host_shared, (u8 *)&host_now};
    u32 size[] = {sizeof M, sizeof host_shared, sizeof host_now};
    for (int n = 0; n < 3; n++)
        for (u32 i = 0; i < size[n]; i++, state++) {
            u8 old = part[n][i];
            part[n][i] = *state;
            *state = old;
        }
}

void host_seed(u32 seed) {
    host_now = seed;
    M.ready = 0;
}

/* Takes a mix as op 62 does. 0: the keyboard would refuse it too. */
int host_set(const u8 *blob, u32 length) {
    if (length > BLOB) return 0;
    memcpy(M.upload, blob, length);
    const Mix *m = (const Mix *)M.upload;
    if (!valid(m, length)) return 0;
    if (!M.ready) geometry();
    int same = M.live && m->count == M.mix.count;
    for (int i = 0; same && i < m->count; i++) same = m->layer[i].fx == M.mix.layer[i].fx;
    take(length, 0);
    M.live = 1;
    M.dim = 100;
    M.slice = ~0u;
    if (!same) {
        M.busy = 0;
        M.started = host_now;
        for (int i = 0; i < M.mix.count; i++) reset(&M.state[i], &M.mix.layer[i]);
    }
    return 1;
}

/* The next frame, `ticks` of 1/16000000 s after the last one. 243 bytes. */
const u8 *host_frame(u32 ticks, const u8 *keys, u32 count, const u8 *levels) {
    host_now += ticks;
    M.heard = host_now;
    memcpy(M.input, levels, INPUTS);
    M.pending = count < sizeof M.queue ? count : sizeof M.queue;
    memcpy(M.queue, keys, M.pending);
    work(host_now);
    return M.back;
}
