"""Validate the first part of each scene against the index, text and captures."""
from collections import Counter
import struct

from scene_evidence import angle
from shot_evidence import expect


TAGS = {3: "Actor", 4: "Ammo", 8: "Creature", 13: "Health", 15: "Item",
        23: "Platform", 36: "Weapon"}
TYPES = {22: "Actor", 1: "Ammo", 24: "Creature", 10: "Health", 11: "Health",
         40: "Item", 42: "Platform", 41: "Weapon"}
WEAPON_ALIAS = ("data/common/congun.wpn", "data/congun.wpn")


def u32(data, pos):
    return int.from_bytes(data[pos:pos+4], "little")


def members(data, r):
    """Work backwards over the returned ranges. The outermost record finishes last."""
    cursor = r["end"]
    first = r["population"] + 4
    result = []
    for name, a, b in reversed(r["ranges"]):
        if b != cursor or b <= first:
            continue
        expect(first < a and b - a >= 197 and TAGS.get(data[a-1]) == name,
               "invalid outer scene object")
        marker = data[a+196]
        expect(marker == 0 or (marker == 1 and b - a >= 201), "unexpected shot marker")
        result.append({"type": name, "start": a, "end": b,
                       "name": data[a:a+32].split(b"\0", 1)[0].decode("latin1"),
                       "shot": u32(data, a+197) if marker else None})
        cursor = a - 1
    expect(cursor == first and len(result) == r["count"], "scene object count or end differs")
    return result[::-1]


def check(data, scenes, rows):
    expect(len(scenes) == len(rows), "wrong scene prefix count")
    for (sid, scene), row in zip(scenes.items(), rows, strict=True):
        a, b = row["start"], row["end"]
        expect(row["id"] == sid and a == scene["tag"] + 5 and b == scene["entry_list"],
               f"scene {sid} prefix position differs")
        p, q, pop = row["enter"], row["leave"], row["population"]
        expect(a + 21 <= p < q < pop <= b - 4 and data[p-17:p] == b"\3" + bytes(16)
               and u32(data, pop) == row["count"], f"scene {sid} header differs")
        spans = row["ranges"]
        expect(all(a <= l < h <= b for _, l, h in spans)
               and all(x[2] <= y[2] for x, y in zip(spans, spans[1:])),
               f"scene {sid} prefix ranges differ")
        for left, right in ((p, q), (q, pop)):
            expect((data[left] == 0 and right == left + 1)
                   or (data[left] == 26 and ["Script", left+1, right] in spans),
                   f"scene {sid} script range differs")
        scene["prefix"] = {**row, "members": members(data, row)}


def tokens(path):
    for line in path.read_text(encoding="latin1").splitlines():
        parts = line.partition("#")[0].split()
        if parts:
            yield parts


def placements(rows, sid):
    defs, positions = [], {}
    for line, w in rows:
        if not w:
            continue
        if w[0].lower() == "sobject":
            expect(len(w) == 2, "malformed object path")
            defs.append(w[1].replace("\\", "/").lower())
        if [s.lower() for s in w[:2]] == ["set", "sobject"]:
            expect(len(w) == 9, "malformed placement")
            name = w[2].upper()
            if name in positions:
                expect((sid, name, positions[name][0], line) == (152, "GUARD04", 31, 32),
                       "unexpected duplicate placement")
            positions[name] = line, w
    expect(len(defs) == len(positions), f"scene {sid} placement count differs")
    return list(zip(defs, positions.values(), strict=True))


def verify_text(data, sid, items, records, sources):
    expect(len(items) == len(records), f"scene {sid} source member count differs")
    for obj, (path, (_, w)) in zip(items, records, strict=True):
        if sid == 151 and path == WEAPON_ALIAS[0]:
            path = WEAPON_ALIAS[1]
        expect(path in sources and path.endswith((".dat", ".wpn")), "object definition unavailable")
        declarations = [t for t in tokens(sources[path]) if t[0].lower() == "object"]
        expect(len(declarations) == 1 and len(declarations[0]) >= 3, "missing object declaration")
        _, kind, code = declarations[0][:3]
        name = w[2].upper()
        expect(obj["type"] == TYPES.get(int(kind)) and obj["name"] == name == code.upper(),
               f"scene {sid} object class, order or name differs")
        a = obj["start"]
        xyz = struct.pack("<3f", *map(float, w[4:7]))
        header = struct.pack("<32si", name.encode("latin1"), angle(w[7])) + xyz + xyz
        expect(data[a:a+60] == header and data[a+196:a+201] == struct.pack("<BI", 1, int(w[3])),
               f"scene {sid} object placement differs")


def source_check(data, scenes, paths, sources):
    for sid, row in scenes.items():
        lines = paths[sid].read_text(encoding="latin1").splitlines()
        records = placements(((i, s.partition("#")[0].split()) for i, s in enumerate(lines, 1)), sid)
        verify_text(data, sid, row["prefix"]["members"], records, sources)


def summary(levels):
    prefixes = [s["prefix"] for rows in levels.values() for s in rows.values()]
    counts = Counter(k for r in prefixes for k, _, _ in r["ranges"])
    return {"bytes": sum(r["end"] - r["start"] for r in prefixes),
            "members": sum(r["count"] for r in prefixes),
            "commands_including_abort": sum(r["commands"] for r in prefixes),
            "nested_calls": sum(counts.values()), "records": dict(sorted(counts.items()))}


def compare_demo(data, demo, disc, retail, sources):
    shared, extras, changed = 0, [], []
    for sid, scene in demo.items():
        items = scene["prefix"]["members"]
        other = retail[sid]["prefix"]["members"]
        kept = []
        for item in items:
            if item["name"] == "NYGREY2":
                extras.append((sid, item))
            else:
                kept.append(item)
        expect(len(kept) == len(other), f"scene {sid} shared members differ")
        for left, right in zip(kept, other, strict=True):
            a, b = left["start"], right["start"]
            expect(left["type"] == right["type"] and data[a:a+60] == disc[b:b+60],
                   f"scene {sid} shared placement differs")
            shared += 1
            if left["shot"] != right["shot"]:
                changed.append((sid, left["name"], left["shot"], right["shot"]))
    expect(shared == 11 and changed == [(114, "NYTHUG8", None, 1142)],
           "unexpected demo shot assignments")
    expect(len(extras) == 1 and extras[0][0] == 114, "unexpected demo population")
    obj = extras[0][1]
    expect(obj == {"type": "Actor", "name": "NYGREY2", "start": 251049, "end": 264198,
                   "shot": 1141}, "unexpected demo actor")
    if sources:
        lines = sources["data/newyork/114.scn"].read_text(encoding="latin1").splitlines()
        expect(len(lines) >= 25 and all(s.lstrip().startswith("#") for s in lines[23:25]),
               "missing disabled actor lines")
        rows = [(i, s.lstrip()[1:].split()) for i, s in enumerate(lines[23:25], 24)]
        records = placements(rows, 114)
        expect(records and records[0][0] == "data/common/nygrey2.dat", "different actor path")
        verify_text(data, 114, [obj], records, sources)
    return {**summary({"newyork": demo}), "shared_placements": shared,
            "extra_actor": obj, "changed_shot_assignments": changed, "text_checked": bool(sources)}
