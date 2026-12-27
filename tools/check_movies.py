"""Audit user-owned retail movies with the same decoder as the optional media host."""
import argparse
import json
from pathlib import Path
import shlex
import subprocess
import tempfile

from link_media import patch, PINS
from media_common import ROOT, child, external, inventory, require, sha


def compile_probe(reference, chain, temp):
    runtime = reference / "src/runtime"
    hle = chain / "runtime/win32hle"
    raw = (runtime / "mib_avi.c").read_bytes().replace(b"\r\n", b"\n")
    require(sha(raw) == PINS["mib_avi.c"], "unrecognized reference decoder")
    (temp / "mib_avi.c").write_text(patch("mib_avi.c", raw.decode()), encoding="utf-8")
    exe = temp / "check-movie"
    flags = subprocess.check_output(["pkg-config", "--libs", "--cflags", "sdl2", "libavcodec",
                                     "libavformat", "libavutil", "libswscale", "libswresample"],
                                    text=True, timeout=20)
    includes = (temp, ROOT / "tools", ROOT / "include", runtime, hle, chain / "runtime",
                chain / "runtime/recomp32")
    subprocess.run(["gcc", "-std=gnu11", "-O3", "-Wall", "-Wextra", "-DMIB_WITH_FFMPEG",
                    "-DRECOMP_MEM_BASE=0x100000000000ull", "-DRECOMP_LOCAL_REGS", "-DRECOMP_RETADDR=0u",
                    *("-I" + str(x) for x in includes), ROOT / "tools/movie_probe.c",
                    ROOT / "src/movie.c", ROOT / "src/media.c", *shlex.split(flags), "-lm", "-o", exe],
                   timeout=180, check=True)
    return exe


def check(exe, source):
    run = subprocess.run([exe, source], text=True, capture_output=True, timeout=150)
    entry = json.loads(run.stdout) if run.stdout else {}
    pts = subprocess.check_output(["ffprobe", "-v", "error", "-threads", "1", "-select_streams",
                                   "v:0", "-show_entries", "frame=best_effort_timestamp",
                                   "-of", "csv=p=0", source], text=True, timeout=120)
    times = [int(t.split(",")[0]) for t in pts.splitlines() if t]
    if entry:
        require(entry["max_queue"] + 4096 < 1 << 18, f"movie stream queue too small for {source.name}")
        entry["decoded"] = len(times)
        entry["held"] = entry["expected"] - len(times)
        order = 0
        for tick in times:
            order = (order * 16777619 ^ tick) & ((1 << 64) - 1)
        require(order == entry["pts_order"] and len(times) == entry["frames"]
                and sum(times) == entry["pts_sum"]
                and entry["held"] >= 0, f"video timing mismatch for {source.name}")
    entry.update(status=run.returncode, sha256=sha(source.read_bytes()))
    if run.returncode:
        entry["error"] = run.stderr[-600:]
    return entry


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("chain", type=Path)
    parser.add_argument("disc", type=Path)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    output = external(args.report, args.reference, args.chain, args.disc)
    require(not args.report.is_symlink() and not output.exists(), "use a fresh report path")
    movies = inventory(child(args.disc, "Movies"), {".avi"})
    require(movies, "no AVI files found")
    with tempfile.TemporaryDirectory(dir=output.parent, prefix="om-movies-") as tmp:
        exe = compile_probe(args.reference, args.chain, Path(tmp))
        result = {}
        for name, source in movies.items():
            row = result[name] = check(exe, source)
            print(name, row["status"], row.get("frames", 0), flush=True)
    with output.open("x", encoding="utf-8") as f:
        json.dump(result, f, indent=2)
    return int(any(x["status"] for x in result.values()))


if __name__ == "__main__":
    raise SystemExit(main())
