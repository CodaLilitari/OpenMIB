"""No disc or installed game required. All records are synthetic."""
from pathlib import Path
import json
import struct
import subprocess
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import verify
import shot_evidence
import cross_load
import compare_replay
import demo_setup

PROBE = Path(sys.argv.pop(1)).resolve()


def header(kind="Level"):
    banner = f"\r\nGigawatt Studios\r\nMen in Black v1.00.37\r\n{kind} File\r\n\r\n\x1a\0"
    return banner.encode("ascii").ljust(125, b"-") + bytes([1, 0, 37])


def level(start=4002, count=2, first=2, repeat=False, ambiguous=False):
    raw = header() + b"UNIT"
    raw = raw.ljust(77136, b"\0") + struct.pack("<I", start)
    raw += struct.pack("<IBI", count, 42, 400)
    if ambiguous:
        raw += struct.pack("<BI", 42, 400)
    raw += b"unused" + struct.pack("<I", first)
    raw += struct.pack("<BIII", 44, 4001, 400, 1)
    raw += struct.pack("<BIII", 44, 4001 if repeat else 4002, 400, 5)
    raw += struct.pack("<BII", 42, 402, 1)
    return raw + struct.pack("<BIII", 44, 4021, 402, 7)


def run(raw):
    return subprocess.run([str(PROBE)], input=raw, capture_output=True, timeout=5)


def bitmap(rows, palette, top_down=False, pad=0):
    width = len(rows[0])
    height = len(rows)
    stride = (width + 3) & ~3
    pixels = b"".join(bytes(row) + bytes([pad]) * (stride - width)
                      for row in (rows if top_down else reversed(rows)))
    head = struct.pack("<2sIII", b"BM", 1078 + len(pixels), 0, 1078)
    dib = struct.pack("<IiiHHIIIIII", 40, width, -height if top_down else height, 1, 8,
                      0, len(pixels), 0, 0, 256, 0)
    return head + dib + b"".join(bytes(p) for p in palette).ljust(1024, b"\0") + pixels


class Bitmap(unittest.TestCase):
    palette = [(0, 0, 0, 0), (0, 0, 128, 0), (0, 255, 0, 0)]

    def compare(self, a, b):
        return verify.inspect_payload(PROBE, "bitmaps", a + b, "--bitmaps")

    def test_padding_orientation_and_reserved_byte(self):
        rows = [[2, 1, 2], [1, 0, 1]]
        a = bitmap(rows, self.palette)
        b = bitmap(rows, [(0, 0, 0, 255), *self.palette[1:]], True, 172)
        result = self.compare(a, b)
        self.assertEqual(result["same_rgb_same_index"], 6)
        for k in ("palette_differences", "rgb_differences", "index_differences"):
            self.assertEqual(result[k], 0)

    def test_all_four_pixel_cases(self):
        a = bitmap([[0, 1, 1, 2]], self.palette)
        b = bitmap([[0, 2, 1, 0]], [self.palette[0], self.palette[2], self.palette[1]])
        self.assertEqual(self.compare(a, b), {
            "width": 4, "height": 1, "palette_differences": 2,
            "index_differences": 2, "rgb_differences": 2,
            "same_rgb_same_index": 1, "same_rgb_new_index": 1,
            "new_rgb_same_index": 1, "new_rgb_new_index": 1})

    def test_malformed_or_incompatible_bitmap(self):
        a = bitmap([[0], [1]], self.palette)
        errors = [b"", a[:54], a[:-1], a + b"x", bitmap([[0, 1]], self.palette)]
        for offset, value in [(0, 0), (2, 0xffffffff), (10, 54), (14, 108), (18, 0),
                              (18, 0xffffffff), (22, 0x80000000), (26, 1), (30, 1),
                              (34, 13), (46, 16)]:
            errors.append(a[:offset] + struct.pack("<I", value) + a[offset + 4:])
        for b in errors:
            for pair in ((a, b), (b, a)):
                with self.assertRaisesRegex(ValueError, "bitmaps:"):
                    self.compare(*pair)


