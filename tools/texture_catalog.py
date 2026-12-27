"""List candidate HD artwork paths and target sizes for an owner's installation."""
import argparse
from collections import Counter
import json
from pathlib import Path

from hd_textures import PAGES, inspect_bmp, layer_catalog
from media_common import EDITIONS, child, edition, inventory, require


def catalog(game, probe=None):
    region = edition(game)
    sources = inventory(child(game, "Art"), {".bmp"})
    folders = {}
    if probe:
        for level in sorted(EDITIONS[region]["files"]):
            if level.startswith("data/") and level.endswith(".mib"):
                folder = Path(level).stem
                folders[folder] = layer_catalog(game, region, folder, probe)
    found, excluded = {}, Counter()
    for relative, path in sorted(sources.items()):
        key = "art/" + relative
        try:
            require(path.stat().st_size < 2**21, "oversized original")
            w, h = inspect_bmp(path.read_bytes())
        except ValueError as error:
            excluded[str(error)] += 1
            continue
        entry = {"width": 2 * w, "height": 2 * h}
        if key.startswith(PAGES) and key.count("/") == 3 and (w, h) == (128, 128):
            entry["mode"] = "page"
        elif key.count("/") == 2:
            folder, name = relative.split("/")
            positions, masks = folders.get(folder, ({}, {}))
            if (w, h) == (640, 480):
                entry.update(mode="scene", foregrounds=len(masks.get(name, ())))
            elif len(positions.get(name, ())) == 1:
                base, width, height, x, y = next(iter(positions[name]))
                if (w, h) != (width, height):
                    excluded["layer dimensions disagree"] += 1
                    continue
                entry.update(mode="layer", background=f"art/{folder}/{base}", x=x, y=y)
            else:
                excluded["no unique opaque placement"] += 1
                continue
        else:
            excluded["other page or folder layout"] += 1
            continue
        found[key[:-4] + ".png"] = entry
    for name, item in list(found.items()):
        if item["mode"] == "layer":
            base = item["background"][:-4] + ".png"
            if found.get(base, {}).get("mode") != "scene":
                excluded["unsupported base"] += 1
                del found[name]
            else:
                item["background"] = base
    return {"edition": region, "inspected": len(sources), "excluded": dict(excluded),
            "counts": dict(Counter(row["mode"] for row in found.values())), "art": found}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path)
    parser.add_argument("--probe", type=Path, help="also list fixed-position opaque cels")
    parser.add_argument("--json", action="store_true", help="include per-image paths and sizes")
    args = parser.parse_args()
    result = catalog(args.game, args.probe)
    if not args.json:
        result.pop("art")
    print(json.dumps(result, indent=2, sort_keys=True))
