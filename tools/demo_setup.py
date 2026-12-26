"""Check the October PC demo's installer metadata without extracting or running it."""
import argparse
from collections import Counter
from hashlib import sha256
from itertools import pairwise
import json
from pathlib import Path
import re
import struct
import sys
import zlib

# Two disjoint byte ranges, all offsets zero-based. Only setup metadata and
# the central directory are read. The intervening payloads remain unchecked.
LENGTH = 17789266
BEGIN, END = 28241, 38099
DIRECTORY = 17759477
SETUP_HASH = "5cae94c0d050c218efdad5c9f56d8f079fbc828781f5b393f358a2ac25869ca5"
TAIL_HASH = "20bc78a7f76ecfee20d342fe86d76878dcad5b55c841dcb7ff2bf2491153b9e2"
DATA_HASH = "ff1d79c000298c75ba38c365c362d819eabe3f2da2bccfd965de4a94135bb194"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def decode(record):
    require(len(record) == END - BEGIN and sha256(record).hexdigest() == SETUP_HASH,
            "different setup record")
    magic, _, flags, method, _, _, crc, packed, size, name, extra = struct.unpack_from(
        "<4s5H3I2H", record)
    require(magic == b"PK\x03\x04" and (flags, method, name, extra) == (0x8000, 8, 0, 0)
            and (packed, size) == (9828, 44932), "unexpected local header")
    stream = zlib.decompressobj(-15)
    data = stream.decompress(record[30:], size + 1)
    require(stream.eof and not stream.unused_data and len(data) == size
            and zlib.crc32(data) == crc and sha256(data).hexdigest() == DATA_HASH,
            "invalid setup metadata")
    return data


def directory(tail):
    require(len(tail) == LENGTH - DIRECTORY and sha256(tail).hexdigest() == TAIL_HASH,
            "different directory or footer")
    entries = {}
    pos = 0
    while tail[pos:pos + 4] == b"PK\x01\x02":
        row = struct.unpack_from("<4s6H3I5H2I", tail, pos)
        name_size, extra, comment = row[10:13]
        name = tail[pos + 46:pos + 46 + name_size].decode("ascii").upper()
        offset = row[-1]
        require(name and "/" not in name and "\\" not in name and offset not in entries,
                "expected unique local headers and flat member names")
        entries[offset] = (name, row[9], row[6], row[5])  # name, size, DOS date and time
        pos += 46 + name_size + extra + comment
    footer = struct.unpack_from("<4s4H2IH", tail, pos)
    require(footer == (b"PK\x05\x06", 0, 0, 515, 515, pos, DIRECTORY, 34)
            and pos + 22 + footer[-1] == len(tail) and min(entries) == END
            and len({r[0] for r in entries.values()}) == len(entries) == 515,
            "unexpected directory layout")
    return entries


def match(data, entries, base, stop):
    """Use range and metadata, never the destination basename, as the join key."""
    offsets = sorted(entries)
    following = dict(pairwise([*offsets, stop]))
    result = {}
    for m in re.finditer(rb"%MAINDIR%\\[ -~]{1,125}(?=\0)", data):
        pos = m.start()
        if pos < 40:
            continue
        start, end, date, time, size = struct.unpack_from("<IIHHI", data, pos - 40)
        offset = start + base
        if following.get(offset) != end + base:
            continue
        name, length, day, stamp = entries[offset]
        if (size, date, time) != (length, day, stamp):
            continue
        require(name not in result, "duplicate destination mapping")
        result[name] = {"target": m[0].decode("ascii"), "position": pos, "size": size,
                        "member_offset": offset, "next_offset": following[offset]}
    return result


def inspect(record, tail):
    data = decode(record)
    entries = directory(tail)
    base, = [o for o, item in entries.items() if item[0] == "W32INST.DLL"]
    rows = match(data, entries, base, DIRECTORY)
    require(len(rows) == 489, "different number of destinations")
    targets = {n: r["target"] for n, r in rows.items()}
    renamed = sorted(n for n, p in targets.items() if n != p.rsplit("\\", 1)[-1].upper())
    require(renamed == ["MIB.EXE"] and targets["MIB.EXE"] == r"%MAINDIR%\MiBDemo.exe"
            and targets.get("DEMO1.BMP") == r"%MAINDIR%\Art\Common\Demo1.bmp",
            "unexpected target or rename")
    folders = Counter(parts[1] if len(parts) > 2 else "root"
                      for parts in (s.split("\\") for s in targets.values()))
    return {"central_entries": len(entries), "matched_destinations": len(rows),
            "setup_sha256": DATA_HASH, "directory_and_footer_sha256": TAIL_HASH,
            "base": base, "folders": dict(folders), "renamed": renamed,
            "whole_installer_checked": False, "selected": {
                k: rows[k] for k in ("DEMO1.BMP", "MIB.EXE", "GIGAWATT.AVI", "NEWYORK.MIB")}}


def read_ranges(head, tail=None):
    if tail is None:
        require(head.stat().st_size == LENGTH, "unexpected installer length")
    with head.open("rb") as f:
        f.seek(BEGIN)
        setup = f.read(END - BEGIN)
    with (tail or head).open("rb") as f:
        f.seek(DIRECTORY - LENGTH, 2)
        directory_bytes = f.read(LENGTH - DIRECTORY)
    return inspect(setup, directory_bytes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--installer", type=Path)
    group.add_argument("--ranges", nargs=2, type=Path, metavar=("PREFIX", "SUFFIX"))
    args = parser.parse_args()
    try:
        result = read_ranges(*args.ranges) if args.ranges else read_ranges(args.installer)
    except (ValueError, OSError, zlib.error, struct.error) as exc:
        print(f"Setup check failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
