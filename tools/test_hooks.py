"""Read-only local comparison hooks. Paths and the native probe are fixed at startup."""
import argparse
import json
from pathlib import Path
from typing import Literal

import compare_replay
import check_campaign
import file_evidence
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
        self.require_files = args.require_files
        self.require_inventory = args.require_inventory
        self.require_icons = args.require_icons
        self.require_weapons = args.require_weapons
        self.require_typed = args.require_typed
        self.require_writes = args.require_writes
        self.require_triggers = args.require_triggers
        self.require_sync = args.require_sync
        self.require_controls = args.require_controls
        self.copy_mode = args.copy_mode
        self.sources = args.sources
        self.traces = {"it": args.it_traces, "en": args.en_traces}
        self.replays = {"it": args.it_replay, "en": args.en_replay}
        self.actions = {"it": args.it_actions, "en": args.en_actions}
        self.campaigns = {"it": args.it_campaign, "en": args.en_campaign}
        self.smoke = {"it": args.it_smoke, "en": args.en_smoke}
        self.pins = json.loads(verify.MANIFEST.read_text(encoding="utf-8"))

    def verify_edition(self, edition: Edition) -> dict:
        """Rerun the native reader and configured source, demo and saved trace comparisons."""
        report = verify.verify(self.roots[edition], self.probe, self.sources, self.traces[edition],
                               self.demo, self.teasers, self.require_fields, self.copy_mode,
                               self.require_ranges, self.require_scenes, self.require_prefixes,
                               self.require_files, self.require_inventory and bool(self.traces[edition]),
                               self.require_icons and bool(self.traces[edition]),
                               self.require_weapons and bool(self.traces[edition]))
        verify.require(report["edition"] == self.pins[edition]["id"], "incorrect edition binding")
        return {"ok": True, "edition": report["edition"],
                "compiled_inputs": sum(report["headers"].values()),
                "scenes": sum(row["scenes"] for row in report["levels"].values()),
                "shots": sum(row["shots"] for row in report["levels"].values()),
                "sources_checked": report["source_check"], "path_remaps": len(report["path_repairs"]),
                "shot_details": report["shot_details"], "saved_traces": report.get("runtime"),
                "level_layout": report["level_layout"], "standalone_layout": report["standalone_layout"],
                "file_walk": report["file_walk"], "source_tables": report.get("source_tables"),
                "source_inventory": report.get("source_inventory"), "source_items": report.get("source_items"),
                "source_weapons": report.get("source_weapons"),
                "source_triggers": report.get("source_triggers"), "players": report["players"],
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

    def inspect_level(self, edition: Edition, level: Level) -> dict:
        """Inspect embedded player length, table boundaries and local starting values."""
        result = {"edition": edition, "level": level}
        for key, data in self._levels(edition, level):
            idx = verify.inspect_payload(self.probe, key, data)
            row = verify.inspect_file(self.probe, key, data, idx)
            result[key] = file_evidence.describe_level(data, row)
        return result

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

    def media_inventory(self, edition: Edition) -> dict:
        """Count local source clips, movie containers and candidate art. No media extraction."""
        from collections import Counter
        from media_common import child, inventory
        from hd_audio import parse, read_clip
        from texture_catalog import catalog

        root = self.roots[edition]
        verify.require(root is not None, "no media directory configured")
        art = catalog(root, self.probe)
        verify.require(art["edition"] == edition, "incorrect media edition")
        clips = Counter()
        loops = 0
        for path in inventory(child(root, "audio"), {".wav"}).values():
            wave = parse(read_clip(path), retail=True)
            clips[f"{wave.rate}Hz/{wave.bits}bit/{wave.channels}ch"] += 1
            loops += int(bool(wave.sampler))
        movies = (len(inventory(child(root, "movies"), {".avi"}))
                  if any(p.name.lower() == "movies" for p in root.iterdir()) else 0)
        return {"edition": edition, "art_candidates": art["counts"], "art_skipped": art["excluded"],
                "wavs": sum(clips.values()), "input_formats": dict(clips), "samplers": loops,
                "avi_in_this_directory": movies}

    def check_replay(self, edition: Edition) -> dict:
        """Recheck file-traced logs, captures and save overlays. No game execution."""
        root = self.replays[edition]
        verify.require(root is not None, "no replay directory configured")
        report = compare_replay.recheck(self.roots[edition], self.probe, edition, root,
                                        self.require_sync, self.require_controls, self.require_inventory,
                                        self.require_icons, self.require_weapons, self.require_typed,
                                        self.require_writes)

        def fields(name):
            return {m: {"part1": report[m + "_traces"][0]["file_reads"].get(name),
                        "part2": report[m + "_traces"][1]["file_reads"].get(name),
                        "saveload_save": report["save_traces"][m]["file_reads"].get(name),
                        "saveload_load": report["loads"][m].get(name)}
                    for m in compare_replay.MODES}

        save = report["phases"]["saveload_save"]
        return {"edition": edition, "ok": report["output_match"], "source": "saved replay files",
                "capture_count": report["capture_count"], "matching_captures": report["matching_captures"],
                "weapon_writes": report["weapon_writes"],
                "clock_diagnostics_match": report["same_clock_diagnostics"],
                "presentation": report.get("presentation"),
                "inventory": {m: report[m + "_traces"][0]["file_reads"] for m in compare_replay.MODES},
                "icon_assignments": fields("icon_assignments"),
                "weapon_assignments": fields("weapon_assignments"),
                "transfers": {p: {m: pair[m]["copy"] for m in compare_replay.MODES}
                              for p, pair in report["phases"].items()},
                "save": report["save_comparison"], "saves": {
                    m: {"bytes": save[m]["save_bytes"], "sha256": save[m]["save_sha256"]}
                    for m in compare_replay.MODES},
                "phases": {key: {"comparison": pair["comparison"], "mixer": pair["native"]["mixer"],
                                 "timer": pair["native"]["timer"], "media": pair["native"].get("media")}
                           for key, pair in report["phases"].items()},
                "loads": {m: {k: row[k] for k in ("save_ranges", "saved_player", "scene_returns", "verified_bodies",
                                                   "verified_ranges", "prefix_ranges", "scene_ranges")}
                          for m, row in report["loads"].items()},
                "controls": {m: pair["comparison"] for m, pair in report.get("controls", {}).items()}}

    def check_campaign(self, edition: Edition) -> dict:
        """Compare saved reference, shadow and native campaign reports. Does not run a game."""
        return check_campaign.recheck(edition, self.campaigns[edition])

    def check_actions(self, edition: Edition) -> dict:
        """Recheck the configured two-slot pistol experiment without launching either game host."""
        import compare_weapon
        from media_common import external

        root = self.actions[edition]
        verify.require(root is not None, "no action comparison configured")
        game = self.roots[edition].resolve(strict=True)
        report = compare_weapon.run(game, self.probe, external(root, game))
        verify.require(report["edition"] == edition, "incorrect action edition")
        verify.require(not self.require_writes or report["weapon_writes"], "missing settings writer")
        verify.require(not self.require_triggers or report["empty_checks_per_mode"] == 42,
                       "missing empty-trigger checks")
        phases = {}
        for name, group in report["phases"].items():
            phases[name] = {}
            for phase, pair in group.items():
                row = pair["native"]
                state = row["state"]
                phases[name][phase] = {
                    "captures": pair["comparison"]["capture_count"],
                    "remaining": state["remaining"], "sha256": state["sha256"],
                    "ticks": [event["tick"] for event in row["uses"]],
                    "empty_ticks": [e["tick"] for e in row["empty"]["events"]] if row["empty"] else None,
                    "cursor_queries": row["mixer"]["cursor_queries"],
                    "changed_pixels": row.get("changed_pixels"),
                }
        return {"edition": edition, "ok": True, "source": "saved action files",
                "capture_count": report["captures_compared"],
                "activations_per_mode": report["activations_per_mode"],
                "empty_checks_per_mode": report["empty_checks_per_mode"],
                "weapon_writes": report["weapon_writes"], "phases": phases}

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
        parser.add_argument("--" + name + "-replay", type=Path)
        parser.add_argument("--" + name + "-actions", type=Path)
        parser.add_argument("--" + name + "-campaign", type=Path, nargs=3,
                            metavar=("REFERENCE", "SHADOW", "NATIVE"))
        parser.add_argument("--" + name + "-traces", nargs=2, type=Path)
    parser.add_argument("--sources", type=Path)
    parser.add_argument("--demo", type=Path)
    parser.add_argument("--teasers", action="store_true")
    parser.add_argument("--require-fields", action="store_true")
    parser.add_argument("--require-ranges", action="store_true")
    parser.add_argument("--require-scenes", action="store_true")
    parser.add_argument("--require-prefixes", action="store_true")
    parser.add_argument("--require-files", action="store_true")
    parser.add_argument("--require-inventory", action="store_true", help="require inventory observations in configured traces and replays")
    parser.add_argument("--require-typed", action="store_true", help="require typed adapters in replays")
    parser.add_argument("--require-triggers", action="store_true", help="verify empty-trigger calls in actions")
    parser.add_argument("--require-writes", action="store_true", help="verify weapon writes in replays")
    parser.add_argument("--require-weapons", action="store_true", help="require observed weapon settings")
    parser.add_argument("--require-icons", action="store_true", help="require observed icon fields in configured traces and replays")
    parser.add_argument("--require-sync", action="store_true", help="require synchronized replay receipts")
    parser.add_argument("--require-controls", action="store_true", help="require both saved control pairs")
    parser.add_argument("--copy-mode", choices=("shadow", "native"))
    parser.add_argument("--serve", action="store_true", help="serve MCP over stdio instead of one JSON run")
    args = parser.parse_args()
    if (args.require_inventory or args.require_icons or args.require_weapons) and not (
            args.it_replay or args.en_replay or args.it_traces or args.en_traces):
        parser.error("inventory observations need at least one trace pair or replay directory")
    if args.require_triggers and not (args.it_actions or args.en_actions):
        parser.error("trigger checks need --it-actions or --en-actions")
    if args.require_writes and not (args.it_actions or args.en_actions or args.it_replay or args.en_replay):
        parser.error("write checks need a saved action or replay directory")
    if (args.require_sync or args.require_controls or args.require_typed) and not (
            args.it_replay or args.en_replay):
        parser.error("replay requirements need --it-replay or --en-replay")
    hooks = Hooks(args)
    if args.serve:
        from mcp.server.fastmcp import FastMCP
        from mcp.types import ToolAnnotations

        server = FastMCP("OpenMIB local checks")
        hints = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)
        for tool in (hooks.verify_edition, hooks.inspect_level, hooks.inspect_scene, hooks.inspect_shot,
                     hooks.compare_teasers, hooks.check_replay, hooks.check_actions, hooks.check_campaign,
                     hooks.media_inventory, hooks.check_smoke):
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
        if hooks.replays[ed]:
            row["replay"] = hooks.check_replay(ed)
            passed = passed and row["replay"]["ok"]
        if hooks.actions[ed]:
            row["actions"] = hooks.check_actions(ed)
            passed = passed and row["actions"]["ok"]
        if hooks.campaigns[ed]:
            row["campaign"] = hooks.check_campaign(ed)
            passed = passed and row["campaign"]["ok"]
        results[ed] = row
    print(json.dumps(results, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
