"""Synthetic media pack checks. No retail files, decoder or reference build needed."""
from io import BytesIO
from importlib.util import find_spec
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import compare_action as action
import compare_replay as replay
import cross_load
import hd_audio as audio
import hd_textures as art
import media_common as common
import play_media as play
import restore_audio as restoration
import texture_catalog as catalog


def chunk(tag, content):
    return tag + struct.pack("<I", len(content)) + content + b"\0" * (len(content) % 2)


def wav(*chunks, over=0):
    body = b"WAVE" + b"".join(chunks)
    return b"RIFF" + struct.pack("<I", len(body) + over) + body


def fmt(ch=1, rate=11025, bits=8):
    step = ch * bits // 8
    return chunk(b"fmt ", struct.pack("<HHIIHH", 1, ch, rate, rate * step, step, bits))


def sampler(start, end):
    return struct.pack("<15I", 0, 0, 0, 60, 0, 0, 0, 1, 0, 1, 0, start, end, 0, 0)


class RestorationTests(unittest.TestCase):
    mono = wav(fmt(), chunk(b'data', bytes([115, 140]) * 700))

    def test_eligible_and_excluded(self):
        clip = audio.parse(self.mono)
        self.assertEqual(restoration.kind('audio/agentj/example.wav', clip), 'speech')
        self.assertEqual(restoration.kind('audio/hqvv123.wav', clip), 'speech')
        self.assertEqual(restoration.kind('audio/click.wav', clip), 'sfx')
        self.assertIsNone(restoration.kind('audio/music.wav', clip))
        for data in [wav(fmt(), chunk(b'data', b'abc')),
                     wav(fmt(2), chunk(b'data', bytes(2600))),
                     wav(fmt(rate=44100), chunk(b'data', bytes(4500))),
                     wav(fmt(), chunk(b'data', bytes(1300)), chunk(b'smpl', sampler(0, 1299)))]:
            self.assertIsNone(restoration.kind('audio/click.wav', audio.parse(data)))

    def test_repeat_recording(self):
        item = restoration.disc.File(len(self.mono), lambda: self.mono)
        other = wav(fmt(), chunk(b'data', bytes(1300)))
        entries = {'audio/other.wav': item, 'audio/accessd.wav': item, 'movies/x.avi': item,
                   'audio/ambient.wav': restoration.disc.File(len(other), lambda: other)}
        with patch.dict(restoration.ALIASES, {common.sha(self.mono): 'sfx'}):
            unique, counts = restoration.jobs(entries)
        self.assertEqual(unique, {common.sha(self.mono): (item, 'sfx')})
        self.assertEqual(counts, {'sfx': 2, 'studio': 1})

    def test_receipt_and_interruption(self):
        item = restoration.disc.File(len(self.mono), lambda: self.mono)
        key = common.sha(self.mono)
        output = audio.encode(1, bytes(2*audio.parse(self.mono).target_frames()))
        with tempfile.TemporaryDirectory() as tmp:
            def export(fn, recipe='a'):
                return restoration.export_one(fn, Path(tmp), key, item, 'sfx', recipe)
            file = Path(tmp) / (key + '.wav')
            file.write_bytes(output)
            with self.assertRaisesRegex(ValueError, 'untracked'):
                export(None)
            file.unlink()
            with self.assertRaisesRegex(ValueError, 'format'):
                export(lambda *_: (self.mono, {'kept': True}))
            self.assertFalse(list(Path(tmp).iterdir()))
            self.assertEqual(export(lambda *_: (output, {'kept': True})), 'kept')
            self.assertEqual(export(None), 'cached')
            with self.assertRaisesRegex(ValueError, 'recipe mismatch'):
                export(None, 'b')
            file.write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError, 'cache changed'):
                export(None)

    def test_no_wave_on_rejected_candidate(self):
        item = restoration.disc.File(len(self.mono), lambda: self.mono)
        with tempfile.TemporaryDirectory() as tmp:
            args = (Path(tmp), common.sha(self.mono), item, 'speech', 'example')
            self.assertEqual(restoration.export_one(lambda *_: (None, {'kept': False}), *args), 'studio')
            self.assertFalse(list(Path(tmp).glob('*.wav')))
            self.assertEqual(restoration.export_one(None, *args), 'cached')

    @unittest.skipUnless(find_spec("numpy"), "numpy required")
    def test_window_alignment(self):
        import numpy as np
        for frames in (7200, 245760, 245761, 511300):
            src = np.linspace(-1., 1., frames)
            np.testing.assert_allclose(restoration.windows(src, lambda x, i: x), src, atol=1e-10)
        with self.assertRaisesRegex(ValueError, 'bad model'):
            restoration.windows(src, lambda x, i: x[1:])

    @unittest.skipUnless(find_spec("numpy") and find_spec("scipy"), "numpy and scipy required")
    def test_reject_high_band_energy_independently(self):
        import numpy as np
        t = np.arange(24000) * (2*np.pi / 48000)
        x = .25*np.sin(400*t)
        y = x + .09*np.sin(14000*t)
        self.assertTrue(restoration.assess(x, x, 11025)['kept'])
        row = restoration.assess(x, y, 11025)
        self.assertTrue(row['correlation'] > .999 and row['changed_low_db'] < -12)
        self.assertGreater(row['added_high_db'], -12)
        self.assertFalse(row['kept'])
        self.assertTrue(restoration.assess(x, restoration.splice(x, y, 11025, 'speech'), 11025)['kept'])
        self.assertFalse(restoration.assess(x, -x, 11025)['kept'])


