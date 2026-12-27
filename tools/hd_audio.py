"""Build an external, edition-specific PCM bank. Run with Python 3.10+, numpy and soxr."""
import argparse
from dataclasses import dataclass
import math
from pathlib import Path
import struct

from media_common import begin, child, edition, finish, inventory, plain, require, sha

RATE = 48000
CEILING = 10 ** (-0.5 / 20)
MAX_INPUT = 64 * 1024 * 1024


@dataclass(frozen=True)
class Wave:
    channels: int
    rate: int
    bits: int
    data: bytes
    sampler: bytes = b""

    @property
    def frames(self):
        return len(self.data) // (self.channels * (self.bits // 8))

    def target_frames(self):
        return (self.frames * RATE + self.rate // 2) // self.rate


def parse(blob, *, retail=False):
    """Read PCM independently of RIFF chunk order. Do not treat metadata as samples."""
    require(12 <= len(blob) <= MAX_INPUT and blob[:4] == b"RIFF" and blob[8:12] == b"WAVE",
            "expected a bounded RIFF WAVE file")
    end = struct.unpack_from("<I", blob, 4)[0] + 8
    # Some disc headers include a removed 12, 14, 66 or 78 byte trailer.
    # The inner chunks must still fit the physical file exactly.
    if retail and end - len(blob) in (12, 14, 66, 78):
        end = len(blob)
    require(end == len(blob), "RIFF size mismatch")
    pos = 12
    chunks = {}
    while pos < end:
        require(end - pos >= 8, "short chunk header")
        name, size = struct.unpack_from("<4sI", blob, pos)
        pos += 8
        require(size <= end - pos, "truncated RIFF chunk")
        if name in (b"fmt ", b"data", b"smpl"):
            require(name not in chunks, "duplicate PCM chunk")
            chunks[name] = blob[pos:pos + size]
        pos += size
        if size & 1 and pos < end:
            pos += 1
    fmt = chunks.get(b"fmt ", b"")
    require(len(fmt) >= 16 and chunks.get(b"data"), "missing fmt or empty data")
    tag, channels, rate, avg, block, bits = struct.unpack_from("<HHIIHH", fmt)
    require(tag == 1 and channels in (1, 2) and bits in (8, 16) and 8000 <= rate <= 96000,
            "expected mono/stereo PCM8 or PCM16")
    require(block == channels * (bits // 8) and avg == rate * block
            and len(chunks[b"data"]) % block == 0, "inconsistent PCM alignment")
    smpl = chunks.get(b"smpl", b"")
    if b"smpl" in chunks:
        require(len(smpl) >= 36, "truncated smpl header")
        count, extra = struct.unpack_from("<II", smpl, 28)
        require(len(smpl) == 36 + 24 * count + extra, "inconsistent sampler loops")
    return Wave(channels, rate, bits, chunks[b"data"], smpl)


def scale_loops(src):
    """WAVE smpl end offsets are inclusive. Convert boundaries, then subtract one."""
    if not src.sampler:
        return b"", []
    data = bytearray(src.sampler)
    struct.pack_into("<I", data, 8, round(1e9 / RATE))
    issues = []
    for i in range(struct.unpack_from("<I", data, 28)[0]):
        off = 36 + 24 * i + 8
        start, end = struct.unpack_from("<II", data, off)
        require(start <= end and start < src.frames, "invalid sample loop start")
        if end >= src.frames:
            issues.append(f"loop {i} end {end} clamped to {src.frames - 1} before conversion")
            end = src.frames - 1
        first = min((start * RATE + src.rate // 2) // src.rate, src.target_frames() - 1)
        last = max(first, ((end + 1) * RATE + src.rate // 2) // src.rate - 1)
        struct.pack_into("<II", data, off, first, last)
    return bytes(data), issues


def encode(channels, pcm, sampler=b""):
    align = 2 * channels
    header = struct.pack("<4sIHHIIHH4sI", b"fmt ", 16, 1, channels, RATE,
                         align * RATE, align, 16, b"data", len(pcm))
    tail = b""
    if sampler:
        tail = struct.pack("<4sI", b"smpl", len(sampler)) + sampler + b"\0" * (len(sampler) % 2)
    return (struct.pack("<4sI4s", b"RIFF", 4 + len(header) + len(pcm) + len(tail), b"WAVE")
            + header + pcm + tail)



def block_peaks(y, periodic, block=48):
    """Linked sample and 4x intersample estimates in aligned windows."""
    import numpy as np
    import soxr

    peaks = []
    for first in range(0, len(y), 4 * RATE):
        hi = min(first + 4 * RATE, len(y))
        if periodic:
            window = np.take(y, np.arange(first - 256, hi + 256), axis=0, mode="wrap")
            before = 256
        else:
            before = min(256, first)
            window = y[first - before:hi + 256]
        up = soxr.resample(window, RATE, 4 * RATE, quality="HQ")
        up = up[4 * before:4 * (before + hi - first)]
        for_peak = np.maximum(np.max(np.abs(y[first:hi]), axis=1),
                              np.max(np.abs(up.reshape(hi - first, -1)), axis=1))
        peaks.append(np.maximum.reduceat(for_peak, np.arange(0, len(for_peak), block)))
    return np.concatenate(peaks)


def apply_curve(y, periodic, peaks, block, attack, release):
    """Attack and release are measured in blocks. Both channels share one gain."""
    import numpy as np

    cuts = 1. - CEILING / np.maximum(CEILING, peaks)
    n = len(cuts)
    padded = np.pad(cuts, (release, attack), mode="wrap" if periodic else "constant")
    envelope = cuts.copy()
    for offset in range(-release, attack + 1):
        scale = release if offset < 0 else attack
        shape = 0.5 + 0.5 * math.cos(math.pi * offset / scale)
        start = release + offset
        np.maximum(envelope, shape * padded[start:start + n], out=envelope)
    # Use the stricter of adjacent windows at each endpoint. Interpolation
    # cannot exceed the allowed gain anywhere inside an individual block.
    padded = np.pad(envelope, 1, mode="wrap" if periodic else "edge")
    knots = 1. - np.maximum(padded[:-1], padded[1:])
    offsets = np.minimum(np.arange(n + 1) * block, len(y))
    gain = np.interp(np.arange(len(y)), offsets, knots)
    out = y * gain[:, None]
    # Tiny intersample changes can arise during the ramp.
    trim = min(1., CEILING / float(block_peaks(out, periodic).max()))
    out *= trim
    attenuation = -20 * math.log10(gain.min() * trim)
    rms_change = 10 * math.log10(float(np.sum(out * out) / np.sum(y * y)))
    return out, round(attenuation, 4), round(rms_change, 4)

def limit(y, periodic):
    """Prefer a gentle release. Avoid suppressing the tail of a short transient."""
    import numpy as np

    peaks = block_peaks(y, periodic)
    if peaks.max() <= CEILING:
        return y, 0., 0.
    original = apply_curve(y, periodic, peaks, block=48, attack=5, release=50)
    if periodic or original[2] >= -1.:
        return original
    # Try 1 ms attack and 3 ms release at quarter-millisecond resolution.
    # Keep this only when both energy and normalized agreement improve.
    short = apply_curve(y, False, block_peaks(y, False, 12), block=12, attack=4, release=12)

    def agreement(z):
        # The energy of y cancels when comparing the two squared cosines.
        return np.einsum("ij,ij->", y, z) ** 2 / np.einsum("ij,ij->", z, z)

    return short if short[2] > original[2] and agreement(short[0]) > agreement(original[0]) else original


def convert(src, digest, master=None):
    """Preserve source channels. Apply linked attenuation only when needed."""
    import numpy as np
    import soxr

    count = src.target_frames()
    require(0 < count <= 120 * RATE, "unsupported clip duration (expected at most two minutes)")
    sampler, repairs = scale_loops(src)
    # Periodic padding avoids injecting silence into a full-span sample loop.
    periodic = (sampler and struct.unpack_from("<I", sampler, 28)[0] == 1 and
                struct.unpack_from("<II", sampler, 44) == (0, count - 1))
    if master is not None:
        require((master.channels, master.rate, master.bits, master.frames)
                == (src.channels, RATE, 16, count), "master changes channels, format or timing")
        y = np.frombuffer(master.data, dtype="<i2").reshape(count, src.channels) / 32768.0
    else:
        if src.bits == 8:
            x = (np.frombuffer(src.data, dtype=np.uint8).astype(np.float64) - 128) / 128
        else:
            x = np.frombuffer(src.data, dtype="<i2") / 32768.0
        x = x.reshape(src.frames, src.channels)
        if periodic:
            # Make the pad an exact integer number of output frames.
            step = src.rate // math.gcd(src.rate, RATE)
            pad = ((4096 + step - 1) // step) * step
            x = np.pad(x, ((pad, pad), (0, 0)), mode="wrap")
            first = pad * RATE // src.rate
            y = soxr.resample(x, src.rate, RATE, quality="VHQ")[first:first + count]
        else:
            y = soxr.resample(x, src.rate, RATE, quality="VHQ")[:count]
        if len(y) < count:
            y = np.pad(y, ((0, count - len(y)), (0, 0)))
    y, attenuation, rms_change = limit(y, bool(periodic))
    if master is not None and attenuation == 0.:
        pcm = master.data   # never dither an unchanged integer master a second time
    else:
        rng = np.random.default_rng(int(digest[:16], 16))
        scaled = y * 32768.
        if np.any(y):
            scaled += rng.random(y.shape) - rng.random(y.shape)
        pcm = np.rint(scaled).clip(-32767, 32767).astype("<i2").tobytes()
    return encode(src.channels, pcm, sampler), {
        "source_rate": src.rate, "channels": src.channels, "source_frames": src.frames,
        "frames": count, "processing": "master" if master is not None else "soxr-vhq",
        "peak_cut_db": attenuation, "rms_change_db": rms_change, "repairs": repairs,
    }


def read_clip(path):
    require(plain(path).stat().st_size <= MAX_INPUT, f"oversized WAV: {path}")
    return path.read_bytes()


def build(game, output, masters=None, *, progress=None):
    region = edition(game)
    sources = inventory(child(game, "Audio"), {".wav"})
    dest = begin(output, game, *([masters] if masters else []))
    entries = {}
    for i, (rel, path) in enumerate(sources.items(), 1):
        if progress and (i == 1 or i % 25 == 0 or i == len(sources)):
            progress(f'Preparing 48 kHz sound ({i}/{len(sources)})')
        key = "audio/" + rel
        try:
            raw = read_clip(path)
            digest = sha(raw)
            master = None
            override = masters / (digest + ".wav") if masters else None
            if override and override.exists():
                master = parse(read_clip(override))
            data, notes = convert(parse(raw, retail=True), digest, master)
            extra = struct.unpack_from("<I", raw, 4)[0] + 8 - len(raw)
            if extra:
                notes["repairs"].append(f"removed {extra} phantom bytes from RIFF size")
            target = dest / key
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as f:
                f.write(data)
            entries[key] = {"source": digest, "sha256": sha(data), **notes}
        except (ValueError, OSError) as exc:
            raise ValueError(f"{key}: {exc}") from exc
    return finish(dest, region, "audio", entries)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path, help="retail directory containing MiB.exe and Audio")
    parser.add_argument("output", type=Path, help="new external bank directory")
    parser.add_argument("--masters", type=Path, help="optional PCM16/48 kHz WAVs named <source SHA-256>.wav")
    args = parser.parse_args()
    if args.masters:
        require(plain(args.masters).is_dir(), "masters directory not found")
    bank = build(args.game, args.output, args.masters)
    print(f"{bank['edition']}: {len(bank['entries'])} files at {RATE} Hz")


if __name__ == "__main__":
    main()
