"""Recheck the three independent, local, complete campaign reports for one edition."""

import argparse
import hashlib
import json
from pathlib import Path
import re

PINS = Path(__file__).resolve().parents[1] / "data/campaign.json"
COUNTERS = {"native", "copy_calls", "copies", "copy_bytes", "copy_fallback", "copy_mismatch",
            "icons", "weapons", "field_bytes", "field_fallback", "field_mismatch", "after_refill"}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def digest(report):
    """Ignore whitespace and key order. Preserve types, list order and every observation."""
    data = json.dumps(report, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(data.encode()).hexdigest()


def read(path):
    def unique(pairs):
        item = dict(pairs)
        require(len(item) == len(pairs), "duplicate report field")
        return item

    require(path.is_file() and not path.is_symlink() and path.stat().st_size <= 1024 * 1024,
            "expected a local campaign report of at most 1 MiB")
    value = json.loads(path.read_bytes(), object_pairs_hook=unique)
    require(isinstance(value, dict), "expected a campaign report")
    return value


def check_reference(run, build, pins):
    pin = pins["editions"][build]
    require(run.get("build") == build and run.get("schema") == pins["schema"] and
            run.get("route_sha256") == pins["route_sha256"], "wrong edition, schema or route")
    require(run.get("campaign_finished") is True and run.get("all_parts") is True and
            run.get("movies") == "skipped" and run.get("clock_us") == 500 and
            run.get("input") == "normal", "incomplete or different test profile")
    parts = run.get("parts")
    require(isinstance(parts, list) and len(parts) == 33 and all(isinstance(p, dict) for p in parts),
            "expected 33 campaign sections")
    require(digest(run) == pin["report_sha256"], "reference differs from the verified campaign")
    points = [point for p in parts for point in p["checks"]]
    require(len(points) == 222 and sum(p["ticks"] for p in parts) == run["updates"] == pin["updates"]
            and sum(p["waited"] for p in points) == pin["wait"], "incomplete campaign timing")
    require(parts[0]["loaded"] is None and parts[-1]["saved"] is None and
            len({p["saved"] for p in parts[:-1]}) == 32, "unexpected save count")
    for left, right in zip(parts, parts[1:]):
        require(re.fullmatch("[a-f0-9]{64}", left["saved"]) and right["loaded"] == left["saved"],
                "broken save chain")
        last = left["checks"][-1]
        require(all(last[k] == right["start"][k] for k in
                    ("level", "scene", "shot", "health", "x", "y", "z", "heading")),
                "reload changed the player")
    require(parts[0]["start"]["shot"] == 1091 and parts[-1]["part"] == "final-duel" and
            [(p["boss_health"], p["health"], p["mode"], p["finale"], p["credits"])
             for p in points[-4:]] == [(1, 11, 1, 0, 0), (0, 11, 1, 0, 0),
                                      (0, 11, 2, 1, 0), (0, 11, 2, 1, 1)], "missing victory or ending")
    return len(points)


def extract(run, baseline, native):
    label = "native" if native else "shadow"
    sections = run.get("parts")
    require(isinstance(sections, list) and len(sections) == len(baseline["parts"]),
            f"incomplete {label} campaign")
    require(digest({**run, "parts": []}) == digest({**baseline, "parts": []}),
            f"{label} header differs")
    counts = []
    for part, want in zip(sections, baseline["parts"]):
        where = f"{label} {want['part']}"
        require(isinstance(part, dict), f"invalid section in {where}")
        plain = dict(part)
        c = plain.pop("counters", None)
        require(digest(plain) == digest(want), f"state, frame, save or timing differs in {where}")
        require(isinstance(c, dict) and set(c) == COUNTERS and
                all(type(n) is int and 0 <= n < 2**63 for n in c.values()) and c["native"] == int(native),
                f"missing or wrong adapter counts in {where}")
        require(c["copy_mismatch"] == c["copy_fallback"] == c["field_mismatch"] == 0 and
                c["copies"] == c["copy_calls"] and min(c["copies"], c["copy_bytes"],
                c["icons"], c["weapons"], c["field_bytes"]) > 0, f"adapter failure in {where}")
        # One icon name starts in the very last byte of a full buffer.
        # PCRecomp owns the refill. All five subsequent words qualify again.
        split = int(baseline["build"] == "retail-en-1.00" and want["part"] == "mirror-room")
        require(c["field_fallback"] == split and c["after_refill"] == split * 5,
                f"unexpected field fallback or refill in {where}")
        counts.append(c)
    return counts


def compare(edition, reference, shadow, native):
    build = f"retail-{edition}-1.00"
    pins = read(PINS)
    require(build in pins["editions"], "unsupported edition")
    checks = check_reference(reference, build, pins)
    predicted = extract(shadow, reference, False)
    actual = extract(native, reference, True)
    for a, b, part in zip(predicted, actual, reference["parts"]):
        # Each substituted field bypasses one inner copy. A comparison that
        # accidentally linked the original code everywhere must fail too.
        require(all(a[k] == b[k] for k in ("icons", "weapons", "field_bytes")) and
                a["copies"] == b["copies"] + b["icons"] + b["weapons"] and
                a["copy_bytes"] == b["copy_bytes"] + b["field_bytes"],
                f"transfer accounting differs in {part['part']}")
    # The comparison hooks themselves are shared. A lost call in both modes
    # can leave the equations above balanced, even with unchanged end totals.
    coverage = digest({"shadow": predicted, "native": actual})
    require(coverage == pins["transfers_sha256"][build], "per-section transfer coverage changed")
    totals = {k: sum(c[k] for c in actual) for k in sorted(COUNTERS - {"native"})}
    return {"ok": True, "edition": build, "source": "saved campaign reports",
            "route_sha256": pins["route_sha256"], "reference_sha256": digest(reference),
            "transfers_sha256": coverage,
            "parts": len(actual), "frames": checks, "saves": len(actual) - 1,
            "updates": reference["updates"], "movies": reference["movies"],
            "ending_requested": True, "campaign_finished": True, "native": totals}


def recheck(edition, paths):
    require(paths and len(paths) == 3, "configure reference, shadow and native reports")
    return compare(edition, *(read(path) for path in paths))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("edition", choices=("en", "it"))
    for mode in ("reference", "shadow", "native"):
        parser.add_argument(mode, type=Path)
    options = parser.parse_args()
    try:
        result = recheck(options.edition, [options.reference, options.shadow, options.native])
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2))
