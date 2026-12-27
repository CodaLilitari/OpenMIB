"""Build optional palette-aware 2x pages and user-provided PNG/BMP replacements."""
import argparse
from io import BytesIO
from pathlib import Path
import struct
import zlib

from media_common import begin, child, edition, finish, inventory, plain, require, sha

PAGES = "art/3d/textures/"
SCENE_BYTES = 640 * 480 * 4 * 5
COMMON_CURSORS = {f"cursor{i}.bmp" for i in range(1, 5)}


def inspect_bmp(data):
    require(len(data) >= 54 and data[:2] == b"BM", "expected retail BMP")
    size, offset, header, w, h, planes, bpp, compression, pixels, _, _, used = struct.unpack_from(
        "<I4xIIiiHHIIIII", data, 2)
    colors = used or 256
    stride = (w + 3) & ~3
    # Some authoring tools emitted two trailing zero bytes or one redundant
    # palette entry. Indices are always 8 bit. No extra entry is addressed.
    length = offset + stride * h
    require(size == len(data) and header == 40 and planes == 1 and bpp == 8 and compression == 0
            and 0 < w <= 640 and 0 < h <= 480 and 1 <= colors <= 257
            and offset == 54 + 4 * colors and pixels in (0, stride * h)
            and (length == size or (length + 2 == size and data[-2:] == b"\0\0")),
            "unsupported BMP or attached mask")
    if colors < 256:
        require(all(max(data[p:p+w]) < colors for p in range(offset, length, stride)),
                "index outside BMP palette")
    return w, h


