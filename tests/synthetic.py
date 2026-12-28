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
import file_evidence
import file_trace
import item_evidence
import player_evidence
import save_evidence
import shot_evidence
import layout_evidence
import prefix_evidence
import scene_evidence
import cross_load
import compare_replay
import demo_setup
import disc_evidence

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

    def test_typed_receipts(self):
        def receipt(mode, calls, size):
            return (f"[openmib-copy] summary mode={mode} calls={calls} copied={calls} bytes={size} "
                    "fallback=0 mismatches=0\n[openmib-icon] start=100\n[openmib-weapon] start=20\n"
                    f"[openmib-fields] summary mode={mode} icons=6 weapons=8 bytes=87 fallback=0 mismatches=0")

        a = receipt("shadow", 20, 100)
        b = receipt("native", 6, 13)
        left = {"frames": {"a": "x"}, "clock": {"ticks": 3}, "reader": 1, "inputs": 1,
                "copy": shot_evidence.copy_report(a)}
        right = {**left, "copy": shot_evidence.copy_report(b)}
        self.assertEqual(right["copy"]["calls"], 6)
        self.assertEqual(right["copy"]["transfers"], {"calls": 20, "bytes": 100})
        self.assertTrue(compare_replay.comparison(left, right)["same_copy_totals"])
        for bad in (receipt("native", 7, 13), receipt("native", 6, 14),
                    receipt("native", 20, 100).split("[openmib-fields]")[0]):
            self.assertFalse(compare_replay.comparison(
                left, {**right, "copy": shot_evidence.copy_report(bad)})["same_copy_totals"])
        for log in (a.replace("icons=6", "icons=5"), b.replace("weapons=8", "weapons=0"),
                    a.replace("bytes=87", "bytes=88"), b.replace("mode=native", "mode=shadow", 1),
                    a.replace("icon]", "other]"), b.replace("weapon]", "other]"),
                    a + "\n[openmib-fields] mismatch", b.replace("fallback=0", "fallback=1"),
                    a.replace("mismatches=0", "mismatches=1"), b[b.index("[openmib-icon]"):],
                    receipt("shadow", 13, 100), receipt("shadow", 14, 86)):
            with self.assertRaises(ValueError):
                shot_evidence.copy_report(log)


def words(*values):
    return struct.pack(f"<{len(values)}I", *values)


def code(*commands):
    return bytes(32) + words(1, len(commands)) + b"".join(commands)


class Layout(unittest.TestCase):
    pre = header("Shot") + Details.prefix
    empty = code() * 2 + words(0, 0, 0)
    msg = words(12) + bytes(81)
    cel = b"\x27" + bytes(29)
    frame = b"\x28" + bytes(37) + b"\1" + code(msg) + bytes(2)
    anim = b"\x26" + bytes(16) + words(1) + frame + bytes(5)
    obj = words(7, 1) + cel + words(1) + anim + bytes(5)
    control = b"\x07" + bytes(40) + words(1) + b"\x29" + obj + bytes(20)
    trigger = b"\x22" + bytes(136) + words(1) + bytes(48) + code(msg) + bytes(12)
    brain = words(0) + b"\1" + obj + words(1) + control + words(0, 1) + b"\x1c" + bytes(50)

    def layout(self, data):
        return verify.inspect_payload(PROBE, "fixture", data, "--layout")

    def test_empty_and_decoy(self):
        data = self.pre + self.empty + Details.unset + b"other" + Details.active
        row, = self.layout(data)
        self.assertEqual((row["exit_start"], row["trigger_start"], row["object_starts"],
                          row["camera"], row["end"]), (180, 220, [224, 228], 232, 273))
        self.assertEqual(row["ranges"], [["Script", 140, 180], ["Script", 180, 220]])
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            verify.inspect_payload(PROBE, "fixture", data, "--details")

    def test_nested_and_trailing(self):
        body = code(words(7, 27, 1, 0, 2) + bytes(33)) + code() + words(1) + self.trigger
        body += words(1) + self.obj + words(0)
        raw = self.pre + body + Details.active + self.brain
        r, = self.layout(raw)
        self.assertEqual(r["end"], len(raw))
        self.assertEqual(r["camera"], len(self.pre + body))
        self.assertEqual(r["exit_start"], 233)
        self.assertEqual(r["ranges"][0], ["Command", 180, 233])
        self.assertEqual(r["ranges"][-1], ["Brain", r["after"], len(raw)])
        self.assertEqual(sum(t == "Script" for t, a, b in r["ranges"]), 6)
        self.assertTrue(all(140 <= a < b <= r["end"] for t, a, b in r["ranges"]))
        for pos in (0, 141, r["camera"]-2, r["after"]-1, len(raw)-1):
            with self.assertRaises(ValueError):
                self.layout(raw[:pos])

    def test_structural_rejections(self):
        for invalid in (code(words(999)), code(words(2, 3, 999)), code(words(7, 12345)),
                        code(words(2) + words(17)*45 + words(1, 0)*46),
                        bytes(32) + words(0, 0), bytes(32) + words(1, 0xffffffff)):
            with self.assertRaises(ValueError):
                self.layout(self.pre + invalid + code() + words(0, 0, 0) + Details.unset)
        for part in (words(1, 0), words(0xffffffff), words(0, 1) + self.obj.replace(
                self.anim, b"\x00" + self.anim[1:]) + words(0), words(0, 0, 0) + b"\x01"):
            with self.assertRaises(ValueError):
                self.layout(self.pre + code() * 2 + part + Details.unset)
        with self.assertRaises(ValueError):
            self.layout(self.pre + self.empty + Details.active + self.brain[:-1])

    def test_fail_before_emitting_any_shot(self):
        raw = level()
        for pos in (77173, 77160):
            raw = raw[:pos+12] + self.empty + Details.unset + raw[pos+12:]
        res = subprocess.run([PROBE, "--layout"], input=raw, capture_output=True, timeout=5)
        self.assertEqual((res.returncode, res.stdout), (1, b""))
        self.assertIn(b"ID at byte", res.stderr)

    def test_other_command_forms(self):
        binary = words(1, 7, 1, 8)
        commands = [words(2, 3, 12) + binary, words(5), words(4), words(6),
                    words(8, 12) + binary, words(9), words(10), words(13) + bytes(34),
                    words(29) + bytes(272), words(30) + bytes(16) + words(5) + bytes(33),
                    words(36) + bytes(256), words(37, 1, 1)]
        raw = self.pre + code(*commands) + code() + words(0, 0, 0) + Details.unset
        r, = self.layout(raw)
        self.assertEqual([raw[a:b] for t, a, b in r["ranges"] if t == "Command"], commands)

    def test_compare_independent_ranges(self):
        data = self.pre + self.empty + Details.unset
        idx = json.loads(run(data).stdout)
        rows = self.layout(data)
        scanned = verify.inspect_payload(PROBE, "scan", data, "--details")
        checked = layout_evidence.check(data, idx, rows, scanned)
        row = checked[4001]
        self.assertEqual(layout_evidence.summary(checked)["observed_kinds_total"], 2)
        line = "[openmib] range id=4001 kind=Script start=140 end=180"
        second = "[openmib] range id=4001 kind=Script start=180 end=220"
        bits = "".join(f"{u:08x}" for u in row["words"])
        body = ("[openmib] body id=4001 parent=400 flags=5 prefix_end=140 "
                f"camera=232 words={bits} tail=0 after=273 end=273")
        log = "\n".join(("[mib-host] Bound IATs: dispatch=8941",
                         r"[mib-host] Booting C:\MiB.exe (0x00445390)",
                         "[script] +1.00s click (140, 82)", r'[io] READ  "C:\DATA\UNIT.mib"',
                         "[openmib] shot id=4001 offset=128", line, second, body,
                         "[mib-host] Script completed after 3s"))

        def compare(text):
            return verify.compare_trace(text, "retail-en-1.00", {"unit": [("shot", 4001, 128)]},
                                        ["unit"], [], {"unit": checked}, require_ranges=True)

        self.assertEqual(compare(log)["verified_ranges"], 2)
        for old, new in ((line, ""), (line, second), (line, line + "\n" + line),
                         (line + "\n" + second, ""), (second, second.replace("4001", "4002")),
                         ("kind=Script", "kind=Cel2D"), ("end=180", "end=179"), ("end=273", "end=272")):
            with self.assertRaises(ValueError):
                compare(log.replace(old, new))
        for key, value in (("camera", 231), ("trigger_start", 219), ("object_starts", [225, 228]),
                           ("ranges", []), ("end", 274)):
            with self.assertRaises(ValueError):
                layout_evidence.check(data, idx, [{**rows[0], key: value}], scanned)

    def test_return_offset_inside_window(self):
        data = self.pre + self.empty + Details.active + self.brain
        row, = self.layout(data)
        row["limit"] = len(data) + 4
        bits = "".join(f"{u:08x}" for u in row["words"])
        body = ("[openmib] body id=4001 parent=400 flags=5 prefix_end=140 "
                f"camera=232 words={bits} tail=1 after=273 end=")
        shot_evidence.check_body(body + str(len(data)), row)
        with self.assertRaisesRegex(ValueError, "return position"):
            shot_evidence.check_body(body + str(len(data)+1), row)

    def test_trigger_prediction(self):
        raw = self.pre + code() * 2 + words(1) + self.trigger + words(0, 0) + Details.unset
        row, = self.layout(raw)
        a, b = layout_evidence.parts(row, "Trigger")[0]
        data = bytearray(raw)
        data[a:a+4] = b"UNIT"
        data[a+36:a+84] = struct.pack("<12f", *range(12))
        text = ("# trigger Ignored\ntrigger Unit {\nSetPoint 0 42 42 42\n"
                "setpoint 0 0 1 2\nsetpoint 2 6 7 8\nsetpoint 3 9 10 11\n"
                "setpoint 1 3 4 5 # comment\n}\ntrigger extra\n")
        with tempfile.TemporaryDirectory() as root:
            path = Path(root, "unit.sht")
            path.write_text(text)
            self.assertEqual(layout_evidence.compare_triggers(data, {4001: row}, {4001: path}),
                             (1, [[4001, 9, "EXTRA"]], [[4001, 4, 0]]))
            for old, new in (("Unit", "Other"), ("0 1 2", "0 1 -2"),
                             ("setpoint 2", "# setpoint 2"), ("setpoint 2", "setpoint 7")):
                path.write_text(text.replace(old, new))
                with self.assertRaises(ValueError):
                    layout_evidence.compare_triggers(data, {4001: row}, {4001: path})


