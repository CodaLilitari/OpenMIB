"""Synthetic smoke reports only. No reference host, game data or logs required."""

import json
import unittest

from tools.smoke_report import summarize


def report():
    def script(name, **fields):
        return dict(name=name, ok=True, fatals=[], rc=0, stop_reasons=["Script completed"], **fields)

    audio = dict(nonzero_frames=1, total_frames=5, peak=10)
    first = ("newyork_combat hq_walk arctic_walk amazon_walk swap_02_hq_k swap_03_arctic_l "
             "swap_04_amazon_x swap_04_amazon_k swap_04_amazon_j")
    second = "gallery_walk frales_walk undergnd_walk temple_walk"
    return {"ok": True, "checks": [
        dict(name="gamepad_selftest", ok=True, rc=0),
        dict(name="lang_rt_string", ok=True, en_0x0409_ok=True, it_0x0410_ok=True),
        script("levels_part1_menu_combat_agents", audio=audio, lang_calls=2,
               levels_loaded=["NEWYORK.MIB", "HQ.MIB", "ARCTIC.MIB", "AMAZON.MIB"],
               agents_loaded=["AGENTK.BIN", "AGENTL.BIN", "AGENTX.BIN", "AGENTJ.BIN"],
               deltas=dict.fromkeys(first.split(), 501)),
        script("levels_part2_gallery_frales_undergnd_temple", audio=audio,
               levels_loaded=["GALLERY.MIB", "FRALES.MIB", "UNDERGND.MIB", "TEMPLE.MIB"],
               deltas=dict.fromkeys(second.split(), 201)),
        dict(name="save_load_roundtrip", ok=True, fatals=[], rc_save=0, rc_load=0,
             stop_reasons_save=["Script completed"], stop_reasons_load=["Script completed"],
             save_write_observed=True, save_header_valid=True, save_bytes=100001,
             restored_without_newyork=True, after_load_colors=100, after_load_walk_delta=1001),
        script("demo_mode_missing_movies", movies_absent=True, newyork_read=True, ny_colors=100),
        script("avi_cutscenes_and_credits", audio=audio, movie_errors=[],
               movies=[dict(name="intro.avi", frames=19), dict(name="Credits.avi", frames=1)],
               avis_decoded=["intro.avi", "Credits.avi"], total_video_frames=20),
    ]}


class SmokeReportTests(unittest.TestCase):
    def test_complete_report_is_order_independent(self):
        data = report()
        data["checks"].reverse()
        self.assertEqual(summarize(data), dict(ok=True, failures=[], checks=7, levels=8,
                         agents=4, save_bytes=100001, demo_colors=100, credits_frames=1,
                         total_video_frames=20))

    def test_pass_flags_cannot_replace_evidence(self):
        for index, key, wrong in (
            (0, "rc", False), (1, "en_0x0409_ok", 1), (2, "stop_reasons", ["Watchdog timeout"]),
            (2, "agents_loaded", ["AGENTJNY/J", "AGENTK.BIN", "AGENTL.BIN"]),
            (2, "deltas", {}), (3, "levels_loaded", []), (3, "rc", 124), (3, "audio", None),
            (4, "save_write_observed", False), (4, "save_bytes", 0), (4, "save_header_valid", False),
            (4, "restored_without_newyork", False), (4, "stop_reasons_load", []), (4, "rc_save", 1),
            (5, "newyork_read", 1), (5, "ny_colors", 99), (5, "movies_absent", 1),
            (5, "movies_absent", False), (6, "movie_errors", ["orphan"]),
            (6, "total_video_frames", 999), (6, "avis_decoded", ["Credits.avi"]),
        ):
            with self.subTest(index=index, field=key):
                data = report()
                data["checks"][index][key] = wrong
                self.assertFalse(summarize(data)["ok"])

    def test_zero_credits_cannot_borrow_intro_frames(self):
        data = report()
        intro, credits = data["checks"][-1]["movies"]
        intro["frames"], credits["frames"] = 20, 0
        self.assertFalse(summarize(data)["ok"])

    def test_invalid_shapes_and_private_values_never_echo(self):
        secret = "private/custom/path"
        for malformed in (None, [], {}, {"checks": [None] * 7}, {"checks": [1] * 500}):
            self.assertFalse(summarize(malformed)["ok"])
        for index, key, wrong in (
            (0, "name", []), (0, "name", "lang_rt_string"), (1, "name", secret),
            (2, "fatals", [secret]), (4, "save_bytes", 10**1000),
            (5, "stop_reasons", [secret]), (6, "movies", [None, {}]),
            (6, "movies", [dict(name=secret, frames=1)] * 1000),
        ):
            data = report()
            data["checks"][index][key] = wrong
            summary = summarize(data)
            self.assertFalse(summary["ok"])
            self.assertNotIn(secret, json.dumps(summary))
            self.assertLess(len(json.dumps(summary)), 1024)
