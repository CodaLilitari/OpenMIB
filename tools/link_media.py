"""Link an optional local Linux x86-64 media host. Never edit either reference checkout."""
import argparse
import os
from pathlib import Path
import platform
import shlex
import subprocess
import tempfile

from media_common import ROOT, EDITIONS, external, require, sha

# Context-checked edits are applied to temporary copies only. Pin all five
# hand-written files so an upstream refactor cannot silently take the wrong hook.
PINS = {
    "ddraw.c": "40532131598f70c95429af67c0c69ad86ad244dc5329d5622f66c91522aaef57",
    "mib_host.c": "e0d2f78068b5b931f77223151192d84c803181ed7b1d92f1603af5d7b67752da",
    "mib_avi.c": "c716b4fb0e95323a574a2749740fe6507ff7828b64ba389e5073e9032002d02d",
    "screen.c": "c140e61953c2b0ff2b8184ea2c6b3d981b05bc29231b4c27e8ffd13959f94c71",
    "dsound.c": "4960ea9596d9cc25a0798fa3ff7453b337572d6c791e4f7a61ab4f274659333d",
}

HEADER = '#include "media_host.h"\n'
CAPTURE = "    om_capture(&px, &w, &h, &pitch, &bpp, pal ? pal : g_sys_pal_dd);\n"


def adjust(text, pairs):
    for old, new in pairs:
        require(text.count(old) == 1, f"expected one host anchor {old!r}")
        text = text.replace(old, new)
    return text


def patch(name, text):
    if name == "mib_host.c":
        anchor = "static void print_summary(const char *reason) {\n"
        return adjust(text, [
            ("#define BASE_MIB ", HEADER + "#define BASE_MIB "),
            ("    hle_screen_hold(500);", CAPTURE + "    hle_screen_hold(500);"),
            ("    if (bpp != 8 && bpp != 32) capture_failed",
             CAPTURE + "    if (bpp != 8 && bpp != 32) capture_failed"),
            ("Save rendered 640x480 frames as PPMs", "Save presented frames as PPMs"),
            ("[snap] %s -> %s (", "[snap] %s -> %s (guest "),
            ("[capture] %s (", "[capture] %s (guest "),
            (anchor, anchor + "    om_report();\n"),
        ])
    if name == "screen.c":
        # Change upload dimensions only. Leave the guest dimensions used for
        # mouse, aspect and overlay coordinate mapping untouched.
        return adjust(text, [
            ("static SDL_Texture *g_tex;", HEADER + "static SDL_Texture *g_tex;"),
            ("    if (!g_tex || g_tex_w != tw", """
    const uint32_t *om_img = om_picture(px, w, h, pitch, bpp, pal);
    if (om_img) tw = w * 2, th = h * 2;
    if (!g_tex || g_tex_w != tw"""),
            # Movie uploads are 1280x960 already. Integer mode and the mouse
            # still work in 640x480 units, including in a single-size window.
            ("    int ww, wh;\n    SDL_GetRendererOutputSize(g_ren, &ww, &wh);\n    if ((long long)ww * h", """
    if (om_movie_hd && bpp == 32 && w == 1280 && h == 960) {
        g_src_w = w = 640;
        g_src_h = h = 480;
    }
    int ww, wh;
    SDL_GetRendererOutputSize(g_ren, &ww, &wh);
    if ((long long)ww * h"""),
            ("SDL_SetTextureScaleMode(g_tex, g_mode == 1 ?",
             "SDL_SetTextureScaleMode(g_tex, g_mode == 1 || (sharp && k < 1 && "
             "(om_img || (om_movie_hd && bpp == 32))) ?"),
            ("    if (hd) {\n        SDL_UpdateTexture(g_tex", """
    if (om_img) {
        SDL_UpdateTexture(g_tex, NULL, om_img, tw * 4);
    } else if (hd) {
        SDL_UpdateTexture(g_tex"""),
        ])
    if name == "ddraw.c":
        # On X11 the guest sometimes creates another primary without a back
        # buffer, then continues flipping the 8-bit chain. The primary hook,
        # display and scripts would all wait forever on the idle surface.
        anchor = "        g_flipping = 1;"
        return adjust(text, [(anchor, """
        if (s->primary && s->back && s != g_primary && g_primary && !g_primary->back &&
            s->w == 640 && s->h == 480 && s->bpp == 8) {
            g_primary = s;
            fprintf(stderr, "[om-media] resumed active 640x480 flip chain\\n");
        }
""" + anchor)])
    if name == "dsound.c":
        return adjust(text, [
            ("#define OUT_RATE 44100", HEADER + "#define OUT_RATE om_device_rate"),
            ("#define STREAM_FRAMES (1 << 17)",
             "#define STREAM_FRAMES (om_device_rate == 48000 ? (1 << 18) : (1 << 17))"),
            ("        double step = (double)b->rate / OUT_RATE;",
             "        if (!nframes) continue;\n        double step = (double)b->rate / OUT_RATE;"),
            ("            acc[2 * f] += l * b->gl;", """
            if (OUT_RATE == 48000 && step != 1.0) {
                uint32_t next = at + 1 < nframes ? at + 1 : b->looping ? 0 : at;
                float phase = (float)(b->pos - at);
                l += phase * (sample(b, next, 0) - l);
                if (b->channels > 1) r += phase * (sample(b, next, 1) - r);
                else r = l;
            }
            acc[2 * f] += l * b->gl;"""),
            ("    for (int k = 0; k < 2 * frames; k++) {", """
    if (OUT_RATE == 48000) om_master(acc, out, frames, g_master);
    else for (int k = 0; k < 2 * frames; k++) {"""),
        ])
    require(name == "mib_avi.c", "unknown host source")
    return movie(text)


