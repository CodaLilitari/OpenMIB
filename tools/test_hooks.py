"""Read-only local comparison hooks. Paths and the native probe are fixed at startup."""
import argparse
import json
from pathlib import Path
from typing import Literal

import layout_evidence
import prefix_evidence
import scene_evidence
import verify
from smoke_report import summarize

Edition = Literal["it", "en"]
Level = Literal["amazon", "arctic", "frales", "gallery", "hq", "newyork", "temple", "undergnd"]


class Hooks:
    def __init__(self, args):
        self.probe = args.probe.resolve(strict=True)
        self.roots = {"it": args.it, "en": args.en}
        self.demo = args.demo
        self.teasers = args.teasers
        self.require_fields = args.require_fields
        self.require_ranges = args.require_ranges
        self.require_scenes = args.require_scenes
        self.require_prefixes = args.require_prefixes
        self.copy_mode = args.copy_mode
        self.sources = args.sources
        self.traces = {"it": args.it_traces, "en": args.en_traces}
        self.smoke = {"it": args.it_smoke, "en": args.en_smoke}
        self.pins = json.loads(verify.MANIFEST.read_text(encoding="utf-8"))

    def verify_edition(self, edition: Edition) -> dict:
        """Rerun the native reader and configured source, demo and saved trace comparisons."""
        report = verify.verify(self.roots[edition], self.probe, self.sources, self.traces[edition],
                               self.demo, self.teasers, self.require_fields, self.copy_mode,
                               self.require_ranges, self.require_scenes, self.require_prefixes)
        verify.require(report["edition"] == self.pins[edition]["id"], "incorrect edition binding")
        return {"ok": True, "edition": report["edition"],
                "compiled_inputs": sum(report["headers"].values()),
                "scenes": sum(row["scenes"] for row in report["levels"].values()),
                "shots": sum(row["shots"] for row in report["levels"].values()),
                "sources_checked": report["source_check"], "path_remaps": len(report["path_repairs"]),
                "shot_details": report["shot_details"], "saved_traces": report.get("runtime"),
                "level_layout": report["level_layout"], "standalone_layout": report["standalone_layout"],
                "source_triggers": report.get("source_triggers"),
                "scene_layout": report["scene_layout"], "scene_prefixes": report["scene_prefixes"],
                "source_objects": report.get("source_objects"),
                "demo": report.get("demo"), "teasers": report.get("teasers")}

    def _levels(self, edition, level):
        key = f"data/{level}.mib"
        pin = self.pins[edition]["files"]
        files = verify.read_tree(self.roots[edition])
        data = files[key].read_bytes()
        verify.require(verify.digest(data) == pin[key] and
                       verify.digest(files["mib.exe"].read_bytes()) == pin["mib.exe"],
                       "retail fingerprint mismatch")
        yield "retail", data
        if level == "newyork" and self.demo:
            pins = json.loads(verify.MANIFEST.with_name("demo.json").read_text(encoding="utf-8"))
            yield "demo", verify.demo_members(self.demo, pins["members"])["NEWYORK.MIB"]

    def inspect_scene(self, edition: Edition, level: Level, scene: int) -> dict:
        """Compare scene objects, boundaries, shots, entry IDs and lights across builds."""
        verify.require(100 <= scene <= 999, "expected a three-digit scene")
        result = {"edition": edition, "level": level, "scene": scene}
        for key, data in self._levels(edition, level):
            idx = verify.inspect_payload(self.probe, key, data)
            shots = verify.inspect_shots(self.probe, key, data, idx)
            rows = scene_evidence.check(data, idx, shots,
                                        verify.inspect_payload(self.probe, key, data, "--scenes"))
            prefix_evidence.check(data, rows, verify.inspect_payload(self.probe, key, data, "--prefixes"))
            if scene not in rows:
                result[key] = {"present": False}
                continue
            r = rows[scene]
            result[key] = {"present": True, "tag_offset": r["tag"], "end": r["end"],
                           "shots": [shot for shot, _ in r["shots"]], "shots_end": r["shots_end"],
                           "members": r["prefix"]["members"], "entry_ids": r["entry_ids"], "initial": r["initial"],
                           "entry_ids_outside_level": [i for i in r["entry_ids"] if i not in rows],
                           "lights": len(r["ranges"]) - len(r["entry_ids"])}
        return result

    def inspect_shot(self, edition: Edition, level: Level, shot: int) -> dict:
        """Locate a shot and its parent in a pinned retail level and optionally demo New York."""
        verify.require(1000 <= shot <= 9999, "expected a four-digit shot")

        def locate(key, payload):
            idx = verify.inspect_payload(self.probe, key, payload)
            details = verify.inspect_shots(self.probe, key, payload, idx)
            for scene in idx["scenes"]:
                for item in scene["shots"]:
                    if item["id"] == shot:
                        row = details[shot]
                        return {"present": True, "scene": scene["id"],
                                "tag_offset": item["offset"], "id_offset": item["offset"] + 1,
                                "flags": row["flags"], "firstperson": bool(row["flags"] & 4),
                                "nobackplane": bool(row["flags"] & 2),
                                "camera_offset": row["camera"],
                                "end": row["end"], "body_sha256": row["body_sha256"],
                                "records": layout_evidence.summary({shot: row})["records"],
                                "camera_set": row["words"][-1] != 0xbf800000,
                                "brain_marker": bool(row["tail"])}
            return {"present": False}

        result = {"edition": edition, "level": level, "shot": shot}
        for key, data in self._levels(edition, level):
            result[key] = locate(key, data)
        return result

    def compare_teasers(self, edition: Edition) -> dict:
        """Compare pinned local demo and retail bitmaps. Returns measurements without artwork."""
        root = self.roots[edition]
        files = verify.read_tree(root)
        verify.require(verify.digest(files["mib.exe"].read_bytes()) ==
                       self.pins[edition]["files"]["mib.exe"], "incorrect edition binding")
        return {"edition": edition, **verify.compare_teasers(self.probe, self.demo, root)}

    def check_smoke(self, edition: Edition) -> dict:
        """Check the configured saved smoke JSON. No game launch. Edition is the operator's label."""
        report = self.smoke[edition]
        verify.require(report is not None, "no smoke report configured")
        verify.require(report.stat().st_size <= 1024 * 1024, "oversized smoke report")
        payload = report.read_bytes()
        result = summarize(json.loads(payload))
        result.update(report_sha256=verify.digest(payload), source="saved report", label=edition)
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--probe", required=True, type=Path)
    for name in ("it", "en"):
        parser.add_argument("--" + name, required=True, type=Path)
        parser.add_argument("--" + name + "-smoke", type=Path)
        parser.add_argument("--" + name + "-traces", nargs=2, type=Path)
    parser.add_argument("--sources", type=Path)
    parser.add_argument("--demo", type=Path)
    parser.add_argument("--teasers", action="store_true")
    parser.add_argument("--require-fields", action="store_true")
    parser.add_argument("--require-ranges", action="store_true")
    parser.add_argument("--require-scenes", action="store_true")
    parser.add_argument("--require-prefixes", action="store_true")
    parser.add_argument("--copy-mode", choices=("shadow", "native"))
    parser.add_argument("--serve", action="store_true", help="serve MCP over stdio instead of one JSON run")
    args = parser.parse_args()
    hooks = Hooks(args)
    if args.serve:
        from mcp.server.fastmcp import FastMCP
        from mcp.types import ToolAnnotations

        server = FastMCP("OpenMIB local checks")
        hints = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)
        for tool in (hooks.verify_edition, hooks.inspect_scene, hooks.inspect_shot,
                     hooks.compare_teasers, hooks.check_smoke):
            server.add_tool(tool, annotations=hints)
        server.run(transport="stdio")
        return 0

    results = {}
    passed = True
    for ed in ("it", "en"):
        row = hooks.verify_edition(ed)
        if hooks.smoke[ed]:
            row["smoke"] = hooks.check_smoke(ed)
            passed = passed and row["smoke"]["ok"]
        results[ed] = row
    print(json.dumps(results, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