class Details(unittest.TestCase):
    prefix = struct.pack("<III", 4001, 400, 5)
    active = struct.pack("<10fB", 11, -22, 33, 2, -3, -4, 0, 1, 0, .625, 1)
    unset = struct.pack("<10fB", *([0] * 9), -1, 0)

    def details(self, data):
        return verify.inspect_payload(PROBE, "fixture", data, "--details")

    def test_mixed_alignment_and_windows(self):
        raw = level()
        offsets = (77160, 77173, 77195)
        for pos, camera in reversed(list(zip(offsets, (self.active, self.unset, self.active)))):
            raw = raw[:pos+12] + b"opaque!" + camera + b"trail" + raw[pos+12:]
        details = self.details(raw)
        idx = json.loads(run(raw).stdout)
        by_id = shot_evidence.validate(raw, idx, details)
        self.assertEqual([r["flags"] for r in details], [1, 5, 7])
        self.assertEqual(details[0]["camera"], 77160 + 19)
        self.assertEqual(details[1]["words"][-1], 0xbf800000)
        self.assertEqual(details[2]["words"][-1], 0x3f200000)
        self.assertEqual(shot_evidence.summarize(by_id)["explicit_cameras"], 2)
        self.assertEqual(shot_evidence.summarize(by_id)["brain_markers"], 2)
        with self.assertRaisesRegex(ValueError, "no supported camera"):
            self.details(raw.replace(self.unset, b"", 1))

    def test_standalone_and_bad_windows(self):
        data = header("Shot") + self.prefix
        row, = self.details(data + self.active)
        self.assertEqual((row["id"], row["prefix_end"], row["camera"], row["after"]),
                         (4001, 140, 140, 181))
        for bad in (header("Shot") + self.prefix[:11], data + self.active[:-1],
                    data + self.active[:-1] + b"\2", data + self.active + self.unset,
                    data + struct.pack("<I", 0x7f800000) + self.active[4:],
                    data + self.active[:36] + struct.pack("<fB", -1, 0),
                    data[:-4] + struct.pack("<I", 3) + self.active,
                    data[:-8] + struct.pack("<II", 401, 1) + self.unset):
            with self.assertRaises(ValueError):
                self.details(bad)

    def test_script_fields(self):
        data = header("Shot") + self.prefix + self.active
        idx, records = json.loads(run(data).stdout), self.details(data)
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "unit.sht"
            source = ("firstPerson # test\n# nobackplane\nbrain test\n"
                      "camera Example 11 -22 33 2 -3 -4 .625\n")
            path.write_text(source)
            self.assertIn(4001, shot_evidence.validate(data, idx, records, {4001: path}))
            for old, new in [("# no", "no"), (".625", ".68"), ("brain", "#brain"),
                             ("camera", "camera duplicate\ncamera"), (".625", "missing")]:
                path.write_text(source.replace(old, new))
                with self.assertRaises(ValueError):
                    shot_evidence.validate(data, idx, records, {4001: path})

    def test_body_trace_and_downgrade(self):
        data = header("Shot") + self.prefix + self.active + b"more"
        row, = self.details(data)
        row["limit"] = len(data)
        words = "".join(f"{u:08x}" for u in row["words"])
        body = ("[openmib] body id=4001 parent=400 flags=5 prefix_end=140 "
                f"camera=140 words={words} tail=1 after=181 end=185")
        log = "\n".join(("[mib-host] Bound IATs: dispatch=8941",
                         r"[mib-host] Booting C:\MiB.exe (0x00445390)",
                         "[script] +1.00s click (140, 82)", r'[io] READ  "C:\DATA\UNIT.mib"',
                         "[openmib] shot id=4001 offset=128", body,
                         "[mib-host] Script completed after 3s"))

        def compare(text):
            return verify.compare_trace(text, "retail-en-1.00", {"unit": [("shot", 4001, 128)]},
                                        ["unit"], [], {"unit": {4001: row}}, True)

        self.assertEqual(compare(log)["verified_bodies"], 1)
        for old, new in [(body, ""), (body, body + "\n" + body), ("parent=400", "parent=401"),
                         ("flags=5", "flags=1"), ("prefix_end=140", "prefix_end=141"),
                         ("camera=140", "camera=152"), (words, "0" * 80),
                         ("after=181", "after=180"), ("end=185", "end=186"), ("tail=1", "tail=0")]:
            with self.assertRaises(ValueError):
                compare(log.replace(old, new))

    def test_copy_receipts(self):
        line = "[openmib-copy] summary mode=shadow calls=7 copied=7 bytes=15 fallback=0 mismatches=0"
        self.assertEqual(shot_evidence.copy_report(line, "shadow")["calls"], 7)
        self.assertIsNone(shot_evidence.copy_report(""))
        for text in ("", line + "\n" + line, line.replace("=7", "=0"),
                     line.replace("shadow", "native"), line.replace("fallback=0", "fallback=1"),
                     line.replace("copied=7", "copied=6"), line.replace("mismatches=0", "mismatches=1")):
            with self.assertRaises(ValueError):
                shot_evidence.copy_report(text, "shadow")


