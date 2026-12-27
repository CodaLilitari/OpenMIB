"""Cross-check complete PC files, pre-scene tables and the shared sales image."""
from collections import Counter
import hashlib
import struct

from layout_evidence import parts, word
from shot_evidence import expect

# These envelopes have a native extent but no separate call in the file trace.
FRAMING = {"Frame2D", "PlayerMovie"}
SIZES = {"Variable": 36, "Movie": 62, "PlayerMovie": 71, "Font": 57, "Palette": 978,
         "Sound": 36, "SoundStatic": 50, "Element": 72, "Model": 32,
         "Sprite2D": 37, "Cel2D": 29}
OTHER = {"SoundMgr", "Game", "Level", "Creature", "Actor", "Player", "Object", "Weapon", "Item",
         "Anim", "Anim2D", "Object2D", "Script", "ScrptObj", "Frame2D"}
TABLES = ("player", "globals", "global_scripts", "movies", "palette", "variables",
          "scripts", "sounds", "loading", "intro", "outro", "third", "scenes")


def counted(data, row, key, stop, kind, tag):
    start, end = row["tables"][key], row["tables"][stop]
    n, width = word(data, start), SIZES[kind] + 1
    expect(start + 4 + n * width == end, f"{key} list length differs")
    intervals = [(i+1, i+width) for i in range(start+4, end, width)]
    expect(parts(row, kind, start, end) == intervals and all(data[a-1] == tag for a, _ in intervals),
           f"{key} list tags or boundaries differ")
    return n


def check(data, index, row):
    """Validate before using returned positions as offsets, including all nested spans."""
    expect(row["end"] == len(data) and row["index"] == index, "sequential and scanned indexes differ")
    previous = 128
    for k, a, b in row["ranges"]:
        expect((k in SIZES or k in OTHER) and 128 <= a < b <= len(data) and b >= previous
               and b-a == SIZES.get(k, b-a), f"invalid {k} file range")
        previous = b
    kind = index["kind"]
    if kind in ("Level", "Save Game"):
        t = row["tables"]
        offsets = [t[k] for k in TABLES]
        expect(all(128 <= a < b for a, b in zip(offsets, offsets[1:])) and
               t["scenes"] + 4 == index["scenes"][0]["offset"] < len(data) and
               word(data, t["scenes"]) == len(index["scenes"]), "invalid level table order")
        expect(t["player"] == 76939 and data[t["player"]-1] == 24 and
               parts(row, "Player") == [(t["player"], t["globals"])] and
               word(data, t["player"] + 197) == index["start"], "invalid embedded player")
        game = t["player"]-1 if kind == "Save Game" else 128
        expect(parts(row, "Game") == [(game, len(data))] and
               parts(row, "Level") == [(t["palette"], len(data))] and
               parts(row, "Palette") == [(t["palette"]+32, t["variables"])],
               "invalid level or palette span")
        expect(t["third"]+4 == t["scenes"] and not word(data, t["third"]), "unknown third list")
        for key, stop, label, marker in (
            ("globals", "global_scripts", "Variable", 35), ("variables", "scripts", "Variable", 35),
            ("sounds", "loading", "SoundStatic", 28), ("intro", "outro", "PlayerMovie", 25),
            ("outro", "third", "PlayerMovie", 25)
        ):
            counted(data, row, key, stop, label, marker)
        for key, stop in (("global_scripts", "movies"), ("scripts", "sounds")):
            expect(len(parts(row, "ScrptObj", t[key], t[stop])) == word(data, t[key]),
                   f"incorrect {key} count")
        m = t["movies"]
        audio = m + 4 + word(data, m) * 72
        expect(parts(row, "SoundMgr") == [(audio, t["palette"]-9)], "invalid sound manager extent")
        if kind == "Level":
            expect(data[audio:t["palette"]-9] == bytes(12), "nonempty level sound manager")
        loading = t["loading"]
        expect((t["intro"] == loading + 1 and data[loading] == 0) or
               (data[loading] == 41 and parts(row, "Object2D", loading, t["intro"]) ==
                [(loading+1, t["intro"])]), "loading image differs")
    elif kind == "Game Manager":
        a, b = row["second_image"]
        expect(128 <= a < b <= len(data) and data[a] == 41 and
               parts(row, "Object2D", a, b) == [(a+1, b)], "invalid second manager image")
    elif kind == "Shot":
        expect(not row["ranges"], "unexpected file-level shot ranges")
    else:
        expect(row["ranges"] and row["ranges"][-1] == [kind, 128 if kind == "Player" else 129, len(data)],
               f"incorrect {kind} return")
    return row


