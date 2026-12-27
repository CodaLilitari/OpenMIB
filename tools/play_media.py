"""Verify local replacements and launch an optional OpenMIB media host."""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import tempfile

from media_common import (MAX_FILES, MAX_SCENES, VERSION, child, edition, external,
                          inventory, key_for, plain, require, sha)
from hd_audio import RATE, parse, read_clip, scale_loops
from hd_textures import COMMON_CURSORS, PAGES, inspect_bmp, pair_size, palette_table, unpack_pair


def pack_entries(root, region, kind):
    root = plain(root).resolve(strict=True)
    marker = plain(root / "pack.json")
    require(marker.stat().st_size < 8 * 1024 * 1024, "oversized manifest")
    meta = json.loads(marker.read_bytes())
    require(meta["format"] == VERSION and meta["edition"] == region and meta["kind"] == kind,
            "pack type, edition or format mismatch")
    entries = meta["entries"]
    require(isinstance(entries, dict) and 0 < len(entries) <= MAX_FILES + MAX_SCENES, "invalid pack size")
    require(all(isinstance(m, dict) for m in entries.values()), "invalid pack entry")
    return entries


def check_audio(raw, data, key):
    src, out = parse(raw, retail=True), parse(data)
    require((out.rate, out.bits, out.channels, out.frames, out.sampler)
            == (RATE, 16, src.channels, src.target_frames(), scale_loops(src)[0]),
            f"wrong audio layout, timing or loops for {key}")
    return src, out


def verify_bank(game, region, root, kind, *, deep=True):
    """Only exact paths with matching original AND replacement content are exposed."""
    root = plain(root).resolve(strict=True)
    entries = pack_entries(root, region, kind)
    audio = kind == "audio"
    audio_paths = inventory(child(game, "Audio"), {".wav"}) if audio else {}
    for key, item in sorted(entries.items()):
        require(key == key_for(key), "pack keys must be lowercase")
        if audio:
            require(key.startswith("audio/") and key.endswith(".wav"), "invalid audio key")
            path = audio_paths.get(key[6:])
            if not path and region == "it" and key == "audio/bbbbbb.wav":
                continue     # Disc-only duplicate, absent in some installations.
            require(path, f"missing audio source {key}")
            raw = read_clip(path)
            mode = "audio"
        else:
            require(key.startswith("art/") and key.endswith(".bmp"), "invalid art key")
            path = game
            for part in key.split("/"):
                path = child(path, part)
            require(path.stat().st_size <= 2**21, "oversized source BMP")
            raw = path.read_bytes()
            mode = item["mode"]
            size = inspect_bmp(raw)
            if mode == "layer":
                base = item["background"]
                require(base in entries and entries[base]["mode"] == "scene"
                        and base.rsplit("/", 1)[0] == key.rsplit("/", 1)[0]
                        and type(item["x"]) is int and type(item["y"]) is int
                        and 0 <= item["x"] <= 640 - size[0] and 0 <= item["y"] <= 480 - size[1],
                        "invalid cel base or coordinates")
                mode = "scene"
            require((mode == "page" and key.startswith(PAGES) and key.count("/") == 3
                     and size == (128, 128)) or
                    (mode == "scene" and key.count("/") == 2
                     and (item["mode"] == "layer" or size == (640, 480))),
                    "unsupported texture mode")
        require(sha(raw) == item["source"], f"wrong source for {key}")
        file = root
        for part in (key + (".pair" if mode == "scene" else "")).split("/"):
            file = plain(file / part)
        require(file.is_file() and file.stat().st_size <= 64 << 20, "invalid pack member")
        data = file.read_bytes()
        require(sha(data) == item["sha256"], f"changed pack file {key}")
        if audio:
            check_audio(raw, data, key)
        elif mode == "page":
            require(inspect_bmp(data) == (256, 256) and data[54:1078] == palette_table(raw),
                    f"wrong page size or palette for {key}")
        else:
            if deep:
                unpack_pair(data)
            else:
                pair_size(data)
            guards = item.get("foregrounds", {})
            require(isinstance(guards, dict), "invalid mask references")
            for name, digest in guards.items():
                common = name in {"common/" + c for c in COMMON_CURSORS}
                require((common or "/" not in name) and name.endswith(".bmp")
                        and key_for(name) == name, "invalid mask reference")
                folder = child(path.parent.parent, "common") if common else path.parent
                mask = child(folder, name.split("/")[-1])
                require(mask.stat().st_size < 2**21 and sha(mask.read_bytes()) == digest,
                        f"wrong foreground for {key}")
        require(not any(c in str(file) for c in "\t\r\n") and len(os.fsencode(file)) < 1024,
                "unsupported media filename")
        yield mode, key, file


