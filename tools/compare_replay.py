"""Run a fixed-step comparison on two locally linked Linux test binaries."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import cross_load
import file_trace
import save_evidence
import store_evidence
from cross_load import capture, changed_pixels, sha
from shot_evidence import copy_report, expect
import verify

# Files emitted by the reference's smoke suite at 909dd91. An altered input
# schedule is a separate experiment, not the baseline reported in the docs.
SCRIPTS = {
    "saveload_save": "ae9a5d7d61059bdd6c2fbbeb5341ef70ff5bea9c54b41b61d279994671067f1a",
    "saveload_load": "21446aedccf8a054b5fe6f04d658a8b4c41ea8514a4cb1904857ef60766f976e",
    "part1": "27103b2cd0c6b3260b324417e5e90d00008d8f339f080985bd2242d70a8ed73a",
    "part2": "1c229c173b881187aa78b5ed7d124ca1ea68844adc0d1cd6ae04069c16bc69fd",
}
# Additional paired New York experiment, outside the four reference schedules.
ACTIONS = {
    "ny_idle": "2cf1ca4900848cf17f51f0484709508d649ff38b5f5096dffe62602225e3aedd",
    "ny_fire": "5b0734413f86ce3b33eb001a8b82261e7a0af76656f4b41cfa28c77e9296691d",
}
# Separate weapon trials. A control and a live trigger use identical saves.
FOLLOW_UP = {
    "ny_resume": "b5215750149b0e7c81a0c5bf8bc372a09a8a8eca0f1f951ae94330e85ad7b8ad",
    "ny_again": "f69d7837e8597f70236ac3456da540a60b9a196ec09836798c11bc5b24c324b2",
    "ny_second_load": "ca445ccc06d7aa4806343edab9efe1aab5a85063ced346589e23e1946f2a3b4e",
    "ny_empty": "8a5ffb122e5e96b6bdb918108d2befc6b06bca081a59f4cd171ba0bf49378ca3",
}
MODES = ("shadow", "native")


def clock(text):
    rows = [s for s in text.splitlines() if s.startswith("[openmib-clock]")]
    expect(len(rows) == 1, "expected one fixed clock receipt")
    match = re.fullmatch(r"\[openmib-clock\] step_us=50 samples=([1-9]\d*) order=([0-9a-f]{16}) "
                         r"ticks=([1-9]\d*) seeded=1", rows[0])
    expect(match, "missing fixed step or single seed")
    expect(int(match[3]) < int(match[1]), "implausible timer ticks")
    return {"samples": int(match[1]), "order": match[2], "ticks": int(match[3])}


def media_receipt(text, edition):
    """Return opt-in presentation settings and observed host activity, if enabled."""
    lines = text.splitlines()
    headers = [s for s in lines if s.startswith("[om-media] edition=")]
    if not headers:
        return None
    reports = [s for s in lines if s.startswith("[om-media] rate=")]
    expect(len(headers) == len(reports) == 1, "incomplete media report")
    head = re.fullmatch(r"\[om-media\] edition=(it|en) rate=(44100|48000) picture=([012]) "
                        r"movies=0 files=(\d+) scenes=(\d+)", headers[0])
    row = re.fullmatch(r"\[om-media\] rate=(\d+) audio=(\d+) pages=(\d+) pictures=(\d+) "
                       r"scenes=(\d+) protected=(\d+) overs=(\d+)", reports[0])
    expect(head and row and head[1] == edition and head[2] == row[1], "invalid media report")
    hz, picture, files, scenes = map(int, head.groups()[1:])
    _, audio, pages, presented, hits, protected, overs = map(int, row.groups())
    expect(files <= 4096 and scenes <= 1024 and hits <= presented and (scenes or not hits)
           and (files or not (audio or pages)) and (hz == 48000 or not (audio or overs)),
           "inconsistent media report")
    return {"options": {"rate": hz, "picture": picture, "files": files, "scenes": scenes},
            "audio": audio, "pages": pages, "pictures": presented, "backdrops": hits,
            "protected": protected, "overs": overs}


def mixer(text, ticks, rate=44100):
    rows = [s for s in text.splitlines() if s.startswith("[openmib-mix]")]
    fingerprints = [s for s in text.splitlines() if s.startswith("[openmib-pcm]")]
    cursors = [s for s in text.splitlines() if s.startswith("[openmib-cursor]")]
    if not rows:
        expect(not fingerprints and not cursors, "samples without mixer")
        return None
    expect(len(rows) == 1 and rate in (44100, 48000), "expected one mixer receipt")
    m = re.fullmatch(rf"\[openmib-mix\] hz={rate} frames=1024 origin=([1-9]\d*) blocks=([1-9]\d*)",
                     rows[0])
    expect(m, "invalid mixer receipt")
    epoch, blocks = map(int, m.groups())
    expect(epoch < ticks and blocks == (ticks-epoch) * 50 * rate // (1024 * 1000000),
           "wrong mixer block count")
    result = {"origin": epoch, "blocks": blocks, "rate": rate, "frames": 1024}
    if cursors:
        expect(len(cursors) == 1, "duplicate cursor receipt")
        cursor = re.fullmatch(r"\[openmib-cursor\] samples=([1-9]\d*) queries=(\d+)", cursors[0])
        expect(cursor and int(cursor[1]) == blocks + int(cursor[2]), "inconsistent cursor reads")
        result["cursor_queries"] = int(cursor[2])
    if fingerprints:
        expect(len(fingerprints) == 1, "duplicate PCM fingerprint")
        p = re.fullmatch(r"\[openmib-pcm\] order=([0-9a-f]{16}) peak=(\d+) full_scale=(\d+)",
                         fingerprints[0])
        expect(p and int(p[2]) <= 32768 and int(p[3]) <= blocks * 2048
               and (int(p[2]) >= 32767) == (int(p[3]) > 0), "invalid PCM fingerprint")
        result["pcm"] = {"order": p[1], "peak": int(p[2]), "full_scale": int(p[3])}
    return result


def timer(text):
    rows = [s for s in text.splitlines() if s.startswith("[openmib-timer]")]
    if not rows:
        return None
    expect(len(rows) == 1, "expected one multimedia timer receipt")
    m = re.fullmatch(r"\[openmib-timer\] period_ms=250 starts=([1-9]\d*) fired=([1-9]\d*) "
                     r"order=([0-9a-f]{16})", rows[0])
    expect(m and int(m[2]) >= int(m[1]), "invalid multimedia timer receipt")
    return {"period_ms": 250, "starts": int(m[1]), "fired": int(m[2]), "order": m[3]}


def slot(directory, index=0):
    return directory / "save" / "SAVES" / f"Save{index:04d}.MiB"


def run_one(binary, mode, phase, script, root, game, edition, input_save=None, plan=None, *, slots=()):
    directory = root / (phase + "-" + mode)
    caps = directory / "cap"
    caps.mkdir(parents=True)
    save = slot(directory)
    save.parent.mkdir(parents=True)
    if phase == "saveload_load":
        if input_save is None:
            input_save = other_save(root, mode)
        save.write_bytes(input_save)
    if slots:
        expect(phase in FOLLOW_UP and len(slots) <= 2, "unexpected save inputs")
        for index, payload in enumerate(slots):
            with slot(directory, index).open("xb") as stream:
                stream.write(payload)
    args = [binary, "--game-dir", game, "--headless", "--skip-movies", "--lang", "en",
            "--save-dir", directory / "save", "--capture-dir", caps, "--script", script,
            "--max-sec", "120"]
    env = {**os.environ, "SDL_AUDIODRIVER": "dummy", "SDL_VIDEODRIVER": "dummy",
           "OM_CLOCK_STEP_US": "50"}
    env.pop("OPENMIB_MEDIA", None)
    if plan:
        env["OPENMIB_MEDIA"] = str(plan)
    run = subprocess.run(args, cwd=directory, env=env, timeout=135,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    log = directory / "host.log"
    log.write_bytes(run.stdout)
    expect(run.returncode == 0, f"{phase}-{mode} exited with {run.returncode}")
    return read_one(mode, phase, root, edition, input_save, script)


def other_save(root, mode):
    opposite = "native" if mode == "shadow" else "shadow"
    return slot(root / ("saveload_save-" + opposite)).read_bytes()


def read_one(mode, phase, root, edition, original=None, script=None):
    directory = root / (phase + "-" + mode)
    caps = directory / "cap"
    save = slot(directory)
    if script is None:
        script = root / (phase + ".script")
    expected = {**SCRIPTS, **ACTIONS, **FOLLOW_UP}[phase]
    expect(script.stat().st_size < 65536 and sha(script.read_bytes()) == expected,
           "wrong script schedule")
    if phase == "saveload_load" and original is None:
        original = other_save(root, mode)
    log = directory / "host.log"
    expect(log.stat().st_size <= 32*1024*1024, "oversized host log")
    raw = log.read_bytes()
    text = raw.decode("utf8", "replace")
    cross_load.check_host(text, edition)
    receipt = {"log_sha256": sha(raw), "clock": clock(text),
               "copy": copy_report(text, mode), "frames": {}}
    stores = store_evidence.read(text, mode, phase)
    if stores is not None:
        receipt['stores'] = stores
    scale = 1
    rate = 44100
    media = media_receipt(text, edition)
    if media:
        receipt["media"] = media
        opts = media["options"]
        rate = opts["rate"]
        scale = 2 if opts["picture"] else None if opts["scenes"] else 1
    receipt["mixer"] = mixer(text, receipt["clock"]["ticks"], rate)
    if media:
        pcm = (receipt["mixer"] or {}).get("pcm")
        expect(pcm and (rate != 48000 or pcm["peak"] <= 30801), "missing or over-limit mix")
    receipt["timer"] = timer(text)
    expect(not receipt["timer"] or receipt["mixer"], "timer without mixer")
    lines = text.splitlines()
    outer = [s for s in lines if s.startswith(file_trace.PREFIX)]
    for key, marker in (("icons", file_trace.ICON), ("weapons", file_trace.WEAPON)):
        values = [s for s in lines if s.startswith(marker)]
        if values:
            receipt[key] = sha("\n".join(values).encode())
    if outer:
        receipt["files"] = sha("\n".join(outer).encode())
    for key, prefix in (("reader", "[openmib]"), ("inputs", "[script] +")):
        events = [s for s in lines if s.startswith(prefix)]
        expect(events, f"no {key} events")
        receipt[key] = sha("\n".join(events).encode())
    if phase == "saveload_save":
        cross_load.check_save(text, mode, edition)
        payload = save.read_bytes()
        expect(len(payload) > 100000 and b"Save Game File" in payload[:64], "missing saved state")
        receipt.update(save_sha256=sha(payload), save_bytes=len(payload))
    if phase == "saveload_load":
        cross_load.check_log(text, mode, edition)
        expect(original == save.read_bytes(), "input save changed")
        delta = changed_pixels(caps / "after_load.ppm", caps / "after_load_walk.ppm", scale)
        expect(delta > 1000 * (scale or 1) ** 2, "too little change after Up")
        receipt.update(input_sha256=sha(original), slot_unchanged=True, changed_pixels=delta)
    names = re.findall(r"^\S+\s+snap\s+(\w+)", script.read_text(), re.M)
    expect(names and len(names) == len(set(names)), "missing or duplicated capture name")
    expect(sorted(names) == sorted(p.stem for p in caps.glob("*.ppm")), "capture names differ")
    expect(re.findall(r"^\[snap\] (\w+) -> ", text, re.M) == names, "wrong capture order")
    for name in names:
        receipt["frames"][name] = sha(capture(caps / (name + ".ppm"), scale))
    return receipt


def comparison(a, b):
    expect(a["frames"] and a["frames"].keys() == b["frames"].keys(), "different capture set")
    expect(a["copy"]["mode"] == "shadow" and b["copy"]["mode"] == "native", "wrong pair")
    changed = [k for k, v in a["frames"].items() if v != b["frames"][k]]
    left, right = (r["copy"] for r in (a, b))
    same_reads = (left.get("inventory") == right.get("inventory") and all(
        left.get("transfers", left)[k] == right.get("transfers", right)[k] for k in ("calls", "bytes")))
    return {"capture_count": len(a["frames"]), "different_images": changed,
            "same_timer_ticks": a["clock"]["ticks"] == b["clock"]["ticks"],
            "same_clock_diagnostic": a["clock"] == b["clock"],
            "same_observations": a["reader"] == b["reader"], "same_copy_totals": same_reads,
            "same_file_observations": (a.get("files") == b.get("files") and
                                       a.get("icons") == b.get("icons") and
                                       a.get("weapons") == b.get("weapons")),
            "same_mixer": a.get("mixer") == b.get("mixer"),
            "same_media": a.get("media") == b.get("media"),
            "same_timer": a.get("timer") == b.get("timer"),
            "same_logged_inputs": a["inputs"] == b["inputs"]}


def matched(row):
    return not row["different_images"] and all(row[k] for k in (
        "same_observations", "same_copy_totals", "same_logged_inputs", "same_timer_ticks",
        "same_file_observations", "same_mixer", "same_media", "same_timer"))


def load_evidence(root, receipts, probe, edition, prepared):
    checked = {}
    for mode in MODES:
        directory = root / ("saveload_load-" + mode)
        payload = slot(directory).read_bytes()
        log = (directory / "host.log").read_bytes()
        expect(sha(payload) == receipts[mode]["input_sha256"] and sha(log) == receipts[mode]["log_sha256"],
               "load inputs or log changed")
        checked[mode] = save_evidence.check_load(probe, payload, log.decode("utf8", "replace"),
                                                 edition, mode, prepared)
    return checked


def repeated_load(a, b):
    """Same lane and input, separate directories. Log paths and diagnostic polls may vary."""
    return (a["clock"]["ticks"] == b["clock"]["ticks"] and a.get("icons") == b.get("icons")
            and a.get("weapons") == b.get("weapons") and a.get("media") == b.get("media") and all(
        a[k] == b[k] for k in ("input_sha256", "frames", "copy", "inputs", "reader", "files", "timer", "mixer")))


def controls(game, probe, edition, hosts, output, saves, prepared, plan=None):
    """Run four fresh overlays, or read them when no hosts are supplied."""
    result = {}
    script = output / "saveload_load.script"
    expect(sha(script.read_bytes()) == SCRIPTS["saveload_load"], "control script changed")
    for origin in MODES:
        base = output / ("control-from-" + origin)
        if hosts is None:
            pair = {m: read_one(m, "saveload_load", base, edition, saves[origin], script) for m in MODES}
        else:
            pair = {m: run_one(hosts[m], m, "saveload_load", script, base, game, edition,
                               input_save=saves[origin], plan=plan) for m in MODES}
        expect(all(pair[m]["input_sha256"] == sha(saves[origin]) for m in MODES),
               "control used the wrong input")
        pair["comparison"] = comparison(pair["shadow"], pair["native"])
        pair["loads"] = load_evidence(base, pair, probe, edition, prepared)
        result[origin] = pair
    return result


def run_all(args):
    # Each media experiment uses one verified plan across all processes. Do
    # not allow an inherited environment to change an unenhanced comparison.
    if not (args.audio or args.textures or args.mix48 or args.picture != "off"):
        return run_verified(args, None)
    import play_media
    from contextlib import redirect_stdout
    with redirect_stdout(sys.stderr), play_media.plan(
            args.game_dir.resolve(strict=True), args.audio, args.textures,
            args.mix48, args.picture) as (region, plan):
        manifests = {name: sha((p / "pack.json").read_bytes()) for name, p in
                     (("audio", args.audio), ("textures", args.textures)) if p}
        lines = plan.read_text(encoding="utf-8").splitlines()
        scenes = sum(s.startswith("scene\t") for s in lines[1:])
        settings = {"rate": 48000 if args.audio or args.mix48 else 44100,
                    "picture": ("off", "detail", "shadows").index(args.picture),
                    "files": len(lines) - 1 - scenes, "scenes": scenes}
        result = run_verified(args, plan)
        expect(region == result["edition"] and result.get("presentation") == settings,
               "requested media settings missing")
        result["packs"] = manifests
        return result


def run_verified(args, plan):
    game = args.game_dir.resolve(strict=True)
    require_files = (args.require_writes or args.require_typed or args.require_files or args.save_controls or args.require_inventory
                     or args.require_icons or args.require_weapons)
    probe = args.probe.resolve(strict=True)
    scripts = args.scripts.resolve(strict=True)
    hosts = {m: getattr(args, m + "_bin").resolve(strict=True) for m in MODES}
    from media_common import external
    output = external(args.out, *[p for p in (args.audio, args.textures) if p])
    for source in (game, scripts, cross_load.ROOT):
        expect(output != source and source not in output.parents, "use fresh external output")
    ids = {mode: sha(host.read_bytes()) for mode, host in hosts.items()}
    expect(ids["native"] != ids["shadow"], "identical hosts")
    baseline = verify.verify(game, probe)
    edition = {"retail-it-1.00": "it", "retail-en-1.00": "en"}[baseline["edition"]]
    schedules = {p: (scripts / (p + ".script")).read_bytes() for p in SCRIPTS}
    expect({k: sha(v) for k, v in schedules.items()} == SCRIPTS, "wrong script schedule")
    output.mkdir(parents=True, exist_ok=False)
    result = {"edition": edition, "hosts": ids, "schedules": SCRIPTS, "phases": {}}
    for phase, schedule in schedules.items():
        script = output / (phase + ".script")
        script.write_bytes(schedule)
        pair = {m: run_one(hosts[m], m, phase, script, output, game, edition, plan=plan) for m in MODES}
        pair["comparison"] = comparison(pair["shadow"], pair["native"])
        result["phases"][phase] = pair
        print(phase, json.dumps(pair["comparison"]), file=sys.stderr, flush=True)
    return validate(result, game, probe, output, hosts, require_files, args.require_mixer or args.require_sync,
                    args.require_sync, args.save_controls, args.require_inventory, args.require_icons,
                    require_weapons=args.require_weapons, plan=plan, require_typed=args.require_typed,
                    require_writes=args.require_writes)


def recheck(game, probe, edition, output, require_sync=False, require_controls=False,
            require_inventory=False, require_icons=False, require_weapons=False, require_typed=False,
            require_writes=False):
    """Recompute a file-traced run from its artifacts. No hosts or saved JSON are executed."""
    result = {"edition": edition, "hosts": None, "schedules": SCRIPTS, "phases": {}}
    for phase in SCRIPTS:
        pair = {m: read_one(m, phase, output, edition) for m in MODES}
        pair["comparison"] = comparison(pair["shadow"], pair["native"])
        result["phases"][phase] = pair
    has_controls = any((output / ("control-from-" + m)).exists() for m in MODES)
    return validate(result, game, probe, output, None, True, require_sync, require_sync,
                    has_controls or require_controls, require_inventory, require_icons,
                    require_weapons=require_weapons, require_typed=require_typed, require_writes=require_writes)


def validate(result, game, probe, output, hosts, require_files, require_mixer, require_sync, save_controls,
             require_inventory=False, require_icons=False, plan=None, require_weapons=False, require_typed=False,
             require_writes=False):
    edition = result["edition"]
    result["weapon_writes"] = store_evidence.summary(result["phases"].values(), require_writes)
    if result["weapon_writes"]:
        require_typed = require_sync = require_mixer = True
    receipts = [pair[m] for pair in result["phases"].values() for m in MODES]
    typed = ["inventory" in row["copy"] for row in receipts]
    if require_typed or any(typed):
        expect(all(typed), "missing or mixed typed inventory adapters")
        require_files = require_icons = require_weapons = require_inventory = True
    for key, required in (("files", require_files), ("icons", require_icons), ("weapons", require_weapons),
                          ("mixer", require_mixer),
                          ("timer", require_sync)):
        present = [bool(row.get(key)) for row in receipts]
        expect(all(present) or not (required or any(present)), f"missing or mixed {key} observations")
    options = [r.get("media", {}).get("options") for r in receipts]
    expect(all(o == options[0] for o in options), "media changed across phases")
    if options[0]:
        result["presentation"] = options[0]
    if hosts:
        expect(bool(plan) == bool(options[0]), "media active without requested plan or plan ignored")
    saved = result["phases"]["saveload_save"]
    for mode in MODES:
        paths = [output / (p + "-" + mode) / "host.log" for p in ("part1", "part2")]
        save_log = None
        if saved[mode].get("files"):
            raw = (output / ("saveload_save-" + mode) / "host.log").read_bytes()
            expect(sha(raw) == saved[mode]["log_sha256"], "save log changed")
            save_log = raw.decode("utf8")
        checked = verify.verify(game, probe, traces=paths, require_fields=True, copy_mode=mode,
                                require_files=require_files, require_inventory=require_inventory,
                                require_icons=require_icons, require_weapons=require_weapons, save_log=save_log)
        expect(checked["edition"] == f"retail-{edition}-1.00", "wrong replay edition")
        result[mode + "_traces"] = checked["runtime"]
        if save_log is not None:
            result.setdefault("save_traces", {})[mode] = checked["save_trace"]
    result["same_save"] = saved["shadow"]["save_sha256"] == saved["native"]["save_sha256"]
    if receipts[0].get("files"):
        prepared = save_evidence.startup(game, probe, edition)
        saves = {m: slot(output / ("saveload_save-" + m)).read_bytes() for m in MODES}
        loaded = result["phases"]["saveload_load"]
        for mode, other in zip(MODES, reversed(MODES), strict=True):
            if result["weapon_writes"]:
                layout, _ = save_evidence.inspect(probe, saves[mode])
                store_evidence.match(saved[mode]["stores"], saves[mode], layout)
            expect(saved[mode]["save_sha256"] == sha(saves[mode]) == loaded[other]["input_sha256"],
                   "cross-load input changed")
        result["loads"] = load_evidence(output, loaded, probe, edition, prepared)
        result["save_comparison"] = save_evidence.differences(
            result["loads"]["native"]["input"], result["loads"]["shadow"]["input"])
        if save_controls:
            result["controls"] = controls(game, probe, edition, hosts, output, saves, prepared, plan)
            for origin, lane in zip(MODES, reversed(MODES), strict=True):
                pair = result["controls"][origin]
                pair["comparison"]["repeats_cross_load"] = repeated_load(loaded[lane], pair[lane])
            expect(all(bool(pair[m].get(k)) == bool(loaded[m].get(k))
                       for pair in result["controls"].values() for m in MODES for k in ("files", "icons", "weapons", "mixer", "timer")),
                   "inconsistent control coverage")
            if result["weapon_writes"]:
                expect(all(pair[m].get("stores") == [] for pair in result["controls"].values()
                           for m in MODES), "missing write checks on load controls")
    rows = [phase["comparison"] for phase in result["phases"].values()]
    result["matching_captures"] = sum(r["capture_count"] - len(r["different_images"]) for r in rows)
    result["capture_count"] = sum(r["capture_count"] for r in rows)
    # Matching controls never waive a difference in the original pair.
    result["output_match"] = (result["same_save"] and all(map(matched, rows)) and
                              all(matched(p["comparison"]) and p["comparison"]["repeats_cross_load"]
                                  for p in result.get("controls", {}).values()))
    result["same_clock_diagnostics"] = all(r["same_clock_diagnostic"] for r in rows)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("game-dir", "probe", "shadow-bin", "native-bin", "scripts", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--audio", type=Path, help="test a verified local WAV bank")
    parser.add_argument("--mix48", action="store_true", help="test 48 kHz output")
    parser.add_argument("--picture", choices=["off", "detail", "shadows"], default="off")
    parser.add_argument("--textures", type=Path, help="test a verified local art pack")
    parser.add_argument("--require-files", action="store_true", help="reject traces without file observations")
    parser.add_argument("--require-inventory", action="store_true", help="require inventory fingerprints")
    parser.add_argument("--require-typed", action="store_true", help="require typed inventory adapter receipts")
    parser.add_argument("--require-writes", action="store_true", help="verify saved weapon transfers")
    parser.add_argument("--require-weapons", action="store_true", help="require observed weapon settings")
    parser.add_argument("--require-icons", action="store_true", help="require inventory icon assignments")
    parser.add_argument("--require-mixer", action="store_true", help="require clock-driven mixer receipts")
    parser.add_argument("--require-sync", action="store_true",
                        help="require both fixed mixer and multimedia timer receipts")
    parser.add_argument("--save-controls", action="store_true",
                        help="also load each save in both modes, requires file observations")
    try:
        result = run_all(parser.parse_args())
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"Comparison failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True, indent=2))
    return 0 if result["output_match"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
