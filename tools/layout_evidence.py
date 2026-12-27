"""Validate structural ranges and compare selected local PC data without executing it."""
from collections import Counter
import hashlib
import json
import re
import struct

from shot_evidence import expect, validate

# These are the nine observed readers. Command and Frame2D are native framing
# boundaries inside observed records, not independent runtime measurements.
OBSERVED = {"Script", "Trigger", "Object2D", "Cel2D", "Anim2D", "Brain",
            "Control", "TextBox", "SoundStatic"}
KINDS = OBSERVED | {"Command", "Frame2D"}


def word(buf, i):
    return struct.unpack_from("<I", buf, i)[0]


def label(buf, i):
    return buf[i:i + 32].split(b"\0", 1)[0].upper()


def parts(row, kind, start=0, end=None):
    return [(a, b) for name, a, b in row["ranges"] if name == kind and
            start <= a and b <= (row["end"] if end is None else end)]


def expected_ranges(row):
    return [(name, a, b) for name, a, b in row["ranges"] if name in OBSERVED]


def check(payload, idx, rows, scanned, scripts=None):
    """Use independent camera search, raw byte checks and optionally text predictions."""
    checked = validate(payload, idx, scanned, scripts)
    expect(len(rows) == len(checked), "wrong layout count")
    for row, shot in zip(rows, checked, strict=True):
        base = checked[shot]
        expect(all(row[key] == val for key, val in base.items() if key != "limit"),
               f"shot {shot} walk and search disagree")
        entry, exit_at, trigger = row["prefix_end"], row["exit_start"], row["trigger_start"]
        first, second = row["object_starts"]
        camera, after, end = row["camera"], row["after"], row["end"]
        expect(entry + 40 <= exit_at and exit_at + 40 <= trigger and
               trigger + 4 <= first and first + 4 <= second and second + 4 <= camera
               and after <= end <= base["limit"] and (end > after) == bool(row["tail"]),
               f"shot {shot} section bounds")
        if idx["kind"] == "Shot":
            expect(end == len(payload), f"standalone shot {shot} has trailing data")
        prev = entry
        for kind, a, b in row["ranges"]:
            expect(kind in KINDS and entry <= a < b <= end and (b <= camera or a >= after)
                   and b >= prev, f"shot {shot} invalid {kind} range")
            prev = b
        expect(parts(row, "Script", entry, trigger) == [(entry, exit_at), (exit_at, trigger)]
               and parts(row, "Brain") == ([(after, end)] if row["tail"] else []),
               f"shot {shot} script or brain extent")
        for kind, start, stop, tag in (("Trigger", trigger, first, 0x22),
                                      ("Object2D", first, second, None),
                                      ("Object2D", second, camera, None)):
            children = parts(row, kind, start, stop)
            expect(word(payload, start) == len(children), f"shot {shot} {kind} count")
            cursor = start + 4
            for a, b in children:
                if tag is not None:
                    expect(cursor < stop and payload[cursor] == tag, f"shot {shot} {kind} tag")
                    cursor += 1
                expect(a == cursor, f"shot {shot} {kind} gap")
                cursor = b
            expect(cursor == stop, f"shot {shot} {kind} list end")
        base.update(row)
        base["body_sha256"] = hashlib.sha256(payload[entry-12:end]).hexdigest()
        base["controls"] = [label(payload, a).decode("ascii") for a, b in parts(row, "Control")]
    return checked


def summary(rows):
    counts = Counter(t for row in rows.values() for t, _, _ in row["ranges"])
    index = [[r["id"], r["prefix_end"] - 12, r["end"], r["body_sha256"]]
             for r in rows.values()]
    return {"shots": len(rows), "records": dict(sorted(counts.items())),
            "observed_kinds_total": sum(counts[k] for k in OBSERVED),
            "indexed_bytes": sum(b - a for _, a, b, _ in index),
            "body_index_sha256": hashlib.sha256(json.dumps(index).encode()).hexdigest()}


def source_triggers(path):
    """Read declarations up to the next closing brace. Do not repair unmatched braces."""
    rows, repeats = [], []
    current = None
    for line, raw in enumerate(path.read_text(encoding="latin1").splitlines(), 1):
        for fragment in re.split(r"([{}])", raw.partition("#")[0].upper()):
            tokens = fragment.split()
            if not tokens:
                continue
            if tokens[0] == "}":
                current = None
            elif tokens[0] == "TRIGGER":
                current = {}
                rows.append((tokens[1], line, current))
            elif tokens[0] == "SETPOINT" and current is not None:
                expect(len(tokens) == 5 and tokens[1] in ("0", "1", "2", "3"),
                       f"{path.name} line {line} unexpected point")
                if tokens[1] in current:
                    repeats.append((line, int(tokens[1])))
                current[tokens[1]] = tuple(map(float, tokens[2:]))
    return rows, repeats