class WaveTests(unittest.TestCase):
    def test_chunk_order_and_alignment(self):
        raw = wav(chunk(b"data", b"ABC"), chunk(b"JUNK", b"not PCM"), fmt())
        self.assertEqual(audio.parse(raw).data, b"ABC")
        for bad in (wav(fmt(), fmt(), chunk(b"data", b"a")),
                    wav(fmt(2), chunk(b"data", b"a")),
                    wav(fmt(), chunk(b"data", b"")),
                    wav(fmt(), chunk(b"smpl", bytes(20)), chunk(b"data", b"a")),
                    wav(fmt(), b"data\x02\0\0\0a"), raw[:-1], raw + b"?"):
            with self.assertRaises(ValueError):
                audio.parse(bad, retail=True)

    def test_known_outer_size_repairs_only(self):
        for n in (12, 14, 66, 78):
            raw = wav(fmt(), chunk(b"data", b"AB"), over=n)
            with self.assertRaises(ValueError):
                audio.parse(raw)
            self.assertEqual(audio.parse(raw, retail=True).frames, 2)
        with self.assertRaises(ValueError):
            audio.parse(wav(fmt(), chunk(b"data", b"AB"), over=10), retail=True)
        with self.assertRaises(ValueError):
            audio.parse(wav(fmt(), b"data\x40\0\0\0AB", over=12), retail=True)

    def test_inclusive_loop_and_repair(self):
        clip = audio.Wave(1, 11025, 8, bytes(147), sampler(3, 151))
        self.assertEqual(clip.target_frames(), 640)
        data, issues = audio.scale_loops(clip)
        self.assertEqual(struct.unpack_from("<II", data, 44), (13, 639))
        self.assertEqual(len(issues), 1)
        self.assertEqual(audio.parse(audio.encode(1, bytes(1280), data)).sampler, data)
        with self.assertRaises(ValueError):
            audio.scale_loops(audio.Wave(1, 22050, 8, bytes(20), sampler(20, 21)))

    def test_half_sample_boundaries_match_target(self):
        clip = audio.Wave(1, 96000, 8, bytes(5), sampler(1, 4))
        self.assertEqual(clip.target_frames(), 3)
        self.assertEqual(struct.unpack_from("<II", audio.scale_loops(clip)[0], 44), (1, 2))


