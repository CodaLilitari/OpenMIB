"""Compare a native PC data index with pinned editions and optional script sources."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

MANIFEST = Path(__file__).resolve().parents[1] / "data" / "editions.json"
SCRIPT_TYPES = {".lvl", ".scn", ".sht", ".dat", ".ply", ".wpn", ".itm"}
# Only these two directory renames are established by the Italian source tree.
OLD_DIR = {"gallery": "hq", "undergnd": "arctic"}


def require(test, message):
    if not test:
        raise ValueError(message)


def bind(files, name, file):
    key = name.casefold()
    require(key not in files, f"ambiguous paths for {key}")
    files[key] = file


def read_tree(root, scripts=False):
    """Resolve names from the user's tree, never open a path taken from a script."""
    files = {}
    data_dirs = []
    for child in root.iterdir():
        key = child.name.casefold()
        if key == "data" and child.is_dir():
            data_dirs.append(child)
        elif key in ("mib.exe", "mib.bin", "rwl21.dll", "rwdl8d21.dll") and child.is_file():
            bind(files, key, child)
        elif key in ("program dlls", "shared dlls") and child.is_dir():
            for dll in child.iterdir():
                if dll.name.casefold() in ("rwl21.dll", "rwdl8d21.dll") and dll.is_file():
                    bind(files, dll.name, dll)
    require(len(data_dirs) == 1, f"expected one Data directory in {root}")
    data = data_dirs[0]
    for p in data.iterdir():
        if p.is_file() and p.suffix.lower() in (".mib", ".bin"):
            bind(files, "data/" + p.name, p)
    if scripts:
        for p in data.rglob("*"):
            if p.suffix.lower() in SCRIPT_TYPES and p.is_file():
                bind(files, p.relative_to(root).as_posix(), p)
    return files


def digest(data):
    return hashlib.sha256(data).hexdigest()


def script_id(files):
    # The relative name and content hash are both part of the evidence.
    keys = sorted(k for k in files if Path(k).suffix in SCRIPT_TYPES)
    rows = "".join(f"{k}\t{digest(files[k].read_bytes())}\n" for k in keys)
    return {"count": len(keys), "sha256": digest(rows.encode("utf-8"))}


def tokens(file, keyword):
    for line in file.read_text(encoding="latin1").splitlines():
        words = line.split("#", 1)[0].split()
        if words and words[0].lower() == keyword:
            require(len(words) >= 2, f"missing argument for {keyword} in {file}")
            yield words[1]


def scalar(file, keyword):
    items = list(tokens(file, keyword))
    require(len(items) == 1, f"expected one {keyword} in {file}")
    return int(items[0])


def resolve(files, level, raw, suffix, repairs):
    key = raw.lower().replace("\\", "/")
    if "/" not in key:
        key = f"data/{level}/{key}"
    require(key.endswith(suffix), f"unexpected reference {key}")
    if key in files:
        return files[key]
    parts = key.split("/")
    if len(parts) == 3 and parts[:2] == ["data", OLD_DIR.get(level)]:
        replacement = f"data/{level}/{parts[2]}"
        if replacement in files:
            repairs.append([key, replacement])
            return files[replacement]
    raise ValueError(f"missing {key} in {level}")


def source_index(files, level, repairs):
    manifest = files[f"data/{level}.lvl"]
    scenes = []
    for name in tokens(manifest, "scene"):
        scene = resolve(files, level, name, ".scn", repairs)
        shots = []
        for shot in tokens(scene, "shot"):
            path = resolve(files, level, shot, ".sht", repairs)
            shots.append(scalar(path, "shot"))
        scenes.append([scalar(scene, "scene"), shots])
    return {"start": scalar(manifest, "startshot"), "scenes": scenes}


def structure(index):
    return {"start": index["start"],
            "scenes": [[scene["id"], [shot["id"] for shot in scene["shots"]]]
                       for scene in index["scenes"]]}


def events(idx):
    return "".join("S" + "s" * len(group["shots"]) for group in idx["scenes"])


