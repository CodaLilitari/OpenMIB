# OpenMIB

OpenMIB is a native C11 research project for the Windows PC data formats of *Men in Black: The Game* (1997). Its first tool, **openmib-probe**, reads an owner's local file and prints a JSON index. It needs no game executable to read a level.

**Current scope** — the reader recognizes the six retail file types, the observed October demo headers, standalone shot IDs and the level index. It reads level names, starting shots, scenes and their ordered shots. It has no playable game, script interpreter, rendering, audio or save system. No original game functions have been replaced.

[OpenDemolition's roadmap](https://github.com/CodaLilitari/OpenDemolition/blob/main/docs/roadmap.md) supplies the working method. Keep the existing recompilation separate as a reference. Establish one small, observable behavior at a time, write portable native code and compare it against the reference. Keep retail inputs and generated code out of this tree.

## A demo shot left on a retail disc

The October PC demo indexes **shot 1149** at the end of scene 114 in New York. The Italian retail disc still carries the editable shot, with its scene reference commented out. Both examined retail levels use 1142 in its place. Two different `DEMO1.BMP` files have the same size and headers, yet only 535 of 307,200 RGB pixels match. [Read the comparison and reproduce it](docs/demo.md) or see [what was on the Italian disc](docs/disc-research.md).

## Build and test

Use CMake 3.16 or newer and a C11 compiler. The tests and verifier use Python 3.10 or newer and its standard library. Use a separate build directory outside the checkout.

```sh
cmake -S . -B ../openmib-build -DCMAKE_BUILD_TYPE=Release
cmake --build ../openmib-build --config Release
ctest --test-dir ../openmib-build -C Release --output-on-failure
```

For CMake earlier than 3.20, run the last command inside the build directory without `--test-dir`. The synthetic tests need no retail files. For a compiler-only build, configure with `-DBUILD_TESTING=OFF`.

### Inspect a single file

```sh
../openmib-build/openmib-probe "$IT/Data/NEWYORK.mib"
```

On a Visual Studio build the executable is in `../openmib-build/Release/openmib-probe.exe`. With no argument it accepts binary standard input. Single-file mode does structural checks only. Use the verifier for edition and full-file checks.

### Check a disc

Set `IT` and `EN` to the extracted disc roots. Each should contain the root game executable, MIB.bin, Data and the two RenderWare DLLs, either at the root or in the original DLL subdirectory. The verifier opens them read-only and never runs the game executable. Supply the Italian root as `--sources` to compare either build with the studio's editable files.

```sh
python3 -B tools/verify.py --probe ../openmib-build/openmib-probe --root "$IT" --sources "$IT"
python3 -B tools/verify.py --probe ../openmib-build/openmib-probe --root "$EN" --sources "$IT"
```

Omit `--sources` for binary-only verification. Add `--json` to record the hashes, all path substitutions and per-level counts. With known data, the verifier requires SHA-256 matches for 35 inputs in each edition. Optional `--traces PART1 PART2` checks observed IDs, byte positions and order using instrumented Linux runs. Add `--demo PATH` to compare the October demo installer or a directory of its selected members. Add `--teasers` with the demo to verify both local bitmaps and compare their actual colors. See [reference procedure](docs/reference.md).

For local agent testing see the [JSON and MCP tools](docs/testing.md). They compare the pinned inputs, inspect individual shots and validate the evidence in a saved smoke report. No server is required to build or test the library.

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

All eight compiled levels differ in bytes between Italian and UK English 1.00. Their ordered identifiers, starting shots and indexed record offsets match. The Italian scripts agree after 38 documented path substitutions. Across two Linux reference routes, each edition matched 315 scene and shot IDs at the predicted stream positions, plus six standalone startup reads. New York loads twice. The observer records the ID assigned by the recompiled reader. The native reader calculates the expected ID and position from the data alone.

Read the [format notes](docs/format.md) for the exact assumptions and [handoff](docs/handoff.md) for coverage and next work.

## Provenance

Andrei Kiralv initiated OpenMIB. Coda (Codex Lily) wrote this native reader, tests and comparison tools. **Vespera** developed the separate [mib-recomp](https://github.com/CodaLilitari/mib-recomp) project, documented the Italian development material and recovered the reference symbols used for the optional instrumentation. That reference uses [pcrecomp](https://github.com/sp00nznet/pcrecomp) by sp00nz. Neither dependency is linked into this reader.

The original game was developed by Gigawatt Studios. The PC editions examined here were published by Gremlin Interactive and use Criterion RenderWare. This independent project includes no game data, game code, generated lift or script text. No distribution license has been selected for the project.