def movie(text):
    # The original timestamps still drive the player. Expand measured 320x240
    # content once in RGB. The off path retains the reference scaler and rate.
    return adjust(text, [
        ("    g_avi.opened = 0;", "    g_avi.opened = 0;\n    g_avi.audio_rate = g_avi.audio_channels = 0;"),
        ("static void push_audio_frame(void) {", """
static struct om_bus om_stream_gain;

/* Keep resampling overs in float until the channel-linked limiter sees them. */
static void om_push_movie(const void *samples, int frames) {
    if (om_device_rate != 48000) {
        hle_audio_stream_push(g_avi.audio_id, (const int16_t *)samples, frames);
        return;
    }
    int channels = g_avi.audio_channels;
    const float *input = (const float *)samples;
    while (frames > 0) {
        int16_t block[2048];
        float scratch[1024];
        int n = frames > 1024 ? 1024 : frames;
        om_limit48(&om_stream_gain, input, block, (size_t)n, (size_t)channels, 1.f, scratch);
        hle_audio_stream_push(g_avi.audio_id, block, n);
        frames -= n;
        input += n * channels;
    }
}

static void push_audio_frame(void) {"""),
        ("int16_t *pcm = (int16_t *)malloc((size_t)out_samples * (size_t)g_avi.audio_channels * sizeof(int16_t));",
         "void *pcm = malloc((size_t)out_samples * (size_t)g_avi.audio_channels * sizeof(float));"),
        ("hle_audio_stream_push(g_avi.audio_id, pcm, got);", "om_push_movie(pcm, got);"),
        ("#define AVI_OUT_W 640\n#define AVI_OUT_H 480", HEADER + """
#include "openmib_media.h"
#define AVI_OUT_W (om_movie_hd ? 1280 : 640)
#define AVI_OUT_H (om_movie_hd ? 960 : 480)
#define OM_DECODE_W (om_movie_hd ? 320 : 640)
#define OM_DECODE_H (om_movie_hd ? 240 : 480)
static uint32_t om_raw[320 * 240], om_rows[1280 * 240];
static double om_last_frame_end;
"""),
        ("AVI_OUT_W, AVI_OUT_H, AV_PIX_FMT_BGRA,", "OM_DECODE_W, OM_DECODE_H, AV_PIX_FMT_BGRA,"),
        ("{ g_avi.bgra, NULL, NULL, NULL }",
         "{ om_movie_hd ? (uint8_t *)om_raw : g_avi.bgra, NULL, NULL, NULL }"),
        ("{ AVI_OUT_W * 4, 0, 0, 0 }", "{ OM_DECODE_W * 4, 0, 0, 0 }"),
        ("    g_avi.has_frame = 1;", """
    if (om_movie_hd) om_movie4x((uint32_t *)g_avi.bgra, om_raw, om_rows);
    om_last_frame_end = g_avi.next_pts_sec + g_avi.v_tb;
    /* A zero-length AVI packet holds the previous frame. This includes
       trailing holds, which never reach avcodec_receive_frame. */
    AVStream *track = g_avi.fmt->streams[g_avi.vid_idx];
    if (track->duration > 0 && track->duration * g_avi.v_tb > om_last_frame_end)
        om_last_frame_end = track->duration * g_avi.v_tb;
    g_avi.has_frame = 1;"""),
        ("&out_layout, AV_SAMPLE_FMT_S16, g_avi.actx->sample_rate,",
         "&out_layout, om_device_rate == 48000 ? AV_SAMPLE_FMT_FLT : AV_SAMPLE_FMT_S16, "
         "om_device_rate == 48000 ? 48000 : g_avi.actx->sample_rate,"),
        ("g_avi.audio_rate = g_avi.actx->sample_rate;",
         "g_avi.audio_rate = om_device_rate == 48000 ? 48000 : g_avi.actx->sample_rate;"),
        ("            avcodec_send_packet(g_avi.vctx, NULL);", """
            if (om_device_rate == 48000 && g_avi.swr && g_avi.audio_id >= 0) {
                float tail[1024 * 2];
                uint8_t *planes[] = { (uint8_t *)tail };
                int n;
                while ((n = swr_convert(g_avi.swr, planes, 1024, NULL, 0)) > 0)
                    om_push_movie(tail, n);
            }
            avcodec_send_packet(g_avi.vctx, NULL);"""),
        ("    g_avi.start_ns = hle_mono_ns();", """
    om_last_frame_end = 0;
    memset(&om_stream_gain, 0, sizeof om_stream_gain);
    g_avi.start_ns = hle_mono_ns();"""),
        ("    if (!g_avi.pending_vframe) {\n        mib_avi_close();", """
    if (!g_avi.pending_vframe) {
        if ((om_movie_hd || om_device_rate == 48000) &&
            (elapsed < om_last_frame_end ||
             (elapsed < om_last_frame_end + 0.1 && g_avi.audio_id >= 0 &&
              hle_audio_stream_queued(g_avi.audio_id) > 0))) {
            usleep(1000);
            return 1;
        }
        mib_avi_close();"""),
        ("        if (!g_avi.pending_vframe) {\n            mib_avi_close();",
         "        if (!g_avi.pending_vframe && !om_movie_hd && om_device_rate != 48000) {\n"
         "            mib_avi_close();"),
    ])