def compare_trace(log, edition, expected, route):
    dispatch, entry = {"retail-en-1.00": (8941, "00445390"),
                       "retail-it-1.00": (8948, "00445480")}[edition]
    require(log.count("[mib-host] Script completed after") == 1 and
            not any(s in log for s in ("Watchdog timeout", "FATAL", "stub ")),
            "incomplete or failed host script")
    require(re.search(rf"^\[mib-host\] Bound IATs: .*dispatch={dispatch}$", log, re.M)
            and re.search(rf"^\[mib-host\] Booting .* \(0x{entry}\)", log, re.M),
            "wrong runtime edition")
    require(re.search(r"^\[script\] .*click \(\d+, 82\)", log, re.M),
            "no observed start input")
    observed = []
    current = []
    for line in log.splitlines():
        match = re.match(r'^\[io\] READ\s+"C:\\DATA\\(\w+)\.mib"$', line, re.I)
        if match:
            if not observed:
                require(current == ["s"] * 3, "unexpected startup shot reads")
            current = []
            observed.append((match[1].lower(), current))
        elif line.startswith("[openmib] "):
            current.append({"[openmib] scene": "S", "[openmib] shot": "s"}[line])
    require([k for k, _ in observed] == route, "wrong or incomplete level order")
    for key, calls in observed:
        actual = "".join(calls)
        if actual != expected[key]:
            pos = next((i for i, (a, b) in enumerate(zip(actual, expected[key])) if a != b),
                       min(len(actual), len(expected[key])))
            raise ValueError(f"{key}: first reader call mismatch at {pos + 1}")
    return {"route": route, "level_reader_calls": sum(len(c) for _, c in observed),
            "pre_level_shot_calls": 3, "trace_sha256": digest(log.encode())}


def verify(root, probe, sources=None, traces=None):
    pins = json.loads(MANIFEST.read_text(encoding="utf-8"))
    files = read_tree(root)
    exe_hash = digest(files["mib.exe"].read_bytes())
    matches = [e for e in pins.values() if e["files"]["mib.exe"] == exe_hash]
    require(len(matches) == 1, f"unrecognized root executable {exe_hash}")
    pin = matches[0]
    require(set(files) == set(pin["files"]),
            f"missing or extra inputs: {sorted(set(files) ^ set(pin['files']))}")
    source = None
    if sources:
        source = read_tree(sources, scripts=True)
        require(script_id(source) == pins["it"]["scripts"], "Italian script set differs")
    repairs = []
    levels = {}
    expected_events = {}
    counts = {}
    for key, expected in sorted(pin["files"].items()):
        payload = files[key].read_bytes()
        require(digest(payload) == expected, f"{pin['id']}: wrong hash for {key}")
        if not key.endswith((".mib", ".bin")):
            continue
        result = subprocess.run([str(probe.resolve())], input=payload, capture_output=True,
                                timeout=10, check=False)
        require(result.returncode == 0, f"{key}: {result.stderr.decode(errors='replace')}")
        idx = json.loads(result.stdout)
        kind = idx["kind"]
        counts[kind] = counts.get(kind, 0) + 1
        require((kind == "Level") == key.endswith(".mib"), f"wrong type for {key}")
        if kind != "Level":
            continue
        name = Path(key).stem
        require(idx["level"] == name.upper(), f"wrong level name in {key}")
        graph = structure(idx)
        expected_events[name] = events(idx)
        if source is not None:
            reference = source_index(source, name, repairs)
            require(graph == reference, f"{key}: native index and source graph differ")
        levels[name] = {
            "start": graph["start"], "scenes": len(graph["scenes"]),
            "shots": sum(len(group[1]) for group in graph["scenes"]),
            "graph_sha256": digest(json.dumps(graph, sort_keys=True).encode()),
            "index_sha256": digest(json.dumps(idx, sort_keys=True).encode()),
        }
    require(counts == {"Level": 8, "Game Manager": 1, "Shot": 3, "Item": 5,
                       "Player": 5, "Weapon": 10}, f"unexpected headers {counts}")
    require(levels == pin["levels"], "index differs from verified reference")
    result = {"edition": pin["id"], "root_exe_sha256": exe_hash, "headers": counts,
              "source_check": source is not None, "path_repairs": repairs, "levels": levels}
    if traces:
        routes = [["newyork", "hq", "arctic", "amazon"],
                  ["newyork", "gallery", "frales", "undergnd", "temple"]]
        result["runtime"] = [
            compare_trace(path.read_text(encoding="utf-8"), pin["id"], expected_events, route)
            for path, route in zip(traces, routes, strict=True)
        ]
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", type=Path, required=True, help="extracted disc or full installation")
    ap.add_argument("--probe", type=Path, required=True, help="built openmib-probe executable")
    ap.add_argument("--sources", type=Path, help="Italian disc root for independent source check")
    ap.add_argument("--traces", type=Path, nargs=2, metavar=("PART1", "PART2"),
                    help="optional instrumented Linux host logs for both smoke routes")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    try:
        report = verify(args.root, args.probe, args.sources, args.traces)
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        print(f"Verification failed: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0
    print(f"{report['edition']}  |  {sum(report['headers'].values())} compiled headers")
    print("Level       Start   Scenes   Shots")
    for name, row in report["levels"].items():
        print(f"{name:<11} {row['start']:>5} {row['scenes']:>8} {row['shots']:>7}")
    if report["source_check"]:
        print(f"Source order and starts match after {len(report['path_repairs'])} path remaps.")
    else:
        print("Pinned data verified. Script comparison skipped.")
    if "runtime" in report:
        count = sum(part["level_reader_calls"] for part in report["runtime"])
        print(f"{count} ordered level reader entries match over two routes.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
