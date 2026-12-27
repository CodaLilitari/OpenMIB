"""Cross-check native shot records against local text, raw bytes and reference observations."""
from collections import Counter
import hashlib
import json
import re
import struct


def expect(ok, message):
    if not ok:
        raise ValueError(message)


def from_script(path):
    """Only interpret the measured fields. Do not evaluate or expand commands."""
    lines = [row.partition("#")[0].split()
             for row in path.read_text(encoding="latin1").splitlines()]
    keys = [row[0].casefold() for row in lines if row]
    flags = 1 | (4 if "firstperson" in keys else 0) | (2 if "nobackplane" in keys else 0)
    cameras = [row for row in lines if row and row[0].casefold() == "camera"]
    expect(len(cameras) <= 1, f"multiple cameras in {path.name}")
    if cameras:
        row, = cameras
        expect(len(row) == 9, f"unsupported camera in {path.name}")
        try:
            packed = struct.pack("<10f", *map(float, row[2:8]), 0, 1, 0, float(row[8]))
        except (OverflowError, ValueError, struct.error) as exc:
            raise ValueError(f"invalid camera in {path.name}") from exc
    else:
        packed = struct.pack("<10f", *([0] * 9), -1)
    return flags, list(struct.unpack("<10I", packed)), int("brain" in keys)


def validate(payload, index, records, scripts=None):
    """Independently read each at its reported offset, using exclusive upper bounds."""
    if index["kind"] == "Shot":
        offsets = [(index["id"], index["offset"], index["id"] // 10, len(payload))]
    else:
        offsets = []
        scenes = index["scenes"]
        for i, scene in enumerate(scenes):
            stop = scenes[i + 1]["offset"] if i + 1 < len(scenes) else len(payload)
            shots = scene["shots"]
            for j, shot in enumerate(shots):
                bound = shots[j + 1]["offset"] if j + 1 < len(shots) else stop
                offsets.append((shot["id"], shot["offset"] + 1, scene["id"], bound))
    expect(len(records) == len(offsets), "wrong detail count")
    checked = {}
    for row, (shot, start, parent, limit) in zip(records, offsets, strict=True):
        expect(shot not in checked, f"duplicate shot {shot}")
        pos = row["camera"]
        expect(0 <= start and start + 12 == row["prefix_end"] <= pos and
               pos + 41 == row["after"] <= limit <= len(payload), f"shot {shot} bounds")
        prefix = struct.unpack_from("<III", payload, start)
        expect(prefix == (shot, parent, row["flags"]) and row["id"] == shot and
               row["parent"] == parent and row["flags"] in (1, 5, 7), f"shot {shot} prefix")
        expect(list(struct.unpack_from("<10I", payload, pos)) == row["words"] and
               payload[pos + 40] == row["tail"] in (0, 1), f"shot {shot} camera or marker")
        if scripts is not None:
            expect(shot in scripts, f"missing source for shot {shot}")
            expected = from_script(scripts[shot])
            for key, value in zip(("flags", "words", "tail"), expected, strict=True):
                expect(row[key] == value, f"shot {shot} {key} disagrees with source")
        checked[shot] = {**row, "limit": limit}
    return checked


def summarize(rows):
    # Keep the original field digest independent of later structural observations.
    keys = ("id", "parent", "flags", "prefix_end", "camera", "words", "tail", "after", "limit")
    items = [{k: r[k] for k in keys if k in r} for r in rows.values()]
    flagged = Counter(r["flags"] for r in items)
    return {"count": len(items), "flags": {str(k): v for k, v in sorted(flagged.items())},
            "explicit_cameras": sum(r["words"][-1] != 0xbf800000 for r in items),
            "unset_cameras": sum(r["words"][-1] == 0xbf800000 for r in items),
            "brain_markers": sum(r["tail"] for r in items),
            "sha256": hashlib.sha256(json.dumps(items, sort_keys=True).encode()).hexdigest()}


def check_body(line, row):
    match = re.fullmatch(
        r"\[openmib\] body id=(\d+) parent=(\d+) flags=(\d+) prefix_end=(\d+) "
        r"camera=(\d+) words=([0-9a-f]{80}) tail=(\d+) after=(\d+) end=(\d+)", line)
    expect(match, "invalid body observation")
    values = match.groups()
    for k, v in zip(("id", "parent", "flags", "prefix_end", "camera", "words", "tail", "after"),
                    values[:-1], strict=True):
        actual = [int(v[i:i + 8], 16) for i in range(0, 80, 8)] if k == "words" else int(v)
        expect(actual == row[k], f"shot {row['id']} {k} differs from trace")
    end = int(values[-1])
    if "end" in row:
        expect(end == row["end"], f"shot {row['id']} return position differs from walk")
    expect(row["after"] <= end <= row["limit"] and (end > row["after"]) == bool(row["tail"]),
           f"shot {row['id']} end inconsistent with marker")


def copy_report(log, required=None):
    lines = [s for s in log.splitlines() if s.startswith("[openmib-copy]")]
    fields = [s for s in log.splitlines() if s.startswith("[openmib-fields]")]
    if not lines and not required and not fields:
        return None
    expect(len(lines) == 1, "expected one buffered read summary and no mismatch")
    m = re.fullmatch(r"\[openmib-copy\] summary mode=(shadow|native) calls=(\d+) "
                     r"copied=(\d+) bytes=(\d+) fallback=(\d+) mismatches=(\d+)", lines[0])
    expect(m and (required is None or required == m[1]), "invalid buffered read mode or summary")
    count, copied, size, fallback, mismatches = map(int, m.groups()[1:])
    expect(count == copied > 0 and size > 0 and not fallback and not mismatches,
           "incomplete or divergent buffered reads")
    report = {"mode": m[1], "calls": count, "bytes": size, "fallback": fallback, "mismatches": mismatches}
    if not fields:
        return report
    expect(len(fields) == 1, "expected one inventory field summary and no mismatch")
    f = re.fullmatch(r"\[openmib-fields\] summary mode=(shadow|native) icons=(\d+) weapons=(\d+) "
                     r"bytes=(\d+) fallback=0 mismatches=0", fields[0])
    expect(f and f[1] == m[1], "mixed modes or incomplete inventory field transfer")
    icons, weapons, moved = map(int, f.groups()[1:])
    ni = len(re.findall(r"^\[openmib-icon\] start=", log, re.M))
    nw = len(re.findall(r"^\[openmib-weapon\] start=", log, re.M))
    expect(ni and nw and (icons, weapons, moved) == (ni * 6, nw * 8, ni * 33 + nw * 54),
           "inventory field totals disagree with assignments")
    report["inventory"] = {"icons": icons, "weapons": weapons, "bytes": moved}
    # The reference calls its inner buffer once per field. Shadow counts
    # both levels. Native returns directly and skips those inner calls.
    if m[1] == "shadow":
        expect(count >= icons + weapons and size >= moved, "missing nested buffer reads")
    else:
        count += icons + weapons
        size += moved
    report["transfers"] = {"calls": count, "bytes": size}
    return report