class Sequential(unittest.TestCase):
    item_tail = bytes(34)
    effect = bytes(4622) + b"\x14" + bytes(37)

    def walk(self, raw):
        return verify.inspect_payload(PROBE, "stream", raw, "--walk")

    def player(self, embedded=False):
        shot = b"\1" + words(4001) if embedded else b"\0"
        return (b"PLAYER".ljust(196, b"\0") + shot + self.effect[197:] + bytes(84 + 104 + 46))

    def level(self, swap=False):
        # Use a small player, different counts and an extra movie. No retail
        # offset other than the fixed prefix will locate the first scene.
        head = header() + b"UNIT".ljust(10, b"\0") + bytes(76800)
        head += b"\x18" + self.player(True)
        head += words(1) + b"#GLOBAL".ljust(33, b"\0") + words(9)
        head += words(0, 1) + b"\x19" + bytes(71) + bytes(21)
        head += b"UNIT".ljust(32, b"\0") + b"UNIT.PAL".ljust(978, b"\0")
        head += words(1) + b"#FLAG".ljust(33, b"\0") + words(7)
        head += words(1) + b"\x1b" + code(words(34) + bytes(32)) + words(0)
        head += words(1) + b"\x1c" + bytes(50) + b"\x29" + Layout.obj
        head += words(1) + b"\x19" + bytes(71) + words(0, 0)
        tail = Scenes().data(swap)[77140:].replace(b"opaque", words(0, 3) + bytes(19))
        return head + tail

    def manager(self):
        return (header("Game Manager") + bytes(2) + words(1) + b"\x15" + bytes(62) +
                words(1) + b"\x0a" + bytes(57) + words(0) + (b"\x29" + Layout.obj) * 2 +
                bytes(996) + (b"\x16" + self.effect) * 5 + b"\0")

    def save(self, short=2, fx=1, last=1):
        raw = self.level()
        p = self.walk(raw)["tables"]["palette"] - 21
        head = (b"\r\nGigawatt Studios\r\nMen in Black v1.00\r\nSave Game File\r\n\r\n\x1a\0"
                .ljust(125, b"-") + bytes([1, 0, 0]))
        mgr = words(short) + b"\x1f\0" * short
        for n in (fx, last):
            mgr += words(n) + (b"\x1d" + bytes(54)) * n
        return head + b"PRIVATE\0\0\0" + raw[138:p] + mgr + b"UNIT".ljust(9, b"\0") + raw[p+21:]

    def test_save_boundaries(self):
        for counts in [(2, 1, 1), (0, 0, 0), (5, 2, 0)]:
            raw = self.save(*counts)
            row = self.walk(raw)
            self.assertNotIn("PRIVATE", json.dumps(row))
            idx = row["index"]
            self.assertEqual((idx["kind"], idx["version"], idx["level"]), ("Save Game", "1.00", "UNIT"))
            self.assertNotEqual(run(raw).returncode, 0)
            end = row["tables"]["palette"] - 9
            self.assertEqual(layout_evidence.parts(row, "Game"), [(76938, len(raw))])
            n = 12 + 2*counts[0] + 55*sum(counts[1:])
            self.assertEqual(layout_evidence.parts(row, "SoundMgr"), [(end-n, end)])

    def test_populated_sound_slots(self):
        base = self.save(0, 1, 0)
        p, end = layout_evidence.parts(self.walk(base), "SoundMgr")[0]
        # The extended form has 12 transfers after the flag. Include
        # misleading markers in each payload to catch delimiter scans.
        body = bytes([31, 0, 29, 1]) * 26 + bytes(2)
        slot = b"\x1f\x01" + body
        for forms in ((slot,), (slot, b"\x1f\0"), (b"\x1f\0", slot, slot)):
            data = base[:p] + words(len(forms)) + b"".join(forms) + base[p+4:]
            row, info = save_evidence.inspect(PROBE, data)
            used = sum(len(f) for f in forms)
            self.assertEqual(info["sound_manager"], [p, end+used])
            self.assertEqual(info["lists"][0], {
                "records": len(forms), "width": 108 if len(forms) == forms.count(slot) else None,
                "extended": forms.count(slot), "bytes": used, "sha256": verify.digest(b"".join(forms))})
            self.assertEqual(info["lists"][1]["records"], 1)
            self.assertEqual(row["tables"]["palette"], end+used+9)
            pos, expected = p+4, []
            for form in forms:
                if form == slot:
                    expected.append((pos+2, pos+38))
                pos += len(form)
            self.assertEqual(layout_evidence.parts(row, "Sound", p, end+used), expected)
        for bad in [b"\x1f\x02"+body, b"\x1e\x01"+body, slot[:-1], b"\x1f\x01", b"\x1f"]:
            part = words(1) + bad + base[p+4:end]
            with self.assertRaises(ValueError):
                self.walk(base[:p] + part + base[end:])
            with self.assertRaises(ValueError):
                save_evidence.audio_lists(part, 0, len(part))
        for n in (1, 2, 32, 98, 107):
            with self.assertRaises(ValueError):
                self.walk(base[:p] + words(1) + slot[:n])

    def test_save_rejects_unsupported_framing(self):
        raw = self.save()
        p = self.walk(self.level())["tables"]["palette"] - 21
        for pos in (35, 65, 127, p, p+4, p+5, p+8, p+12, p+67, p+71, p+126, p+135, -1):
            damaged = bytearray(raw)
            damaged[pos] ^= 0x80
            with self.assertRaises(ValueError, msg=str(pos)):
                self.walk(damaged)
        for end in (p, p+4, p+12, p+66, p+71, p+125, p+134, p+135, len(raw)-1):
            with self.assertRaises(ValueError, msg=str(end)):
                self.walk(raw[:end])

    def test_forward_ranges_and_manifest(self):
        data = bytearray(self.level())
        idx = json.loads(run(data).stdout)
        row = verify.inspect_file(PROBE, "fixture", data, idx)
        t = row["tables"]
        self.assertEqual(file_evidence.describe_level(data, row)["initial_values"]["FLAG"]["value"], 7)
        self.assertEqual(file_evidence.summary({"level": row})["records"]["Movie"], 2)
        sound, movie = t["sounds"]+4, t["intro"]+4
        data[sound+1:sound+51] = (b"STEP".ljust(32, b"\0") + struct.pack("<i", -77) +
                                  b"T.WAV".ljust(13, b"\0") + b"\1")
        data[movie+1:movie+72] = (b"START".ljust(32, b"\0") + b"UNIT.AVI".ljust(30, b"\0") +
                                  b"TEST".ljust(9, b"\0"))
        text = ("palette unit.pal\nvariables\n{\nflag 7 # comment\n}\n"
                "sounds\n{\neffects:\nstep t.wav -77 loop\n}\nintromovie test start unit.avi\n")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "unit.lvl")
            path.write_text(text)
            result = file_evidence.source_check(data, row, path)
            self.assertEqual(result, {"variables": 1, "sounds": 1, "movies": 1, "numeric_exceptions": []})
            for old, new in [("flag 7", "flag 9"), ("unit.pal", "test.pal"), (" loop", ""),
                             ("step ", "other "), ("unit.avi", "other.avi"), ("test start", "x start")]:
                path.write_text(text.replace(old, new))
                with self.assertRaises(ValueError, msg=old):
                    file_evidence.source_check(data, row, path)
            path.write_text(text.replace("-77", "-100"))
            self.assertEqual(file_evidence.source_check(data, row, path)["numeric_exceptions"],
                             [["UNIT", "STEP", -100, -77]])
        row["ranges"][-1][2] -= 1
        with self.assertRaises(ValueError):
            file_evidence.check(data, idx, row)

    def test_save_difference_keeps_exact_failure(self):
        raw = self.save()
        row, original = save_evidence.inspect(PROBE, raw)
        _, other = save_evidence.inspect(PROBE, self.save(3, 0, 1))
        difference = save_evidence.differences(original, other)
        self.assertFalse(difference["equal"])
        self.assertTrue(difference["only_sound_manager_differs"])
        self.assertEqual(difference["changed_lists"], [0, 1])
        changed = bytearray(raw)
        changed[132] ^= 4
        _, title = save_evidence.inspect(PROBE, changed)
        self.assertFalse(save_evidence.differences(original, title)["same_outside_manager"])
        self.assertTrue(save_evidence.differences(original, original)["equal"])
        a, b = original["sound_manager"]
        for mutated in (raw[a:b-1], raw[a:b+1], words(0xffffffff) + raw[a+4:b],
                        raw[a:a+4] + b"\0" + raw[a+5:b]):
            with self.assertRaises(ValueError):
                save_evidence.audio_lists(mutated, 0, len(mutated))
        idx = row["index"]
        shots = verify.inspect_shots(PROBE, "save", raw, idx)
        scenes = scene_evidence.check(raw, idx, shots, verify.inspect_payload(PROBE, "save", raw, "--scenes"))
        prefix_evidence.check(raw, scenes, verify.inspect_payload(PROBE, "save", raw, "--prefixes"))
        self.assertEqual(len(scenes), 2)

    def test_all_six_families(self):
        item = self.effect + self.item_tail
        weapon = item + bytes(154) + b"\x0f" + item
        for raw in (header("Item") + b"\x0f" + item, header("Weapon") + b"\x24" + weapon,
                    header("Player") + self.player(), Layout.pre + Layout.empty + Details.unset,
                    self.level(), self.manager()):
            with self.subTest(kind=raw[42:58]):
                out = self.walk(raw)
                self.assertEqual(out["end"], len(raw))
                self.assertEqual(out["index"], json.loads(run(raw).stdout))
                for bad in (raw[:-1], raw + b"\0"):
                    with self.assertRaises(ValueError):
                        self.walk(bad)
        a, b = self.walk(self.manager())["second_image"]
        self.assertEqual(self.manager()[a:b], b"\x29" + Layout.obj)

    def test_weapon_settings_and_assignments(self):
        item = self.effect + self.item_tail
        head = header("Weapon") + b"\x24"
        effect = b"DUMMY.DAT".ljust(32, b"\x01")
        settings = struct.pack("<iiIBBii", 20, 99, 0x3f800000, 1, 0, 2, 3) + effect
        data = head + item + settings + bytes(100) + b"\x0f" + item
        row = self.walk(data)
        start, at, end = len(head), len(head) + len(item), len(data)
        token = file_trace.fingerprint(effect)
        self.assertEqual(row["weapons"], [[start, at, end, 20, 99, 0x3f800000, 1, 0, 2, 3, token]])
        self.assertNotIn("DUMMY.DAT", json.dumps(row))
        file_trace.check_weapons(data, row)
        receipt = (f"[openmib-weapon] start={start} at={at} ammo=20 max=99 kick=3f800000"
                   f" bytes=1,0 variation=2 field=3 effect={token}")
        done = f"[openmib-files] kind=Weapon start={start} end={end}"
        log = receipt + "\n" + done
        self.assertEqual(file_trace.weapon_fields(log, [row], True), 1)
        opening = f"[openmib-files] header kind=Weapon size={end} key={'f'*16}\n"
        self.assertEqual(file_trace.weapon_fields(opening + log, [row], True), 1)
        self.assertIsNone(file_trace.weapon_fields(done, [row], False))
        self.assertEqual(file_trace.weapon_fields(log.replace("[openmib-files]",
                         "[openmib] prefix-range id=100"), [row], True), 1)
        for bad in (done, receipt, done + "\n" + receipt, receipt + "\n" + log,
                    log.replace("ammo=20", "ammo=21"), log.replace("max=99", "max=98"),
                    log.replace("bytes=1,0", "bytes=0,1"), log.replace("3f800000", "00000000"),
                    log.replace("variation=2", "variation=1"), log.replace("field=3", "field=4"),
                    log.replace(token, "0"*16), log.replace(f"at={at}", f"at={at+1}"),
                    log.replace(f"end={end}", f"end={end+1}")):
            with self.assertRaises(ValueError):
                file_trace.weapon_fields(bad, [row], True)
        for off in (0, 4, 8, 12, 13, 14, 18, 22, 53):
            changed = bytearray(data)
            changed[at+off] ^= 1
            with self.assertRaises(ValueError):
                file_trace.check_weapons(changed, row)
        with self.assertRaises(ValueError):
            file_trace.check_weapons(data, {**row, "weapons": []})
        with self.assertRaises(ValueError):
            file_trace.check_weapons(data, {**row, "ranges": row["ranges"][:-1]})

    def test_inventory_icon_assignment(self):
        fields = words(40, 12, 1, 566, 4)
        sprite = bytes(4) + b"NAME.BMP".ljust(13, b"\0") + fields
        data = header("Item") + b"\x0f" + self.effect + b"\x2d" + sprite + bytes(33)
        r = self.walk(data)
        a = len(header("Item")) + 1 + len(self.effect) + 1
        name = file_trace.fingerprint(sprite[4:17])
        self.assertEqual(r["icons"], [[a, name, 40, 12, 1, 566, 4]])
        self.assertNotIn("NAME.BMP", json.dumps(r))
        file_trace.check_icons(data, r)
        changed = bytearray(data)
        changed[a+17] ^= 1
        with self.assertRaises(ValueError):
            file_trace.check_icons(changed, r)
        line = f"[openmib-icon] start={a} name={name} w=40 h=12 field=1 x=566 y=4"
        done = f"[openmib-files] kind=Sprite2D start={a} end={a+37}"
        log = line + "\n" + done
        self.assertEqual(file_trace.icon_fields(log, [r], True), 1)
        self.assertIsNone(file_trace.icon_fields(done, [r], False))
        for bad in (done, line, line + "\n" + log, log.replace("w=40", "w=41"),
                    log.replace("y=4", "y=5"), log.replace(name, "0"*16), done + "\n" + line):
            with self.assertRaises(ValueError):
                file_trace.icon_fields(bad, [r], True)

    def test_ignore_false_tags(self):
        raw = self.level(swap=True)
        expected = self.walk(raw)
        self.assertEqual(expected["index"]["scenes"][0]["id"], 401)
        p = raw.index(b"#GLOBAL")
        decoy = b"\x2c" + words(4001, 400, 1)
        altered = raw[:p+8] + decoy + raw[p+8+len(decoy):]
        self.assertNotEqual(run(altered).returncode, 0)
        self.assertEqual(expected, self.walk(altered))

    def test_declared_boundaries(self):
        raw = self.level()
        out = self.walk(raw)
        t = out["tables"]
        scenes = out["index"]["scenes"]
        self.assertEqual(t["scenes"] + 4, scenes[0]["offset"])
        self.assertEqual(t["globals"], 76939 + len(self.player(True)))
        self.assertEqual(t["variables"] + 4, raw.index(b"#FLAG"))
        positions = [76938, 77135, 77136, t["globals"], t["globals"]+4, t["movies"],
                     t["palette"], t["variables"], t["scripts"], t["sounds"]+4,
                     t["loading"], t["intro"]+4, t["outro"], t["third"], t["scenes"]]
        for scene in scenes:
            positions.extend([scene["offset"], scene["offset"]+5, scene["shots"][0]["offset"]-4,
                              scene["shots"][0]["offset"], scene["shots"][0]["offset"]+5])
        # Last light starts with a tag followed by its 68-byte payload.
        for p in positions + [-1, -26, -26-69]:
            damaged = bytearray(raw)
            damaged[p] ^= 0x80
            res = subprocess.run([PROBE, "--walk"], input=damaged, capture_output=True, timeout=5)
            self.assertEqual((res.returncode, res.stdout), (1, b""), p)

    def test_payload_change_needs_a_source_check(self):
        data = bytearray(self.level())
        idx = self.walk(data)["index"]
        rows = verify.inspect_payload(PROBE, "fixture", data, "--scenes")
        with tempfile.TemporaryDirectory() as root:
            path = Path(root, "fixture.scn")
            path.write_text("entrypos 401 1 -2 3 -40\nlight a 1 2 3 9 8 7 30 0.5 45\n"
                            "light b 1 2 3 9 8 7 31 0.5 45\n")
            paths = {400: path, 401: path}
            for row in rows:
                for (kind, a, b), (name, value) in zip(row["ranges"], scene_evidence.predictions(path),
                                                       strict=True):
                    self.assertEqual((kind, b-a), (name, len(value)))
                    data[a:b] = value
            shots = verify.inspect_shots(PROBE, "level", data, idx)
            scene_evidence.check(data, idx, shots, rows, paths)
            before = self.walk(data)
            data[-27] ^= 0x80   # Last byte of the final conical light's angle.
            self.assertEqual(before, self.walk(data))
            with self.assertRaisesRegex(ValueError, "light differs from text"):
                scene_evidence.check(data, idx, shots, rows, paths)

    def test_truncation_and_trailing_bytes(self):
        raw = self.level()
        for pos in (0, 128, 76937, 77136, len(raw)-40, len(raw)-1, *self.walk(raw)["tables"].values()):
            with self.assertRaises(ValueError, msg=str(pos)):
                self.walk(raw[:pos])
        idx = json.loads(run(raw).stdout)
        self.assertEqual(idx, json.loads(run(raw + b"\0").stdout))
        with self.assertRaises(ValueError):
            self.walk(raw + b"\0")