@contextmanager
def plan(game, audio=None, textures=None, mix48=False, picture="off", movies=False, *, deep=True):
    region = edition(game)
    mix = int(mix48 or audio is not None)
    mode = ("off", "detail", "shadows").index(picture)
    with tempfile.TemporaryDirectory(prefix="openmib-media-") as temp:
        manifest = Path(temp) / "media.tsv"
        with manifest.open("x", encoding="utf-8", newline="\n") as f:
            f.write(f"OpenMIB {VERSION} {region} {mix} {mode} {int(movies)}\n")
            files = scenes = 0
            for folder, kind in ((audio, "audio"), (textures, "textures")):
                if folder is not None:
                    count = 0
                    for tag, key, path in verify_bank(game, region, folder, kind, deep=deep):
                        scenes += int(tag == "scene")
                        files += int(tag != "scene")
                        require(scenes <= MAX_SCENES and files <= MAX_FILES,
                                "combined packs exceed host limits")
                        f.write(f"{tag}\t{key}\t{path}\n")
                        count += 1
                    require(count, f"no installed files for {kind}")
                    print(f"{region} {kind} verified ({count})", flush=True)
        yield region, manifest


def check_drivers(game):
    for name in ("RWL21.DLL", "RWDL8D21.DLL"):
        matches = [p for p in game.iterdir() if p.name.lower() == name.lower()]
        require(len(matches) == 1 and plain(matches[0]).is_file(),
                f"use an installed game with {name} beside MiB.exe and pass the disc as --cd-dir")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--game-dir", type=Path, required=True)
    p.add_argument("--host", type=Path, help="executable produced by link_media.py")
    p.add_argument("--save-dir", type=Path, help="external save directory, separate from packs")
    p.add_argument("--audio", type=Path, help="validated WAV bank, enables the 48 kHz bus")
    p.add_argument("--mix48", action="store_true", help="enable 48 kHz output even without a bank")
    p.add_argument("--textures", type=Path, help="validated 3D pages and/or backdrops")
    p.add_argument("--picture", choices=["off", "detail", "shadows"], default="off")
    p.add_argument("--movies", action="store_true", help="4x movie decoding at the source frame rate")
    p.add_argument("--check-only", action="store_true", help="verify without running the game")
    p.add_argument("options", nargs=argparse.REMAINDER, help="-- followed by host options")
    args = p.parse_args()
    game = args.game_dir.resolve(strict=True)
    with plan(game, args.audio, args.textures, args.mix48, args.picture, args.movies,
              deep=args.check_only) as (region, index):
        if args.check_only:
            print(f"media plan verified for {region}")
            return 0
        if not args.host or not args.save_dir:
            p.error("--host and --save-dir are required for playback")
        # The reference can locate images in Program DLLs for startup, yet
        # the guest enumerates RenderWare drivers in the installed root.
        check_drivers(game)
        host = args.host.resolve(strict=True)
        info = subprocess.run([host, "--openmib-media-info"], capture_output=True, timeout=10,
                              text=True, check=True)
        require(info.stdout.strip() == f"OpenMIB {VERSION} {region}", "wrong media host edition")
        saves = external(args.save_dir, game, *[x for x in (args.audio, args.textures) if x])
        saves.mkdir(exist_ok=True, parents=True)
        require(all(x.name.lower() not in ("audio", "art") for x in saves.iterdir()),
                "use saves without loose media overrides")
        extra = args.options
        if extra and extra[0] == "--":
            extra = extra[1:]
        require(not any(arg.split("=")[0] in ("--game-dir", "--save-dir") for arg in extra),
                "do not override the verified directories")
        env = dict(os.environ, OPENMIB_MEDIA=str(index))
        return subprocess.call([host, "--game-dir", game, "--save-dir", saves, *extra], env=env)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError) as error:
        raise SystemExit(f"OpenMIB media: {error}") from error
