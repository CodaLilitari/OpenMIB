"""Compare five local files with the reported demo ending. Requires Pillow."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path


# Use the original files linked by Hidden Palace revision 184381, not thumbnails.
PNGS = {
    "alley": "f9491c5dc9c69fb13e0307f08049c521d59a00ff8b3180e36fb086e2c01b5771",
    "ending": "7dcd990489dfbc6739a85b414cdaf0d7f717a7f9122104f28b7dca0c0edd9b22",
    "montage": "a461a7705a553a0f90dbcbd152e38dd771dd44980afbda8a2e2c84d7c7658aa9",
}
SIZE = (640, 480)


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def load_image(name, path, digest):
    from PIL import Image

    with path.open("rb") as src:
        data = src.read(2_000_000)
    require(sha256(data).hexdigest() == digest, f"unexpected {name} file")
    with Image.open(BytesIO(data)) as image:
        require(image.size == SIZE, f"unexpected {name} dimensions")
        indices = None
        if name not in PNGS:
            require(image.mode == "P" and image.format == "BMP", "expected indexed BMP")
            indices = image.tobytes()
        return image.convert("RGB").tobytes(), indices


def compare(demo, indices, retail, alley, ending, montage):
    """Use top-down RGB samples and inclusive bounds, no scaling or tolerance."""
    count = SIZE[0] * SIZE[1]
    require(len(indices) == count and all(len(img) == 3 * count
            for img in (demo, retail, alley, ending, montage)), "wrong buffer size")
    require(retail == montage, "retail PNG differs from disc")
    equal = same_files = same_retail = remapped = bar = 0
    remaining = []
    for i, index in enumerate(indices):
        pos = slice(3 * i, 3 * i + 3)
        source, frame, disc = demo[pos], ending[pos], retail[pos]
        same_files += source == disc
        same_retail += frame == disc
        y, x = divmod(i, SIZE[0])
        if index == 247:
            require(source == bytes((160, 160, 164)) and frame == bytes((162, 150, 126)),
                    "palette index 247 did not map consistently")
            remapped += 1
        elif source == frame:
            equal += 1
        elif 7 <= x <= 134 and 6 <= y <= 15:
            require(frame == alley[pos], "changed bar pixel differs from alley")
            bar += 1
        else:
            remaining.append((x, y))

    require((equal, remapped, bar, len(remaining)) == (301644, 4338, 1196, 22)
            and (same_files, same_retail) == (535, 525), "different pixel counts")
    x, y = zip(*remaining)
    box = [min(x), min(y), max(x), max(y)]
    require(box == [450, 0, 470, 3], "residual pixels moved")
    return {"total": count, "demo_matches_retail": same_files,
            "frame_matches_retail": same_retail, "frame_matches_demo": equal,
            "palette_index_247_changed": remapped, "changed_bar_matches_alley": bar,
            "other_changes": len(remaining), "other_bounds_inclusive": box,
            "montage_matches_retail": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("demo", "retail", *PNGS):
        parser.add_argument("--" + key, required=True, type=Path)
    args = vars(parser.parse_args())
    manifest = Path(__file__).resolve().parents[1] / "data" / "demo.json"
    pins = json.loads(manifest.read_text(encoding="utf-8"))["teasers"]
    hashes = {name: pins[name]["sha256"] for name in ("demo", "retail")}
    hashes.update(PNGS)
    try:
        frames = {name: load_image(name, args[name], digest) for name, digest in hashes.items()}
        report = compare(*frames["demo"], frames["retail"][0], frames["alley"][0],
                         frames["ending"][0], frames["montage"][0])
    except (OSError, ValueError, ImportError) as error:
        parser.error(str(error))
    print(json.dumps({"sha256": hashes, "comparison": report}, indent=2))


if __name__ == "__main__":
    main()
