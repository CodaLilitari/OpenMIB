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
