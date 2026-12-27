/* Compile beside a temporary instrumented decoder, without the game.
   Advance by the announced timestamp and count frames at the output hooks.
   No display, sound device or file extraction is involved. */
#include "mib_avi.c"
#include <inttypes.h>
#include <math.h>

int om_device_rate = 48000, om_movie_hd = 1;
static uint64_t clock_ns, samples, clipped, frames, checksum, pts_sum, max_queue;
static int rate, channels, open_audio, peak, failed;
static double last;
static uint64_t pts_order;
uint64_t hle_mono_ns(void) { return clock_ns; }
void hle_screen_pump(void) {}

int hle_audio_stream_open(int hz, int ch) {
    if (hz != om_device_rate || ch < 1 || ch > 2 || open_audio) failed = 1;
    rate = hz;
    channels = ch;
    open_audio = 1;
    return 0;
}
void hle_audio_stream_push(int id, const int16_t *s, int count) {
    if (id || count < 1 || !open_audio) failed = 1;
    samples += (uint64_t)count;
    uint64_t played = clock_ns * (uint64_t)rate / UINT64_C(1000000000);
    if (samples > played && samples - played > max_queue) max_queue = samples - played;
    for (int i = 0; i < count * channels; i++) {
        int v = abs(s[i]);
        if (v > peak) peak = v;
        if (v >= 32767) clipped++;
    }
}
int hle_audio_stream_queued(int id) { (void)id; return 0; }
void hle_audio_stream_gain(int id, float gain) { (void)id; (void)gain; }
void hle_audio_stream_close(int id) {
    if (id || !open_audio) failed = 1;
    open_audio = 0;
}

static void frame(void) {
    const uint8_t *px = NULL;
    int w, h, pitch, bpp;
    unsigned seq;
    if (!mib_avi_frame(&px, &w, &h, &pitch, &bpp, &seq) || !px ||
        w != 1280 || h != 960 || pitch != 5120 || bpp != 32 ||
        g_avi.next_pts_sec <= last || seq != frames + 2) {
        failed = 1;
        return;
    }
    last = g_avi.next_pts_sec;
    uint64_t tick = (uint64_t)llround(last / g_avi.v_tb);
    pts_sum += tick;
    pts_order = (pts_order * 16777619u) ^ tick;
    /* Exercise both corners of the actual output and sample a movable scanline. */
    const uint32_t *out = (const uint32_t *)px;
    if (out[0] != om_raw[0] || out[w * h - 1] != om_raw[320 * 240 - 1]) failed = 1;
    for (int x = 0; x < w; x += 13)
        checksum = (checksum * 16777619u) ^ out[(frames * 19 % 960) * (size_t)w + (size_t)x];
    frames++;
}
void (*hle_dd_primary_hook)(void) = frame;

int main(int argc, char **argv) {
    if (argc != 2) return 2;
    if (mib_avi_open(argv[1], 1, 0) || !mib_avi_open(argv[1], 0, 0)) return 3;
    AVStream *video = g_avi.fmt->streams[g_avi.vid_idx];
    int64_t expected = video->nb_frames;
    double seconds = (double)video->duration * g_avi.v_tb;
    int64_t audio_in = 0, target = 0;
    if (g_avi.aud_idx >= 0) {
        AVStream *audio = g_avi.fmt->streams[g_avi.aud_idx];
        audio_in = audio->nb_frames;
        if (!g_avi.actx || rate != 48000 || channels != g_avi.actx->ch_layout.nb_channels)
            return 4;
        target = av_rescale(audio_in, rate, g_avi.actx->sample_rate);
    }
    last = -1;
    mib_avi_play();
    for (int64_t i = 0; i <= expected + 2 && mib_avi_active(); i++) {
        double next = g_avi.pending_vframe ? g_avi.next_pts_sec : g_avi.last_frame_end;
        clock_ns = (uint64_t)(next * 1e9) + 10;
        if (!mib_avi_step()) break;
    }
    if (mib_avi_active() || open_audio) failed = 1;
    mib_avi_close();
    printf("{\"frames\":%" PRIu64 ",\"expected\":%" PRId64 ",\"end\":%.9f,"
           "\"pts_sum\":%" PRIu64 ",\"pts_order\":%" PRIu64 ",\"max_queue\":%" PRIu64 ","
           "\"duration\":%.9f,\"rate\":%d,\"channels\":%d,\"input_frames\":%" PRId64 ","
           "\"target\":%" PRId64 ",\"output_frames\":%" PRIu64 ",\"peak\":%d,"
           "\"full_scale_samples\":%" PRIu64 ",\"fingerprint\":\"%016" PRIx64 "\"}\n",
           frames, expected, g_avi.last_frame_end, pts_sum, pts_order, max_queue, seconds, rate, channels, audio_in, target, samples,
           peak, clipped, checksum);
    if (frames > (uint64_t)expected || !frames || clipped || llabs((int64_t)samples - target) > 1 ||
        fabs(g_avi.last_frame_end - seconds) > 0.0001 || failed) return 5;
    /* Exercise an explicit user stop independently of EOF. */
    frames = 0;
    last = -1;
    if (!mib_avi_open(argv[1], 0, 0)) return 6;
    mib_avi_play();
    mib_avi_stop();
    if (mib_avi_step() || mib_avi_active() || open_audio || failed || frames != 1) return 7;
    return 0;
}
