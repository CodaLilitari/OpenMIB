"""Measure standalone items, weapons and the nested effect objects from local declarations."""
from pathlib import PureWindowsPath
import struct

from file_evidence import field
from layout_evidence import parts
import player_evidence
from shot_evidence import expect


def icon(tokens):
    expect(len(tokens) == 7, "invalid item icon")
    _, path, width, height, x, y, flag = tokens
    name = field(PureWindowsPath(path).name, 13)
    return bytes(4) + name + struct.pack("<5i", *map(int, (width, height, flag, x, y)))


def declarations(path):
    known = {"object", "scale", "highpoly", "gameicon", "invicon", "ammo", "ammomax",
             "kickback", "attackvariation", "weaponeffect", "soundfire", "soundempty"}
    result = {}
    for raw in path.read_text(encoding="latin1").splitlines():
        w = raw.partition("#")[0].split()
        if w and w[0].lower() in known:
            key = w[0].lower()
            if key == "ammo" and len(w) == 2 and w[1].lower() == "unlimited":
                expect("ammo" in result, "unlimited without numeric ammunition")
                key = "unlimited"
            expect(key not in result and len(w) >= 2, "unexpected inventory declaration")
            result[key] = w
    return result


def weapon_catalog(sources):
    """Index only text predictions. Matching a path is not proof the compiler used it."""
    index = {}
    for name, path in sorted(sources.items()):
        if not name.endswith((".itm", ".wpn", ".dat")):
            continue
        lines = [line.partition("#")[0].split() for line in path.read_text(encoding="latin1").splitlines()]
        if not any(len(row) > 1 and row[0].lower() == "object" and row[1] == "41" for row in lines):
            continue
        values = declarations(path)
        expect(len(values["object"]) == 3 and values["object"][1] == "41", "invalid weapon declaration")
        effect = PureWindowsPath(values["weaponeffect"][1]).name
        kick = float(values["kickback"][1]) if "kickback" in values else 0.
        # Some sources give a starting count AND an unlimited-ammo flag.
        # Retain both. One measured declaration even has ammo above maximum.
        numbers = struct.pack("<iifBi", int(values["ammo"][1]), int(values["ammomax"][1]),
                              kick, "unlimited" in values, int(values["attackvariation"][1]))
        takeable = any(row and row[0].lower() == "takeable" for row in lines)
        fire = field(PureWindowsPath(values["soundfire"][1]).name, 13)
        empty = (field(PureWindowsPath(values["soundempty"][1]).name, 13)
                 if "soundempty" in values else bytes(13))
        signature = (field(values["object"][2], 32), numbers, field(effect, 32), takeable, fire, empty)
        index.setdefault(signature, []).append(name)
    return index


def compare_weapons(data, row, index):
    """Check initial loads only. Saved runtime amounts may legitimately differ."""
    matches = []
    for a, at, end, *_ in row["weapons"]:
        expect(0 < a and a+144 <= at and at+155 < end <= len(data), "invalid weapon bounds")
        flags, = struct.unpack_from("<I", data, a+76)
        duplicate, = struct.unpack_from("<I", data, a+140)
        takeable = bool(flags & 64)
        expect(duplicate == int(takeable), "weapon object flag differs")
        key = (bytes(data[a:a+32]), bytes(data[at:at+13]+data[at+14:at+18]),
               bytes(data[at+22:at+54]), takeable,
               bytes(data[at+90:at+103]), bytes(data[at+140:at+153]))
        names = index.get(key)
        expect(names, f"no matching weapon declaration at {at}")
        matches.append((tuple(names), takeable, data[at+12]))
    return matches