def compare_triggers(payload, rows, paths):
    observed = 0
    extras, repeats = [], []
    for shot, row in rows.items():
        declared, repeated = source_triggers(paths[shot])
        repeats.extend([shot, line, point] for line, point in repeated)
        compiled = parts(row, "Trigger")
        for j, (name, line, points) in enumerate(declared):
            if j >= len(compiled):
                extras.append([shot, line, name])
                continue
            start, stop = compiled[j]
            expect(stop - start >= 84 and label(payload, start) == name.encode("latin1"),
                   f"shot {shot} trigger {j} name differs")
            expect(len(points) == 4, f"shot {shot} trigger {j} needs four points")
            coords = [x for key in "0123" for x in points[key]]
            expect(struct.pack("<12f", *coords) == payload[start+36:start+84],
                   f"shot {shot} trigger {j} coordinates differ")
            observed += 1
        expect(len(compiled) <= len(declared), f"shot {shot} unexpected compiled trigger")
    return observed, extras, repeats


def message(buf, a):
    return (word(buf, a+5), label(buf, a+9), label(buf, a+41),
            *struct.unpack_from("<III", buf, a+73))


def switch(buf, row, target, origin=1141):
    name = f"SHOT{target}".encode()
    matches = [(a, b) for a, b in parts(row, "Trigger") if label(buf, a) == name]
    expect(len(matches) == 1, f"missing or ambiguous {name!r} trigger")
    a, b = matches[0]
    messages = [(i, message(buf, i)) for i, j in parts(row, "Command", a, b)
                if j - i == 85 and word(buf, i) == 12 and word(buf, i+5) in (652, 851)]
    expect([fields for _, fields in messages] ==
           [(652, b"SCENEMGR", b"NONE", origin, 0, target),
            (851, b"SCENEMGR", b"WORLDOBJECT", origin, 0, target)],
           "unexpected scene-manager messages")
    return {"trigger": a, "target": target, "messages": [p for p, _ in messages]}


def check_text(path, link, buf, commented):
    """Compare only the two measured blocks of the pinned Italian 1141 file."""
    rows = path.read_text(encoding="latin1").splitlines()
    start, points, messages = ((273, 278, [285, 286]) if commented else (246, 250, [259, 264]))

    def tokens(line):
        value = rows[line - 1].strip()
        expect(value.startswith("#") == commented, f"unexpected comment at 1141 line {line}")
        return value.removeprefix("#").upper().split()

    expect(tokens(start) == ["TRIGGER", "SHOT" + str(link["target"])], "trigger name differs")
    coords = []
    for j in range(4):
        row = tokens(points + j)
        expect(row[:2] == ["SETPOINT", str(j)] and len(row) == 5, "unexpected setpoint")
        coords.extend(map(float, row[2:]))
    a = link["trigger"]
    expect(struct.pack("<12f", *coords) == buf[a+36:a+84], "trigger geometry differs")
    for line, pos in zip(messages, link["messages"], strict=True):
        op, code, owner, name, source, target = tokens(line)
        fields = (int(code), owner.encode(), name.encode(), int(source), 0, int(target))
        expect(op == "MESSAGE" and message(buf, pos) == fields, "source and message disagree")


def compare(demo, retail, demo_rows, retail_rows, demo_options, retail_options, scripts=None):
    """Cross-check the route to 1149, its image and movie, and the options panel."""
    left = switch(demo, demo_rows[1141], 1149)
    right = switch(retail, retail_rows[1141], 1142)
    a, b = left["trigger"], right["trigger"]
    expect(demo[a+36:a+84] == retail[b+36:b+84], "trigger points differ")
    for i, j in zip(left["messages"], right["messages"], strict=True):
        expect([k for k in range(85) if demo[i+k] != retail[j+k]] == [81],
               "additional message differences")
    if scripts:
        check_text(scripts[1141], left, demo, True)
        check_text(scripts[1141], right, retail, False)
    teaser = demo_rows[1149]
    expect(teaser["end"] == 281386 and parts(teaser, "Cel2D") == [(281240, 281269)]
           and demo[281244:281257].split(b"\0", 1)[0] == b"DEMO1.BMP", "bitmap record differs")
    expect((281122, 281207) in parts(teaser, "Command") and word(demo, 281122) == 12
           and message(demo, 281122) == (805, b"GAMEMGR", b"GIGAWATT.AVI", 0, 0, 0)
           and (281029, 281215) in parts(teaser, "Script")
           and any(i < 281029 and 281215 < j for i, j in parts(teaser, "Frame2D")),
           "movie message differs")
    controls = [f"SFXVOL{i}" for i in range(1, 11)]
    extra = [f"MUSICVOL{i}" for i in range(1, 11)]
    expect(demo_options["controls"] == controls + extra + ["HELPSCREEN"] and
           retail_options["controls"] == controls + ["HELPSCREEN"], "unexpected options controls")
    same = sorted(k for k in demo_rows.keys() & retail_rows.keys()
                  if demo_rows[k]["body_sha256"] == retail_rows[k]["body_sha256"])
    expect(same == [1102, 1103, 1111, 1131, 1191], "unexpected shared shot payloads")
    return {"identical_shot_bodies": same, "demo_link": left, "retail_link": right,
            "matching_coordinates": 12, "text_links_checked": bool(scripts),
            "changed_byte_in_each_message": 81, "movie_command": 281122, "bitmap_cel": 281240,
            "end_1149": teaser["end"], "demo_controls": len(demo_options["controls"]),
            "retail_controls": len(retail_options["controls"]), "extra_music_controls": len(extra)}
