"""Compare embedded players with the separate BINs, then test the Italian PLY declarations."""
from collections import Counter
from pathlib import PureWindowsPath
import struct

from layout_evidence import parts, word
from scene_evidence import angle
from shot_evidence import expect


def read(data, row):
    """Return private slices for comparison. Never serialize these in the verification report."""
    (a, b), = parts(row, "Player")
    return read_object(data, row, a, b)


def read_object(data, row, a, b):
    (end,) = [y for x, y in parts(row, "Object", a, b) if x == a]
    # Restrict this list to the player object. Inventory items have their own animations.
    spans = parts(row, "Anim", a, end)
    expect(spans and spans[0][0] >= a+4 and word(data, spans[0][0]-4) == len(spans) and
           all(y == z for (_, y), (z, _) in zip(spans, spans[1:])), "player animation boundaries differ")
    animations = []
    for x, y in spans:
        expect(y-x >= 66, "short player animation")
        name = data[x+8:x+21].split(b"\0", 1)[0]
        expect(name.endswith(b".cea") and name.ljust(13, b"\0") == data[x+8:x+21],
               "unexpected player animation field")
        scripts = [v-u for u, v in parts(row, "Script", x, y)]
        # Twenty single-byte script markers follow the first 25 bytes.
        # Some effects have an extra 12 bytes after the final count.
        trailer = x + 45 + sum(scripts)
        expect(trailer+21 <= y, "short animation trailer")
        count = word(data, trailer+17)
        expect(count in (0, 1) and trailer+21+12*count == y, "animation tail differs")
        numbers = [struct.unpack_from("<i", data, pos)[0]
                   for pos in (x, x+21, trailer, trailer+8, trailer+12)]
        animations.append((name, numbers, y-x, scripts))
    return {"body": data[a:b], "animations": animations,
            "block": data[spans[0][0]:spans[-1][1]]}


def check_text(player, path):
    rows = [line.partition("#")[0].split() for line in path.read_text(encoding="latin1").splitlines()]
    rows = [w for w in rows if w and w[0].lower() == "anim"]
    expect(len(rows) == len(player["animations"]), "wrong number of player animations")
    for i, (w, (name, values, _, _)) in enumerate(zip(rows, player["animations"], strict=True)):
        expect(len(w) == 7, "invalid player animation declaration")
        ref = PureWindowsPath(w[1])
        expect(ref.suffix.lower() == ".rwv" and ref.stem.upper().encode("ascii")+b".cea" == name
               and list(map(int, w[2:])) == values, f"{path.name} animation {i+1} differs")


def embedded(player, standalone, shot):
    """Compare all bytes except the 28-byte placement and explicit shot reference."""
    x, y = player["body"], standalone["body"]
    expect(len(y) >= 197 and len(x) == len(y)+4 and x[:32] == y[:32] and y[32:60] == bytes(28)
           and x[60:196] == y[60:196] and y[196] == 0 and x[196:201] == struct.pack("<BI", 1, shot)
           and x[201:] == y[197:] and player["block"] == standalone["block"],
           "embedded player differs outside placement and shot reference")


def start_placement(data, body, scene, source=None):
    """Compare the stored starting pose by shot. An entrance may have a different ID or pose."""
    shot = scene["initial"]
    pose = body[32:60]
    expect(shot and len(pose) == 28 and pose[4:16] == pose[16:], "different starting positions")
    if source is not None:
        rows = [s.partition("#")[0].split() for s in source.read_text(encoding="latin1").splitlines()]
        active = [w for w in rows if [x.lower() for x in w[:3]] == ["set", "wobject", "player"]
                  and len(w) >= 4 and w[3] == str(shot)]
        expect(len(active) == 1 and len(active[0]) == 8, "missing or ambiguous starting placement")
        target = active[0]
        xyz = struct.pack("<fff", *map(float, target[4:7]))
        expect(struct.pack("<i", angle(target[7])) + xyz*2 == pose, "starting placement differs")
    entries = [word(data, a) for kind, a, b in scene["ranges"] if kind == "SceneTransform"
               and data[a+4:b] == pose[4:16] + pose[:4]]
    return {"shot": shot, "entry_ids": entries, "source_checked": source is not None}


def retail(players, walks, sources):
    counts = {}
    for key, row in walks.items():
        if row["index"]["kind"] == "Player":
            if sources:
                check_text(players[key], sources[key[:-4] + ".ply"])
            counts[PureWindowsPath(key).stem] = len(players[key]["animations"])
        elif row["index"]["kind"] == "Level":
            embedded(players[key], players["data/agentjny.bin"], row["index"]["start"])
    expect(counts == {"agentj": 40, "agentjny": 39, "agentk": 41, "agentl": 41, "agentx": 40} and
           len(players) == 13, "different player distribution")
    return {"embedded_agentjny": 8, "animation_counts": counts,
            "source_animations": sum(counts.values()) if sources else 0}


def compare_demo(files, walks, players, sources):
    demo = {k: read(files[k], walks[k]) for k in ("NEWYORK.MIB", "AGENTJ.BIN", "AGENTJNY.BIN")}
    regular, early = demo["AGENTJ.BIN"], demo["AGENTJNY.BIN"]
    embedded(demo["NEWYORK.MIB"], regular, walks["NEWYORK.MIB"]["index"]["start"])
    expect(demo["NEWYORK.MIB"]["body"][32:60] == players["data/newyork.mib"]["body"][32:60],
           "different New York starting placement")
    expect(early["body"] == players["data/agentjny.bin"]["body"] and len(early["body"]) == 20230,
           "older standalone New York player body differs")
    expect(regular["block"] == players["data/agentj.bin"]["block"] and
           regular["body"] != players["data/agentj.bin"]["body"], "standalone J comparison differs")
    if sources:
        check_text(regular, sources["data/agentj.ply"])
        check_text(early, sources["data/agentjny.ply"])
    left, right = regular["animations"], early["animations"]
    a, b = Counter(x[0] for x in left), Counter(x[0] for x in right)
    expect(a-b == Counter([b"P250M324.cea", b"P250M364.cea"]) and
           b-a == Counter([b"P250M190.cea"]) and b[b"P250M190.cea"] == 2, "animation names differ")
    expect((len(left), len(right), len(regular["block"]), len(early["block"])) == (40, 39, 5920, 5434)
           and left[9][0] == right[9][0] == b"P250M033.cea" and
           left[9][2:] == (486, [295, 125]) and right[9][2:] == (66, []),
           "player animation sizes differ")
    return {"demo_embedded": "AGENTJ", "retail_embedded": "AGENTJNY",
            "same_placement_bytes": 28, "same_early_body_bytes": len(early["body"]), "regular_animation_bytes": len(regular["block"]),
            "new_york_animation_bytes": len(early["block"]), "demo_animation_count": len(left),
            "retail_animation_count": len(right), "extra_script_bytes_on_033": sum(left[9][3]),
            "source_animations": len(left)+len(right) if sources else 0}
