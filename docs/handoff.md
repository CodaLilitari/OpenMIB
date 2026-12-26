# OpenMIB handoff · 26 December 2026

## Current checkpoint

Only the native data index is implemented. The standalone C11 library and probe build with GCC, Clang and MSVC x64. All nine synthetic tests passed on each compiler. Both edition reports agreed across all three builds. The opt-in reference logs came from Linux. Windows verified the native reader against those logs offline.

| Boundary | Demonstrated | Still open |
| --- | --- | --- |
| Edition | Root executable, DLLs and 32 compiled inputs pinned independently | Other regions and demo |
| Binary data | Headers, level names, initial shots, ordered scene and shot indexes | Record bodies, resource bindings, save compatibility |
| Source | 733-file inventory, active manifest graph, 38 explicit substitutions | Script semantics, compilation and unused branches |
| Reference | All 8 levels, 315 ordered reader entries per edition across two runs | Per-call state, field parity and frame effects |
| Game routines | **0 replaced** | No native gameplay, display, input, sound or player |

Counts in Vespera's dispatch table include alias stubs and library entries. They are unsuitable as a native game-code coverage denominator. Record verified routines and their evidence individually.

## Next measurable comparison

Use New York as the small case. Keep the pinned versions in distinct trees. Extend the optional trace to record the IDs actually consumed at the scene and shot read boundaries and the corresponding stream offsets. Compare those with the standalone index before interpreting more fields. Include one repeated load and a negative input. Keep address maps edition-specific. The next claim to establish is agreement on values read by the running program.

OpenDemolition separates native source, the running reference, and the original data. Preserve those boundaries here. A routine earns a replacement claim only after comparing its effects on identical inputs and checking a full scripted run for regressions. Save comparison reports outside the checkout. No toolkit change is required to use this checkpoint.

## Working locations

This project is independent of Vespera's checkout. Local machine paths, test logs, captures, original binaries and generated code are excluded. The core builds with no recompiler runtime. See [reference procedure](reference.md) for the optional comparison and [format notes](format.md) for the limits of the index.
