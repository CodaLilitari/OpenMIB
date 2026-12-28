# Local checks for people and agents

Use the CMake tests for synthetic fixtures. A separate Python command can recheck two known local editions, compare the October demo and inspect saved runtime evidence. It prints JSON and exits nonzero on verification failure. The normal command uses only Python's standard library.

```sh
python3 -B tools/test_hooks.py --probe "$PROBE" --it "$IT" --en "$EN" \
  --sources "$IT" --demo "$DEMO" --teasers --require-fields --copy-mode native \
  --it-traces "$IT_PART1" "$IT_PART2" --en-traces "$EN_PART1" "$EN_PART2" \
  --it-smoke "$IT_JSON" --en-smoke "$EN_JSON"
```

Only `--probe`, `--it` and `--en` are required. Build the probe from this checkout and use trusted absolute paths. Supply the Italian root as `--sources` to check the active source graph, including when verifying English data. The demo may be a local October self-extractor or a directory containing the [selected members](demo.md). The [reference procedure](reference.md) produces the instrumented logs. Smoke inputs are full seven-check JSON reports from [mib-recomp da401d2](https://github.com/CodaLilitari/mib-recomp/commit/da401d22994a96a0b50da1287ceddc291597d5af) with movies enabled. Use matching toolkit and edition inputs from [the reference guide](reference.md#select-the-reference).

Add `--require-weapons` to require [weapon field observations](weapon-settings.md) on both routes and every replay phase, including same-input controls. Omit this flag to recheck older logs. When present, the observations are verified even without the flag.

For current `files` builds add `--require-icons` to check the [six transfers per icon](file-walk.md#what-reached-the-icon-objects) and the inventory, file, scene and shot observations. `check_replay` reports the four counts by mode and phase. A null count means there was no icon observation in that phase.

For logs linked with `files`, use `--require-files` to include the [file-level observations](file-walk.md) as well as all scene and shot checks. Add `--require-inventory` to demand the six [inventory matches](file-walk.md#which-inventory-files-did-the-reference-read) in each configured trace pair and saved replay. For logs linked with `prefixes`, use `--require-prefixes` to check all observed scene [object and script calls](scene-objects.md) plus the other readers. For logs linked with `ranges`, use `--require-scenes` to check the [scene records](scene-layout.md) as well as every nested shot reader and shot return. Use `--require-ranges` for older logs containing only the shot ranges. Use `--require-fields` with both trace pairs to reject older ID-only evidence. `--copy-mode` also requires full fields and checks the requested shadow or native build for a clean transfer summary. Omit those switches for the original ID-only traces. `--teasers` adds the pinned bitmap comparison to edition verification. The separate [live comparison utilities](native-reads.md) require explicit local binaries and fresh output paths. The MCP cannot launch them.

For a completed [file-traced replay](replay-audio.md), add `--it-replay "$IT_RUN/replay"` or `--en-replay "$EN_RUN/replay"` at startup. Supply the directory containing the four scripts and phase directories. The checker reopens the logs, captures, saves and any paired controls. It ignores previously generated JSON. It checks any recorded mixer and timer observations for consistency. For strict offline checks use `--require-sync --require-controls` to reject missing timer or mixer observations and missing same-input runs. The corresponding live options are `--require-sync --save-controls`. An offline check cannot identify the original linked executables.

For the [pistol comparison](weapon-use.md), supply `--it-actions "$IT_RUN/actions"` or `--en-actions "$EN_RUN/actions"`. The directory must contain the original scripts, traces, captures and saves. The tool rechecks those inputs and ignores saved report JSON. With a [write comparison](weapon-writes.md), add `--require-writes` to require every configured replay and action run to include the settings writer. Omit that flag for runs linked before write support. For [empty-trigger comparisons](empty-trigger.md), `--require-triggers` requires all 42 empty calls in each configured action run. The tool returns the per-phase ticks and a total. Older logs have no observation, represented as `null`.

## Full campaign comparisons

Follow the [three-build comparison](campaign.md) to generate the reports. To recheck them without launching any game, add `--en-campaign "$UK/reference.json" "$UK/shadow.json" "$UK/native.json"` or `--it-campaign "$ITALY/reference.json" "$ITALY/shadow.json" "$ITALY/native.json"` to the command above. The arguments are fixed at startup. These reports use a separate schema from the replay directories. The comparison checks the reference digest, every checkpoint and save, and the amount of work done by the two OpenMIB adapters.

## Optional MCP over standard input and output

The server uses the [official MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) and has been tested with 1.30.0. Install it in a virtual environment outside this checkout. For example, with uv on Linux:

```sh
uv venv ../openmib-tools
uv pip install --python ../openmib-tools/bin/python "mcp==1.30.0"
../openmib-tools/bin/python -B tools/test_hooks.py --serve \
  --probe "$PROBE" --it "$IT" --en "$EN" --sources "$IT" --demo "$DEMO"
```

On Windows use the environment's `Scripts/python.exe`. Configure your local client to start the chosen interpreter with `-B`, the absolute path to `tools/test_hooks.py`, `--serve` and the same path arguments. No network listener, background daemon or global registration is required. Close the client to stop the server. Keep machine paths and reports outside Git.

| Tool | Request example | What it checks |
| --- | --- | --- |
| `verify_edition` | `{"edition":"it"}` | Recomputes the native index, shot fields, structural counts and input hashes. Includes configured script, saved trace and demo checks. Omitted inputs are flagged as unchecked or null. |
| `inspect_level` | `{"edition":"it","level":"newyork"}` | Compares the player length, starting values, list counts and table offsets. Includes New York from the demo if configured. |
| `inspect_scene` | `{"edition":"it","level":"newyork","scene":114}` | Checks the pinned level and reports top-level members (type, name, shot if present and byte range), the shot group, scene and shot end positions, light count, entry IDs and IDs outside the level. Includes the demo if configured. |
| `inspect_shot` | `{"edition":"en","level":"newyork","shot":1149}` | Checks the EXE and level hashes and reports presence, parent scene, tag and ID positions, flags, camera offset, camera presence, marker, exact end, body SHA-256 and record counts. Compares the demo for New York if configured. |
| `compare_teasers` | `{"edition":"it"}` | Checks the edition and both bitmap hashes, then compares palette entries, stored indices and RGB colors. Requires `--demo` with `DEMO1.BMP` and the retail artwork directory. Returns counts and digests only. |
| `media_inventory` | `{"edition":"it"}` | Count WAV formats and sampler chunks, available movies and supported [artwork placements](media.md). The optional disc-only clip and AVI files may be absent on an installation. No media bytes are returned. |
| `check_campaign` | `{"edition":"it"}` | Rechecks the three saved reports for a complete campaign and returns counts. Requires the corresponding campaign paths. |
| `check_replay` | `{"edition":"en"}` | Recomputes capture and save matches, compares reader calls including travel to the save point, checks the restored player, both cross-loads and any same-input controls, and reports clock diagnostics separately. For media hosts the result includes presentation settings, per-phase mixer fingerprints and media counts. |
| `check_actions` | `{"edition":"it"}` | Checks the two save slots, held and empty triggers, activation and empty-response timings, paired captures and any recorded writes. Returns counts, selected comparisons and hashes. |
| `check_smoke` | `{"edition":"en"}` | Reads the configured JSON, checks stop reasons, observed levels and agents, save and restore evidence, New York demo read and decoded frames per movie. Returns a report hash and short failure labels. |

Tool calls accept no paths, shell commands or game input events. They run only the operator-selected native probe and read local inputs. They do not launch the game or run the installer. A label on a saved smoke report comes from the operator. The report reader cannot identify the executable or prove a new run occurred. Look for `ok` in the response. An earlier run with normal script exits but no save gives `save_write`, `save_header` and `save_restore` failures.

For smoke reports, use the pinned reference's current `tools/smoke_levels.py`. Its demo-mode test isolates the installation from the Movies folder and records `movies_absent`. Earlier reports without that evidence need a fresh run. This test uses the retail executable in demo mode. It does not verify the separate October demo.

Run `python3 -B -m unittest discover -s tests -p test_smoke_report.py -v` for the four smoke-reader tests. These tests and the CMake fixtures need neither game files nor an MCP installation.
