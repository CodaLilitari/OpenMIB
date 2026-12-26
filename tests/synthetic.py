"""No disc or installed game required. All records are synthetic."""
from pathlib import Path
import json
import struct
import subprocess
import sys
import tempfile
import unittest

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


class Native(unittest.TestCase):
    def test_all_nonlevel_headers(self):
        for kind in ("Game Manager", "Player", "Shot", "Weapon", "Item"):
            result = run(header(kind) + b"X")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout), {"kind": kind})

    def test_two_scene_level(self):
        result = run(level())
        self.assertEqual(result.returncode, 0, result.stderr)
        idx = json.loads(result.stdout)
        self.assertEqual(idx["level"], "UNIT")
        self.assertEqual(idx["scenes"][0]["offset"], 77144)
        self.assertEqual(verify.structure(idx),
                         {"start": 4002, "scenes": [[400, [4001, 4002]], [402, [4021]]]})
        self.assertEqual(verify.events(idx), "SssSs")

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

    def test_trace_guards(self):
        log = "\n".join([
            "[mib-host] Bound IATs: dispatch=8941",
            r"[mib-host] Booting C:\MiB.exe (0x00445390)",
            *["[openmib] shot"] * 3, "[script] +1.00s click (140, 82)",
            r'[io] READ  "C:\DATA\UNIT.MiB"', "[openmib] scene", "[openmib] shot",
            "[mib-host] Script completed after 3s"
        ])
        def compare(text):
            return verify.compare_trace(text, "retail-en-1.00", {"unit": "Ss"}, ["unit"])
        self.assertEqual(compare(log)["level_reader_calls"], 2)
        for broken in (log.replace("Script completed", "Watchdog timeout"),
                       log.replace("click", "move"), log.replace("8941", "8948"),
                       log.replace("[openmib] scene", "[openmib] shot"),
                       log.replace("UNIT.MiB", "WRONG.MiB"), log + "\n[openmib] shot"):
            with self.assertRaises(ValueError):
                compare(broken)


if __name__ == "__main__":
    unittest.main(verbosity=2)