class Scenes(unittest.TestCase):
    def data(self, swap=False):
        head = (header() + b"UNIT").ljust(77136, b"\0") + words(4001, 2)
        end = b"\1" + words(400) + b"\0" + words(4001) + bytes(16)

        def one(scene, initial):
            field = b"\1" + words(4001) if initial else b"\0"
            entry = b"\x2b" + words(401) + struct.pack("<fffi", 1, -2, 3, -40)
            data = b"\x2a" + words(scene) + b"opaque" + words(1) + entry + words(1)
            data += b"\x2c" + words(scene * 10 + 1, scene, 1) + Layout.empty + Details.unset
            return data + field + b"\0" + words(2) + b"\x12" + bytes(52) + b"\x13" + bytes(68)

        parts = [one(400, True), one(401, False)]
        return head + b"".join(reversed(parts) if swap else parts) + end

    def test_start_out_of_file_order(self):
        data = self.data(swap=True)
        first, second = verify.inspect_payload(PROBE, "scene", data, "--scenes")
        self.assertEqual((first["id"], first["initial"]), (401, 0))
        self.assertEqual((second["id"], second["initial"]), (400, 4001))

    def test_entry_and_lights(self):
        data = self.data()
        a, b = verify.inspect_payload(PROBE, "scene", data, "--scenes")
        self.assertEqual(a["end"], b["tag"])
        self.assertEqual(b["end"] + 26, len(data))
        for j, r in enumerate((a, b)):
            self.assertEqual(r["id"], 400 + j)
            self.assertEqual(r["entry_ids"], [401])
            self.assertEqual(r["initial"], 0 if j else 4001)
            self.assertEqual(r["light_list"] - r["shots_end"], 2 if j else 6)
            self.assertEqual(r["ranges"], [["SceneTransform", r["tag"] + 16, r["tag"] + 36],
                ["Light", r["light_list"] + 5, r["light_list"] + 57],
                ["LightCon", r["light_list"] + 58, r["end"]]])

    def test_bad_scene_boundaries(self):
        data = self.data()
        last = data.rfind(b"\x13") - 54
        for i in [77144 + 11, 77144 + 15, last, last + 1, last + 54, -26, -25, -21, -20, -1]:
            damaged = bytearray(data)
            damaged[i] ^= 0x80
            result = subprocess.run([PROBE, "--scenes"], input=damaged, capture_output=True, timeout=5)
            self.assertEqual((result.returncode, result.stdout), (1, b""), i)
        for size in (1, 26, 52):
            with self.assertRaises(ValueError):
                verify.inspect_payload(PROBE, "partial", data[:-size], "--scenes")

    def test_entry_and_light_fields(self):
        kind, data = scene_evidence.entry("entrypos 201 2.5 1 -1 325.5".split())
        self.assertEqual((kind, data), ("SceneTransform", struct.pack("<Ifffi", 201, 2.5, 1, -1, -35)))
        self.assertEqual(scene_evidence.angle("180.0"), 180)
        kind, data = scene_evidence.light("light unit 1 2 3 9 8 7 30 0.5 45".split())
        self.assertEqual((kind, data), ("Light", struct.pack("<32sIffff", b"UNIT", 3, 1, 2, 3, 0.5)))
        text = "light spot 12.25 2 3 12.26 9 8 31 0.75 300"
        kind, data = scene_evidence.light(text.split())
        self.assertEqual(kind, "LightCon")
        self.assertEqual(data[48:52], struct.pack("<f", 0.75))
        self.assertEqual(data[52:], struct.pack("<fffi", 0.010000228881835938, 7, 5, -60))
        self.assertNotEqual(data[52:56], struct.pack("<f", 12.26 - 12.25))
        _, other = scene_evidence.light("light conical spot 12.25 2 3 0.75 off 12.26 9 8 300".split())
        self.assertEqual(other, data[:32] + words(1) + data[36:])
        with self.assertRaises(ValueError):
            scene_evidence.light(text.replace("31", "32").split())

    def test_scene_trace(self):
        data = self.data()
        idx = json.loads(run(data).stdout)
        shots = verify.inspect_shots(PROBE, "level", data, idx)
        scenes = scene_evidence.check(data, idx, shots,
                                      verify.inspect_payload(PROBE, "level", data, "--scenes"))
        lines = ["[mib-host] Bound IATs: dispatch=8941", r"[mib-host] Booting C:\MiB.exe (0x00445390)",
                 "[script] +1.00s click (140, 82)", r'[io] READ  "C:\DATA\UNIT.mib"']
        for line in scene_evidence.trace_lines(scenes):
            lines.append(line)
            if line.startswith("[openmib] shot"):
                r = shots[int(line.split("id=")[1].split()[0])]
                for name, a, b in layout_evidence.expected_ranges(r):
                    lines.append(f"[openmib] range id={r['id']} kind={name} start={a} end={b}")
                bits = "".join(f"{u:08x}" for u in r["words"])
                lines.append(f"[openmib] body id={r['id']} parent={r['parent']} flags=1 "
                             f"prefix_end={r['prefix_end']} camera={r['camera']} words={bits} "
                             f"tail=0 after={r['after']} end={r['end']}")
        lines.append("[mib-host] Script completed after 3s")

        def compare(records, require=True, prefixes=False):
            return verify.compare_trace("\n".join(records), "retail-en-1.00", {"unit": verify.events(idx)},
                                        ["unit"], [], {"unit": shots}, require_ranges=True,
                                        scene_rows={"unit": scenes}, require_scenes=require,
                                        require_prefixes=prefixes)

        report = compare(lines)
        self.assertEqual((report["scene_ranges"], report["scene_returns"]), (8, 2))
        augmented = []
        for text in lines:
            augmented.append(text)
            if text.startswith("[openmib] scene id="):
                sid = int(text.split("id=")[1].split()[0])
                a = scenes[sid]["tag"] + 5
                scenes[sid]["prefix"] = {"ranges": [["Script", a, a + 6]]}
                augmented.append(f"[openmib] prefix-range id={sid} kind=Script start={a} end={a+6}")
        self.assertEqual(compare(augmented, prefixes=True)["prefix_ranges"], 2)
        with self.assertRaises(ValueError):
            compare(lines, prefixes=True)
        for j, text in enumerate(augmented):
            if text.startswith("[openmib] prefix-range"):
                with self.assertRaises(ValueError):
                    compare(augmented[:j] + augmented[j+1:])
                with self.assertRaises(ValueError):
                    compare(augmented[:j] + [text] + augmented[j:])
        legacy = [s for s in lines if not s.startswith("[openmib] scene-")]
        self.assertEqual(compare(legacy, False)["scene_returns"], 0)
        with self.assertRaises(ValueError):
            compare(legacy)
        for j, rec in enumerate(lines):
            if rec.startswith("[openmib] scene-"):
                with self.assertRaises(ValueError):
                    compare(lines[:j] + lines[j+1:])
                with self.assertRaises(ValueError):
                    compare(lines[:j] + [rec] + lines[j:])