class Pack(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.top = Path(temp.name)
        self.game = self.top / "game"
        self.dest = self.top / "compiled"
        self.incoming = self.top / "custom"
        self.game.mkdir()
        (self.game / "MiB.EXE").write_bytes(b"synthetic")
        editions = patch.dict(common.EDITIONS, {"it": {"files": {"mib.exe": common.sha(b"synthetic")}}})
        editions.start()
        self.addCleanup(editions.stop)


class ReplayTests(Pack):
    def test_mixer_rate_and_order(self):
        row = ("[openmib-mix] hz=48000 frames=1024 origin=1 blocks=46\n"
               "[openmib-pcm] order=3423beef01892273 peak=30800 full_scale=0\n")
        self.assertEqual(replay.mixer(row, 20001, 48000)["pcm"]["peak"], 30800)
        with self.assertRaises(ValueError):
            replay.mixer(row, 20001)
        for bad in (row.replace("46\n", "45\n"), row.replace("30800", "32768"),
                    row.replace("scale=0", "scale=1"), row + row):
            with self.assertRaises(ValueError):
                replay.mixer(bad, 20001, 48000)
        old = "[openmib-mix] hz=44100 frames=1024 origin=1 blocks=43\n"
        self.assertNotIn("pcm", replay.mixer(old, 20001))

    def test_media_coverage(self):
        log = ("[om-media] edition=it rate=48000 picture=1 movies=0 files=6 scenes=2\n"
               "[om-media] rate=48000 audio=3 pages=15 pictures=5 scenes=2 protected=3 overs=0\n")
        self.assertEqual(replay.media_receipt(log, "it")["options"]["files"], 6)
        self.assertIsNone(replay.media_receipt("", "en"))
        for bad in (log + log, log.replace("edition=it", "edition=en"),
                    log.replace("pictures=5", "pictures=1"), log.replace("48000", "44100", 1)):
            with self.assertRaises(ValueError):
                replay.media_receipt(bad, "it")

    def test_capture_scale_is_explicit(self):
        image = self.top / "frame.ppm"
        image.write_bytes(b"P6\n1280 960\n255\n" + bytes(1280 * 960 * 3))
        with self.assertRaises(ValueError):
            cross_load.capture(image)
        self.assertEqual(len(cross_load.capture(image, 2)), 1280 * 960 * 3)
        image.write_bytes(b"P6\n1280 960\n255\n" + bytes(640 * 480 * 3))
        with self.assertRaises(ValueError):
            cross_load.capture(image, None)


class BoundaryTests(Pack):
    def test_output_and_members(self):
        for name in ("../a.wav", "a//b", "a\\b", "/absolute", "a/.dot", "d/a\nb", "a/..",
                     "x:y", "a..b", "a.", "\u212a.wav", "a" * 240):
            with self.assertRaises(ValueError, msg=name):
                common.key_for(name)
        self.assertEqual(common.key_for("FX/Sound-2.WAV"), "fx/sound-2.wav")
        with self.assertRaises(ValueError):
            common.begin(self.game / "out", self.game)
        (self.top / ".git").mkdir()
        with self.assertRaises(ValueError):
            common.begin(self.dest, self.game)

    def test_linked_input(self):
        try:
            (self.game / "x.wav").symlink_to(self.game / "MiB.EXE")
        except OSError:
            self.skipTest("Symlinks unavailable")
        with self.assertRaises(ValueError):
            common.inventory(self.game, {".wav"})

    def test_case_collision(self):
        one, two = self.game / "a.wav", self.game / "A.WAV"
        one.touch()
        if two.exists():
            self.skipTest("Case-insensitive volume")
        two.touch()
        with self.assertRaises(ValueError):
            common.inventory(self.game, {".wav"})

    def test_install_layout(self):
        (self.game / "Program DLLs").mkdir()
        (self.game / "Program DLLs" / "RWDL8D21.DLL").touch()
        (self.game / "rwl21.dll").touch()
        with self.assertRaisesRegex(ValueError, "beside MiB.exe"):
            play.check_drivers(self.game)
        (self.game / "rwdl8d21.dll").touch()
        play.check_drivers(self.game)

    def test_independent_switches_and_cleanup(self):
        for opts, flags in (({}, "0 0 0"), (dict(movies=True), "0 0 1"),
                            (dict(mix48=True), "1 0 0"), (dict(picture="detail"), "0 1 0"),
                            (dict(mix48=True, picture="shadows", movies=True), "1 2 1")):
            with play.plan(self.game, **opts) as (region, plan):
                self.assertEqual(region, "it")
                self.assertEqual(plan.read_text(), f"OpenMIB 1 it {flags}\n")
            self.assertFalse(plan.exists())

    def test_disc_only_and_empty_banks(self):
        (self.game / "Audio").mkdir()
        common.begin(self.dest, self.game)
        common.finish(self.dest, "it", "audio", {"audio/bbbbbb.wav": {}})
        self.assertFalse(list(play.verify_bank(self.game, "it", self.dest, "audio")))
        with self.assertRaises(ValueError):
            with play.plan(self.game, audio=self.dest):
                self.fail("empty plan accepted")
        with self.assertRaises(ValueError):
            list(play.verify_bank(self.game, "en", self.dest, "audio"))

    def test_compressed_header_and_content(self):
        raw = b"\x11\x22\x33\xff" * (art.SCENE_BYTES // 4)
        encoded = art.pack_pair(raw)
        self.assertEqual(len(art.fingerprint(raw)), 3072)
        self.assertEqual(art.pair_size(encoded), len(raw))
        self.assertEqual(art.unpack_pair(encoded), raw)
        for bad in (encoded[:-1], encoded + b"x", b"X" + encoded[1:],
                    encoded[:8] + struct.pack("<I", 0xffffffff) + encoded[12:],
                    encoded[:12] + b"\x44" + encoded[13:]):
            with self.assertRaises(ValueError):
                art.unpack_pair(bad)

    def test_pair_bounds(self):
        pair = bytes(art.SCENE_BYTES)
        art.check_pair(pair + struct.pack("<5I", 639, 479, 1, 1, 0xff123456))
        for tail in (bytes(4), struct.pack("<4I", 0, 0, 0, 2),
                     struct.pack("<5I", 639, 479, 2, 1, 1), struct.pack("<4I", 0, 0, 1, 1)):
            with self.assertRaises(ValueError):
                art.check_pair(pair + tail)


@unittest.skipUnless(find_spec("numpy") and find_spec("soxr"), "requires numpy and soxr")
class AudioTests(Pack):
    def test_silence_dither_duration_and_channels(self):
        silence = audio.Wave(1, 11025, 8, b"\x80" * 147, sampler(0, 146))
        out = audio.parse(audio.convert(silence, "a" * 64)[0])
        self.assertEqual(out.data, bytes(640 * 2))
        self.assertEqual(struct.unpack_from("<II", out.sampler, 44), (0, 639))
        pcm = struct.pack("<hh", 6300, -3100) * 147
        src = audio.Wave(2, 22050, 16, pcm)
        a = audio.convert(src, "f" * 64)
        self.assertEqual(a, audio.convert(src, "f" * 64))
        output = audio.parse(a[0])
        self.assertEqual((output.rate, output.channels, output.frames, output.bits), (48000, 2, 320, 16))
        left, right = struct.unpack_from("<hh", output.data, 640)
        self.assertGreater(left, 0)
        self.assertLess(right, 0)

    def test_linked_limiter(self):
        import numpy as np
        y = np.zeros((12000, 2))
        y[:, 0] = .1
        y[6000, 0] = 1.6
        y[:, 1] = -.5 * y[:, 0]
        output, attenuation, rms = audio.limit(y, False)
        self.assertGreater(attenuation, 4)
        self.assertLess(rms, 0)
        self.assertLessEqual(audio.block_peaks(output, False).max(), audio.CEILING + 1e-6)
        np.testing.assert_allclose(output[:, 0], -2 * output[:, 1])
        self.assertAlmostEqual(output[100, 0], .1, places=4)

    def test_transient_preserves_tail(self):
        import numpy as np

        # The two-sample overshoot should leave the quieter tail audible.
        x = .23 * np.sin(2 * np.pi * 715 * np.arange(4601) / 48000)
        x[3100:3102] = 1.6
        x[3102:] = np.exp(-np.arange(len(x) - 3102) / 250) * .7
        y = np.stack((x, -.4 * x), axis=1)
        gentle, _, previous = audio.apply_curve(y, False, audio.block_peaks(y, False), 48, 5, 50)
        z, _, change = audio.limit(y, False)
        self.assertLess(previous, -1.5)
        self.assertGreater(change, -1.)
        self.assertLessEqual(audio.block_peaks(z, False).max(), audio.CEILING + 1.e-6)
        self.assertGreater(np.sum(z * y) / np.linalg.norm(z), np.sum(gentle * y) / np.linalg.norm(gentle))
        np.testing.assert_allclose(z[:, 1], -.4 * z[:, 0])
        self.assertEqual(z.shape, y.shape)

        # Full-span loops keep the continuous, slow envelope.
        loop, _, _ = audio.apply_curve(y, True, audio.block_peaks(y, True), 48, 5, 50)
        np.testing.assert_array_equal(audio.limit(y, True)[0], loop)

    def test_master_constraints(self):
        src = audio.Wave(1, 11025, 8, bytes(147))
        pcm = struct.pack("<h", 2000) * 640
        master = audio.Wave(1, 48000, 16, pcm)
        buf, notes = audio.convert(src, "e" * 64, master)
        self.assertEqual(audio.parse(buf).data, pcm)
        self.assertEqual(notes["processing"], "master")
        for bad in (audio.Wave(1, 48000, 16, pcm[:-2]), audio.Wave(1, 44100, 16, pcm),
                    audio.Wave(2, 48000, 16, pcm * 2)):
            with self.assertRaises(ValueError):
                audio.convert(src, "e" * 64, bad)

    def test_build_verify_and_tamper(self):
        folder = self.game / "Audio" / "Spoken"
        folder.mkdir(parents=True)
        raw = wav(fmt(), chunk(b"data", b"\x86" * 147), over=14)
        src = folder / "ONE.WAV"
        src.write_bytes(raw)
        meta = audio.build(self.game, self.dest)
        row = meta["entries"]["audio/spoken/one.wav"]
        self.assertEqual(len(row["repairs"]), 1)
        with play.plan(self.game, audio=self.dest) as (_, plan):
            self.assertTrue(plan.read_text().startswith("OpenMIB 1 it 1 0 0\naudio\taudio/spoken/one.wav\t"))
        src.write_bytes(raw[:-2])
        with self.assertRaisesRegex(ValueError, "wrong source"):
            list(play.verify_bank(self.game, "it", self.dest, "audio"))
        src.write_bytes(raw)
        target = self.dest / "audio/spoken/one.wav"
        target.write_bytes(audio.encode(1, bytes(10)))
        with self.assertRaisesRegex(ValueError, "changed pack"):
            list(play.verify_bank(self.game, "it", self.dest, "audio"))
        row["sha256"] = common.sha(target.read_bytes())
        (self.dest / "pack.json").write_text(json.dumps(meta))
        with self.assertRaisesRegex(ValueError, "timing"):
            list(play.verify_bank(self.game, "it", self.dest, "audio"))


@unittest.skipUnless(find_spec("PIL"), "requires Pillow")
class TextureTests(Pack):
    @staticmethod
    def encode(pic, fmt):
        buf = BytesIO()
        pic.save(buf, format=fmt)
        return buf.getvalue()

    def bmp(self, size):
        from PIL import Image
        pic = Image.new("P", size, 1)
        pic.putpalette([x for i in range(256) for x in (i, 255 - i, 0)])
        pic.putpixel((0, 0), 0)
        return self.encode(pic, "BMP")

    def test_short_palette_and_padding(self):
        bmp = bytearray(self.bmp((3, 2)))
        # Retain two real colors. The physical pixels include row padding.
        bmp = bmp[:62] + bmp[1078:] + b"\0\0"
        struct.pack_into("<I", bmp, 2, len(bmp))
        struct.pack_into("<I", bmp, 10, 62)
        struct.pack_into("<I", bmp, 46, 2)
        self.assertEqual(art.inspect_bmp(bmp), (3, 2))
        image = art.indexed_bmp(bytes(bmp))
        self.assertEqual(image.getpixel((0, 0)), 0)
        self.assertEqual(image.getpixel((0, 1)), 1)
        self.assertEqual(len(art.palette_table(bmp)), 1024)
        bmp[-1] = 42
        with self.assertRaises(ValueError):
            art.inspect_bmp(bmp)
        bmp[-1] = 0
        bmp[62] = 2
        with self.assertRaisesRegex(ValueError, "outside BMP palette"):
            art.inspect_bmp(bmp)

    def test_shared_cursor_and_mismatched_bounds(self):
        root = self.game / "Art"
        (root / "Common").mkdir(parents=True)
        (root / "Example").mkdir()
        (root / "Common/Cursor1.BMP").write_bytes(self.bmp((2, 2)))
        (root / "Example/Wire.bmp").write_bytes(self.bmp((8, 3)))
        masks, sources, boxes = art.foregrounds(self.game, "example", [
            ("cursor1.bmp", 2, 2, 3, 4), ("wire.bmp", 6, 4, 633, 476)])
        self.assertEqual(len(masks), 32)
        self.assertEqual(sorted(sources), ["common/cursor1.bmp", "wire.bmp"])
        self.assertEqual(boxes, [(633, 476, 7, 4)])
        pair = art.reserve(b"\xff" * art.SCENE_BYTES, boxes)
        self.assertEqual(pair.count(0), 7 * 4 * 4)
        self.assertEqual(pair[640 * 480 * 4], 255)

    def test_catalog_checks_dimensions(self):
        root = self.game / "Art/Example"
        root.mkdir(parents=True)
        (root / "B.bmp").write_bytes(self.bmp((640, 480)))
        (root / "C.bmp").write_bytes(self.bmp((4, 5)))
        (root / "D.bmp").write_bytes(self.bmp((3, 5)))
        common.EDITIONS["it"]["files"]["data/example.mib"] = "synthetic"
        positions = {k: {("b.bmp", 4, 5, 0, 0)} for k in ("c.bmp", "d.bmp")}
        with patch.object(catalog, "layer_catalog", return_value=(positions, {})):
            result = catalog.catalog(self.game, Path("probe"))
        self.assertEqual(result["counts"], {"scene": 1, "layer": 1})
        self.assertEqual(result["excluded"], {"layer dimensions disagree": 1})
        self.assertEqual(result["art"]["art/example/c.png"]["background"], "art/example/b.png")

    @unittest.skipUnless(find_spec("numpy"), "requires NumPy")
    def test_automatic_pages_keep_cutouts_and_atlas_edges(self):
        from PIL import Image
        import numpy as np

        src = np.full((128, 128), 10, dtype=np.uint8)
        src[:, 40:75] = 30
        src[:, 75:] = 200
        src[3:8, 38:46] = 0
        src[96, 5:7] = [15, 25]
        image = Image.frombytes("P", (128, 128), src.tobytes())
        image.putpalette([i for i in range(256) for _ in range(3)])
        raw = self.encode(image, "BMP")
        data = art.filtered_page(raw)
        self.assertEqual(data[54:1078], art.palette_table(raw))
        dst = np.asarray(art.indexed_bmp(data))
        self.assertEqual(dst.shape, (256, 256))
        self.assertEqual(set(np.unique(dst)), set(np.unique(src)))
        np.testing.assert_array_equal(dst == 0, (src == 0).repeat(2, axis=0).repeat(2, axis=1))
        np.testing.assert_array_equal(dst[60, 78:82], [10, 15, 25, 30])
        np.testing.assert_array_equal(dst[60, 148:152], [30, 30, 200, 200])
        self.assertEqual(dst[60, 0], 10)
        self.assertEqual(dst[60, -1], 200)
        self.assertEqual(data, art.filtered_page(raw))
        with self.assertRaises(ValueError):
            art.filtered_page(self.bmp((64, 128)))

    @unittest.skipUnless(find_spec("numpy"), "requires NumPy")
    def test_custom_page_wins_when_automatic_enabled(self):
        from PIL import Image

        folder = self.game / "Art/3D/Textures"
        custom = self.incoming / "art/3d/textures"
        folder.mkdir(parents=True)
        custom.mkdir(parents=True)
        for p in ("A", "b"):
            (folder / (p + ".BMP")).write_bytes(self.bmp((128, 128)))
        (folder / "other.bmp").write_bytes(self.bmp((16, 16)))
        incoming = Image.new("RGB", (256, 256), (128, 127, 0))
        incoming.save(custom / "a.png")
        only = art.build(self.game, None, self.top / "pages", auto_pages=True)
        self.assertEqual(len(only["entries"]), 2)
        meta = art.build(self.game, self.incoming, self.dest, auto_pages=True)
        self.assertEqual(len(list(play.verify_bank(self.game, "it", self.dest, "textures"))), 2)
        a, b = art.PAGES + "a.bmp", art.PAGES + "b.bmp"
        self.assertNotEqual(meta["entries"][a]["sha256"], only["entries"][a]["sha256"])
        self.assertEqual(meta["entries"][b], only["entries"][b])
        self.assertEqual(meta["entries"][b]["processing"], "filtered-2x")
        with self.assertRaises(ValueError):
            art.build(self.game, None, self.top / "absent")

    def test_page_quantization_and_binary_alpha(self):
        from PIL import Image
        original = self.bmp((128, 128))
        pic = Image.new("RGBA", (256, 256), (0, 255, 0, 255))
        pic.putpixel((7, 3), (255, 128, 1, 0))
        mode, data = art.artwork(art.PAGES + "sample.bmp", original, self.encode(pic, "PNG"))
        self.assertEqual(mode, "page")
        self.assertEqual(art.inspect_bmp(data), (256, 256))
        self.assertEqual(data[54:1078], original[54:1078])
        page = Image.open(BytesIO(data))
        self.assertEqual(page.getpixel((7, 3)), 0)
        self.assertNotEqual(page.getpixel((0, 0)), 0)
        pic.putpixel((0, 0), (0, 1, 2, 127))
        with self.assertRaisesRegex(ValueError, "partial alpha"):
            art.artwork(art.PAGES + "sample.bmp", original, self.encode(pic, "PNG"))
        with self.assertRaisesRegex(ValueError, "256x256"):
            art.artwork(art.PAGES + "sample.bmp", original, original)
        with self.assertRaises(ValueError):
            art.inspect_bmp(original + b"extra data")

    def test_backdrop_layer_and_foreground(self):
        from PIL import Image
        folder = self.game / "Art" / "Example"
        incoming = self.incoming / "Art" / "Example"
        folder.mkdir(parents=True)
        incoming.mkdir(parents=True)
        (folder / "Base.BMP").write_bytes(self.bmp((640, 480)))
        (folder / "Cel.BMP").write_bytes(self.bmp((4, 3)))
        (folder / "Mask.BMP").write_bytes(self.bmp((2, 2)))
        Image.new("RGB", (1280, 960), "#102030").save(incoming / "Base.png")
        Image.new("RGB", (8, 6), "#abcdef").save(incoming / "Cel.png")
        catalog = ({"cel.bmp": {("base.bmp", 4, 3, 12, 8)}},
                   {"base.bmp": {("mask.bmp", 2, 2, 29, 3)}})
        common.EDITIONS["it"]["files"]["data/example.mib"] = "synthetic"
        with patch.object(art, "layer_catalog", return_value=catalog):
            art.build(self.game, self.incoming, self.dest, Path("probe"))
        entries = list(play.verify_bank(self.game, "it", self.dest, "textures"))
        self.assertEqual(len(entries), 2)
        data = art.unpack_pair((self.dest / "art/example/cel.bmp.pair").read_bytes())
        first = 640 * 480 * 4
        self.assertEqual(data[first:first + 4], b"\x30\x20\x10\xff")
        start = first + 4 * (16 * 1280 + 24)
        self.assertEqual(data[start:start + 4], b"\xef\xcd\xab\xff")
        self.assertEqual(struct.unpack_from("<6I", data, art.SCENE_BYTES),
                         (29, 3, 2, 2, 0, 0xff01fe00))
        (folder / "Mask.BMP").write_bytes(self.bmp((3, 3)))
        with self.assertRaisesRegex(ValueError, "foreground"):
            list(play.verify_bank(self.game, "it", self.dest, "textures"))

    def test_compiler_never_completes_a_partial_pack(self):
        folder = self.game / "Art/3D/Textures"
        folder.mkdir(parents=True)
        incoming = self.incoming / "Art/3D/Textures"
        incoming.mkdir(parents=True)
        (folder / "X.BMP").write_bytes(self.bmp((128, 128)))
        (incoming / "X.BMP").write_bytes(self.bmp((256, 256)))
        (incoming / "X.png").write_bytes(b"bad")
        with self.assertRaisesRegex(ValueError, "duplicate replacement"):
            art.build(self.game, self.incoming, self.dest)
        self.assertFalse((self.dest / "pack.json").exists())


class ActionTests(unittest.TestCase):
    def test_input_pair_differs_only_by_the_up_press(self):
        idle, fire = action.schedule(False), action.schedule(True)
        self.assertEqual(idle.replace(b"#11.", b"11."), fire)
        self.assertEqual(replay.sha(idle), replay.ACTIONS["ny_idle"])
        self.assertEqual(replay.sha(fire), replay.ACTIONS["ny_fire"])
        self.assertTrue(set(replay.ACTIONS).isdisjoint(replay.SCRIPTS))

    def test_only_the_ammo_word_may_change(self):
        initial = [[20, 99, 12], [3, 40, 53]]
        self.assertEqual(action.check_ammo(initial, initial, False), 20)
        self.assertEqual(action.check_ammo(initial, [[19, 99, 12], initial[1]], True), 19)
        self.assertEqual(initial[0][0], 20)
        for other in (initial, [[19, 98, 12], initial[1]], [[19, 99, 12], [2, 40, 53]]):
            with self.assertRaisesRegex(ValueError, "weapon settings"):
                action.check_ammo(initial, other, True)

    def test_mixer_cursor_accounting(self):
        mix = "[openmib-mix] hz=44100 frames=1024 origin=1 blocks=943\n"
        cursor = "[openmib-cursor] samples=999 queries=56\n"
        self.assertEqual(replay.mixer(mix + cursor, 438151)["cursor_queries"], 56)
        for bad in (cursor, mix + cursor + cursor, mix + cursor.replace("999", "1000")):
            with self.assertRaises(ValueError):
                replay.mixer(bad, 438151)


if __name__ == "__main__":
    unittest.main()