class Installer(unittest.TestCase):
    def test_metadata_join_does_not_depend_on_basename(self):
        layout = {100: ("A.BIN", 16, 8, 1), 140: ("B.BIN", 28, 8, 2)}
        target = b"%MAINDIR%\\Folder\\renamed.bin\0"

        def match(start=20, end=60, day=8, stamp=1, size=16):
            data = struct.pack("<IIHHI", start, end, day, stamp, size) + bytes(24) + target
            return demo_setup.match(data, layout, 80, 200)

        row = match()["A.BIN"]
        self.assertEqual(row["target"], target[:-1].decode("ascii"))
        self.assertEqual((row["member_offset"], row["next_offset"]), (100, 140))
        for bad in (match(start=21), match(end=61), match(day=3), match(stamp=4), match(size=12)):
            self.assertFalse(bad)

    def test_setup_guards(self):
        with self.assertRaises(ValueError):
            demo_setup.decode(bytes(demo_setup.END - demo_setup.BEGIN))
        with self.assertRaises(ValueError):
            demo_setup.directory(bytes(demo_setup.LENGTH - demo_setup.DIRECTORY))
        self.assertFalse(demo_setup.match(b"%MAINDIR%\\TooEarly\0", {}, 0, 9))


class Reload(unittest.TestCase):
    LOG = r"""[mib-host] Bound IATs: dummy dispatch=8941
[mib-host] Booting C:\MiB.exe (0x00445390)
[script] +2.28s click (496, 80)
[io] READ  "C:\SAVES\Save0000.MiB"
[snap] load_preview -> preview.ppm
[script] +3.68s click (496, 80)
[io] READ  "C:\SAVES\Save0000.MiB"
[snap] after_load -> game.ppm (colors=159, t=14s)
[script] +11.80s keydown UP (0x26)
[snap] after_load_walk -> walk.ppm (colors=183, t=16s)
[mib-host] Script completed after 16s
"""
    REPORT = ("[openmib-copy] summary mode=native calls=4 copied=4 bytes=7 "
              "fallback=0 mismatches=0\n")

    def test_reload_checks(self):
        self.assertIsNone(cross_load.check_log(self.LOG, None, "en"))
        self.assertEqual(cross_load.check_log(self.LOG + self.REPORT, "native", "en")["calls"], 4)
        for bad in (self.LOG.replace("8941", "8948"), self.LOG.replace("3.68s click", "3.68s skip"),
                    self.LOG.replace("keydown UP", "keydown W"), self.LOG.replace("159", "15"),
                    self.LOG.replace("READ", "WRITE"), self.LOG + self.REPORT,
                    self.LOG + '[io] READ  "C:\\DATA\\NEWYORK.MIB"\n',
                    self.LOG + '[io] READ  "C:\\DATA\\ARCTIC.MIB"\n',
                    self.LOG + '[io] WRITE  "C:\\SAVES\\Save0000.MiB"\n',
                    self.LOG.rsplit('[io] READ', 1)[0] + '[snap]' + self.LOG.split('[snap]', 2)[2]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                cross_load.check_log(bad, None, "en")
        with self.assertRaises(ValueError):
            cross_load.check_log(self.LOG, "native", "en")

    def test_capture_pixels(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp) / "a.ppm", Path(tmp) / "b.ppm"
            data = b"P6\n640 480\n255\n" + bytes(640 * 480 * 3)
            a.write_bytes(data)
            b.write_bytes(data[:-4] + b"\1\2\3\4")
            self.assertEqual(cross_load.changed_pixels(a, b), 2)
            b.write_bytes(data[:-1])
            with self.assertRaises(ValueError):
                cross_load.changed_pixels(a, b)

    def test_save_provenance(self):
        reads = "".join(f'[io] READ  "C:\\DATA\\{name}"\n'
                        for name in ("NEWYORK.mib", "Arctic.MiB", "AGENTK.bin"))
        text = self.LOG + reads + '[io] WRITE "C:\\SAVES\\Save0000.MiB"\n'
        self.assertIsNone(cross_load.check_save(text, None, "en"))
        for key in ("Arctic", "AGENTK", "WRITE"):
            with self.assertRaises(ValueError):
                cross_load.check_save(text.replace(key, "other"), None, "en")

    def test_fixed_receipt(self):
        text = "[openmib-clock] step_us=50 samples=7 order=0123456789abcdef ticks=3 seeded=1\n"
        self.assertEqual(compare_replay.clock(text)["samples"], 7)
        for bad in ("", text + text, text.replace("50", "11"), text.replace("ticks=3", "ticks=8"),
                    text.replace("seeded=1", "seeded=0")):
            with self.assertRaises(ValueError):
                compare_replay.clock(bad)
        left = {"frames": {"a": "abc"}, "clock": {"ticks": 3}, "reader": 1, "inputs": 1,
                "copy": {"calls": 4, "bytes": 7, "mode": "shadow"}}
        right = {**left, "copy": {**left["copy"], "mode": "native"}, "clock": {"ticks": 2}}
        pair = compare_replay.comparison(left, right)
        self.assertFalse(pair["same_clock_diagnostic"])
        self.assertFalse(pair["different_images"])
        right["frames"] = {"a": "xyz"}
        self.assertEqual(compare_replay.comparison(left, right)["different_images"], ["a"])
        with self.assertRaises(ValueError):
            compare_replay.comparison(left, {**right, "frames": {"b": "abc"}})


class Native(unittest.TestCase):
    def test_all_nonlevel_headers(self):
        for kind in ("Game Manager", "Player", "Weapon", "Item"):
            result = run(header(kind) + b"X")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout), {"kind": kind, "version": "1.00.37"})

    def test_demo_versions(self):
        def older(data, patch):
            banner = data[:127].replace(b"in Black v1.00.37", f"In Black v1.00.{patch}".encode())
            return banner + bytes([patch]) + data[128:]
        demo = older(level(), 26)
        result = json.loads(run(demo).stdout)
        self.assertEqual(result["version"], "1.00.26")
        self.assertEqual(result["start"], 4002)
        player = older(header("Player") + b"x", 22)
        self.assertEqual(json.loads(run(player).stdout)["version"], "1.00.22")
        for invalid in (older(level(), 22), older(header("Item") + b"x", 26),
                        demo.replace(b"In Black", b"in Black"), demo[:127] + b"\x25" + demo[128:]):
            self.reject(invalid)

    def test_standalone_id(self):
        data = header("Shot") + struct.pack("<I", 0x12345678)
        self.assertEqual(json.loads(run(data).stdout),
                         {"kind": "Shot", "version": "1.00.37", "id": 0x12345678, "offset": 128})
        for n in range(1, 5):
            self.reject(data[:-n])

    def test_two_scene_level(self):
        result = run(level())
        self.assertEqual(result.returncode, 0, result.stderr)
        idx = json.loads(result.stdout)
        self.assertEqual(idx["level"], "UNIT")
        self.assertEqual(idx["scenes"][0]["offset"], 77144)
        self.assertEqual(verify.structure(idx),
                         {"start": 4002, "scenes": [[400, [4001, 4002]], [402, [4021]]]})
        self.assertEqual(verify.events(idx), [
            ("scene", 400, 77145), ("shot", 4001, 77160), ("shot", 4002, 77173),
            ("scene", 402, 77186), ("shot", 4021, 77195)])

    def reject(self, data):
        result = run(data)
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertTrue(result.stderr)
        self.assertFalse(result.stdout)

    def test_bad_headers_and_truncation(self):
        for data in (b"", header("Player"), header("Other") + b"x",
                     level()[:77137], level()[:-1], level().replace(b"UNIT", b"uniT"),
                     level().replace(b"1.00.37", b"1.00.38"), level()[:127] + b"\x00X"):
            self.reject(data)

    def test_counts(self):
        for data in (level(count=1), level(first=1), level(first=0),
                     level(first=513), level(first=3)):
            self.reject(data)

    def test_ambiguous_and_missing_records(self):
        for data in (level(start=4012), level(repeat=True), level(ambiguous=True),
                     level()[:-4] + struct.pack("<I", 3),
                     level().replace(struct.pack("<BI", 42, 402), b"\0" * 5)):
            self.reject(data)


