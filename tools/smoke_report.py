"""Check a saved seven-check mib-recomp receipt without opening paths or replaying it."""

CHECKS = (
    "gamepad_selftest", "lang_rt_string", "levels_part1_menu_combat_agents",
    "levels_part2_gallery_frales_undergnd_temple", "save_load_roundtrip",
    "demo_mode_missing_movies", "avi_cutscenes_and_credits",
)
AGENTS = ["AGENTK.BIN", "AGENTL.BIN", "AGENTX.BIN", "AGENTJ.BIN"]


def count(value):
    """Keep counts bounded and reject booleans, numeric strings and floats."""
    return value if type(value) is int and 0 <= value <= 0xFFFFFFFF else 0


def zero(value):
    return type(value) is int and value == 0


def audio_ok(check):
    audio = check.get("audio")
    return (isinstance(audio, dict) and count(audio.get("peak")) > 0
            and 0 < count(audio.get("nonzero_frames")) <= count(audio.get("total_frames")))


def summarize(report: dict) -> dict:
    """Validate the fixed harness's full suite. Only known labels and counts leave here."""
    failures = []
    result = dict(ok=False, failures=failures, checks=0, levels=0, agents=0,
                  save_bytes=0, demo_colors=0, credits_frames=0, total_video_frames=0)
    rows = report.get("checks") if isinstance(report, dict) else None
    if not isinstance(rows, list) or len(rows) != len(CHECKS):
        failures.append("checks")
        return result
    by_name = {}
    for row in rows:
        name = row.get("name") if isinstance(row, dict) else None
        if name not in CHECKS or name in by_name:
            failures.append("checks")
            return result
        by_name[name] = row
    result["checks"] = len(rows)
    pad, lang, first, second, save, demo, video = (by_name[name] for name in CHECKS)

    def require(condition, label):
        if not condition:
            failures.append(label)

    require(report.get("ok") is True, "report")
    require(pad.get("ok") is True and zero(pad.get("rc")), "gamepad")
    require(lang.get("ok") is True and lang.get("en_0x0409_ok") is True
            and lang.get("it_0x0410_ok") is True, "language")

    for label, check in (("part1", first), ("part2", second), ("save", save),
                         ("demo", demo), ("video", video)):
        require(check.get("ok") is True and check.get("fatals") == [], label)
        for suffix in ("_save", "_load") if check is save else ("",):
            step = suffix[1:] if suffix else label
            require(zero(check.get("rc" + suffix)), step + "_exit")
            require(check.get("stop_reasons" + suffix) == ["Script completed"], step + "_stop")

    for label, check, levels, keys, threshold in (
        ("part1", first, ["NEWYORK.MIB", "HQ.MIB", "ARCTIC.MIB", "AMAZON.MIB"],
         ("newyork_combat", "hq_walk", "arctic_walk", "amazon_walk", "swap_02_hq_k",
          "swap_03_arctic_l", "swap_04_amazon_x", "swap_04_amazon_k", "swap_04_amazon_j"), 500),
        ("part2", second, ["GALLERY.MIB", "FRALES.MIB", "UNDERGND.MIB", "TEMPLE.MIB"],
         ("gallery_walk", "frales_walk", "undergnd_walk", "temple_walk"), 200),
    ):
        if check.get("levels_loaded") == levels:
            result["levels"] += len(levels)
        else:
            failures.append(label + "_levels")
        deltas = check.get("deltas")
        require(isinstance(deltas, dict) and len(deltas) == len(keys)
                and all(count(deltas.get(key)) > threshold for key in keys), label + "_pixels")
        require(audio_ok(check), label + "_audio")
    require(count(first.get("lang_calls")) >= 2, "language_calls")
    if first.get("agents_loaded") == AGENTS:
        result["agents"] = len(AGENTS)
    else:
        failures.append("agents")

    result["save_bytes"] = count(save.get("save_bytes"))
    require(save.get("save_write_observed") is True, "save_write")
    require(save.get("save_header_valid") is True and result["save_bytes"] > 100_000, "save_header")
    require(save.get("restored_without_newyork") is True and count(save.get("after_load_colors")) >= 100
            and count(save.get("after_load_walk_delta")) > 1000, "save_restore")
    result["demo_colors"] = count(demo.get("ny_colors"))
    require(demo.get("movies_absent") is True, "demo_movies_absent")
    require(demo.get("newyork_read") is True and result["demo_colors"] >= 100, "demo_newyork")

    movies = video.get("movies")
    if not isinstance(movies, list) or not 2 <= len(movies) <= 64:
        failures.append("movies")
        return result
    names = []
    total = credits = 0
    for movie in movies:
        name = movie.get("name") if isinstance(movie, dict) else None
        if (not isinstance(name, str) or not 4 < len(name) <= 255 or not name.upper().endswith(".AVI")
                or any(c in name for c in "/\\:\0")):
            failures.append("movie_name")
            return result
        names.append(name)
        frames = count(movie.get("frames"))
        if not frames:
            failures.append("movie_frames")
            return result
        total += frames
        if name.upper() == "CREDITS.AVI":
            credits += frames
    result["credits_frames"] = credits
    result["total_video_frames"] = total
    require(video.get("movie_errors") == [] and video.get("avis_decoded") == names, "movie_pairs")
    require(0 < credits < total, "credits")
    require(total >= 20 and total == count(video.get("total_video_frames")), "video_total")
    require(audio_ok(video), "video_audio")
    result["ok"] = not failures
    return result
