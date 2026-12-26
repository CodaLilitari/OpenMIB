# OpenMIB handoff · 26 December 2026

## Current checkpoint

The native data index, retail reference observer and local test tools are implemented. The standalone C11 library and probe build with GCC, Clang and MSVC x64. All synthetic tests passed on each compiler. Both edition reports agreed across all three builds. The opt-in reference logs came from Linux. Windows verified the native reader against those logs offline.

| Boundary | Demonstrated | Still open |
| --- | --- | --- |
| Edition | Root executable, DLLs and 32 compiled inputs pinned independently | Other regions and a running demo |
| Binary data | Retail and demo headers, level names, starting shots, standalone IDs, ordered scene and shot indexes | Record bodies, resource bindings, save compatibility |
| Source | 733-file inventory, active manifest graph, 38 explicit substitutions | Script semantics, compilation and unused branches |
| Reference | All 8 levels, 315 IDs and byte positions plus 6 startup reads per edition over two runs | Per-call state, field parity and frame effects |
| October demo | 11 base members plus DEMO1.BMP, 7 New York scenes, 11 shots including 1149, 535 RGB matches | Playback, other builds and runtime effects |
| Game routines | **0 replaced** | No native gameplay, display, input, sound or player |

Counts in Vespera's dispatch table include alias stubs and library entries. They are unsuitable as a native game-code coverage denominator. Record verified routines and their evidence individually.

## Next measurable comparison

Use New York 1091 as a small case. Trace the parent scene field and the next four-byte shot field that currently admits 1, 5 or 7. Compare the observed values and stream movement with independent native reads before assigning meaning to the field. Include a repeated load and a deliberately wrong comparison. Keep the October demo outside the retail address maps.

The [testing hooks](testing.md) expose native rechecks and an evidence reader for saved Linux smoke reports. Both final reports passed the reader. It also rejected an earlier English run that completed the script without writing its save. A stored result cannot prove the state of a new build.

OpenDemolition separates native source, the running reference, and the original data. Preserve those boundaries here. A routine earns a replacement claim only after comparing its effects on identical inputs and checking a full scripted run for regressions. Save comparison reports outside the checkout. No toolkit change is required to use this checkpoint.

## Working locations

This project is independent of Vespera's checkout. Local machine paths, test logs, captures, original binaries and generated code are excluded. The core builds with no recompiler runtime. See [reference procedure](reference.md) for the optional comparison and [format notes](format.md) for the limits of the index.
