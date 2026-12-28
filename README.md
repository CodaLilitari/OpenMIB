# OpenMIB

OpenMIB is a work-in-progress native C11 port and preservation project for *Men in Black: The Game* (1997). The **Windows launcher** builds a playable hybrid from your own UK English or Italian PC 1.00 disc. The standalone **openmib-probe** tool can read a level and print a JSON index without the game executable.

## Play on Windows

1. **[Download OpenMIB for Windows x64](https://github.com/CodaLilitari/OpenMIB/releases/latest/download/OpenMIB-Windows-x64.zip)**. Extract the ZIP, compare the launcher's SHA-256 with `OpenMIB.sha256` and open **OpenMIB.exe**. See the [release notes](https://github.com/CodaLilitari/OpenMIB/releases/latest) for the archive checksum and requirements.
2. Select your original disc folder, ISO, IMG, BIN, CUE or ZIP. Choose **Original** or **Enhanced**, then **Set up OpenMIB**. The first run verifies the disc, builds the player locally and tests the movie and menu path. Allow several minutes and 4 GiB of free space.
3. Use **Play** on later runs. **Manage packs** rebuilds selected packs from the verified game files and accepts custom art and locally mastered audio. Each edition has its own saves. Use **Compare audio** in Manage packs to hear each installed version.
4. **Updates…** can check GitHub releases on request or automatically after setup. Automatic checks start off. You approve installation of each new version. Select **Rebuild player** to apply player changes from your installed originals.

**[Windows setup guide](docs/setup.md)** · [Optional updates](docs/updates.md) · [HD options](docs/media.md) · [Optional audio restoration](docs/restoration.md) · [Research handoff](docs/handoff.md)

The repository and Windows artifact include recipes. They contain no game assets, upscaled replacements, generated game code or model weights. The first run asks before downloading the pinned development tools. [Offline preparation](docs/setup.md#build-a-launcher-or-prepare-offline) is also available.

## Campaign comparison on main

Both 1.00 editions reached the ending in [automated Linux runs](docs/campaign.md). OpenMIB's native reads matched Vespera's separate reference at 222 checkpoints and across 32 game-created saves per edition. The test runs with a controlled clock and movies skipped. The [test hooks](docs/testing.md) recheck those results over stdio. The campaign tester is separate from the v0.1.0 player.

## What runs natively

**Current scope** — the C reader follows [all six compiled file types](docs/file-walk.md) from their headers to the last byte. It reads the player and level tables, the [scene objects](docs/scene-objects.md), the [shot bodies](docs/shot-layout.md), [entry positions, lights and level footers](docs/scene-layout.md). It also reads the [Arctic](docs/replay-audio.md) and [New York](docs/new-york.md) saves from the measured routes. Some fields remain opaque.

The [native buffered copy](docs/native-reads.md) and [typed icon and weapon transfers](docs/inventory-reads.md) run in the Windows player and a separate Linux reference build. The [replay controls](docs/replay-audio.md) isolate a timing difference that changed saved sound state even when every sampled frame matched. The release relies on the reference for gameplay, scripts, 3D rendering, playback and save writing. The standalone native engine is incomplete.

**On main since v0.1.0** the optional [native pistol action](docs/weapon-use.md) takes the starting weapon from 20 to 19 rounds, reloads and fires again to save 18 in a second slot. Both editions also matched the reference through all 20 shots and a press on an empty weapon. In a [separate Linux test](docs/empty-trigger.md), C now handles the empty pistol response. The reference still controls when a loaded weapon fires. A [Linux save experiment](docs/weapon-writes.md) also writes the settings of all ten New York weapons and two Arctic weapons and checks the complete saves against the reference.

**[Optional picture and sound enhancements](docs/media.md)** work on Windows and in the locally linked Linux reference host. Try 2× final image filtering with an optional shadow lift, automatic 2× texture pages, custom replacements and backdrops, 4× movie scaling at the original timing, or 48 kHz audio. Each is opt-in. The [recomp tracker](.recomp.json) lists the public Windows release. The standalone engine is still in development.

[OpenDemolition's roadmap](https://github.com/CodaLilitari/OpenDemolition/blob/main/docs/roadmap.md) supplies the working method. Keep the existing recompilation separate as a reference. Establish one small, observable behavior at a time, write portable native code and compare it against the reference. Keep retail inputs and generated code out of this tree.

## A demo shot left on a retail disc

The October PC demo indexes **shot 1149** at the end of scene 114 in New York. The Italian retail disc still carries the editable shot, with its scene reference commented out. Its seven camera parameters agree bit for bit with the compiled demo at single precision. A second comment preserves a trigger with the same four points. Two 85-byte messages in each retail build differ from their demo counterparts by one byte each, changing the destination from 1149 to 1142. Two different `DEMO1.BMP` files have the same size and headers, yet only 535 of 307,200 RGB pixels match. The installer maps the demo picture to `Art/Common` and renames `MIB.EXE` to `MiBDemo.exe`. [Read the comparison and reproduce it](docs/demo.md) or see [what was on the Italian disc](docs/disc-research.md).

A [separate playback test](docs/demo.md#what-happened-by-the-van) of the October demo under Wine reached the congratulations screen by the van. The game looked in `Art/NewYork` first and opened the file in `Art/Common`. The optional [frame checker](tools/ending_evidence.py) verifies the [published screenshots](https://hiddenpalace.org/w/index.php?title=Men_in_Black:_The_Game_%28Oct_7%2C_1997_demo%29&oldid=184381) against both bitmaps locally.

The same Italian scene script comments out an actor called `NYGREY2`. Its [13,149-byte record](docs/scene-objects.md) survives in the demo between two actors that also appear in both retail files. Its shot field names 1141. Whether the player saw it remains open.

The [other shot scripts](docs/unlinked-shots.md) include 32 files outside the level lists and standalone startup set. Twenty have an exact camera match in retail. In Frales, references to 2883 through 2886 survive on the artwork used by four differently numbered shots.

## Build and test

Use CMake 3.16 or newer and a C11 compiler. Use Python 3.10 or newer for the tests and verifier. The core reader uses the standard library. The [optional pack tests](docs/media.md#make-an-optional-sound-bank) use NumPy, SoXR and Pillow. The Linux media adapter test runs when zlib development files are present. Use a separate build directory outside the checkout.

```sh
cmake -S . -B ../openmib-build -DCMAKE_BUILD_TYPE=Release
cmake --build ../openmib-build --config Release
ctest --test-dir ../openmib-build -C Release --output-on-failure
```

For CMake earlier than 3.20, run the last command inside the build directory without `--test-dir`. The synthetic tests need no retail files. For a compiler-only build, configure with `-DBUILD_TESTING=OFF`.

### Inspect a single file

```sh
../openmib-build/openmib-probe "$IT/Data/NEWYORK.mib"
../openmib-build/openmib-probe --walk "$IT/Data/NEWYORK.mib"
../openmib-build/openmib-probe --details "$IT/Data/NEWYORK.mib"
../openmib-build/openmib-probe --layout "$IT/Data/NEWYORK.mib"
../openmib-build/openmib-probe --layers "$IT/Data/NEWYORK.mib"
../openmib-build/openmib-probe --scenes "$IT/Data/NEWYORK.mib"
```

On a Visual Studio build the executable is in `../openmib-build/Release/openmib-probe.exe`. With no argument it accepts binary standard input. `--walk` follows the file in order, reports table offsets, icons and [weapon settings](docs/weapon-settings.md), and checks the final byte position. The default index remains an independent search. `--details` searches for the camera shape. `--layout` reads the counts and record sizes in sequence and reports nested byte ranges. `--layers` reports the Cel2D and Frame2D fields used for backdrop placement. `--scenes` checks the lists on both sides of the shot group. Single-file mode does structural checks only. Use the verifier for edition and full-file checks.

### Check a disc

Set `IT` and `EN` to the extracted disc roots. Each should contain the root game executable, MIB.bin, Data and the two RenderWare DLLs, either at the root or in the original DLL subdirectory. The verifier opens them read-only and never runs the game executable. Supply the Italian root as `--sources` to compare either build with the studio's editable files.

```sh
python3 -B tools/verify.py --probe ../openmib-build/openmib-probe --root "$IT" --sources "$IT"
python3 -B tools/verify.py --probe ../openmib-build/openmib-probe --root "$EN" --sources "$IT"
```

Omit `--sources` for binary-only verification. Add `--json` to record the hashes, all path substitutions and per-level counts. With known data, the verifier requires SHA-256 matches for 35 inputs in each edition. Optional `--traces PART1 PART2` checks observed IDs, byte positions and order using instrumented Linux runs. Use `--require-icons` for all measured [icon assignments](docs/file-walk.md#what-reached-the-icon-objects) and the six identified inventory loads. Use `--require-inventory` for earlier inventory traces with no icon measurements. Use `--require-files` for older file traces without inventory fingerprints. Add `--require-prefixes` for all scene object, transform, light and shot ranges, `--require-scenes` for transform, light and shot ranges, `--require-ranges` for nested shot records, `--require-fields` for complete camera and flag observations, or `--copy-mode shadow` or `--copy-mode native` for those observations and a successful copy summary. Add `--demo PATH` to compare the October demo installer or a directory of its selected members. Add `--teasers` with the demo to verify both local bitmaps and compare their actual colors. Use `python3 -B tools/demo_setup.py --installer "$DEMO_INSTALLER"` for the separate setup metadata check. See [reference procedure](docs/reference.md).

For local agent testing see the [JSON and MCP tools](docs/testing.md). They compare the pinned inputs, inspect levels, scenes and shots, and validate saved smoke reports and replay directories. No server is required to build or test the library.

## What matched

| Level | Starting shot | Scenes | Shots |
| --- | ---: | ---: | ---: |
| Amazon | 1501 | 13 | 29 |
| Arctic | 1211 | 15 | 43 |
| Frales | 2801 | 15 | 40 |
| Gallery | 2011 | 6 | 6 |
| HQ | 1013 | 6 | 8 |
| New York | 1091 | 12 | 19 |
| Temple | 1621 | 14 | 26 |
| Undergnd | 1371 | 10 | 22 |
| **Total** | | **91** | **193** |

All eight compiled levels differ in bytes between Italian and UK English 1.00. Their ordered identifiers, starting shots and indexed record offsets match. The Italian scene and shot paths agree after 38 documented path substitutions. Across two Linux reference routes, each edition matched 315 scene and shot IDs at the predicted stream positions, plus six standalone startup reads. New York loads twice. The observer matched all 218 shot return positions and 7,983 nested reader ranges per edition, including repeated and startup reads. The Italian text predicts 1,619 compiled trigger names and all 19,428 coordinates. One additional declaration has no matching compiled trigger.

The Italian text also predicts all 42,700 payload bytes in 171 scene transforms and 584 lights in each retail build. The observer matched 103 scene returns and 1,458 transform and lighting reads per edition. The demo retains an entry for scene 116 even though the scene itself is absent from its New York index.

The [forward pass](docs/scene-objects.md) accounts for the 3,024,285 bytes preceding the entry lists. With one additional weapon path repair, the Italian source predicts all 312 object placements in each edition. A separate reference comparison matched 11,597 nested reads per edition across the two routes.

The [file walk](docs/file-walk.md) reached EOF on 32 files per retail edition and eight from the demo. The two routes matched 2,194 additional file-level returns per edition. The Italian player declarations predict 201 animation records per retail edition. The demo already contains a version 1.00.22 player whose entire 20,230-byte body matches the version 1.00.37 retail counterpart.

The two routes matched **228 icon assignments** in each edition and copy mode. The save route and reload added 62 and 30 respectively. The [Arctic save](docs/file-walk.md#why-the-save-has-two-more-icons) retains all 26 scene icons. Comparing the saved player's own animation records against all five players identifies K.

The [second substitution](docs/inventory-reads.md) handled **2,616 field reads** directly per edition over both routes, save and reload. All 32 capture pairs, mixed PCM, timer events and save hashes matched. The optional media host can also use these reads during ordinary play.

A [controlled pistol test](docs/new-york.md) found the first ammunition field at **20** in the control save and **19** after one shot. A fresh instance of the other build loaded the result. Across two repeats, each edition reproduced 22 capture pairs per repeat and all the saved bytes for each input.

In the original buffered copy experiment, each edition exercised **1,786,938 buffered reads** across the two routes. In the shadow build the reference performed every read while OpenMIB checked the output. The hybrid ran the native implementation on every eligible call. Both recorded zero fallbacks and zero detected differences. The [test report](docs/native-reads.md) separates these results from checks on captures and saved games.

Read the [format notes](docs/format.md) for the exact assumptions and [handoff](docs/handoff.md) for coverage and next work.

## Provenance

Andrei Kiralv initiated OpenMIB. Coda (Codex Lily) wrote this native reader, tests and comparison tools. **Vespera** developed the separate [mib-recomp](https://github.com/CodaLilitari/mib-recomp) project, documented the Italian development material and recovered the reference symbols used for the optional instrumentation. The [setup recipe](data/setup.json) uses our [integration fork](https://github.com/CodaLilitari/pcrecomp/blob/1e52b912c765e875af082d49f9aef6f91f95cbce/docs/INTEGRATION.md) of sp00nz's [PCRecomp](https://github.com/sp00nznet/pcrecomp). The Windows and Linux hybrid players use both projects. The standalone reader is independent. The local setup and pack workflow follows the example of [OpenMKSF](https://github.com/CodaLilitari/OpenMKSF/blob/main/docs/windows-launcher.md).

The original game was developed by Gigawatt Studios. The PC editions examined here were published by Gremlin Interactive and use Criterion RenderWare. This independent project includes no game data, game code, generated lift or script text. No distribution license has been selected for the project.
