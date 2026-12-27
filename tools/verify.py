"""Compare a native PC data index with pinned editions and optional script sources."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import zipfile
import disc_evidence
import file_evidence
import file_trace
import item_evidence
import layout_evidence
import player_evidence
import prefix_evidence
import scene_evidence
import shot_evidence

MANIFEST = Path(__file__).resolve().parents[1] / "data" / "editions.json"
SCRIPT_TYPES = {".lvl", ".scn", ".sht", ".dat", ".ply", ".wpn", ".itm"}
# Only these two directory renames are established by the Italian source tree.
OLD_DIR = {"gallery": "hq", "undergnd": "arctic"}


def require(test, message):
    if not test:
        raise ValueError(message)


def bind(files, name, file):
    key = name.casefold()
    require(key not in files, f"ambiguous paths for {key}")
    files[key] = file


def read_tree(root, scripts=False):
    """Resolve names from the user's tree, never open a path taken from a script."""
    files = {}
    data_dirs = []
    for child in root.iterdir():
        key = child.name.casefold()
        if key == "data" and child.is_dir():
            data_dirs.append(child)
        elif key in ("mib.exe", "mib.bin", "rwl21.dll", "rwdl8d21.dll") and child.is_file():
            bind(files, key, child)
        elif key in ("program dlls", "shared dlls") and child.is_dir():
            for dll in child.iterdir():
                if dll.name.casefold() in ("rwl21.dll", "rwdl8d21.dll") and dll.is_file():
                    bind(files, dll.name, dll)
    require(len(data_dirs) == 1, f"expected one Data directory in {root}")
    data = data_dirs[0]
    for p in data.iterdir():
        if p.is_file() and p.suffix.lower() in (".mib", ".bin"):
            bind(files, "data/" + p.name, p)
    if scripts:
        for p in data.rglob("*"):
            if p.suffix.lower() in SCRIPT_TYPES and p.is_file():
                bind(files, p.relative_to(root).as_posix(), p)
    return files


def digest(data):
    return hashlib.sha256(data).hexdigest()


def script_id(files):
    # The relative name and content hash are both part of the evidence.
    keys = sorted(k for k in files if Path(k).suffix in SCRIPT_TYPES)
    rows = "".join(f"{k}\t{digest(files[k].read_bytes())}\n" for k in keys)
    return {"count": len(keys), "sha256": digest(rows.encode("utf-8"))}


def tokens(file, keyword):
    for line in file.read_text(encoding="latin1").splitlines():
        words = line.split("#", 1)[0].split()
        if words and words[0].lower() == keyword:
            require(len(words) >= 2, f"missing argument for {keyword} in {file}")
            yield words[1]


def scalar(file, keyword):
    items = list(tokens(file, keyword))
    require(len(items) == 1, f"expected one {keyword} in {file}")
    return int(items[0])


def resolve(files, level, raw, suffix, repairs):
    key = raw.lower().replace("\\", "/")
    if "/" not in key:
        key = f"data/{level}/{key}"
    require(key.endswith(suffix), f"unexpected reference {key}")
    if key in files:
        return files[key]
    parts = key.split("/")
    if len(parts) == 3 and parts[:2] == ["data", OLD_DIR.get(level)]:
        replacement = f"data/{level}/{parts[2]}"
        if replacement in files:
            repairs.append([key, replacement])
            return files[replacement]
    raise ValueError(f"missing {key} in {level}")


def source_index(files, level, repairs, paths=None, scene_paths=None):
    manifest = files[f"data/{level}.lvl"]
    scenes = []
    for name in tokens(manifest, "scene"):
        scene = resolve(files, level, name, ".scn", repairs)
        shots = []
        for shot in tokens(scene, "shot"):
            path = resolve(files, level, shot, ".sht", repairs)
            number = scalar(path, "shot")
            shots.append(number)
            if paths is not None:
                require(number not in paths, f"duplicate script for {number}")
                paths[number] = path
        scene_id = scalar(scene, "scene")
        if scene_paths is not None:
            require(scene_id not in scene_paths, f"duplicate scene script {scene_id}")
            scene_paths[scene_id] = scene
        scenes.append([scene_id, shots])
    return {"start": scalar(manifest, "startshot"), "scenes": scenes}


def structure(index):
    return {"start": index["start"],
            "scenes": [[scene["id"], [shot["id"] for shot in scene["shots"]]]
                       for scene in index["scenes"]]}


def events(idx):
    # The probe gives tag offsets for embedded records. The ID starts one byte later.
    records = []
    for group in idx["scenes"]:
        records.append(("scene", group["id"], group["offset"] + 1))
        records.extend(("shot", shot["id"], shot["offset"] + 1) for shot in group["shots"])
    return records