class Prefixes(unittest.TestCase):
    @staticmethod
    def fixed(enter=b"\0"):
        return words(0, 3) + bytes(13) + enter + b"\0"

    @staticmethod
    def sample(prefix, second=None):
        a, b, c = Scenes().data().split(b"opaque")
        return a + prefix + b + (prefix if second is None else second) + c

    @staticmethod
    def body(shot=None, scripts=words(0), anim=None):
        obj = b"UNIT".ljust(196, b"\0")
        obj += b"\0" if shot is None else b"\1" + words(shot)
        obj += scripts + b"\0" + bytes(4415)
        obj += words(0) if anim is None else words(1) + anim
        return obj + b"\0\x14" + bytes(37)

    def walk(self, data):
        rows = verify.inspect_payload(PROBE, "unit", data, "--prefixes")
        scenes = {r["id"]: r for r in verify.inspect_payload(PROBE, "unit", data, "--scenes")}
        prefix_evidence.check(data, scenes, rows)
        return [r["prefix"] for r in scenes.values()]

    def test_actor_with_inventory_and_inline_script(self):
        script = code(words(14, 1, 19, 0), words(11) + bytes(32))
        scripts = words(1) + b"\x1b" + script + words(1, 1, 3, 8) + bytes(66)
        anim = bytes(25) + b"\x1a" + code(words(18)) + bytes(19 + 17) + words(1) + bytes(12)
        actor = self.body(4001, scripts, anim) + bytes(84)
        item = self.body() + bytes(34)
        weapon = item + bytes(54 + 50 + 36 + 14) + b"\x0f" + item
        outer = actor + words(1) + b"\x04" + item + bytes(36) + words(1) + b"\x24" + weapon + bytes(96)
        r, empty = self.walk(self.sample(self.fixed() + words(1) + b"\3" + outer,
                                         self.fixed() + words(0)))
        self.assertEqual(r["members"], [{"type": "Actor", "name": "UNIT", "shot": 4001,
                                        "start": r["population"] + 5, "end": r["end"]}])
        self.assertEqual(r["commands"], 4)
        self.assertEqual([k for k, _, _ in r["ranges"] if k in ("Sound", "Ammo", "Actor", "Weapon")],
                         ["Ammo", "Sound", "Sound", "Weapon", "Actor"])
        self.assertEqual(empty["members"], [])

    def test_script_forms_and_optional_shot(self):
        var = words(1, 2)
        expr = words(3, 9) + bytes(33) + var
        script = code(words(20) + b"\x08" + 3 * var + bytes(24),
                      words(20) + bytes(34) + var + bytes(28),
                      words(21, 2) + b"\0" + expr, words(21, 8) + bytes(34),
                      words(15) + 3 * var + bytes(16), words(17, 0) + var * 2 + bytes(8),
                      words(25) + var * 3 + bytes(12), words(24) + var * 2,
                      words(26) + var + bytes(4), words(27, 4) + bytes(34))
        data = self.sample(self.fixed(b"\x1a" + script) + words(1) + b"\x17" + self.body() + bytes(84))
        r, _ = self.walk(data)
        self.assertEqual(r["commands"], 10)
        self.assertIsNone(r["members"][0]["shot"])
        self.assertEqual([v[0] for v in r["ranges"][-2:]], ["Creature", "Platform"])

    def test_bad_second_prefix_leaves_no_output(self):
        valid = self.fixed() + words(0)
        for bad in [valid + b"\0", valid[:-1], b"\x01" + valid[1:], self.fixed(b"\x1a" + code(words(255))) + words(0),
                    self.fixed() + words(1) + b"\x05" + bytes(5000),
                    self.fixed() + words(1) + b"\3" + self.body() + bytes(84) + words(1) + b"\3" + bytes(4800),
                    self.fixed() + words(1) + b"\x08" + self.body(anim=bytes(62) + words(2)) + bytes(84)]:
            res = subprocess.run([PROBE, "--prefixes"], input=self.sample(valid, bad),
                                 capture_output=True, timeout=5)
            self.assertEqual((res.returncode, res.stdout), (1, b""))

    def test_duplicate_placement_uses_last_coordinates(self):
        rows = [(30, ["sobject", "unit.dat"]), (31, "set sobject guard04 1522 1 2 3 92 0".split()),
                (32, "set sobject guard04 1522 4 5 6 92 1".split())]
        last = prefix_evidence.placements(rows, 152)
        with self.assertRaises(ValueError):
            prefix_evidence.placements(rows, 151)
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "unit.dat"
            p.write_bytes(b"object 22 guard04\n")
            obj = {"type": "Actor", "name": "GUARD04", "start": 0}
            raw = struct.pack("<32si6f", b"GUARD04", 92, 4, 5, 6, 4, 5, 6) + bytes(136) + b"\1" + words(1522)
            prefix_evidence.verify_text(raw, 152, [obj], last, {"unit.dat": p})
            with self.assertRaises(ValueError):
                prefix_evidence.verify_text(raw, 152, [obj], prefix_evidence.placements(rows[:2], 152),
                                            {"unit.dat": p})

    def test_prefix_trace_requires_exact_order(self):
        raw = self.sample(self.fixed(b"\x1a" + code()) + words(0))
        idx = json.loads(run(raw).stdout)
        shots = verify.inspect_shots(PROBE, "level", raw, idx)
        scenes = scene_evidence.check(raw, idx, shots,
                                      verify.inspect_payload(PROBE, "level", raw, "--scenes"))
        prefix_evidence.check(raw, scenes, verify.inspect_payload(PROBE, "level", raw, "--prefixes"))
        messages = list(scene_evidence.trace_lines(scenes, True))
        prefixes = [s for s in messages if s.startswith("[openmib] prefix-range")]
        self.assertEqual(len(prefixes), 2)
        self.assertEqual(list(scene_evidence.trace_lines(scenes)),
                         [s for s in messages if s not in prefixes])
        self.assertTrue(messages[1].startswith("[openmib] prefix-range id=400 kind=Script "))
        self.assertTrue(messages[2].startswith("[openmib] scene-range id=400 kind=SceneTransform "))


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

    def test_reference_revisions(self):
        from media_common import reference_matches

        for region, old, current, entry in (("en", "8941", "8932", "00445390"),
                                            ("it", "8948", "8939", "00445480")):
            prior = self.LOG.replace("8941", old).replace("00445390", entry)
            fresh = prior.replace(old, current)
            self.assertTrue(reference_matches(fresh, region))
            self.assertTrue(reference_matches(fresh.replace("\n", "\r\n"), region))
            self.assertFalse(reference_matches(prior, region))
            self.assertTrue(reference_matches(prior, region, allow_previous=True))
            self.assertFalse(reference_matches(fresh.replace(current, current + "0"), region))
            self.assertFalse(reference_matches(fresh + prior, region, allow_previous=True))
            other = "it" if region == "en" else "en"
            self.assertFalse(reference_matches(fresh, other, allow_previous=True))
            for valid in (prior, fresh):
                self.assertIsNone(cross_load.check_log(valid, None, region))
            for invalid in (fresh.replace(entry, "00000000"), fresh.replace(current, "8935")):
                with self.assertRaises(ValueError):
                    cross_load.check_host(invalid, region)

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