def palette_table(data):
    """RGBQUAD bytes for a 256-color page. Repeat the last real color if short."""
    end = min(1078, struct.unpack_from("<I", data, 10)[0])
    return data[54:end] + data[end-4:end] * ((1078 - end) // 4)


def indexed_bmp(data):
    from PIL import Image

    w, h = inspect_bmp(data)
    offset = struct.unpack_from("<I", data, 10)[0]
    stride = (w + 3) & ~3
    image = Image.frombytes("P", (w, h), data[offset:offset + stride * h], "raw", "P", stride, -1)
    colors = palette_table(data)
    image.putpalette(bytes(colors[i+j] for i in range(0, 1024, 4) for j in (2, 1, 0)))
    return image


def artwork(key, source, incoming):
    from PIL import Image

    page = key.startswith(PAGES)
    w, h = inspect_bmp(source)
    if page:
        require(w == h == 128 and key.count("/") == 3, "expected a 128-square texture page")
    else:
        require((w, h) == (640, 480) and key.count("/") == 2, "expected a full 640x480 backdrop")
    base = indexed_bmp(source)
    art = Image.open(BytesIO(incoming), formats=["PNG", "BMP"])
    require(art.size == (w * 2, h * 2) and getattr(art, "n_frames", 1) == 1,
            f"use one {w * 2}x{h * 2} replacement image")
    rgba = art.convert("RGBA")
    alpha = rgba.getchannel("A")
    require(not any(alpha.histogram()[1:255]), "partial alpha is unsupported")
    if not page:
        require(alpha.getextrema() == (255, 255), "backdrops must be opaque")
        # The host reads BGRA words on little-endian machines. Original
        # pixels are retained for comparison, never written into guest memory.
        return "scene", (base.convert("RGBA").tobytes("raw", "BGRA")
                         + rgba.tobytes("raw", "BGRA"))

    require(base.mode == "P" and len(base.getpalette()) == 768, "expected 256 page colors")
    palette = base.getpalette()
    # Explicit binary alpha selects index zero. Opaque art uses the retail
    # palette directly, including its original black entry.
    colors = base.copy()
    if alpha.getextrema()[0] == 0:
        colors.putpalette(palette[3:6] + palette[3:])
    indexed = rgba.convert("RGB").quantize(palette=colors, dither=Image.Dither.NONE)
    if alpha.getextrema()[0] == 0:
        indexed = indexed.point([1, *range(1, 256)])
        indexed.paste(0, mask=alpha.point(lambda a: 255 - a))
    indexed.putpalette(palette)
    return "page", encode_page(indexed, source)


def encode_page(indexed, source):
    buf = BytesIO()
    indexed.save(buf, format="BMP")
    page = buf.getvalue()
    return page[:54] + palette_table(source) + page[1078:]


def filtered_page(raw):
    """Reconstruct a 256-square page without changing the palette or cutout."""
    import numpy as np
    from PIL import Image

    require(inspect_bmp(raw) == (128, 128), "expected a 128-square texture page")
    original = indexed_bmp(raw)
    src = np.asarray(original)
    center = src.repeat(2, axis=0).repeat(2, axis=1)
    pos = np.arange(256)
    other = np.clip(pos // 2 + 2 * (pos % 2) - 1, 0, 127)
    palette = np.asarray(original.getpalette(), dtype=np.int32).reshape(256, 3)
    rgb = palette[center]

    def neighbor(ix):
        delta = palette[ix] - rgb
        # Keep high contrast atlas boundaries and index-zero silhouettes.
        weight = np.clip(96 - np.max(np.abs(delta), axis=2), 0, 48)
        return delta, np.where((ix == 0) | (center == 0), 0, weight)

    h, hx = neighbor(src[(pos // 2)[:, None], other])
    v, vy = neighbor(src[other[:, None], pos // 2])
    d, diag = neighbor(src[other[:, None], other])
    diag = np.minimum(diag, np.minimum(hx, vy))
    # Quarter-texel bilinear weights (9,3,3,1)/16. Rejected contributions
    # stay on the center. A diagonal must also pass both adjacent edges.
    total = 3 * (h * hx[..., None] + v * vy[..., None]) + d * diag[..., None]
    target = rgb + (total + 384) // 768
    result = center.copy()
    mask = np.any(target != rgb, axis=2)
    if mask.any():
        # Only indices actually present on this page are available. Never
        # quantize a nonzero texel to zero or remap an equally good color.
        allowed = np.unique(src[src != 0])
        weights = np.array([2, 3, 1], dtype=np.int32)
        query = target[mask]
        colors, index = np.unique(query, axis=0, return_inverse=True)
        chosen = np.empty(len(colors), dtype=np.uint8)
        for first in range(0, len(colors), 512):
            batch = colors[first:first + 512]
            diff = batch[:, None, :] - palette[allowed]
            scores = np.sum(diff * diff * weights, axis=2, dtype=np.int32)
            chosen[first:first + len(batch)] = allowed[scores.argmin(axis=1)]
        best = chosen[index.reshape(-1)]
        previous = result[mask]
        before = np.sum((palette[previous] - query)**2 * weights, axis=1)
        after = np.sum((palette[best] - query)**2 * weights, axis=1)
        result[mask] = np.where(after < before, best, previous)
    image = Image.frombytes("P", (256, 256), result.tobytes())
    image.putpalette(original.getpalette())
    return encode_page(image, raw)


def add_pages(game, dest, entries, progress=None):
    folder = child(child(child(game, "Art"), "3D"), "Textures")
    inputs = inventory(folder, {".bmp"})
    for i, (name, path) in enumerate(sorted(inputs.items()), 1):
        if progress and (i == 1 or i % 15 == 0 or i == len(inputs)):
            progress(f'Checking 3D texture pages ({i}/{len(inputs)})')
        key = PAGES + name
        if "/" in name or key in entries or path.stat().st_size >= 2**21:
            continue
        raw = path.read_bytes()
        try:
            if inspect_bmp(raw) != (128, 128):
                continue
        except ValueError:
            continue  # Unsupported layouts keep their original implementation.
        payload = filtered_page(raw)
        target = dest / key
        target.parent.mkdir(exist_ok=True, parents=True)
        with target.open("xb") as f:
            f.write(payload)
        entries[key] = {"source": sha(raw), "sha256": sha(payload),
                        "mode": "page", "processing": "filtered-2x"}


def layer_catalog(game, region, folder, probe):
    """Resolve fixed, opaque layer positions from checked Cel2D/Frame2D fields."""
    import subprocess
    import json
    from media_common import EDITIONS

    level = child(child(game, "Data"), folder + ".mib")
    data = level.read_bytes()
    require(sha(data) == EDITIONS[region]["files"].get("data/" + folder + ".mib"),
            f"unrecognized level: {folder}")
    shots = json.loads(subprocess.check_output([probe, "--layers"], input=data, timeout=25,
                                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)))
    catalog, masks = {}, {}
    for shot in shots:
        cels, frames, items = {}, [], []
        for tag, start, *fields in shot["layers"]:
            if tag == "cel":
                num, w, h, flag = fields
                raw = data[start + 4:start + 17].split(b"\0", 1)[0]
                name = raw.decode("ascii", "replace").lower()
                require(num not in cels, f"duplicate cel index at {start}")
                cels[num] = (name, w, h, flag)
            elif tag == "frame":
                _, x, y, sel = fields
                if sel in cels:
                    frames.append((sel, x, y))
            elif tag == "object":
                items.extend((*cels[sel], x, y) for sel, x, y in frames)
                cels.clear()
                frames.clear()
        bases = {f for f, w, h, flag, x, y in items if (w, h, flag, x, y) == (640, 480, 0, 0, 0)}
        if len(bases) != 1:
            continue
        base = bases.pop()
        for f, w, h, flag, x, y in items:
            if f == base or not w or not h or w + x > 640 or h + y > 480:
                continue
            if flag == 1:
                masks.setdefault(base, set()).add((f, w, h, x, y))
            elif flag == 0:
                catalog.setdefault(f, set()).add((base, w, h, x, y))
    return catalog, masks



def foregrounds(game, folder, items):
    from PIL import Image

    output = bytearray()
    sources, reserved = {}, set()
    directory = child(child(game, "art"), folder)
    for name, w, h, x, y in sorted(items):
        # Only local basenames read from pinned levels are accepted.
        require("/" not in name and "\\" not in name and name.endswith(".bmp"),
                "invalid foreground basename")
        key = name
        if name in COMMON_CURSORS and not any(p.name.lower() == name for p in directory.iterdir()):
            path = child(child(directory.parent, "common"), name)
            key = "common/" + name
        else:
            path = child(directory, name)
        require(path.stat().st_size < 2**21, "oversized foreground")
        raw = path.read_bytes()
        sources[key] = sha(raw)
        pw, ph = inspect_bmp(raw)
        if (pw, ph) != (w, h):
            # The two footprints disagree. Keep their union in retail pixels
            # instead of guessing which extent the original compositor used.
            reserved.add((x, y, min(640 - x, max(w, pw)), min(480 - y, max(h, ph))))
            continue
        pic = indexed_bmp(raw)
        require(pic.mode == "P", "expected indexed foreground")
        rgb = pic.convert("RGBA")
        rgb.paste((0, 0, 0, 0), mask=pic.point([255] + [0] * 255, mode="L"))
        output.extend(struct.pack("<4I", x, y, w, h))
        output.extend(rgb.tobytes("raw", "BGRA"))
        require(SCENE_BYTES + len(output) <= 32 << 20, "too many foregrounds")
    return bytes(output), sources, sorted(reserved)


def reserve(pair, boxes):
    if not boxes:
        return pair
    result = bytearray(pair)
    for x, y, w, h in boxes:
        require(0 <= x < x + w <= 640 and 0 <= y < y + h <= 480, "invalid reserved area")
        for row in range(y, y + h):
            p = (640 * row + x) * 4
            # The guest always expands with opaque alpha. Cleared alpha
            # prevents both sampling for recognition and replacement here.
            result[p:p + 4 * w] = bytes(4 * w)
    return bytes(result)


PAIR_MAGIC = b"OMPAIR1\0"
PAIR_HEADER = 12 + 32 * 24 * 4


def fingerprint(data):
    # Same sparse grid as om_fingerprint. The host only reads this header
    # when indexing scenes. It checks the pixels when it loads a match.
    return b"".join(data[i:i + 4] for y in range(10, 480, 20)
                    for i in range((640 * y + 10) * 4, (640 * y + 640) * 4, 80))


def pack_pair(data):
    check_pair(data)
    return (PAIR_MAGIC + struct.pack("<I", len(data)) + fingerprint(data)
            + zlib.compress(data, level=2))


def pair_size(encoded):
    require(PAIR_HEADER < len(encoded) <= 33 << 20 and encoded[:8] == PAIR_MAGIC,
            "invalid scene header")
    length = struct.unpack_from("<I", encoded, 8)[0]
    require(SCENE_BYTES <= length <= 32 << 20 and length % 4 == 0,
            "invalid unpacked scene size")
    return length


def unpack_pair(encoded):
    length = pair_size(encoded)
    stream = zlib.decompressobj()
    try:
        raw = stream.decompress(encoded[PAIR_HEADER:], length + 1)
    except zlib.error as exc:
        raise ValueError("invalid compressed scene") from exc
    require(len(raw) == length and stream.eof and not stream.unused_data and not stream.unconsumed_tail,
            "truncated or oversized scene data")
    require(fingerprint(raw) == encoded[12:PAIR_HEADER], "scene fingerprint mismatch")
    check_pair(raw)
    return raw


def check_pair(data):
    require(SCENE_BYTES <= len(data) <= 32 << 20, "wrong scene size")
    at = SCENE_BYTES
    while at < len(data):
        require(len(data) - at >= 16, "truncated foreground")
        x, y, w, h = struct.unpack_from("<4I", data, at)
        require(w and h and x + w <= 640 and y + h <= 480, "invalid foreground bounds")
        at += 16 + w * h * 4
    require(at == len(data), "incomplete foreground pixels")


def composite(source, incoming, backdrop, x, y):
    """Build one alternate background using the supplied opaque animation cel."""
    from PIL import Image

    w, h = inspect_bmp(source)
    require(0 <= x <= 640 - w and 0 <= y <= 480 - h and len(backdrop) == SCENE_BYTES,
            "invalid layer placement")
    layer = Image.open(BytesIO(incoming), formats=["PNG", "BMP"])
    require(layer.size == (2 * w, 2 * h) and getattr(layer, "n_frames", 1) == 1,
            f"expected an opaque {2 * w}x{2 * h} animation cel")
    hd = layer.convert("RGBA")
    require(hd.getchannel("A").getextrema() == (255, 255), "layer must be opaque")
    original = indexed_bmp(source).convert("RGBA")

    def paste(data, scale, tile):
        image = Image.frombytes("RGBA", (640 * scale, 480 * scale), data, "raw", "BGRA")
        image.paste(tile, (x * scale, y * scale))
        return image.tobytes("raw", "BGRA")

    split = 640 * 480 * 4
    return paste(backdrop[:split], 1, original) + paste(backdrop[split:], 2, hd)


def build(game, incoming, output, probe=None, auto_pages=False, *, progress=None):
    region = edition(game)
    require(incoming or auto_pages, "supply custom artwork or use --auto-pages")
    inputs = inventory(child(incoming, "Art"), {".bmp", ".png"}) if incoming else {}
    dest = begin(output, game, incoming) if incoming else begin(output, game)
    entries, pending, catalogs = {}, {}, {}
    for name, path in inputs.items():
        key = "art/" + name.rsplit(".", 1)[0] + ".bmp"
        require(key not in entries and key not in pending, f"duplicate replacement: {key}")
        original = game
        for component in key.split("/"):
            original = child(original, component)
        require(original.stat().st_size < 2**21 and plain(path).stat().st_size < 2**24,
                f"oversized image: {key}")
        raw = original.read_bytes()
        if not key.startswith(PAGES) and inspect_bmp(raw) != (640, 480):
            require(probe and key.count("/") == 2, f"use --probe for animation layers: {key}")
            pending[key] = (original, path)
            continue
        try:
            mode, payload = artwork(key, raw, path.read_bytes())
        except (OSError, ValueError) as exc:
            raise ValueError(f"{key}: {exc}") from exc
        if mode == "scene":
            payload = pack_pair(payload)
        target = dest / (key if mode == "page" else key + ".pair")
        target.parent.mkdir(exist_ok=True, parents=True)
        with target.open("xb") as f:
            f.write(payload)
        entries[key] = {"source": sha(raw), "sha256": sha(payload), "mode": mode}
    for key, (original, path) in pending.items():
        _, folder, name = key.split("/")
        if folder not in catalogs:
            catalogs[folder] = layer_catalog(game, region, folder, probe)
        candidates = catalogs[folder][0].get(name, set())
        require(len(candidates) == 1, f"no unique fixed opaque position for {key}")
        base, w, h, x, y = candidates.pop()
        background = f"art/{folder}/{base}"
        require(background in entries and entries[background]["mode"] == "scene",
                f"include a 2x base for {key}")
        raw = original.read_bytes()
        require(inspect_bmp(raw) == (w, h), f"inconsistent cel size for {key}")
        pair = unpack_pair((dest / (background + ".pair")).read_bytes())
        data = pack_pair(composite(raw, path.read_bytes(), pair, x, y))
        with (dest / (key + ".pair")).open("xb") as f:
            f.write(data)
        entries[key] = {"source": sha(raw), "sha256": sha(data), "mode": "layer",
                        "background": background, "x": x, "y": y}
    # Add guards only after all derived pairs have been composed. A moving
    # foreground must not become part of the full-resolution backdrop.
    if probe:
        from media_common import EDITIONS
        for key, row in entries.items():
            if row["mode"] == "page":
                continue
            _, folder, base = row.get("background", key).split("/")
            if ("data/" + folder + ".mib") not in EDITIONS[region]["files"]:
                continue
            if folder not in catalogs:
                catalogs[folder] = layer_catalog(game, region, folder, probe)
            items = catalogs[folder][1].get(base, ())
            if items:
                payload, hashes, boxes = foregrounds(game, folder, items)
                target = dest / (key + ".pair")
                data = pack_pair(reserve(unpack_pair(target.read_bytes()), boxes) + payload)
                target.write_bytes(data)
                row.update(foregrounds=hashes, reserved=boxes, sha256=sha(data))
    if auto_pages:
        add_pages(game, dest, entries, progress)
    return finish(dest, region, "textures", entries)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path)
    parser.add_argument("incoming", type=Path, nargs="?", help="folder containing Art/.../*.png or *.bmp")
    parser.add_argument("output", type=Path, help="fresh external output directory")
    parser.add_argument("--probe", type=Path, help="native openmib-probe for fixed-position cels")
    parser.add_argument("--auto-pages", action="store_true",
                        help="filter eligible 3D pages without a supplied replacement")
    args = parser.parse_args()
    if not (args.incoming or args.auto_pages):
        parser.error("supply custom artwork or use --auto-pages")
    bank = build(args.game, args.incoming, args.output, args.probe, args.auto_pages)
    print(f"{bank['edition']}: {len(bank['entries'])} replacement images")