def compare_trace(log, edition, expected, route, startup, details=None, require_fields=False,
                  copy_mode=None, require_ranges=False, scene_rows=None, require_scenes=False,
                  require_prefixes=False, file_rows=None, require_files=False, require_icons=False,
                  require_weapons=False):
    dispatch, entry = {"retail-en-1.00": (8941, "00445390"),
                       "retail-it-1.00": (8948, "00445480")}[edition]
    require(log.count("[mib-host] Script completed after") == 1 and
            not any(s in log for s in ("Watchdog timeout", "FATAL", "stub ")),
            "incomplete or failed host script")
    require(re.search(rf"^\[mib-host\] Bound IATs: .*dispatch={dispatch}$", log, re.M)
            and re.search(rf"^\[mib-host\] Booting .* \(0x{entry}\)", log, re.M),
            "wrong runtime edition")
    require(re.search(r"^\[script\] .*click \(\d+, 82\)", log, re.M),
            "no observed start input")
    copies = shot_evidence.copy_report(log, copy_mode)
    file_mode = (require_files or require_icons or require_weapons or
                 any(tag in log for tag in (file_trace.PREFIX, file_trace.ICON, file_trace.WEAPON)))
    require(not file_mode or file_rows is not None, "file walks required")
    file_report = file_trace.verify(log, route, file_rows, require_icons, require_weapons) if file_mode else None
    prefixes = file_mode or require_prefixes or "[openmib] prefix-" in log
    scenes = prefixes or require_scenes or "[openmib] scene-" in log
    require(not scenes or scene_rows is not None, "scene layout required")
    ranges = scenes or require_ranges or "[openmib] range" in log
    fields = ranges or require_fields or copies is not None or "[openmib] body" in log
    require(not fields or details is not None, "shot detail records required")
    readers = compare_readers(log, expected, route, startup, details, fields, ranges,
                              scene_rows, scenes, prefixes)
    return {**readers, "buffer_copy": copies, "file_reads": file_report}


def compare_readers(log, expected, route, startup, details, fields, ranges,
                    scene_rows, scenes, prefixes, load_line=None):
    """Check nested reads after a level open or the verified full save open."""
    pending = None
    bodies = 0
    verified_ranges = 0
    received = []
    scene_log = []
    observed = []
    current = []
    for line_number, line in enumerate(log.splitlines()):
        match = re.match(r'^\[io\] READ\s+"C:\\DATA\\(\w+)\.mib"$', line, re.I)
        if match or line_number == load_line:
            require(pending is None, "missing shot body before next level")
            if not observed:
                require(current == startup, "unexpected startup shot IDs or positions")
            current = []
            observed.append((match[1].lower() if match else "save", current))
        elif line.startswith(("[openmib] scene-", "[openmib] prefix-")):
            require(pending is None and observed, "scene range outside scene")
            scene_log.append(line)
        elif line.startswith("[openmib] range"):
            part = re.fullmatch(r"\[openmib\] range id=(\d+) kind=(\w+) start=(\d+) end=(\d+)", line)
            require(part and pending is not None and pending["id"] == int(part[1]),
                    "unexpected or invalid reader range")
            received.append((part[2], int(part[3]), int(part[4])))
        elif line.startswith("[openmib] body"):
            require(pending is not None, "unexpected or repeated shot body")
            shot_evidence.check_body(line, pending)
            if ranges:
                require(received and "ranges" in pending and
                        received == layout_evidence.expected_ranges(pending),
                        f"shot {pending['id']} nested reader ranges differ")
                verified_ranges += len(received)
                received.clear()
            pending = None
            bodies += 1
        elif line.startswith("[openmib]"):
            require(pending is None, "missing shot body")
            event = re.fullmatch(r"\[openmib\] (scene|shot) id=(\d+) offset=(\d+)", line)
            require(event, f"missing reader value or invalid position: {line}")
            current.append((event[1], int(event[2]), int(event[3])))
            if scenes and observed:
                scene_log.append(line)
            if fields and event[1] == "shot":
                scope = observed[-1][0] if observed else ""
                pending = details.get(scope, {}).get(int(event[2]))
                require(pending, f"unindexed shot in {scope or 'startup'}")
    require(pending is None, "missing final shot body")
    require([k for k, _ in observed] == route, "wrong or incomplete level order")
    if scenes:
        target = [s for name in route for s in scene_evidence.trace_lines(scene_rows[name], prefixes)]
        require(not prefixes or any(s.startswith("[openmib] prefix-range ") for s in scene_log),
                "no scene prefix records")
        require(scene_log == target, "scene boundaries or nested scene readers differ")
    for key, actual in observed:
        if actual != expected[key]:
            pos = next((i for i, (a, b) in enumerate(zip(actual, expected[key])) if a != b),
                       min(len(actual), len(expected[key])))
            raise ValueError(f"{key}: reader call {pos + 1} expected {expected[key][pos:pos+1]}, "
                             f"observed {actual[pos:pos+1]}")
    agents = re.findall(r'^\[io\] READ\s+"C:\\DATA\\(AGENT\w*)\.bin"$', log, re.I | re.M)
    return {"route": route, "agent_reads": [name.upper() for name in agents],
            "level_reader_calls": sum(len(c) for _, c in observed),
            "pre_level_shot_calls": len(startup), "ids_and_offsets": True,
            "verified_bodies": bodies, "verified_ranges": verified_ranges,
            "prefix_ranges": sum(x.startswith("[openmib] prefix-range ") for x in scene_log),
            "scene_returns": sum(x.startswith("[openmib] scene-end ") for x in scene_log),
            "scene_ranges": sum(x.startswith("[openmib] scene-range ") for x in scene_log),
            "trace_sha256": digest(log.encode())}


