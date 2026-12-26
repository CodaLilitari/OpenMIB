"""Run a fixed-step comparison on two locally linked Linux test binaries."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import cross_load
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
MODES = ("shadow", "native")


def clock(text):
    rows = [s for s in text.splitlines() if s.startswith("[openmib-clock]")]
    expect(len(rows) == 1, "expected one fixed clock receipt")
    match = re.fullmatch(r"\[openmib-clock\] step_us=50 samples=([1-9]\d*) order=([0-9a-f]{16}) "
                         r"ticks=([1-9]\d*) seeded=1", rows[0])
    expect(match, "missing fixed step or single seed")
    expect(int(match[3]) < int(match[1]), "implausible timer ticks")
    return {"samples": int(match[1]), "order": match[2], "ticks": int(match[3])}


def slot(directory):
    return directory / "save" / "SAVES" / "Save0000.MiB"


def run_one(binary, mode, phase, script, root, game, edition):
    directory = root / (phase + "-" + mode)
    caps = directory / "cap"
    caps.mkdir(parents=True)
    save = slot(directory)
    save.parent.mkdir(parents=True)
    if phase == "saveload_load":
        opposite = "native" if mode == "shadow" else "shadow"
        original = slot(root / ("saveload_save-" + opposite)).read_bytes()
        save.write_bytes(original)
    args = [binary, "--game-dir", game, "--headless", "--skip-movies", "--lang", "en",
            "--save-dir", directory / "save", "--capture-dir", caps, "--script", script,
            "--max-sec", "120"]
    env = {**os.environ, "SDL_AUDIODRIVER": "dummy", "SDL_VIDEODRIVER": "dummy",
           "OM_CLOCK_STEP_US": "50"}
    run = subprocess.run(args, cwd=directory, env=env, timeout=135,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    log = directory / "host.log"
    log.write_bytes(run.stdout)
    expect(run.returncode == 0, f"{phase}-{mode} exited with {run.returncode}")
    text = run.stdout.decode("utf8", "replace")
    cross_load.check_host(text, edition)
    receipt = {"log_sha256": sha(run.stdout), "clock": clock(text),
               "copy": copy_report(text, mode), "frames": {}}
    lines = text.splitlines()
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
        delta = changed_pixels(caps / "after_load.ppm", caps / "after_load_walk.ppm")
        expect(delta > 1000, "too little change after Up")
        receipt.update(input_sha256=sha(original), slot_unchanged=True, changed_pixels=delta)
    names = re.findall(r"^\S+\s+snap\s+(\w+)", script.read_text(), re.M)
    expect(names and len(names) == len(set(names)), "missing or duplicated capture name")
    expect(sorted(names) == sorted(p.stem for p in caps.glob("*.ppm")), "capture names differ")
    expect(re.findall(r"^\[snap\] (\w+) -> ", text, re.M) == names, "wrong capture order")
    for name in names:
        receipt["frames"][name] = sha(capture(caps / (name + ".ppm")))
    return receipt


def comparison(a, b):
    expect(a["frames"] and a["frames"].keys() == b["frames"].keys(), "different capture set")
    expect(a["copy"]["mode"] == "shadow" and b["copy"]["mode"] == "native", "wrong pair")
    changed = [k for k, v in a["frames"].items() if v != b["frames"][k]]
    same_reads = all(a["copy"][k] == b["copy"][k] for k in ("calls", "bytes"))
    return {"capture_count": len(a["frames"]), "different_images": changed,
            "same_timer_ticks": a["clock"]["ticks"] == b["clock"]["ticks"],
            "same_clock_diagnostic": a["clock"] == b["clock"],
            "same_observations": a["reader"] == b["reader"], "same_copy_totals": same_reads,
            "same_logged_inputs": a["inputs"] == b["inputs"]}


def run_all(args):
    game = args.game_dir.resolve(strict=True)
    probe = args.probe.resolve(strict=True)
    scripts = args.scripts.resolve(strict=True)
    hosts = {m: getattr(args, m + "_bin").resolve(strict=True) for m in MODES}
    output = args.out.resolve()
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
        pair = {m: run_one(hosts[m], m, phase, script, output, game, edition) for m in MODES}
        pair["comparison"] = comparison(pair["shadow"], pair["native"])
        result["phases"][phase] = pair
        print(phase, json.dumps(pair["comparison"]), file=sys.stderr, flush=True)
    for mode in MODES:
        paths = [output / (p + "-" + mode) / "host.log" for p in ("part1", "part2")]
        checked = verify.verify(game, probe, traces=paths, require_fields=True, copy_mode=mode)
        result[mode + "_traces"] = checked["runtime"]
    saved = result["phases"]["saveload_save"]
    result["same_save"] = saved["shadow"]["save_sha256"] == saved["native"]["save_sha256"]
    rows = [phase["comparison"] for phase in result["phases"].values()]
    result["matching_captures"] = sum(r["capture_count"] - len(r["different_images"]) for r in rows)
    result["capture_count"] = sum(r["capture_count"] for r in rows)
    result["output_match"] = result["same_save"] and all(
        not r["different_images"] and r["same_observations"] and r["same_copy_totals"]
        and r["same_logged_inputs"] and r["same_timer_ticks"] for r in rows)
    result["same_clock_diagnostics"] = all(r["same_clock_diagnostic"] for r in rows)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("game-dir", "probe", "shadow-bin", "native-bin", "scripts", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    try:
        result = run_all(parser.parse_args())
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"Comparison failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True, indent=2))
    return 0 if result["output_match"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
