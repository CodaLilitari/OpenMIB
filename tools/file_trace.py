"""Compare the ordered file-level cursor observations on the smoke and save routes."""
import re
import struct

from file_evidence import FRAMING
from shot_evidence import expect

# Only levels and agents have individual open events in the reference log.
# Several inventory files have identical lengths and layouts. Check each
# against every candidate, never assign an arbitrary basename to a load.
STARTUP = ("mib.bin", "data/9000.bin", "data/9800.bin", "data/9805.bin", "data/newyork.mib")
ROUTES = {
    ("newyork", "arctic"): ("data/arctic.mib", "data/agentk.bin"),
    ("newyork", "hq", "arctic", "amazon"): (
        ("Weapon", 10030), ("Weapon", 10030), ("Weapon", 10030), ("Weapon", 10030),
        ("Weapon", 10128), "data/hq.mib", "data/agentk.bin", "data/arctic.mib",
        "data/agentl.bin", "data/amazon.mib", ("Item", 5029), "data/agentx.bin",
        "data/agentk.bin", "data/agentj.bin"),
    ("newyork", "gallery", "frales", "undergnd", "temple"): (
        "data/gallery.mib", "data/frales.mib", "data/undergnd.mib", "data/temple.mib")
}
PREFIX = "[openmib-files]"
INVENTORY = ["data/" + stem + ".bin" for stem in
             ("cricket", "d4atom", "tribarel", "bigblast", "congun", "amulet")]


def inventory_key(data):
    """FNV-1a on a fixed slice. Only a discriminator within the SHA-256 pinned set."""
    expect(len(data) >= 256, "short inventory payload")
    return fingerprint(data[128:256])


def fingerprint(data):
    key = 14695981039346656037
    for value in data:
        key = ((key ^ value) * 1099511628211) & 0xffffffffffffffff
    return f"{key:016x}"


ICON = "[openmib-icon]"


def check_icons(data, row, scenes=None):
    """Independently unpack the measured fields and check against the regular range visitors."""
    icons = row["icons"]
    for pos, name, *fields in icons:
        expect(0 < pos <= len(data)-37 and data[pos-1] == 45 and
               name == fingerprint(data[pos+4:pos+17]) and
               fields == list(struct.unpack_from("<5I", data, pos+17)), "incorrect icon payload")
    bounds = [r[1:] for r in row["ranges"] if r[0] == "Sprite2D"]
    if scenes is None and row["index"].get("scenes"):
        icons = [v for v in icons if v[0] < row["index"]["scenes"][0]["offset"]]
    if scenes is not None:
        bounds.extend(r[1:] for s in scenes.values() for r in s["prefix"]["ranges"] if r[0] == "Sprite2D")
    expect([[v[0], v[0]+37] for v in icons] == bounds, "icon range order differs")


def icon_fields(log, walks, required):
    if ICON not in log and not required:
        return None
    lines = [s for s in log.splitlines() if s.startswith(ICON) or
             (s.startswith((PREFIX, "[openmib] prefix-range ")) and " kind=Sprite2D " in s)]
    expected = [record for walk in walks for record in walk["icons"]]
    expect(expected and len(lines) == len(expected)*2, "missing or extra icon comparisons")
    for i, (pos, key, width, height, field, x, y) in enumerate(expected):
        header = f"{ICON} start={pos} name={key} w={width} h={height} field={field} x={x} y={y}"
        expect(lines[2*i] == header and lines[2*i+1].endswith(f" kind=Sprite2D start={pos} end={pos+37}"),
               f"icon assignment {i+1} differs")
    return len(expected)


WEAPON = "[openmib-weapon]"


def check_weapons(data, row, scenes=None):
    """Match native predictions to raw bytes and both Item intervals, including the effect."""
    records = row["weapons"]
    for start, at, end, *fields, key in records:
        expect(0 < start < at and at+155 < end <= len(data) and data[start-1] == 0x24
               and data[at+154] == 0x0f and fields == list(struct.unpack_from("<IIIBBII", data, at))
               and fingerprint(data[at+22:at+54]) == key, "incorrect weapon payload")
    groups = [row["ranges"]]
    if scenes is not None:
        groups.extend(s["prefix"]["ranges"] for s in scenes.values())
    elif row["index"].get("scenes"):
        records = [v for v in records if v[0] < row["index"]["scenes"][0]["offset"]]
    expected = []
    for ranges in groups:
        items = {a: b for kind, a, b in ranges if kind == "Item"}
        for kind, a, b in ranges:
            if kind == "Weapon":
                at = items.get(a)
                expect(at is not None and items.get(at+155) == b, "incorrect weapon Item pair")
                expected.append([a, at, b])
    expect([r[:3] for r in records] == expected, "weapon range order differs")