def inspect_payload(probe, key, payload, *args):
    result = subprocess.run([str(probe.resolve()), *args], input=payload, capture_output=True,
                            timeout=10, check=False)
    require(result.returncode == 0, f"{key}: {result.stderr.decode(errors='replace')}")
    return json.loads(result.stdout)


def inspect_file(probe, key, payload, idx):
    row = file_evidence.check(payload, idx, inspect_payload(probe, key, payload, "--walk"))
    file_trace.check_icons(payload, row)
    file_trace.check_weapons(payload, row)
    return row


def inspect_shots(probe, key, payload, idx, scripts=None):
    return layout_evidence.check(payload, idx,
                                 inspect_payload(probe, key, payload, "--layout"),
                                 inspect_payload(probe, key, payload, "--details"), scripts)


def demo_members(path, pins):
    """Read only named inputs. Never execute an installer or extract archive paths."""
    members = {}
    if path.is_dir():
        candidates = {}
        for child in path.iterdir():
            if child.name.upper() in pins and child.is_file():
                bind(candidates, child.name, child)
        for name, pin in pins.items():
            match = candidates.get(name.lower())
            require(match and match.stat().st_size == pin["size"], f"missing or wrong size: {name}")
            members[name] = match.read_bytes()
    else:
        with zipfile.ZipFile(path) as package:
            candidates = {}
            for info in package.infolist():
                if info.filename.upper() in pins:
                    bind(candidates, info.filename, info)
            for name, pin in pins.items():
                match = candidates.get(name.lower())
                require(match and match.file_size == pin["size"], f"missing or wrong size: {name}")
                members[name] = package.read(match)
    for name, content in members.items():
        require(digest(content) == pins[name]["sha256"], f"wrong demo hash for {name}")
    return members


def compare_teasers(probe, demo, root):
    """Compare the separately pinned pictures. No decoding or rendering by the host OS."""
    pins = json.loads(MANIFEST.with_name("demo.json").read_text(encoding="utf-8"))["teasers"]
    require(demo is not None, "bitmap comparison needs --demo")
    left = demo_members(demo, {"DEMO1.BMP": pins["demo"]})["DEMO1.BMP"]
    path = root
    for component in ("art", "common", "demo1.bmp"):
        matches = [child for child in path.iterdir() if child.name.casefold() == component]
        require(len(matches) == 1, f"missing or ambiguous retail {component}")
        path = matches[0]
    require(path.is_file() and path.stat().st_size == pins["retail"]["size"], "wrong retail BMP size")
    right = path.read_bytes()
    require(digest(right) == pins["retail"]["sha256"], "wrong retail BMP digest")
    require(left[:54] == right[:54], "different BMP headers")
    result = inspect_payload(probe, "DEMO1.BMP", left + right, "--bitmaps")
    require(result == pins["comparison"], "native BMP comparison differs from reference")
    return {"demo_sha256": digest(left), "retail_sha256": digest(right),
            "header_bytes_equal": 54, "comparison": result}