class Reference(unittest.TestCase):
    def test_alias_and_comments(self):
        with tempfile.TemporaryDirectory() as tmp:
            files = {}
            for idx, (key, text) in enumerate([
                ("data/gallery.lvl", "StartShot 4021\nscene 402.scn # note\n"),
                ("data/gallery/402.scn", "Scene 402\n#shot 4022.sht\nshot Data\\HQ\\4021.SHT"),
                ("data/gallery/4021.sht", "shot 4021")]):
                p = Path(tmp) / str(idx)
                p.write_text(text, encoding="ascii")
                files[key] = p
            repairs = []
            self.assertEqual(verify.source_index(files, "gallery", repairs),
                             {"start": 4021, "scenes": [[402, [4021]]]})
            self.assertEqual(repairs, [["data/hq/4021.sht", "data/gallery/4021.sht"]])
            with self.assertRaises(ValueError):
                verify.resolve(files, "gallery", "data/other/4021.sht", ".sht", [])

    def test_duplicate_names(self):
        with self.assertRaises(ValueError):
            verify.bind({"mib.exe": None}, "MiB.exe", None)

    def test_edition_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "Data").mkdir()
            (root / "MiB.exe").write_bytes(b"synthetic")
            with self.assertRaisesRegex(ValueError, "unrecognized root"):
                verify.verify(root, PROBE)

    def test_selective_demo_read(self):
        sample = b"synthetic"
        pins = {"UNIT": {"size": len(sample), "sha256": verify.digest(sample)}}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            package = root / "test.zip"
            with zipfile.ZipFile(package, "w") as archive:
                archive.writestr("unit", sample)
                archive.writestr("unused", b"ignored")
            self.assertEqual(verify.demo_members(package, pins), {"UNIT": sample})
            self.assertFalse((root / "unused").exists())
            with zipfile.ZipFile(package, "a") as archive:
                archive.writestr("UNIT", sample)
            with self.assertRaisesRegex(ValueError, "ambiguous"):
                verify.demo_members(package, pins)
            (root / "unit").write_bytes(sample)
            self.assertEqual(verify.demo_members(root, pins), {"UNIT": sample})
            (root / "unit").write_bytes(sample[::-1])
            with self.assertRaisesRegex(ValueError, "wrong demo hash"):
                verify.demo_members(root, pins)

    def test_trace_guards(self):
        startup = [("shot", i, 128) for i in (81, 82, 83)]
        expected = {"unit": [("scene", 400, 77145), ("shot", 4001, 77160), ("shot", 4002, 77173)]}
        log = "\n".join([
            "[mib-host] Bound IATs: dispatch=8941",
            r"[mib-host] Booting C:\MiB.exe (0x00445390)",
            *(f"[openmib] shot id={i} offset=128" for _, i, _ in startup),
            "[script] +1.00s click (140, 82)", r'[io] READ  "C:\DATA\UNIT.MiB"',
            "[openmib] scene id=400 offset=77145", "[openmib] shot id=4001 offset=77160",
            "[openmib] shot id=4002 offset=77173",
            "[mib-host] Script completed after 3s"
        ])
        def compare(text):
            return verify.compare_trace(text, "retail-en-1.00", expected, ["unit"], startup)
        self.assertEqual(compare(log)["level_reader_calls"], 3)
        for broken in (log.replace("Script completed", "Watchdog timeout"),
                       log.replace("click", "move"), log.replace("8941", "8948"),
                       log.replace("[openmib] scene", "[openmib] shot"),
                       log.replace("id=4001", "id=4002"), log.replace("77160", "77159"),
                       log.replace("77160", "-1"), log.replace("id=82", "id=81"),
                       log.replace(" id=4001 offset=77160", ""),
                       log.replace("4001", "swap").replace("4002", "4001").replace("swap", "4002"),
                       log.replace("UNIT.MiB", "WRONG.MiB"), log + "\n[openmib] shot"):
            with self.assertRaises(ValueError):
                compare(broken)


if __name__ == "__main__":
    unittest.main(verbosity=2)