def summary(files):
    counts = Counter(k for row in files.values() for k, _, _ in row["ranges"])
    return {"files": len(files), "bytes": sum(r["end"] for r in files.values()),
            "ranges": sum(counts.values()), "records": dict(sorted(counts.items())),
            "icons": sum(len(w["icons"]) for w in files.values())}


def block(rows, name):
    starts = [i for i, w in enumerate(rows) if w[0].lower() == name]
    expect(len(starts) == 1, f"missing or repeated {name} block")
    i = starts[0]
    expect(i+1 < len(rows) and rows[i+1] == ["{"], f"invalid {name} block")
    return rows[i+2:rows.index(["}"], i+2)]


def field(name, width):
    encoded = name.upper().encode("latin1")
    expect(0 < len(encoded) < width and b"\0" not in encoded, "invalid source field size")
    return encoded.ljust(width, b"\0")


def source_check(data, row, manifest):
    """Predict only fields present in the local .lvl files. No paths are followed."""
    t = row["tables"]
    rows = [s.partition("#")[0].split() for s in manifest.read_text(encoding="latin1").splitlines()]
    rows = [w for w in rows if w]
    palette = [w[1] for w in rows if len(w) == 2 and w[0].lower() == "palette"]
    expect(len(palette) == 1 and field(palette[0], 14) == data[t["palette"]+32:t["palette"]+46],
           "wrong palette reference")
    variables = block(rows, "variables")
    expect(len(variables) == word(data, t["variables"]), "variable count differs")
    for i, w in enumerate(variables):
        a = t["variables"] + 4 + 37*i
        expect(len(w) == 2 and data[a:a+37] == field("#" + w[0], 33) + struct.pack("<i", int(w[1])),
               "initial variable differs")

    sounds = [w for w in block(rows, "sounds") if w[0].lower().rstrip(":") not in {"music", "effects"}]
    expect(len(sounds) == word(data, t["sounds"]), "sound count differs")
    exceptions = []
    for i, w in enumerate(sounds):
        a = t["sounds"] + 4 + 51*i
        expect(len(w) in (3, 4) and (len(w) == 3 or w[3].lower() == "loop"), "unknown sound syntax")
        expect(data[a:a+33] == b"\x1c" + field(w[0], 32) and
               data[a+37:a+51] == field(w[1], 13) + bytes([len(w) == 4]), "sound label or loop differs")
        numeric = struct.unpack_from("<i", data, a+33)[0]
        if numeric != int(w[2]):
            exceptions.append([row["index"]["level"], w[0].upper(), int(w[2]), numeric])

    movies = 0
    for key in ("intro", "outro"):
        selected = [w for w in rows if w[0].lower() == key + "movie"]
        expect(len(selected) == word(data, t[key]), "movie count differs")
        for i, w in enumerate(selected):
            a = t[key] + 4 + 72*i
            expect(len(w) == 4 and data[a:a+72] == b"\x19" + field(w[2], 32) +
                   field(w[3], 30) + field(w[1], 9), f"invalid {key} movie")
        movies += len(selected)
    return {"variables": len(variables), "sounds": len(sounds), "movies": movies,
            "numeric_exceptions": exceptions}


def source_totals(rows):
    totals = {key: sum(r[key] for r in rows) for key in ("variables", "sounds", "movies")}
    differences = sorted(x for r in rows for x in r["numeric_exceptions"])
    expect(len(rows) == 8 and list(totals.values()) == [107, 82, 17], "manifest totals differ")
    expect(differences == [["HQ", "VWALKL", -1000, 0], ["HQ", "VWALKR", -1000, 0]],
           "unexpected numerical sound fields")
    return {**totals, "numeric_exceptions": differences, "palettes": len(rows)}