class DiscEvidence(unittest.TestCase):
    def test_camera_order_and_trigger_multiplicity(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp, "sample.sht")
            cam = "camera Sample 0 1 2 3 4 5 0.5\n"
            tri = "trigger Test\n{\n" + "".join(f"setpoint {k} {k} 0 0\n" for k in range(4)) + "}\n"
            src.write_text(cam + tri * 2)
            buf = bytes(36) + struct.pack("<12f", *(x for n in range(4) for x in (n, 0, 0)))
            words = shot_evidence.from_script(src)[1]
            row = {"words": words, "end": len(buf), "ranges": [["Trigger", 0, len(buf)]]}
            live = disc_evidence.measure(buf, {3001: row})
            # Two identical source shapes cannot both consume the same compiled polygon.
            self.assertEqual(disc_evidence.compare(src, live), ("matched", [[3001, 1]]))
            b = bytearray(buf)
            b[-1] ^= 1
            self.assertEqual(disc_evidence.compare(src, disc_evidence.measure(b, {3001: row})),
                             ("matched", [[3001, 0]]))
            src.write_text(cam.replace("0.5", "0.75") + tri)
            self.assertEqual(disc_evidence.compare(src, live), ("unmatched", []))
            src.write_text(cam.replace("0.5", "0.75 0.5"))
            self.assertEqual(disc_evidence.compare(src, live), ("other_arity", []))
            src.write_text("#" + cam)
            self.assertEqual(disc_evidence.compare(src, live), ("absent", []))


