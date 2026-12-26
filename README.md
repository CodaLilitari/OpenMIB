# OpenMIB

OpenMIB is a native C11 research project for the Windows PC data formats of *Men in Black: The Game* (1997). Its first tool, **openmib-probe**, reads an owner's local file and prints a JSON index. It needs no game executable to read a level.

**Current scope** — the reader recognizes the six v1.00.37 file types and indexes level names, starting shots, scenes and their ordered shots. It has no playable game, script interpreter, rendering, audio or save system. No original game functions have been replaced.

[OpenDemolition's roadmap](https://github.com/CodaLilitari/OpenDemolition/blob/main/docs/roadmap.md) supplies the working method. Keep the existing recompilation separate as a reference. Establish one small, observable behavior at a time, write portable native code and compare it against the reference. Keep retail inputs and generated code out of this tree.

## Build and test

Use CMake 3.16 or newer and a C11 compiler. The tests and verifier use Python 3.10 or newer and its standard library. Use a separate build directory outside the checkout.

```sh
cmake -S . -B ../openmib-build -DCMAKE_BUILD_TYPE=Release
cmake --build ../openmib-build --config Release
ctest --test-dir ../openmib-build -C Release --output-on-failure
```

For CMake earlier than 3.20, run the last command inside the build directory without `--test-dir`. The nine synthetic tests need no retail files. For a compiler-only build, configure with `-DBUILD_TESTING=OFF`.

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

Omit `--sources` for binary-only verification. Add `--json` to record the hashes, all path substitutions and per-level counts. With known data, the verifier requires SHA-256 matches for 35 inputs in each edition. Optional `--traces PART1 PART2` checks live reader order using previously instrumented Linux runs. See [reference procedure](docs/reference.md).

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

All eight compiled levels differ in bytes between Italian and UK English 1.00. Their ordered identifiers, starting shots and indexed record offsets match. The Italian scripts agree after 38 documented path substitutions. In the two observed Linux test routes, both editions matched the predicted sequence of 315 scene and shot reader entries. New York loads twice. Each trace records call kinds, so the IDs are checked separately against the scripts.

Read the [format notes](docs/format.md) for the exact assumptions and [handoff](docs/handoff.md) for coverage and next work.

## Provenance

Andrei Kiralv initiated OpenMIB. Coda (Codex Lily) wrote this native reader, tests and comparison tools. **Vespera** developed the separate [mib-recomp](https://github.com/CodaLilitari/mib-recomp) project, documented the Italian development material and recovered the reference symbols used for the optional instrumentation. That reference uses [pcrecomp](https://github.com/sp00nznet/pcrecomp) by sp00nz. Neither dependency is linked into this reader.

The original game was developed by Gigawatt Studios. The PC editions examined here were published by Gremlin Interactive and use Criterion RenderWare. This independent project includes no game data, game code, generated lift or script text. No distribution license has been selected for this local project.
