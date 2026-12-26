"""Independent checks for the transform list, final light list and scene return."""
from collections import Counter
import struct

from shot_evidence import expect


def single(x):
    return struct.unpack("<f", struct.pack("<f", float(x)))[0]


def angle(s):
    degrees = int(float(s))
    return degrees - 360 if degrees > 180 else degrees


def entry(tokens):
    expect(len(tokens) == 6, "unexpected entrypos")
    return "SceneTransform", struct.pack("<Ifffi", int(tokens[1]), *map(float, tokens[2:5]),
                                         angle(tokens[5]))


def light(tokens):
    """The two observed text spellings place the target and intensity differently."""
    if len(tokens) == 11 and tokens[8] in ("30", "31"):
        name, origin, target = tokens[1], tokens[2:5], tokens[5:8]
        conical, intensity, flags = tokens[8] == "31", tokens[9], 3
    elif len(tokens) == 12 and tokens[1].lower() == "conical" and tokens[7].upper() in ("ON", "OFF"):
        name, origin, target = tokens[2], tokens[3:6], tokens[8:11]
        conical, intensity, flags = True, tokens[6], 3 if tokens[7].upper() == "ON" else 1
    else:
        raise ValueError("unexpected light definition")
    name = name.upper().encode("latin1")
    expect(len(name) <= 32, "long light name")
    common = struct.pack("<32sIffff", name, flags, *map(float, origin), float(intensity))
    if not conical:
        return "Light", common
    # Rounding only the final answer gives a different direction on 492
    # of the 554 numeric-form conical lights in the pinned Italian text.
    delta = [single(a) - single(b) for a, b in zip(target, origin, strict=True)]
    return "LightCon", common + struct.pack("<fffi", *delta, angle(tokens[-1]))


def predictions(path):
    rows = [line.partition("#")[0].split() for line in path.read_text(encoding="latin1").splitlines()]
    transforms = [entry(w) for w in rows if w and w[0].lower() == "entrypos"]
    lights = [light(w) for w in rows if w and w[0].lower() == "light"]
    return transforms + lights


def check(payload, idx, shots, rows, paths=None):
    scenes = idx["scenes"]
    expect(len(rows) == len(scenes), "unexpected scene layout count")
    checked = {}
    for i, (scene, row) in enumerate(zip(scenes, rows, strict=True)):
        number = scene["id"]
        group = scene["shots"]
        expect(number not in checked and row["id"] == number and row["tag"] == scene["offset"],
               f"scene {number} header differs")
        last_end = shots[group[-1]["id"]]["end"]
        stop = scenes[i+1]["offset"] if i+1 < len(scenes) else len(payload) - 26
        initial = idx["start"] if number == idx["start"] // 10 else 0
        expect(row["shots_end"] == last_end and row["end"] == stop and row["initial"] == initial
               and row["light_list"] == last_end + (6 if initial else 2),
               f"scene {number} bounds or start differ")
        for left, right in zip(group, group[1:]):
            expect(shots[left["id"]]["end"] == right["offset"], "nonadjacent shots")
        ids = row["entry_ids"]
        cursor = row["entry_list"]
        expect(row["tag"] + 5 <= cursor and ids and cursor + 8 + 21 * len(ids) == group[0]["offset"]
               and payload[cursor:cursor+4] == struct.pack("<I", len(ids)), "entry list differs")
        cursor += 4
        spans = row["ranges"]
        expect(len(spans) >= len(ids), f"scene {number} missing entry ranges")
        for j, code in enumerate(ids):
            expect(payload[cursor:cursor+5] == struct.pack("<BI", 43, code)
                   and spans[j] == ["SceneTransform", cursor+1, cursor+21], "entry range differs")
            cursor += 21
        light_count = len(spans) - len(ids)
        cursor = row["light_list"]
        expect(payload[cursor:cursor+4] == struct.pack("<I", light_count), "light count differs")
        cursor += 4
        for kind, a, b in spans[len(ids):]:
            expect(cursor < stop and a == cursor+1 and b <= stop and
                   (kind, payload[cursor], b-a) in (("Light", 18, 52), ("LightCon", 19, 68)),
                   f"scene {number} light range differs")
            cursor = b
        expect(cursor == stop, f"scene {number} lighting length differs")
        if paths is not None:
            expected = predictions(paths[number])
            actual = [(name, payload[a:b]) for name, a, b in spans]
            expect(expected == actual, f"scene {number} entry or light differs from text")
        checked[number] = {**row, "shots": [(g["id"], g["offset"] + 1) for g in group]}
    return checked


def totals(levels):
    records = Counter()
    count = size = 0
    for scenes in levels.values():
        count += len(scenes)
        for row in scenes.values():
            for kind, a, b in row["ranges"]:
                records[kind] += 1
                size += b - a
    return {"scenes": count, "records": dict(sorted(records.items())), "payload_bytes": size}


def compare_demo(data, demo, retail_data, retail):
    """Compare only counted transform and light records in the shared scenes."""
    missing = []
    for number, scene in demo.items():
        other = retail[number]
        for key in ("entry_list", "light_list"):
            a, b = scene[key], other[key]
            x = scene["shots"][0][1] - 5 if key == "entry_list" else scene["end"]
            y = other["shots"][0][1] - 5 if key == "entry_list" else other["end"]
            expect(data[a:x] == retail_data[b:y], f"demo scene {number} {key} differs")
        missing.extend([number, code] for code in scene["entry_ids"] if code not in demo)
    expect(missing == [[114, 116]] and 116 in retail, "unexpected demo entry identifiers")
    r = demo[114]
    expect(r["shots_end"] == 281386 and r["end"] == 281944 and r["light_list"] == 281388,
           "unexpected scene 114 tail")
    return {**totals({"newyork": demo}), "entry_ids_absent_from_demo": missing,
            "retail_lists_identical": True, "bytes_after_shot_1149": r["end"] - r["shots_end"]}


def trace_lines(rows, prefixes=False):
    for row in rows.values():
        sid = row["id"]
        yield f"[openmib] scene id={sid} offset={row['tag'] + 1}"
        if prefixes:
            expect("prefix" in row, "scene prefix measurements required")
            for kind, a, b in row["prefix"]["ranges"]:
                yield f"[openmib] prefix-range id={sid} kind={kind} start={a} end={b}"
        for kind, a, b in row["ranges"][:len(row["entry_ids"])]:
            yield f"[openmib] scene-range id={sid} kind={kind} start={a} end={b}"
        for shot, start in row["shots"]:
            yield f"[openmib] shot id={shot} offset={start}"
        for kind, a, b in row["ranges"][len(row["entry_ids"]):]:
            # A conical record calls the common reader for its first 52 bytes.
            if kind == "LightCon":
                yield f"[openmib] scene-range id={sid} kind=Light start={a} end={a+52}"
            yield f"[openmib] scene-range id={sid} kind={kind} start={a} end={b}"
        yield f"[openmib] scene-end id={sid} end={row['end']}"