class PlayerTables(unittest.TestCase):
    def test_animation_extra_block_is_after_fields(self):
        body = bytearray(118)
        body[36:40] = words(1)
        body[40:65] = words(4, 1) + b"UNIT.cea".ljust(13, b"\0") + words(2)
        body[85:101] = words(3, 0, 1, 4)
        body[102:106] = words(1)
        body[106:] = bytes(range(12))
        row = {"ranges": [["Anim", 40, 118], ["Object", 0, 118], ["Player", 0, 118]], "end": 118}
        data = player_evidence.read(body, row)
        self.assertEqual(data["animations"], [(b"UNIT.cea", [4, 2, 3, 1, 4], 78, [])])
        body[102] = 0
        with self.assertRaises(ValueError):
            player_evidence.read(body, row)

    def test_weapon_declaration_signature(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.wpn"
            text = ("Object 41 TEST\nAmmo 20\nAmmoMax 10\nWeaponEffect Data\\test.dat\n"
                    "Ammo unlimited\nAttackVariation 2\nTakeable\nSoundFire Audio\\fire.wav\n")
            path.write_text(text)
            index = item_evidence.weapon_catalog({"test.wpn": path})
            raw = bytearray(320)
            raw[1:5] = b"TEST"
            raw[77] = 64
            raw[141] = 1
            struct.pack_into("<iifBBii", raw, 160, 20, 10, 0., 1, 0, 2, 3)
            raw[182:190] = b"TEST.DAT"
            raw[250:258] = b"FIRE.WAV"
            row = {"weapons": [[1, 160, 320]]}
            self.assertEqual(item_evidence.compare_weapons(raw, row, index), [(("test.wpn",), True, 1)])
            for offset in (1, 77, 141, 160, 164, 170, 172, 174, 182, 250, 262, 300, 312):
                bad = raw.copy()
                bad[offset] ^= 64
                with self.assertRaises(ValueError):
                    item_evidence.compare_weapons(bad, row, index)
            path.write_text(text.replace("Ammo unlimited\n", "SoundEmpty Audio\\empty.wav\n"))
            finite = item_evidence.weapon_catalog({"test.wpn": path})
            raw[172] = 0
            with self.assertRaises(ValueError):
                item_evidence.compare_weapons(raw, row, finite)
            raw[300:309] = b"EMPTY.WAV"
            self.assertEqual(item_evidence.compare_weapons(raw, row, finite), [(("test.wpn",), True, 0)])
            raw[250:263], raw[300:313] = raw[300:313], raw[250:263]
            with self.assertRaises(ValueError):
                item_evidence.compare_weapons(raw, row, finite)
            with self.assertRaises(ValueError):
                item_evidence.compare_weapons(raw, {"weapons": [[1, 160, 312]]}, finite)
            path.write_text(text + "Ammo 21\n")
            with self.assertRaises(ValueError):
                item_evidence.weapon_catalog({"test.wpn": path})

    def test_item_icons_by_role(self):
        tokens = ["GameIcon", r"Art\Common\name.bmp", "40", "12", "-3", "18", "1"]
        raw = bytes(4) + b"NAME.BMP".ljust(13, b"\0") + struct.pack("<5i", 40, 12, 1, -3, 18)
        self.assertEqual(item_evidence.icon(tokens), raw)
        self.assertNotEqual(item_evidence.icon(tokens[:-1] + ["0"]), raw)
        with self.assertRaises(ValueError):
            item_evidence.icon(tokens[:-1])
        with self.assertRaises(ValueError):
            item_evidence.icon(tokens[:1] + ["overlongfilename.bmp"] + tokens[2:])


    def test_start_placement_by_shot(self):
        xyz = struct.pack("<fff", 2.5, -1.25, 0)
        player = bytes(32) + struct.pack("<i", -90) + xyz * 2
        payload = player + words(202) + xyz + struct.pack("<i", -90)
        scene = {"initial": 5013, "ranges": [["SceneTransform", 60, 80]]}
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp, "501.scn")
            decl = "set wobject Player 5013 2.5 -1.25 0 270.0"
            src.write_text("set wobject Player 5012 0 1 2 3\n" + decl + " # comment\n")
            check = player_evidence.start_placement
            self.assertEqual(check(payload, player, scene, src)["entry_ids"], [202])
            # A different scene entrance is allowed. Choosing that entrance
            # instead of the exact starting shot would miss this case.
            other = payload[:64] + bytes(16)
            self.assertEqual(check(other, player, scene, src)["entry_ids"], [])
            for i in (32, 36, 47, 48, 59):
                altered = bytearray(player)
                altered[i] ^= 1
                with self.assertRaises(ValueError):
                    check(payload, altered, scene, src)
            for bad in ("#" + decl, decl.replace("5013", "5012"), decl + "\n" + decl,
                        decl.replace("2.5", "2.6"), decl.replace("270.0", "271")):
                src.write_text(bad)
                with self.assertRaises(ValueError):
                    check(payload, player, scene, src)


    def test_player_projection_and_source(self):
        body = bytearray(330)
        body[256:260] = words(1)
        body[260:285] = words(8, 1) + b"UNIT.cea".ljust(13, b"\0") + words(4)
        body[305:321] = words(1, 0, 3, 5)
        row = {"ranges": [["Anim", 260, 326], ["Object", 0, 329], ["Player", 0, 330]], "end": 330}
        p = player_evidence.read(body, row)
        with tempfile.TemporaryDirectory() as tmp:
            text = Path(tmp, "test.ply")
            text.write_text("#unused\nanim models\\unit.rwv 8 4 1 3 5 # comment\n")
            player_evidence.check_text(p, text)
            for bad in ("anim unit.rwv 8 4 0 3 5", "anim other.rwv 8 4 1 3 5",
                        "anim unit.rwv 8 4 1 3 6", "#anim unit.rwv 8 4 1 3 5"):
                text.write_text(bad)
                with self.assertRaises(ValueError):
                    player_evidence.check_text(p, text)
        embedded = body[:196] + b"\1" + words(4001) + body[197:]
        embedded[32:60] = bytes(range(28))
        q = {**p, "body": embedded}
        player_evidence.embedded(q, p, 4001)
        for i in (31, 60, 195, 196, 197, 201, -1):
            changed = bytearray(embedded)
            changed[i] ^= 1
            with self.assertRaises(ValueError, msg=str(i)):
                player_evidence.embedded({**q, "body": changed}, p, 4001)
        body[256] = 2
        with self.assertRaises(ValueError):
            player_evidence.read(body, row)


