"""Compare the Italian text outside the retail level graph with the observed records.

All paths come from the pinned inventory. No inferred links are added to the graph.
"""
from collections import Counter
from pathlib import PureWindowsPath
import struct

import layout_evidence as layout
from shot_evidence import expect, from_script


def text(path):
    for n, raw in enumerate(path.read_text(encoding="latin1").splitlines(), 1):
        tokens = raw.partition("#")[0].lower().split()
        if tokens:
            yield n, tokens


def measure(data, rows):
    """Group exact single-precision cameras and counted polygons by compiled shot."""
    result = {}
    for number, row in rows.items():
        points = Counter()
        for a, b in layout.parts(row, "Trigger"):
            expect(0 <= a and a + 84 <= b <= len(data), "short trigger in level")
            points[bytes(data[a+36:a+84])] += 1
        result[number] = row["words"], points
    return result


def compare(path, live):
    cameras = [w for _, w in text(path) if w[0] == "camera"]
    if not cameras:
        return "absent", []
    expect(len(cameras) == 1, "multiple camera definitions")
    if len(cameras[0]) != 9:
        return "other_arity", []
    words = from_script(path)[1]
    rows, repeated = layout.source_triggers(path)
    expect(not repeated and all(len(p) == 4 for _, _, p in rows), "incomplete extra trigger")
    shapes = Counter(struct.pack("<12f", *(x for i in "0123" for x in p[i])) for _, _, p in rows)
    shared = [[shot, sum((shapes & points).values())] for shot, (camera, points) in sorted(live.items())
              if camera == words and camera[-1] != 0xbf800000]
    return ("matched" if shared else "unmatched"), shared


def player_refs(scenes, shots):
    """Look only at uncommented player placements within the linked scene files."""
    result = []
    for sid, path in scenes.items():
        for n, w in text(path):
            if w[:3] == ["set", "wobject", "player"]:
                expect(len(w) == 8, "unexpected player placement")
                shot = int(w[3])
                result.append((sid, n, shot, shot in shots))
    return result


def inventory(files, linked_scenes, linked_shots, startup, live, references):
    """Partition all 92 scenes and 228 shot files, including multiple files with the same ID."""
    other_scenes = [k for k, p in files.items() if k.endswith(".scn") and p not in linked_scenes]
    expect(len(linked_scenes) == 91 and other_scenes == ["data/frales/289.scn"], "scene inventory differs")
    standalone = []
    counts, extra = Counter(), {}
    for k, path in sorted(files.items()):
        if not k.endswith(".sht") or path in linked_shots:
            continue
        ids = [int(w[1]) for _, w in text(path) if w[0] == "shot"]
        expect(len(ids) == 1, "unexpected extra shot declaration")
        shot = ids[0]
        if k.count("/") == 1:
            expect(shot in startup and k == f"data/{shot}.sht", "wrong standalone declaration")
            row = startup[shot]
            expect(from_script(path) == (row["flags"], row["words"], row["tail"]),
                   "standalone shot fields differ")
            standalone.append(shot)
            continue
        state, shared = compare(path, live)
        counts[state] += 1
        extra[k] = {"id": shot, "camera": state, "matches_and_trigger_counts": shared}
    expect(len(linked_shots) == len(live) == 193 and standalone == [9000, 9800, 9805] and len(extra) == 32,
           "shot inventory differs")
    expect(counts == {"matched": 20, "absent": 7, "unmatched": 4, "other_arity": 1},
           "unexpected unlinked camera results")
    expect([r["id"] for r in extra.values() if r["camera"] == "unmatched"] == [1313, 2891, 1149, 1622]
           and extra["data/arctic/1256.sht"]["camera"] == "other_arity", "unlinked shots differ")
    for name, target, overlap in (("hq/1033", 2031, 7), ("hq/1034", 2041, 7),
                                  ("frales/2823", 2851, 9), ("arctic/1293", 1301, 0)):
        expect(extra[f"data/{name}.sht"]["matches_and_trigger_counts"] == [[target, overlap]],
               "camera or counted polygon comparison changed")
    outside = sorted([sid, n, shot] for sid, n, shot, active in references if not active)
    expect(len(references) == 163 and outside == [[129, 17, 1293], [131, 17, 1313],
           [288, 15, 2883], [288, 16, 2884], [288, 17, 2885], [288, 18, 2886]],
           "unexpected placements outside the shot graph")
    return {"standalone": standalone, "unlinked_scene": 289, "other_shots": extra,
            "camera_counts": dict(counts), "player_references": len(references), "outside": outside}


def frales(data, rows, scenes, files):
    """Test reuse and differences between the unlinked 2891 text and the compiled 2981."""
    def source(name):
        return files[f"data/frales/{name}"]

    expect(289 not in scenes and 289 in scenes[288]["entry_ids"] and 2891 not in rows,
           "Frales 289 graph differs")
    old_scene = list(text(source("289.scn")))
    expect([w[1] for _, w in old_scene if w[0] == "scene"] == ["289"] and
           [w[1].replace("\\", "/") for _, w in old_scene if w[0] == "shot"] == ["data/frales/2891.sht"]
           and [w[1] for _, w in old_scene if w[0] == "entrypos"] == ["288"], "unexpected 289 links")
    poses = []
    for sid, shot in ((288, 2886), (289, 2891), (298, 2981)):
        pose, = [w[4:] for _, w in text(source(f"{sid}.scn")) if w[:4] == ["set", "wobject", "player", str(shot)]]
        poses.append(struct.pack("<4f", *map(float, pose)))
    expect(len(set(poses)) == 1, "Frales player declarations differ")

    old = source("2891.sht")
    expected_image = PureWindowsPath("art/frales/28860000.bmp")
    expect([PureWindowsPath(w[2]) for _, w in text(old) if w[0] == "cel"] == [expected_image],
           "unlinked background path differs")
    mapped = {}
    for shot, prefix, count in ((2971, 2883, 3), (2972, 2884, 2), (2973, 2885, 1), (2981, 2886, 8)):
        cels = layout.parts(rows[shot], "Cel2D")
        names = [data[a+4:a+17].split(b"\0", 1)[0].decode("ascii").lower() for a, _ in cels]
        declared = [PureWindowsPath(w[2]).name for _, w in text(source(f"{shot}.sht")) if w[0] == "cel"]
        expect(len(names) == count and all(s.startswith(str(prefix)) for s in names)
               and Counter(declared) == Counter(names), "Frales cel names differ")
        mapped[str(shot)] = {"prefix": prefix, "cels": count}
    image, = [a for a, _ in cels if data[a+4:a+17] == b"28860000.BMP\0"]
    expect(image == 978523 and struct.unpack_from("<II", data, image+17) == (640, 480),
           "unexpected Frales background")
    a, b = from_script(old)[1], rows[2981]["words"]
    expect([i for i in range(10) if a[i] != b[i]] == [5] and
           [a[5], b[5]] == list(struct.unpack("<II", struct.pack("<ff", 64.2047, 62.2047))),
           "Frales camera targets differ")
    old_messages = [w[1:] for _, w in text(old) if w[0] == "message" and w[1] in ("652", "851")]
    expect(old_messages == [["652", "scenemgr", "none", "2891", "2885"],
                            ["851", "scenemgr", "worldobject", "2891", "2885"]],
           "unexpected unlinked Frales return")
    exits = [layout.switch(data, rows[2981], target, origin=2981) for target in (2973, 2901)]
    return {"shared_background_cel": image, "camera_word_changed": 5, "same_source_placements": [2886, 2891, 2981],
            "old_destination": 2885, "compiled_exits": exits, "compiled_cels": mapped}
