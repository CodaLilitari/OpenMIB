"""Read-only diagnostics for the reference smoke save and its full load."""
import json
import re

import cross_load
import file_evidence
import file_trace
import prefix_evidence
import scene_evidence
import verify
from layout_evidence import parts, word
from shot_evidence import expect


def audio_lists(data, start, end):
    """Check the observed framing independently. Do not emit names or samples."""
    expect(0 <= start <= end <= len(data), "invalid sound manager bounds")
    result = []
    pos = start
    for width, tag in ((2, 31), (55, 29), (55, 29)):
        expect(end-pos >= 4, "short sound manager count")
        count = word(data, pos)
        pos += 4
        expect(count <= (end-pos)//width, "short sound manager list")
        stop = pos + width*count
        expect(all(data[i] == tag and (width != 2 or data[i+1] == 0)
                   for i in range(pos, stop, width)), "unexpected sound record")
        result.append({"records": count, "width": width, "sha256": verify.digest(data[pos:stop])})
        pos = stop
    expect(pos == end, "trailing sound manager bytes")
    return result


def inspect(probe, data):
    row = verify.inspect_payload(probe, "save", data, "--walk")
    idx = row["index"]
    expect((idx["kind"], idx["version"]) == ("Save Game", "1.00"), "expected a 1.00 save")
    file_evidence.check(data, idx, row)
    (start, end), = parts(row, "SoundMgr")
    return row, {"bytes": len(data), "sha256": verify.digest(data), "level": idx["level"],
                 "shot": idx["start"], "sound_manager": [start, end],
                 "lists": audio_lists(data, start, end),
                 "before_sha256": verify.digest(data[:start]), "after_sha256": verify.digest(data[end:])}


def differences(a, b):
    """A localized difference is still a failed exact comparison."""
    outside = a["sound_manager"][0] == b["sound_manager"][0] and all(
        a[k] == b[k] for k in ("before_sha256", "after_sha256"))
    changed = [i for i, (x, y) in enumerate(zip(a["lists"], b["lists"], strict=True)) if x != y]
    same = a["sha256"] == b["sha256"]
    return {"equal": same, "same_outside_manager": outside, "changed_lists": changed,
            "only_sound_manager_differs": not same and outside and bool(changed)}


def startup(game, probe, edition):
    pins = json.loads(verify.MANIFEST.read_text(encoding="utf-8"))[edition]["files"]
    files = verify.read_tree(game)
    indexes, shots, calls = {}, {}, []
    for name in file_trace.STARTUP[:-1]:
        data = files[name].read_bytes()
        expect(verify.digest(data) == pins[name], "different startup binary")
        idx = verify.inspect_payload(probe, name, data)
        indexes[name] = verify.inspect_file(probe, name, data, idx)
        if idx["kind"] == "Shot":
            shots.update(verify.inspect_shots(probe, name, data, idx))
            calls.append(("shot", idx["id"], idx["offset"]))
    return indexes, shots, calls


def load_ranges(log, indexes, row):
    """The two preview opens do not have full reader calls or a header receipt."""
    lines = log.splitlines()
    opens = [i for i, line in enumerate(lines)
             if re.fullmatch(r'\[io\] READ\s+"C:\\SAVES\\Save0000\.MiB"', line, re.I)]
    expect(len(opens) == 3, "expected two preview opens and one full load")
    full = opens[-1]
    before = file_trace.parse("\n".join(lines[:full]))
    prior = file_trace.verify_groups(before, file_trace.STARTUP[:-1], indexes)
    after = [line for line in lines[full+1:] if line.startswith(file_trace.PREFIX)]
    expected = [f"{file_trace.PREFIX} kind={k} start={a} end={b}"
                for k, a, b in file_trace.expected(row, True)]
    expect(after and after == expected, "saved file reader intervals differ")
    return full, {"startup": prior, "save_ranges": len(after)}


def check_load(probe, data, log, edition, mode, prepared):
    copies = cross_load.check_log(log, mode, edition)
    indexes, shots, calls = prepared
    row, summary = inspect(probe, data)
    idx = row["index"]
    expect((idx["level"], idx["start"]) == ("ARCTIC", 1211), "unexpected smoke save location")
    full, file_report = load_ranges(log, indexes, row)
    saved = verify.inspect_shots(probe, "save", data, idx)
    scenes = scene_evidence.check(data, idx, saved, verify.inspect_payload(probe, "save", data, "--scenes"))
    prefix_evidence.check(data, scenes, verify.inspect_payload(probe, "save", data, "--prefixes"))
    result = verify.compare_readers(log, {"save": verify.events(idx)}, ["save"], calls,
                                    {"": shots, "save": saved}, True, True,
                                    {"save": scenes}, True, True, load_line=full)
    return {**result, **file_report, "buffer_copy": copies, "input": summary}