def weapon_summary(records, index, sources):
    """Keep the three equivalent shotgun inputs visible instead of picking a path."""
    expect(sum(map(len, index.values())) == 23, "unexpected weapon declaration count")
    aliases = ("data/common/shotgun.dat", "data/shotgun.itm", "data/shotgun.wpn")
    multiple = [names for names, _, _ in records if len(names) != 1]
    expect(multiple == [aliases] and len({sources[k].read_bytes() for k in aliases}) == 1,
           "unexpected weapon declaration ambiguity")
    total = len(records)
    distinct = len({names for names, _, _ in records})
    takeable = sum(flag for _, flag, _ in records)
    unlimited = sum(flag for _, _, flag in records)
    expect((total, distinct, takeable, unlimited) == (66, 18, 41, 15),
           "unexpected weapon setting distribution")
    # This relation is observed in the pinned releases. It is not a rule for mods.
    expect(all(bool(numbers[12]) == (empty == bytes(13)) and fire != bytes(13)
               for _, numbers, _, _, fire, empty in index), "unexpected weapon sound pairing")
    return {"records": total, "declarations": sum(map(len, index.values())),
            "fire_sounds": total, "empty_sounds": total-unlimited, "empty_blanks": unlimited,
            "matched_signatures": distinct, "single_path": total-len(multiple),
            "equivalent_paths": list(aliases), "takeable": takeable, "unlimited": unlimited}


def body(data, row, a, b, script):
    decl = declarations(script)
    expect(len(decl["object"]) == 3 and field(decl["object"][2], 32) == data[a:a+32],
           "item name differs")
    expect(struct.pack("<f", float(decl["scale"][1])) == data[a+96:a+100], "item scale differs")
    model = PureWindowsPath(decl["highpoly"][1])
    (start, stop), = parts(row, "Model", a, b)
    expect(model.suffix.lower() == ".rwx" and field(model.with_suffix(".cem").name, 32) == data[start:stop],
           "item model differs")
    obj = player_evidence.read_object(data, row, a, b)
    player_evidence.check_text(obj, script)
    return decl, len(obj["animations"])


def check(data, row, key, sources):
    kind = row["index"]["kind"]
    weapon = kind == "Weapon"
    items = parts(row, "Item")
    expect(kind in ("Item", "Weapon") and len(items) == 1+int(weapon), "incorrect inventory bodies")
    a, b = items[0]
    definition = sources[key[:-4]+(".wpn" if weapon else ".itm")]
    decl, animations = body(data, row, a, b, definition)
    expect(decl["object"][1] == ("41" if weapon else "40"), "wrong declared inventory type")
    sprites = parts(row, "Sprite2D", a, b)
    expect(len(sprites) == 2, "expected two inventory icons")
    for (start, stop), role in zip(sprites, ("gameicon", "invicon"), strict=True):
        expect(icon(decl[role]) == data[start:stop], "item icon differs")
    effect, nested = None, 0
    if weapon:
        initial = struct.pack("<iif", int(decl["ammo"][1]), int(decl["ammomax"][1]),
                              float(decl["kickback"][1]) if "kickback" in decl else 0)
        expect(data[b:b+12] == initial and data[b+14:b+18] == struct.pack("<i", int(decl["attackvariation"][1])),
               "numeric weapon fields differ")
        effect = decl["weaponeffect"][1].lower().replace("\\", "/")
        # Only index the pinned dictionary. Do not open a path supplied by a declaration.
        expect(effect in sources and effect.endswith(".dat") and
               data[b+22:b+54] == field(PureWindowsPath(effect).name, 32), "weapon effect differs")
        sounds = parts(row, "Sound")
        expect(sounds == [(b+54, b+90), (b+104, b+140)], "weapon sound positions differ")
        for (_, end), label in zip(sounds, ("soundfire", "soundempty"), strict=True):
            expect(data[end:end+13] == field(PureWindowsPath(decl[label][1]).name, 13), "sound name differs")
        start, stop = items[1]
        _, nested = body(data, row, start, stop, sources[effect])
    return {"animations": animations, "effect": effect, "nested": nested, "icons": len(sprites)}


def totals(rows, sources):
    expect(sources["data/shotgun.itm"].read_bytes() == sources["data/shotgun.wpn"].read_bytes(),
           "shotgun declarations differ")
    effects = [r["effect"] for r in rows if r["effect"]]
    counts = {name: sum(r[name] for r in rows) for name in ("animations", "nested", "icons")}
    expect(len(rows) == 15 and len(effects) == 10 and len(set(effects)) == 8
           and counts == {"animations": 31, "nested": 20, "icons": 30}, "inventory field counts differ")
    return {**counts, "weapons": len(effects), "items": len(rows)-len(effects),
            "effect_definitions": len(set(effects)), "shotgun_sources_identical": True}