def weapon_fields(log, walks, required):
    if WEAPON not in log and not required:
        return None
    lines = [s for s in log.splitlines() if s.startswith(WEAPON) or
             s.startswith(PREFIX + " kind=Weapon ") or
             (s.startswith("[openmib] prefix-range ") and " kind=Weapon " in s)]
    records = [record for walk in walks for record in walk["weapons"]]
    expect(records and len(lines) == len(records)*2, "missing or extra weapon comparisons")
    for i, (a, at, b, ammo, maximum, kick, x, y, variation, extra, name) in enumerate(records):
        receipt = (f"{WEAPON} start={a} at={at} ammo={ammo} max={maximum} kick={kick:08x}"
                   f" bytes={x},{y} variation={variation} field={extra} effect={name}")
        expect(lines[2*i] == receipt and lines[2*i+1].endswith(f" kind=Weapon start={a} end={b}"),
               f"weapon assignment {i+1} differs")
    return len(records)


def parse(log):
    groups, pending = [], None
    for line in log.splitlines():
        path = re.fullmatch(r'\[io\] READ\s+"C:\\DATA\\(\w+\.mib|agent\w*\.bin)"', line, re.I)
        if path:
            expect(pending is None, "missing file header after open")
            pending = "data/" + path[1].lower()
        if not line.startswith(PREFIX):
            continue
        header = re.fullmatch(r"\[openmib-files\] header kind=(\w+) size=([1-9]\d*)"
                              r"(?: key=([0-9a-f]{16}))?", line)
        if header:
            k = "Game Manager" if header[1] == "Manager" else header[1]
            expect((pending is not None) == (k in ("Level", "Player")), "inconsistent file open")
            expect(not header[3] or k in ("Item", "Weapon"), "unexpected inventory key")
            groups.append((k, int(header[2]), pending, [], header[3]))
            pending = None
            continue
        event = re.fullmatch(r"\[openmib-files\] kind=(\w+) start=(\d+) end=(\d+)", line)
        expect(groups and event and pending is None, "invalid file range or missing header")
        groups[-1][3].append([event[1], int(event[2]), int(event[3])])
    expect(pending is None, "unmatched file open")
    return groups


def expected(row, first_level):
    # On either route Game_Read encloses the first level only. Later
    # level changes return through Level_Read without that outer call.
    return [part for part in row["ranges"] if part[0] not in FRAMING and
            (part[0] != "Game" or first_level)]


def verify(log, route, files, require_icons=False, require_weapons=False):
    expect(tuple(route) in ROUTES, "unknown file trace route")
    plan = STARTUP + ROUTES[tuple(route)]
    report = verify_groups(parse(log), plan, files)
    if "identified_inventory" in report:
        expect(report["identified_inventory"] == INVENTORY, "inventory file order differs")
    icons = require_icons or ICON in log
    weapons = require_weapons or WEAPON in log
    if icons or weapons:
        names = iter(report.get("identified_inventory", ()))
        order = [key if isinstance(key, str) else next(names, None) for key in plan]
        expect(all(key in files for key in order), "missing inventory identity for field comparison")
        walks = [files[key] for key in order]
        if icons:
            report["icon_assignments"] = icon_fields(log, walks, True)
        if weapons:
            report["weapon_assignments"] = weapon_fields(log, walks, True)
    return report


def verify_groups(events, plan, files):
    expect(len(plan) == len(events), "file header count differs")
    ambiguous, identified = [], []
    keyed = any(event[4] for event in events)
    count = 0
    for i, (key, (kind, size, opened, rows, token)) in enumerate(zip(plan, events, strict=True)):
        if isinstance(key, str):
            expect(opened == (key if kind in ("Level", "Player") else None),
                   "wrong level or player in file sequence")
            names = [key]
        else:
            expect(key == (kind, size), "unexpected inventory file")
            names = list(files)
        candidates = [n for n in names if n in files and files[n]["index"]["kind"] == kind
                      and files[n]["end"] == size and
                      expected(files[n], n == "data/newyork.mib") == rows]
        expect(candidates, f"file {i+1} ({kind}) reader intervals differ")
        if keyed and not isinstance(key, str):
            expect(token, "inventory key missing")
            candidates = [n for n in candidates if files[n].get("inventory_key") == token]
            expect(len(candidates) == 1, "unknown or ambiguous inventory key")
            identified.append(candidates[0])
        if len(candidates) > 1:
            ambiguous.append({"ordinal": i+1, "kind": kind, "matches": len(candidates)})
        count += len(rows)
    result = {"headers": len(events), "ranges": count, "ambiguous_inventory": ambiguous}
    if identified:
        result["identified_inventory"] = identified
    return result