def compare_demo(path, probe, retail, retail_payload, retail_pin, sources,
                 retail_details, newyork_scripts, retail_options, retail_scenes, retail_walks,
                 retail_manager, retail_players):
    pin = json.loads(MANIFEST.with_name("demo.json").read_text(encoding="utf-8"))
    files = demo_members(path, pin["members"])
    for name in ("RWL21.DLL", "RWDL8D21.DLL"):
        require(digest(files[name]) == retail_pin["files"][name.lower()], f"different {name}")
    indexes, startup, walks = {}, {}, {}
    for name, payload in files.items():
        if not name.endswith((".BIN", ".MIB")):
            continue
        idx = inspect_payload(probe, name, payload)
        walks[name] = inspect_file(probe, name, payload, idx)
        version = "1.00.22" if name == "AGENTJNY.BIN" else "1.00.26"
        require(idx["version"] == version, f"unexpected demo version for {name}")
        if idx["kind"] == "Shot":
            require(idx["id"] == int(Path(name).stem) and idx["offset"] == 128,
                    f"wrong demo startup record for {name}")
            startup.update(inspect_shots(probe, name, payload, idx))
        indexes[name] = idx
    demo_weapons = sum(len(row["weapons"]) for row in walks.values())
    require(demo_weapons == 8, "unexpected demo weapon record count")
    if sources:
        catalog = item_evidence.weapon_catalog(sources)
        found = [names for name, row in walks.items()
                 for names, _, _ in item_evidence.compare_weapons(files[name], row, catalog)]
        require(sorted(found) == [("data/common/pistol.dat",)]*4 + [("data/pistol.wpn",)]*4,
                "unexpected demo pistol declarations")
    ny = indexes["NEWYORK.MIB"]
    demo = events(ny)
    require(ny["level"] == retail["level"] == "NEWYORK" and
            ny["start"] == retail["start"] == 1091, "unexpected New York start")
    require([i for kind, i, _ in demo if kind == "scene"] == [109, 110, 111, 112, 113, 114, 119],
            "unexpected demo scenes")
    shots = [i for kind, i, _ in demo if kind == "shot"]
    require(shots == [1091, 1101, 1102, 1103, 1111, 1112, 1121, 1131, 1141, 1149, 1191],
            "unexpected demo shots")
    other = [i for kind, i, _ in events(retail) if kind == "shot"]
    require([i for i in shots if i in other] == [i for i in other if i in shots],
            "shared shots out of order")
    index = demo.index(("shot", 1149, 280282))
    require(demo[index + 1] == ("scene", 119, 281945), "unexpected next scene")
    # The interval is bounded by tags. It does not establish a record length.
    raw = files["NEWYORK.MIB"].lower()
    refs = {key: raw.find(key.encode(), demo[index][2], demo[index + 1][2] - 1)
            for key in ("gigawatt.avi", "demo1.bmp")}
    require(refs == {"gigawatt.avi": 281163, "demo1.bmp": 281244}
            and b"demo1.bmp" not in retail_payload.lower(),
            "teaser references differ")
    scripts = None
    if sources:
        scene = sources["data/newyork/114.scn"].read_text(encoding="latin1")
        shot = sources["data/newyork/1149.sht"]
        scripts = {**newyork_scripts, 1149: shot}
        require(re.search(r"(?im)^\s*#\s*shot\s+data[\\/]newyork[\\/]1149\.sht\b", scene)
                and scalar(shot, "shot") == 1149
                and any("demo1.bmp" in line.partition("#")[0].lower()
                        for line in shot.read_text(encoding="latin1").splitlines()),
                "missing Italian teaser evidence")
    data = files["NEWYORK.MIB"]
    demo_details = inspect_shots(probe, "demo New York", data, ny, scripts)
    demo_scenes = scene_evidence.check(data, ny, demo_details,
                                       inspect_payload(probe, "demo New York", data, "--scenes"))
    prefix_evidence.check(data, demo_scenes, inspect_payload(probe, "demo New York", data, "--prefixes"))
    file_trace.check_icons(data, walks["NEWYORK.MIB"], demo_scenes)
    file_trace.check_weapons(data, walks["NEWYORK.MIB"], demo_scenes)
    prefixes = prefix_evidence.compare_demo(data, demo_scenes, retail_payload, retail_scenes, sources)
    scene_check = scene_evidence.compare_demo(data, demo_scenes, retail_payload, retail_scenes)
    branch = layout_evidence.compare(data, retail_payload, demo_details, retail_details,
                                     startup[9800], retail_options, scripts)
    teaser = demo_details[1149]
    player_delta = player_evidence.compare_demo(files, walks, retail_players, sources)
    file_delta = file_evidence.compare_levels(data, walks["NEWYORK.MIB"], retail_payload,
                                              retail_walks["data/newyork.mib"])
    image_delta = file_evidence.compare_images(files["MIB.BIN"], walks["MIB.BIN"], retail_manager,
                                               retail_walks["mib.bin"], data, teaser)
    require((teaser["parent"], teaser["flags"], teaser["camera"], teaser["tail"], teaser["after"])
            == (114, 1, 281345, 0, 281386), "unexpected teaser shot fields")
    same = [i for i in shots if i in retail_details and
            all(demo_details[i][k] == retail_details[i][k] for k in ("parent", "flags", "words", "tail"))]
    require(len(same) == 10, "different shot fields in shared New York shots")
    return {"id": pin["id"], "headers": {k: v["version"] for k, v in indexes.items()},
            "start": ny["start"], "scenes": len(ny["scenes"]), "shots": len(shots),
            "demo_only": sorted(set(shots) - set(other)), "retail_only": sorted(set(other) - set(shots)),
            "shared_shots": len(set(shots) & set(other)), "teaser_references": refs,
            "italian_source_checked": bool(sources), "details": shot_evidence.summarize(demo_details),
            "layout": layout_evidence.summary({**startup, **demo_details}), "branch": branch,
            "file_walk": file_evidence.summary(walks), "initial_state": file_delta,
            "weapon_records": demo_weapons, "weapon_declarations_checked": bool(sources),
            "weapon_sound_pairs_checked": demo_weapons if sources else 0,
            "manager_image": image_delta, "players": player_delta,
            "scene_layout": scene_check, "scene_prefixes": prefixes,
            "shared_shot_fields": len(same), "camera_1149": teaser["camera"],
            "teaser_fields": {k: teaser[k] for k in ("parent", "flags", "tail", "after")},
            "teaser_script_parameters_checked": 7 if sources else 0}