class FileTrace(unittest.TestCase):
    def setUp(self):
        self.route = ("newyork", "gallery", "frales", "undergnd", "temple")
        self.files = {}
        self.log = []
        self.boot = []
        for i, name in enumerate(file_trace.STARTUP + file_trace.ROUTES[self.route]):
            k = "Manager" if i == 0 else "Shot" if i < 4 else "Level"
            if k == "Level":
                self.log.append(r'[io] READ  "C:\DATA\%s"' % Path(name).name)
            self.log.append(f"[openmib-files] header kind={k} size=220")
            ranges = []
            if i == 0:
                ranges = [["Frame2D", 134, 181], ["Object2D", 133, 182]]
                self.log.append("[openmib-files] kind=Object2D start=133 end=182")
            if i >= 4:
                ranges = [["Movie", 136, 198], ["PlayerMovie", 136, 207],
                          ["Level", 208, 220], ["Game", 128, 220]]
                self.log.extend(["[openmib-files] kind=Movie start=136 end=198",
                                 "[openmib-files] kind=Level start=208 end=220"])
                if i == 4:
                    self.log.append("[openmib-files] kind=Game start=128 end=220")
            self.files[name] = {"index": {"kind": "Game Manager" if i == 0 else k},
                                "end": 220, "ranges": ranges}
            if i == 3:
                self.boot = self.log.copy()

    def test_file_order_and_boundaries(self):
        log = "\n".join(self.log)
        result = file_trace.verify(log, self.route, self.files)
        self.assertEqual(result, {"headers": 9, "ranges": 12, "ambiguous_inventory": []})
        for bad in (log.replace("end=198", "end=199", 1), log.replace("kind=Game", "kind=Level"),
                    log.replace("gallery", "frales"), log.replace("size=220", "size=221", 1),
                    log.replace(" header kind=Shot", " header kind=Level", 1),
                    "\n".join(self.log[:-1]), log + "\n" + self.log[-1],
                    log + "\n[openmib-files] malformed", ""):
            with self.assertRaises(ValueError):
                file_trace.verify(bad, self.route, self.files)
        with self.assertRaises(ValueError):
            verify.verify(None, PROBE, require_files=True)

    def test_save_route_checks_the_agent_and_each_icon(self):
        route = ("newyork", "arctic")
        files = {k: {**v, "icons": []} for k, v in self.files.items()}
        files["data/arctic.mib"] = files["data/gallery.mib"]
        files["data/agentk.bin"] = {
            "index": {"kind": "Player"}, "end": 310,
            "ranges": [["Sprite2D", 150, 187], ["Player", 128, 310]],
            "icons": [[150, "a"*16, 12, 10, 1, 0, 5]]}
        # Use only the first two level opens from the longer fixture.
        stop = next(i for i, s in enumerate(self.log) if "frales.mib" in s)
        log = "\n".join(self.log[:stop] + [
            r'[io] READ  "C:\DATA\AGENTK.BIN"',
            "[openmib-files] header kind=Player size=310",
            "[openmib-icon] start=150 name=" + "a"*16 + " w=12 h=10 field=1 x=0 y=5",
            "[openmib-files] kind=Sprite2D start=150 end=187",
            "[openmib-files] kind=Player start=128 end=310"]).replace("gallery", "arctic")
        self.assertEqual(file_trace.verify(log, route, files, True)["icon_assignments"], 1)
        for bad in (log.replace("AGENTK", "AGENTJ"), log.replace("h=10", "h=11"),
                    log.replace("arctic.mib", "gallery.mib"), log.replace("[openmib-icon]", "")):
            with self.assertRaises(ValueError):
                file_trace.verify(bad, route, files, True)
        with self.assertRaises(ValueError):
            verify.verify(None, PROBE, save_log=log)

    def test_inventory_ambiguity_preserved(self):
        rows = [["Weapon", 129, 11000]]
        row = {"index": {"kind": "Weapon"}, "end": 11000, "ranges": rows}
        groups = [("Weapon", 11000, None, rows, None)]
        plan = [("Weapon", 11000)]
        result = file_trace.verify_groups(groups, plan, {"a": row, "b": row})
        self.assertEqual(result["ambiguous_inventory"], [{"ordinal": 1, "kind": "Weapon", "matches": 2}])
        with self.assertRaises(ValueError):
            file_trace.verify_groups(groups, plan, {"a": {**row, "end": 10999}})

    def test_inventory_key_distinguishes_same_layout_and_name(self):
        # Analogous to the same inner name in two nominally different weapons.
        first = bytearray(256)
        first[129:135] = b"SAMPLE"
        second = bytearray(first)
        second[225] = 1
        keys = [file_trace.inventory_key(p) for p in (first, second)]
        self.assertNotEqual(*keys)
        with self.assertRaises(ValueError):
            file_trace.inventory_key(first[:-1])
        log = "[openmib-files] header kind=Weapon size=400 key=" + keys[1]
        plan = [("Weapon", 400)]
        rows = {name: {"index": {"kind": "Weapon"}, "end": 400,
                       "inventory_key": key, "ranges": []}
                for name, key in zip(("a", "b"), keys)}
        result = file_trace.verify_groups(file_trace.parse(log), plan, rows)
        self.assertEqual(result["identified_inventory"], ["b"])
        self.assertEqual(result["ambiguous_inventory"], [])
        altered = log.replace(keys[1], "0"*16)
        for bad in (log.replace("Weapon", "Shot"), altered, log[:-1]):
            with self.assertRaises(ValueError):
                file_trace.verify_groups(file_trace.parse(bad), plan, rows)
        with self.assertRaises(ValueError):
            file_trace.verify_groups(file_trace.parse(log), plan, {"b": rows["b"], "c": rows["b"]})
        with self.assertRaises(ValueError):
            file_trace.verify_groups(file_trace.parse(log + "\n" + log.split(" key=")[0]), plan*2, rows)

    def test_saved_player_needs_a_unique_block_and_the_right_icons(self):
        player = {"block": b"abc", "animations": [1, 2]}
        records = bytes(range(120))
        icons = save_evidence.icon_bodies(records, {"icons": [[1], [40], [80]]})
        self.assertEqual(icons, [records[1:38], records[40:77], records[80:117]])
        blocks = {"agentk": b"abc", "agentl": b"def"}
        items, scenes = icons[:2], icons[2:]
        reference = blocks, items, scenes
        result = save_evidence.compare_player(player, items, scenes, reference)
        self.assertEqual(result, {"match": "agentk", "animations": 2, "animation_bytes": 3,
                                  "equipment_icons": 2, "scene_icons": 1})
        for bad in (b"abc", b"xyz"):
            with self.assertRaises(ValueError):
                save_evidence.compare_player(player, items, scenes,
                                             ({"agentk": bad, "agentl": b"abc"}, items, scenes))
        for wrong, area in ((items[::-1], scenes), (items, []), (icons, [])):
            with self.assertRaises(ValueError):
                save_evidence.compare_player(player, wrong, area, reference)

    def test_load_requires_full_open_and_all_ranges(self):
        opened = r'[io] READ  "C:\SAVES\Save0000.MiB"'
        events = self.boot + [opened]*3 + ["[openmib-files] kind=Game start=76938 end=80000"]
        row = {"ranges": [["Game", 76938, 80000]]}
        full, info = save_evidence.load_ranges("\n".join(events), self.files, row)
        self.assertEqual((full, info["save_ranges"]), (len(events)-2, 1))
        for bad in (events[:-1], events + [opened], events[:-2]+events[-1:], events[1:],
                    events[:-2]+events[-2:][::-1], events + [events[-1]]):
            with self.assertRaises(ValueError):
                save_evidence.load_ranges("\n".join(bad), self.files, row)

    def test_same_input_control_must_repeat_cross_load(self):
        a = {"frames": {"scene": "aa"}, "clock": {"ticks": 5, "samples": 12},
             "copy": {"mode": "native", "bytes": 77, "calls": 2},
             "input_sha256": "abc", "reader": "r", "files": "f", "log_sha256": "1",
             "inputs": "keys", "timer": "t", "mixer": "m"}
        b = {**a, "log_sha256": "2", "clock": {"ticks": 5, "samples": 11}}
        self.assertTrue(compare_replay.repeated_load(a, b))
        for key, bad in (("input_sha256", "def"), ("frames", {"scene": "bb"}),
                         ("clock", {"ticks": 6}), ("files", "g"), ("inputs", "other"),
                         ("copy", {**a["copy"], "calls": 1}), ("timer", None), ("mixer", None)):
            self.assertFalse(compare_replay.repeated_load(a, {**b, key: bad}), key)

    def test_timing_evidence(self):
        mix = "[openmib-mix] hz=44100 frames=1024 origin=1 blocks=43"
        timer = "[openmib-timer] period_ms=250 starts=2 fired=8 order=abcde01234567890"
        self.assertIsNone(compare_replay.mixer(timer, 20001))
        self.assertIsNone(compare_replay.timer(mix))
        self.assertEqual(compare_replay.mixer(mix, 20001)["blocks"], 43)
        self.assertEqual(compare_replay.timer(timer)["fired"], 8)
        for wrong in (mix + "\n" + mix, mix.replace("43", "42"), mix.replace("1024", "512")):
            with self.assertRaises(ValueError):
                compare_replay.mixer(wrong, 20001)
        for wrong in (timer + "\n" + timer, timer.replace("=8", "=1"), timer.replace("250", "1")):
            with self.assertRaises(ValueError):
                compare_replay.timer(wrong)
        a = {"frames": {"a": "abc"}, "clock": {"ticks": 20}, "reader": 1, "inputs": 1,
             "copy": {"calls": 1, "bytes": 1, "mode": "shadow"}, "files": "a", "mixer": mix, "timer": timer}
        b = {**a, "copy": {**a["copy"], "mode": "native"}}
        self.assertTrue(compare_replay.matched(compare_replay.comparison(a, b)))
        for key in ("timer", "files", "mixer"):
            self.assertFalse(compare_replay.matched(compare_replay.comparison(a, {**b, key: None})))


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
        self.assertEqual(compare(log.replace("8941", "8932"))["level_reader_calls"], 3)
        for broken in (log.replace("Script completed", "Watchdog timeout"),
                       log.replace("click", "move"), log.replace("8941", "8948"),
                       log.replace("8941", "8939"), log.replace("8941", "89320"),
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
