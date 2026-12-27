"""Test saved report comparisons with invented numbers. No game or MCP required."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import check_campaign as qa


def fixtures(edition):
    key = f"retail-{edition}-1.00"
    base = dict(schema=1, build=key, route_sha256="a" * 64, campaign_finished=True,
                all_parts=True, movies="skipped", clock_us=500, input="normal", updates=330,
                parts=[])
    pose = dict(shot=1091, level="A", scene=1, health=11, x=0, y=1, z=2, heading=3)
    previous = None
    for i in range(33):
        saved = f"{i:064x}" if i != 32 else None
        label = {26: "mirror-room", 32: "final-duel"}.get(i, str(i))
        points = [dict(**pose, frame="b" * 64, waited=0) for _ in range(7 if i < 24 else 6)]
        base["parts"].append(dict(part=label, ticks=10, start=dict(pose),
                                  loaded=previous, saved=saved, checks=points))
        previous = saved
    for point, (boss, mode, end, credits) in zip(base["parts"][-1]["checks"][-4:],
                                                [(1, 1, 0, 0), (0, 1, 0, 0),
                                                 (0, 2, 1, 0), (0, 2, 1, 1)]):
        point.update(boss_health=boss, mode=mode, finale=end, credits=credits)
    pins = dict(schema=1, route_sha256="a" * 64,
                editions={key: dict(report_sha256=qa.digest(base), updates=330, wait=0)})
    runs = [base]
    for native in (0, 1):
        adapter = copy.deepcopy(base)
        for p in adapter["parts"]:
            split = int(edition == "en" and p["part"] == "mirror-room")
            copies = 500 - 15 * native
            p["counters"] = dict(native=native, copies=copies, copy_calls=copies,
                                 copy_bytes=3000 - native * 120, copy_fallback=0, copy_mismatch=0,
                                 icons=7, weapons=8, field_bytes=120, field_fallback=split,
                                 field_mismatch=0, after_refill=5 * split)
        runs.append(adapter)
    pins["transfers_sha256"] = {key: qa.digest({
        role: [p["counters"] for p in run["parts"]]
        for role, run in zip(("shadow", "native"), runs[1:])
    })}
    return pins, runs


class CheckCampaign(unittest.TestCase):
    def test_shared_loss_of_coverage(self):
        pins, runs = fixtures("en")
        # Accounting still balances when a common hook misses the same copy
        # on both sides. Moving that work also preserves the grand totals.
        for run in runs[1:]:
            for i, delta in ((0, -1), (1, 1)):
                counts = run["parts"][i]["counters"]
                counts["copies"] += delta
                counts["copy_calls"] += delta
                counts["copy_bytes"] += 4 * delta
        with patch.object(qa, "read", return_value=pins):
            with self.assertRaisesRegex(ValueError, "transfer coverage"):
                qa.compare("en", *runs)

    def test_matching_editions(self):
        for name in ("it", "en"):
            pins, runs = fixtures(name)
            with patch.object(qa, "read", return_value=pins):
                report = qa.compare(name, *runs)
                self.assertEqual((report["frames"], report["saves"]), (222, 32))
                self.assertEqual(report["native"]["field_fallback"], int(name == "en"))
                with self.assertRaises(ValueError):
                    qa.compare(name, runs[0], runs[2], runs[1])

    def test_report_changes(self):
        cases = [
            lambda r: r[0].update(build="retail-it-1.00"),
            lambda r: r[2].update(campaign_finished=False),
            lambda r: r[1]["parts"].pop(),
            lambda r: r[0]["parts"][4].update(loaded="e" * 64),
            lambda r: r[1]["parts"][0]["checks"][2].update(frame="f" * 64),
            lambda r: r[2]["parts"][5]["checks"][0].update(x=1),
            lambda r: r[2]["parts"][7]["counters"].update(copy_mismatch=1),
            lambda r: r[1]["parts"][15]["counters"].update(icons=True),
            lambda r: r[2]["parts"][31]["counters"].update(copy_bytes=3000),
            lambda r: r[1]["parts"][26]["counters"].update(after_refill=0),
            lambda r: r[2]["parts"][20]["counters"].update(field_fallback=1),
            lambda r: r[0]["parts"][-1]["checks"][-2].update(finale=0),
        ]
        for i, mutate in enumerate(cases):
            pins, runs = fixtures("en")
            mutate(runs)
            with self.subTest(index=i), patch.object(qa, "read", return_value=pins):
                with self.assertRaises(ValueError):
                    qa.compare("en", *runs)

    def test_read_and_recheck(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(qa, "PINS", Path(tmp) / "pins"):
            pins, runs = fixtures("it")
            qa.PINS.write_text(json.dumps(pins))
            paths = [Path(tmp) / name for name in ("ref", "shadow", "native")]
            for path, data in zip(paths, runs):
                path.write_text(json.dumps(data, indent=2), encoding="utf8")
            self.assertTrue(qa.recheck("it", paths)["ok"])
            paths[-1].write_text('{"x":1,"x":2}')
            with self.assertRaisesRegex(ValueError, "duplicate"):
                qa.recheck("it", paths)
            with self.assertRaises(ValueError):
                qa.recheck("it", paths[1:])


if __name__ == "__main__":
    unittest.main()
