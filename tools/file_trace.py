"""Compare the ordered file-level cursor observations on the two smoke routes."""
import re

from file_evidence import FRAMING
from shot_evidence import expect

# Only levels and agents have individual open events in the reference log.
# Several inventory files have identical lengths and layouts. Check each
# against every candidate, never assign an arbitrary basename to a load.
STARTUP = ("mib.bin", "data/9000.bin", "data/9800.bin", "data/9805.bin", "data/newyork.mib")
ROUTES = {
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
    key = 14695981039346656037
    for value in data[128:256]:
        key = ((key ^ value) * 1099511628211) & 0xffffffffffffffff
    return f"{key:016x}"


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


def verify(log, route, files):
    expect(tuple(route) in ROUTES, "unknown file trace route")
    report = verify_groups(parse(log), STARTUP + ROUTES[tuple(route)], files)
    if "identified_inventory" in report:
        expect(report["identified_inventory"] == INVENTORY, "inventory file order differs")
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