def run(command):
    subprocess.run(command, check=True, timeout=180)


def link(args):
    require(platform.system() == "Linux" and platform.machine() == "x86_64",
            "reference adapter requires Linux x86-64")
    obj, gen, reference, chain = (x.resolve(strict=True) for x in
                                   (args.objects, args.generated, args.reference, args.chain))
    output = external(args.output, reference, chain, obj, gen)
    require(not args.output.is_symlink() and not output.exists() and output.parent.is_dir(),
            "use a fresh output in an existing external directory")
    build = (gen / "mib_build.h").read_text(encoding="utf-8")
    region = next((ed for ed, row in EDITIONS.items()
                   if row["files"]["mib.exe"] in build), None)
    require(region, "unrecognized build identity")
    runtime = reference / "src/runtime"
    hle = chain / "runtime/win32hle"
    packages = ["sdl2", "SDL2_ttf", "libavcodec", "libavformat", "libavutil", "libswscale", "libswresample", "zlib"]

    def pkg(option):
        return shlex.split(subprocess.check_output(["pkg-config", option, *packages],
                                                  text=True, timeout=30))

    sources = {
        "hle_ddraw.o": hle / "ddraw.c",
        "hle_dsound.o": hle / "dsound.c", "hle_screen.o": hle / "screen.c",
        "runtime_mib_host.o": runtime / "mib_host.c", "runtime_mib_avi.o": runtime / "mib_avi.c",
        "om_media.o": ROOT / "src/media.c", "om_movie.o": ROOT / "src/movie.c",
        "om_host.o": ROOT / "tools/media_host.c",
    }
    include = [ROOT / "include", ROOT / "tools", runtime, gen, hle, chain / "runtime/recomp32",
               chain / "runtime"]
    compile_flags = ["gcc", "-std=gnu11", "-O2", "-Wall", "-Wextra", "-DMIB_WITH_FFMPEG",
                     "-DRECOMP_MEM_BASE=0x100000000000ull", "-DRECOMP_LOCAL_REGS", "-DRECOMP_RETADDR=0u",
                     f'-DOM_REGION="{region}"', *("-I" + str(p) for p in include), *pkg("--cflags")]
    with tempfile.TemporaryDirectory(dir=output.parent, prefix="om-link-") as temp:
        tmp = Path(temp)
        for target, src in sources.items():
            flags = ["-Werror"]
            if src.name in PINS:
                flags = ["-Wno-unused-function"]
                raw = src.read_bytes().replace(b"\r\n", b"\n")
                require(sha(raw) == PINS[src.name], f"unrecognized reference file {src.name}")
                name = src.name
                src = tmp / name
                src.write_text(patch(name, raw.decode()), encoding="utf-8")
            run([*compile_flags, *flags, "-c", src, "-o", tmp / target])
        exe = tmp / "openmib-media"
        inventory = getattr(args, "inventory", False)
        actions = getattr(args, "actions", False)
        if args.compare or inventory or actions:
            run(["bash", ROOT / "tools/link_reference.sh", region, args.compare or "native", obj, chain,
                 exe, "actions" if actions else "inventory" if inventory else "files", tmp])
        else:
            original = [f for prefix in ("hle", "gen", "runtime")
                        for f in sorted(obj.glob(prefix + "_*.o")) if f.name not in sources]
            hooks = ("main", "hle_host_path", "hle_gdi_surface_dc", "hle_gdi_release_dc",
                     "hle_gdi_make_dib", "hle_dd_frame")
            run(["gcc", *original, *(tmp / name for name in sources),
                 *("-Wl,--wrap=" + h for h in hooks), *pkg("--libs"), "-lpthread", "-lm", "-ldl",
                 "-o", exe])
        info = subprocess.check_output([exe, "--openmib-media-info"], text=True, timeout=10,
                                       env=dict(os.environ, OM_CLOCK_STEP_US="50"))
        require(info.strip() == f"OpenMIB 1 {region}", "media self-check failed")
        output.hardlink_to(exe)
    print(f"{region} media host ready at {output}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("reference", type=Path, help="mib-recomp checkout")
    p.add_argument("chain", type=Path, help="pcrecomp-chain checkout")
    p.add_argument("generated", type=Path, help="matching external generated directory with mib_build.h")
    p.add_argument("objects", type=Path, help="matching FFmpeg build-linux/obj")
    p.add_argument("output", type=Path)
    p.add_argument("--inventory", action="store_true", help="use experimental native reads in play or test typed reads with --compare")
    p.add_argument("--actions", action="store_true",
                   help="include typed reads and the experimental native starting pistol")
    p.add_argument("--compare", choices=["fixed-sync-shadow", "fixed-sync-native"],
                   help="build a headless test host with trace and fixed clock instead")
    try:
        link(p.parse_args())
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        raise SystemExit(f"OpenMIB link: {error}") from error