def variables(data, start):
    result = {}
    for i in range(word(data, start)):
        a = start+4+37*i
        key = data[a+1:a+33].partition(b"\0")[0].decode("ascii")
        expect(data[a] == 35 and key and key not in result, "invalid variable table")
        result[key] = {"value": struct.unpack_from("<i", data, a+33)[0], "offset": a+33}
    return result


def describe_level(data, row):
    t = row["tables"]
    return {"offsets": t, "player_bytes": t["globals"] - t["player"],
            "global_count": word(data, t["globals"]), "initial_values": variables(data, t["variables"]),
            "sounds": word(data, t["sounds"]), "intro": word(data, t["intro"]),
            "outro": word(data, t["outro"]), "loading_image": bool(data[t["loading"]]),
            "first_scene_tag": t["scenes"] + 4, "file_end": row["end"]}


def compare_levels(demo, left, retail, right):
    """Account for the shifted first scene without assuming a translated demo address."""
    a, b = left["tables"], right["tables"]
    x, y = describe_level(demo, left), describe_level(retail, right)
    va, vb = x["initial_values"], y["initial_values"]
    expect(list(va) == list(vb) and len(va) == 12, "different New York variables")
    delta = [k for k in va if va[k]["value"] != vb[k]["value"]]
    expect(delta == ["BOMBTIMER"] and (va[delta[0]]["value"], vb[delta[0]]["value"]) == (40, 30)
           and va["DEMO"]["value"] == 0 and va["BOMBDELAY"]["value"] == 40,
           "initial New York values differ")
    left_globals, right_globals = variables(demo, a["globals"]), variables(retail, b["globals"])
    expect(list(left_globals) + ["DEBRIEF"] == list(right_globals) and len(left_globals) == 7,
           "global names differ")
    expect(demo[a["sounds"]:a["intro"]] == retail[b["sounds"]:b["intro"]] and
           (x["intro"], x["outro"], y["intro"], y["outro"]) == (0, 0, 1, 1),
           "New York sound or movie lists differ")
    shift = [x["player_bytes"] - y["player_bytes"],
             (x["global_count"] - y["global_count"]) * 37,
             (x["intro"] + x["outro"] - y["intro"] - y["outro"]) * 72]
    expect(shift == [486, -37, -144] and sum(shift) == a["scenes"]-b["scenes"] and
           a["global_scripts"]-b["global_scripts"] == sum(shift[:2]) == a["intro"]-b["intro"],
           "first scene displacement differs")
    return {"first_scene_shift": sum(shift), "player_bytes_delta": shift[0],
            "globals_bytes_delta": shift[1], "movies_bytes_delta": shift[2],
            "timer": {"demo": va["BOMBTIMER"], "retail": vb["BOMBTIMER"]},
            "demo_flag": 0, "delay": 40, "shared_local_names": len(va)}


def compare_images(manager, left, retail_manager, right, level, shot):
    """A matching cel identifies an image reference. Display requires separate playback evidence."""
    a, b = left["second_image"]
    expect([a, b] == right["second_image"] == [1558, 1673] and
           manager[a:b] == retail_manager[a:b], "different manager teaser objects")
    expect(parts(left, "Cel2D", a, b) == parts(right, "Cel2D", a, b) == [(1568, 1597)],
           "manager cel bounds differ")
    expect(parts(shot, "Object2D")[-1:] == [(281231, 281345)] and
           parts(shot, "Cel2D", 281231, 281345) == [(281240, 281269)], "shot image layout differs")
    expect(manager[1568:1597] == level[281240:281269] and manager[1572:1585] == field("DEMO1.BMP", 13)
           and struct.unpack_from("<II", manager, 1585) == (640, 480), "different cel payload")
    changes = [(i, x, y) for i, (x, y) in enumerate(zip(manager[a+1:b], level[281231:281345],
                                                       strict=True)) if x != y]
    expect(changes == [(0, 1, 0), (47, 1, 0), (51, 1, 0)], "unexpected image object differences")
    return {"manager_image": [a, b], "filename_at": 1572, "identical_cel_bytes": 29,
            "body_bytes": b-a-1, "changed_offsets": [i for i, _, _ in changes],
            "image_sha256": hashlib.sha256(manager[a:b]).hexdigest()}