def verify(root, probe, sources=None, traces=None, demo=None, teasers=False,
           require_fields=False, copy_mode=None, require_ranges=False, require_scenes=False,
           require_prefixes=False, require_files=False, require_inventory=False, require_icons=False,
           require_weapons=False, *, save_log=None):
    require_inventory = require_inventory or require_icons or require_weapons
    require_files = require_files or require_inventory or save_log is not None
    require(traces or not (require_fields or copy_mode or require_ranges or require_scenes or
                           require_prefixes or require_files),
            "reference checks require --traces")
    pins = json.loads(MANIFEST.read_text(encoding="utf-8"))
    files = read_tree(root)
    exe_hash = digest(files["mib.exe"].read_bytes())
    matches = [e for e in pins.values() if e["files"]["mib.exe"] == exe_hash]
    require(len(matches) == 1, f"unrecognized root executable {exe_hash}")
    pin = matches[0]
    require(set(files) == set(pin["files"]),
            f"missing or extra inputs: {sorted(set(files) ^ set(pin['files']))}")
    source = None
    if sources:
        source = read_tree(sources, scripts=True)
        require(script_id(source) == pins["it"]["scripts"], "Italian script set differs")
    repairs = []
    levels = {}
    expected_events = {}
    details = {"": {}}
    scene_rows = {}
    walks, table_checks, players, placements = {}, [], {}, {}
    linked_scenes, linked_shots, measured, player_references = set(), set(), {}, []
    inventory_checks = []
    weapon_catalog = item_evidence.weapon_catalog(source) if source else None
    weapon_checks = []
    frales = None
    manager_payload = None
    trigger_count = 0
    extra_triggers, repeated_points = [], []
    newyork_scripts = {}
    startup = []
    counts = {}
    for key, expected in sorted(pin["files"].items()):
        payload = files[key].read_bytes()
        require(digest(payload) == expected, f"{pin['id']}: wrong hash for {key}")
        if not key.endswith((".mib", ".bin")):
            continue
        idx = inspect_payload(probe, key, payload)
        walks[key] = inspect_file(probe, key, payload, idx)
        if source:
            weapon_checks.extend(item_evidence.compare_weapons(payload, walks[key], weapon_catalog))
        if key == "mib.bin":
            manager_payload = payload
        # Version is checked separately so the original level-index pins remain stable.
        require(idx.pop("version") == "1.00.37", f"unexpected retail version in {key}")
        kind = idx["kind"]
        if kind in ("Weapon", "Item"):
            walks[key]["inventory_key"] = file_trace.inventory_key(payload)
            if source is not None:
                inventory_checks.append(item_evidence.check(payload, walks[key], key, source))
        if kind in ("Player", "Level"):
            players[key] = player_evidence.read(payload, walks[key])
        counts[kind] = counts.get(kind, 0) + 1
        require((kind == "Level") == key.endswith(".mib"), f"wrong type for {key}")
        if kind == "Shot":
            require(str(idx["id"]) == Path(key).stem and idx["offset"] == 128,
                    f"wrong standalone shot in {key}")
            startup.append(("shot", idx["id"], idx["offset"]))
            details[""].update(inspect_shots(probe, key, payload, idx))
        if kind != "Level":
            continue
        name = Path(key).stem
        if name == "newyork":
            newyork = idx, payload
        require(idx["level"] == name.upper(), f"wrong level name in {key}")
        graph = structure(idx)
        expected_events[name] = events(idx)
        paths = None
        scene_paths = None
        if source is not None:
            paths = newyork_scripts if name == "newyork" else {}
            scene_paths = {}
            table_checks.append(file_evidence.source_check(payload, walks[key], source[f"data/{name}.lvl"]))
            reference = source_index(source, name, repairs, paths, scene_paths)
            require(graph == reference, f"{key}: native index and source graph differ")
        details[name] = inspect_shots(probe, key, payload, idx, paths)
        scene_rows[name] = scene_evidence.check(payload, idx, details[name],
                                                inspect_payload(probe, key, payload, "--scenes"),
                                                scene_paths)
        prefix_evidence.check(payload, scene_rows[name], inspect_payload(probe, key, payload, "--prefixes"))
        file_trace.check_icons(payload, walks[key], scene_rows[name])
        file_trace.check_weapons(payload, walks[key], scene_rows[name])
        sid = idx["start"] // 10
        placements[name] = player_evidence.start_placement(
            payload, players[key]["body"], scene_rows[name][sid], scene_paths[sid] if scene_paths else None)
        entry_ids = {"gallery": [101], "hq": []}.get(name, [sid])
        require(placements[name]["entry_ids"] == entry_ids, f"{key}: starting entrance matches differ")
        if paths is not None:
            linked_scenes.update(scene_paths.values())
            linked_shots.update(paths.values())
            measured.update(disc_evidence.measure(payload, details[name]))
            player_references.extend(disc_evidence.player_refs(scene_paths, paths))
            if name == "frales":
                frales = disc_evidence.frales(payload, details[name], scene_rows[name], source)
            prefix_evidence.source_check(payload, scene_rows[name], scene_paths, source)
            matched, extras, repeats = layout_evidence.compare_triggers(payload, details[name], paths)
            trigger_count += matched
            extra_triggers.extend(extras)
            repeated_points.extend(repeats)
        levels[name] = {
            "start": graph["start"], "scenes": len(graph["scenes"]),
            "shots": sum(len(group[1]) for group in graph["scenes"]),
            "graph_sha256": digest(json.dumps(graph, sort_keys=True).encode()),
            "index_sha256": digest(json.dumps(idx, sort_keys=True).encode()),
        }
    require(counts == {"Level": 8, "Game Manager": 1, "Shot": 3, "Item": 5,
                       "Player": 5, "Weapon": 10}, f"unexpected headers {counts}")
    require(len({r["inventory_key"] for r in walks.values() if "inventory_key" in r}) == 15,
            "inventory fingerprints overlap")
    require(levels == pin["levels"], "index differs from verified reference")
    all_shots = {(name, shot): row for name, records in details.items() if name
                 for shot, row in records.items()}
    summary = shot_evidence.summarize(all_shots)
    require(summary["flags"] == {"1": 162, "5": 26, "7": 5} and
            summary["explicit_cameras"] == 165 and summary["brain_markers"] == 11,
            "unexpected shot detail distribution")
    result = {"edition": pin["id"], "root_exe_sha256": exe_hash, "headers": counts,
              "file_walk": file_evidence.summary(walks),
              "players": {**player_evidence.retail(players, walks, source), "starts": placements},
              "scene_layout": scene_evidence.totals(scene_rows),
              "scene_prefixes": prefix_evidence.summary(scene_rows),
              "shot_details": summary,
              "level_layout": layout_evidence.summary(all_shots),
              "standalone_layout": layout_evidence.summary(details[""]),
              "standalone_shots": startup,
              "source_check": source is not None, "path_repairs": repairs, "levels": levels}
    prefixes = result["scene_prefixes"]
    require((prefixes["bytes"], prefixes["members"], prefixes["commands_including_abort"],
             prefixes["nested_calls"]) == (3024285, 312, 15074, 10321),
            "scene prefix distribution differs")
    require(result["scene_layout"] == {"scenes": 91, "payload_bytes": 42700, "records":
            {"SceneTransform": 171, "Light": 27, "LightCon": 557}}, "scene distribution differs")
    if source is not None:
        result["source_tables"] = file_evidence.source_totals(table_checks)
        result["source_inventory"] = disc_evidence.inventory(
            source, linked_scenes, linked_shots, details[""], measured, player_references)
        result["source_inventory"]["frales"] = frales
        result["source_items"] = item_evidence.totals(inventory_checks, source)
        result["source_weapons"] = item_evidence.weapon_summary(weapon_checks, weapon_catalog, source)
        result["source_objects"] = {"placements": prefixes["members"],
                                    "additional_path_repair": list(prefix_evidence.WEAPON_ALIAS),
                                    "replaced_placement": [152, "GUARD04", 31, 32]}
        require(trigger_count == 1619 and extra_triggers == [[1236, 43, "PICTURE1231"]]
                and repeated_points == [[1211, 149, 0], [1211, 160, 0]],
                "unexpected trigger correspondence")
        result["source_triggers"] = {"matched": trigger_count, "coordinates": 12 * trigger_count,
                                     "extra_declarations": extra_triggers,
                                     "repeated_point_assignments": repeated_points}
    if demo:
        result["demo"] = compare_demo(demo, probe, *newyork, pin, source,
                                      details["newyork"], newyork_scripts, details[""][9800],
                                      scene_rows["newyork"], walks, manager_payload, players)
    if teasers:
        result["teasers"] = compare_teasers(probe, demo, root)
    if traces:
        routes = [["newyork", "hq", "arctic", "amazon"],
                  ["newyork", "gallery", "frales", "undergnd", "temple"]]
        def check_route(log, route):
            return compare_trace(log, pin["id"], expected_events, route, startup, details,
                                 require_fields, copy_mode, require_ranges, scene_rows,
                                 require_scenes, require_prefixes, walks, require_files, require_icons,
                                 require_weapons)

        result["runtime"] = [check_route(path.read_text(encoding="utf-8"), route)
                             for path, route in zip(traces, routes, strict=True)]
        if save_log is not None:
            result["save_trace"] = check_route(save_log, ["newyork", "arctic"])
        require(len({(bool(r["verified_ranges"]), bool(r["scene_returns"]), bool(r["prefix_ranges"]),
                      bool(r["file_reads"]), bool((r["file_reads"] or {}).get("icon_assignments")),
                      bool((r["file_reads"] or {}).get("weapon_assignments")))
                     for r in result["runtime"]}) == 1,
                "inconsistent range coverage across routes")
        if require_inventory:
            require(result["runtime"][0]["file_reads"].get("identified_inventory") == file_trace.INVENTORY,
                    "missing inventory observations on the first route")
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", type=Path, required=True, help="extracted disc or full installation")
    ap.add_argument("--probe", type=Path, required=True, help="built openmib-probe executable")
    ap.add_argument("--sources", type=Path, help="Italian disc root for independent source check")
    ap.add_argument("--demo", type=Path, help="October 1997 self-extracting ZIP or flat member directory")
    ap.add_argument("--teasers", action="store_true", help="also verify the demo and retail DEMO1.BMP")
    ap.add_argument("--traces", type=Path, nargs=2, metavar=("PART1", "PART2"),
                    help="optional instrumented Linux host logs for both smoke routes")
    ap.add_argument("--require-fields", action="store_true", help="reject ID-only legacy traces")
    ap.add_argument("--require-ranges", action="store_true", help="require complete nested reader traces")
    ap.add_argument("--require-scenes", action="store_true",
                    help="require scene returns and all nested shot and scene traces")
    ap.add_argument("--require-prefixes", action="store_true",
                    help="also require all nested reads before the scene entry lists")
    ap.add_argument("--require-files", action="store_true",
                    help="require the file header sequence and all file, scene and shot observations")
    ap.add_argument("--require-inventory", action="store_true",
                    help="require all file observations and six identified inventory loads")
    ap.add_argument("--require-weapons", action="store_true", help="require measured weapon settings")
    ap.add_argument("--require-icons", action="store_true", help="also require observed icon field assignments")
    ap.add_argument("--copy-mode", choices=("shadow", "native"),
                    help="require complete shot fields and a clean buffered read summary")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    try:
        report = verify(args.root, args.probe, args.sources, args.traces, args.demo, args.teasers,
                        args.require_fields, args.copy_mode, args.require_ranges, args.require_scenes,
                        args.require_prefixes, args.require_files, args.require_inventory, args.require_icons,
                        args.require_weapons)
    except (OSError, ValueError, KeyError, zipfile.BadZipFile, subprocess.SubprocessError) as exc:
        print(f"Verification failed: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0
    print(f"{report['edition']}  |  {sum(report['headers'].values())} compiled headers")
    files = report["file_walk"]
    print(f"Walked {files['files']} files to EOF ({files['bytes']:,} bytes, {files['ranges']:,} outer ranges).")
    print("Level       Start   Scenes   Shots")
    for name, row in report["levels"].items():
        print(f"{name:<11} {row['start']:>5} {row['scenes']:>8} {row['shots']:>7}")
    if report["source_check"]:
        print(f"Source order and starts match after {len(report['path_repairs'])} path remaps.")
        inventory = report["source_inventory"]
        print(f"Compared {len(inventory['other_shots'])} unlinked level scripts, "
              f"{inventory['camera_counts']['matched']} with a retail camera match.")
        items = report["source_items"]
        print(f"Checked {items['weapons']} weapon and {items['items']} item definitions, "
              f"including {items['icons']} icons.")
        triggers = report["source_triggers"]
        print(f"Matched {triggers['matched']:,} trigger names and {triggers['coordinates']:,} "
              f"coordinates. {len(triggers['extra_declarations'])} extra declaration in source.")
    else:
        print("Pinned data verified. Script comparison skipped.")
    if "runtime" in report:
        count = sum(part["level_reader_calls"] for part in report["runtime"])
        initial = sum(part["pre_level_shot_calls"] for part in report["runtime"])
        print(f"Matched IDs and byte offsets for {count} level records and {initial} startup reads.")
        print(f"Shot field comparisons including startup: {sum(p['verified_bodies'] for p in report['runtime'])}.")
        ranges = sum(p["verified_ranges"] for p in report["runtime"])
        if ranges:
            print(f"Matched {ranges:,} nested reader ranges including repeated and startup reads.")
        returns = sum(p["scene_returns"] for p in report["runtime"])
        if returns:
            nested = sum(p["scene_ranges"] for p in report["runtime"])
            print(f"Matched {returns} scene returns and {nested:,} scene entry and light reads.")
        if report["runtime"][0]["file_reads"]:
            reads = [p["file_reads"] for p in report["runtime"]]
            print(f"Matched {sum(p['headers'] for p in reads)} file headers and "
                  f"{sum(p['ranges'] for p in reads):,} file ranges.")
            if "weapon_assignments" in reads[0]:
                print(f"Matched {sum(r['weapon_assignments'] for r in reads)} weapon assignments.")
            if "icon_assignments" in reads[0]:
                print(f"Matched {sum(r['icon_assignments'] for r in reads)} observed icon assignments.")
            if "identified_inventory" in reads[0]:
                print("Matched inventory reads", reads[0]["identified_inventory"])
            elif reads[0]["ambiguous_inventory"]:
                print("Inventory file identities remain ambiguous in the older trace.")
        prefixes = sum(p["prefix_ranges"] for p in report["runtime"])
        if prefixes:
            print(f"Matched {prefixes:,} nested scene prefix reads.")
        for part in report["runtime"]:
            print("Observed agent file loads", part["agent_reads"])
            if part["buffer_copy"]:
                copy = part["buffer_copy"]
                print(f"Buffered read ({copy['mode']}): {copy['calls']:,} calls, {copy['bytes']:,} bytes.")
    prefix = report["scene_prefixes"]
    print(f"Walked {prefix['bytes']:,} bytes before scene entry lists and "
          f"{prefix['members']} top-level objects.")
    layout = report["level_layout"]
    print(f"Walked {layout['shots']} level shots including {layout['records']['Script']:,} scripts "
          f"and {layout['records']['Command']:,} command records.")
    detail = report["shot_details"]
    print(f"Retail shots: {detail['explicit_cameras']} explicit cameras, "
          f"{detail['unset_cameras']} unset, {detail['brain_markers']} brain markers.")
    if "demo" in report:
        demo = report["demo"]
        print(f"New York demo: {demo['scenes']} scenes, {demo['shots']} shots, "
              f"{demo['shared_shots']} shared with retail. Demo-only shots: {demo['demo_only']}.")
        branch = demo["branch"]
        print(f"Shot 1141 targets {branch['demo_link']['target']} in the demo and "
              f"{branch['retail_link']['target']} in retail. "
              f"{len(branch['identical_shot_bodies'])} complete shot bodies are byte-identical.")
    if "teasers" in report:
        bmp = report["teasers"]["comparison"]
        print(f"Teasers: {bmp['rgb_differences']:,} of {bmp['width'] * bmp['height']:,} "
              f"RGB pixels differ, {bmp['palette_differences']} palette entries differ.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
