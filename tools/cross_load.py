"""Opt-in Linux cross-load test. Run two trusted local hosts in fresh save overlays."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

from shot_evidence import copy_report, expect

ROOT = Path(__file__).resolve().parents[1]
PINS = ROOT / "data" / "editions.json"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def only(parent, key):
    matches = [p for p in parent.iterdir() if p.name.casefold() == key.casefold()]
    expect(len(matches) == 1 and matches[0].is_file(), f"expected one {key}")
    return matches[0]


def capture(p, scale=1):
    expect(scale in (None, 1, 2) and p.stat().st_size <= 1280 * 960 * 3 + 32,
           "invalid capture size")
    data = p.read_bytes()
    if scale is None:
        scale = 2 if data.startswith(b"P6\n1280 960\n") else 1
    header = f"P6\n{640 * scale} {480 * scale}\n255\n".encode()
    expect(data.startswith(header) and len(data) == len(header) + 640 * 480 * 3 * scale * scale,
           "unexpected capture layout")
    return memoryview(data)[len(header):]


def changed_pixels(a, b, scale=1):
    x, y = capture(a, scale), capture(b, scale)
    expect(len(x) == len(y), "capture dimensions changed during walk")
    return sum(x[i:i+3] != y[i:i+3] for i in range(0, len(x), 3))


def check_host(text, edition):
    dispatch, entry = {"it": (8948, "00445480"), "en": (8941, "00445390")}[edition]
    expect(re.search(rf"^\[mib-host\] Bound IATs: .*dispatch={dispatch}$", text, re.M)
           and re.search(rf"^\[mib-host\] Booting .* \(0x{entry}\)", text, re.M),
           "unexpected host build")
    expect(text.count("[mib-host] Script completed after") == 1 and
           not any(x in text for x in ("FATAL", "Watchdog timeout", "stub ", "[openmib] invalid")),
           "incomplete run")


def check_save(text, mode, edition):
    check_host(text, edition)
    data = text.upper()
    events = []
    for operation, path in re.findall(r'^\[IO\] (READ|WRITE)\s+"([^"]+)"', data, re.M):
        if operation == "READ" and path in (r"C:\DATA\NEWYORK.MIB", r"C:\DATA\ARCTIC.MIB",
                                             r"C:\DATA\AGENTK.BIN"):
            events.append(path.rsplit("\\", 1)[1])
        if operation == "WRITE" and path == r"C:\SAVES\SAVE0000.MIB":
            events.append("SAVE")
    expect(events == ["NEWYORK.MIB", "ARCTIC.MIB", "AGENTK.BIN", "SAVE"],
           "missing Arctic / K save sequence")
    receipt = copy_report(text, mode)
    expect(mode or receipt is None, "expected an unmodified reference host")
    return receipt


def check_log(text, mode, edition):
    check_host(text, edition)
    reads = list(re.finditer(r'^\[io\] READ\s+"([^"]+)"', text, re.M | re.I))
    expect(not any(m[1].upper().endswith(".MIB") and
                   m[1].upper() != r"C:\SAVES\SAVE0000.MIB" for m in reads),
           "another save or fresh level opened")
    save = [m.start() for m in reads if m[1].upper() == r"C:\SAVES\SAVE0000.MIB"]
    clicks = [m.start() for m in re.finditer(r"^\[script\] \+\d+\.\d+s click \(496, 80\)", text, re.M)]
    preview = re.search(r"^\[snap\] load_preview -> ", text, re.M)
    expect(not re.search(r'^\[io\] WRITE\s+"[^"]*SAVE0000\.MIB"', text, re.M | re.I),
           "load overwrote save")
    before = re.search(r"^\[snap\] after_load -> .*?\bcolors=(\d+),", text, re.M)
    walk = re.search(r"^\[script\] \+\d+\.\d+s keydown UP\b", text, re.M)
    after = re.search(r"^\[snap\] after_load_walk -> .*?\bcolors=(\d+),", text, re.M)
    expect(preview and before and len(clicks) == 2 and clicks[0] < preview.start() < clicks[1]
           and any(clicks[1] < pos < before.start() for pos in save), "no load read after preview")
    expect(walk and after and before.start() < walk.start() < after.start()
           and min(int(before[1]), int(after[1])) >= 100, "missing capture, input or color evidence")
    receipt = copy_report(text, mode)
    expect(mode or receipt is None, "expected an unmodified reference host")
    return receipt


def reload_save(host, data, script, game, work, native, edition):
    work.mkdir()
    captures = work / "captures"
    saves = work / "overlay" / "SAVES"
    saves.mkdir(parents=True)
    captures.mkdir()
    slot = saves / "Save0000.MiB"
    slot.write_bytes(data)
    args = [host, "--game-dir", game, "--save-dir", saves.parent, "--capture-dir", captures,
            "--script", script, "--lang", "en", "--skip-movies", "--headless", "--max-sec", "40"]
    env = {**os.environ, "SDL_VIDEODRIVER": "dummy", "SDL_AUDIODRIVER": "dummy"}
    p = subprocess.run(args, cwd=work, env=env, timeout=55, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    (work / "host.log").write_bytes(p.stdout)
    expect(p.returncode == 0, f"host stopped with status {p.returncode}")
    receipt = check_log(p.stdout.decode("utf-8", "replace"), "native" if native else None, edition)
    expect(slot.read_bytes() == data, "save changed during test")
    delta = changed_pixels(captures / "after_load.ppm", captures / "after_load_walk.ppm")
    expect(delta > 1000, "insufficient pixel change following Up")
    return {"binary_sha256": sha(host.read_bytes()), "input_sha256": sha(data), "bytes": len(data),
            "log_sha256": sha(p.stdout), "changed_pixels": delta, "buffer_copy": receipt,
            "read_save_without_level": True, "slot_unchanged": True}


def run(args):
    game = args.game_dir.resolve(strict=True)
    stock = args.stock_bin.resolve(strict=True)
    native = args.native_bin.resolve(strict=True)
    expect(stock != native and sha(stock.read_bytes()) != sha(native.read_bytes()), "identical hosts")
    pins = json.loads(PINS.read_text(encoding="utf-8"))
    exe = sha(only(game, "mib.exe").read_bytes())
    editions = [key for key, row in pins.items() if row["files"]["mib.exe"] == exe]
    expect(len(editions) == 1, "unknown edition")
    edition, = editions
    inputs, scripts = [], []
    for root, mode in ((args.stock_run, None), (args.native_run, "native")):
        check_save((root / "saveload_save.log").read_text(errors="replace"), mode, edition)
        data = only(root / "saveload_overlay" / "SAVES", "save0000.mib").read_bytes()
        expect(100000 < len(data) < 16 * 1024 * 1024 and b"Save Game File" in data[:64],
               "unexpected save input")
        inputs.append(data)
        scripts.append((root / "saveload_load.script").read_bytes())
    expect(scripts[0] == scripts[1], "different input scripts")
    out = args.out.resolve()
    for source in (ROOT, game, args.stock_run.resolve(), args.native_run.resolve()):
        expect(out != source and source not in out.parents, "use a fresh external output directory")
    out.mkdir(parents=True, exist_ok=False)
    script = out / "reload.script"
    script.write_bytes(scripts[0])
    result = {"edition": edition, "script_sha256": sha(scripts[0]),
              "saves_identical": inputs[0] == inputs[1],
              "stock_loads_native": reload_save(stock, inputs[1], script, game, out / "stock", False, edition),
              "native_loads_stock": reload_save(native, inputs[0], script, game, out / "native", True, edition)}
    print(json.dumps(result, indent=2, sort_keys=True))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("game-dir", "stock-bin", "native-bin", "stock-run", "native-run", "out"):
        parser.add_argument("--" + name, required=True, type=Path)
    try:
        run(parser.parse_args())
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        print(f"Cross-load failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
