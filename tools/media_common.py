"""Shared conventions for optional local media packs. No game data ships here."""
import hashlib
import json
from pathlib import Path
import re
import stat

ROOT = Path(__file__).resolve().parents[1]
EDITIONS = json.loads((ROOT / "data/editions.json").read_bytes())
VERSION = 1
MAX_FILES = 4096
MAX_SCENES = 1024

# Setup requires the pinned build. Trace readers and rollback checks can
# also recognize the earlier 0498c7f player for the same edition.
REFERENCE_DISPATCH = {"it": 8939, "en": 8932}
PREVIOUS_DISPATCH = {"it": 8948, "en": 8941}
REFERENCE_ENTRY = {"it": "00445480", "en": "00445390"}


def reference_matches(log, region, *, allow_previous=False):
    """Match a single binding report and its edition-specific boot address."""
    counts = {str(REFERENCE_DISPATCH[region])}
    if allow_previous:
        counts.add(str(PREVIOUS_DISPATCH[region]))
    bound = re.findall(r"^\[mib-host\] Bound IATs: (.*)$", log, re.M)
    boots = re.findall(r"^\[mib-host\] Booting (.*)$", log, re.M)
    if len(bound) != 1 or len(boots) != 1:
        return False
    count = re.search(r"\bdispatch=(\d+)\r?$", bound[0])
    entry = re.search(r" \(0x([0-9A-F]{8})\)", boots[0])
    return bool(count and count[1] in counts and entry and entry[1] == REFERENCE_ENTRY[region])


def sha(data):
    return hashlib.sha256(data).hexdigest()


def require(value, message):
    if not value:
        raise ValueError(message)


def plain(path):
    # Reject both symlinks and Windows junctions while descending a media tree.
    info = path.lstat()
    require(not stat.S_ISLNK(info.st_mode) and
            not (getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT),
            f"linked media path: {path}")
    return path


def child(folder, name):
    entries = [p for p in folder.iterdir() if p.name.lower() == name.lower()]
    require(len(entries) == 1, f"expected one {name} in {folder}")
    return plain(entries[0])


def edition(game):
    exe = sha(child(game, "mib.exe").read_bytes())
    for name, data in EDITIONS.items():
        if exe == data["files"]["mib.exe"]:
            return name
    raise ValueError("unrecognized retail executable")


def key_for(relative):
    name = relative.lower()
    require(relative.isascii() and 0 < len(name) < 240 and ".." not in name and
            all(re.fullmatch(r"[a-z0-9_][a-z0-9_.\x7e-]*", part) and not part.endswith(".")
                for part in name.split("/")), f"unsupported media path {relative!r}")
    return name


def inventory(base, suffixes):
    found = {}

    def visit(folder):
        for entry in sorted(folder.iterdir()):
            plain(entry)
            if entry.is_dir():
                visit(entry)
            elif entry.is_file() and entry.suffix.lower() in suffixes:
                key = key_for(entry.relative_to(base).as_posix())
                require(key not in found, f"case collision: {key}")
                found[key] = entry

    visit(plain(base))
    return found


def external(path, *inputs):
    dest = path.resolve()
    for parent in (ROOT, *inputs):
        base = parent.resolve()
        require(dest != base and base not in dest.parents, f"use an external output outside {base}")
    require(not any((ancestor / ".git").exists() for ancestor in (dest, *dest.parents)),
            "store generated packs outside Git")
    return dest


def begin(dest, *inputs):
    dest = external(dest, *inputs)
    dest.mkdir(parents=True, exist_ok=False)
    return dest


def finish(dest, region, kind, entries):
    require(entries, "empty media pack")
    scenes = sum(row.get("mode") in ("scene", "layer") for row in entries.values())
    require(scenes <= MAX_SCENES and len(entries) - scenes <= MAX_FILES, "pack exceeds host limits")
    manifest = {"format": VERSION, "edition": region, "kind": kind, "entries": entries}
    # A partial pack never has a valid completion marker.
    with (dest / "pack.json").open("x", encoding="utf-8", newline="\n") as f:
        json.dump(manifest, f, indent=2, sort_keys=True, allow_nan=False)
        f.write("\n")
    return manifest
