# OpenMIB handoff · 26 December 2026

## Current checkpoint

The standalone C11 reader and probe build with GCC, Clang and MSVC x64. The 26 synthetic Python cases, stream tests and four smoke-report cases passed on all three build paths. Linux also exercised two mock guest adapters. The optional runtime work used Vespera’s recompilation on Linux x86-64. Windows reproduced the static and saved-trace results.

| Boundary | Demonstrated | Still open |
| --- | --- | --- |
| Edition | 35 pinned inputs per retail edition | Other regions and a running October demo |
| Binary data | Header families, scene and shot order, shot prefix, camera and marker | Variable lists, script blocks, object bindings |
| Source | 733-file inventory, manifest graph, 38 path substitutions, 193 linked shot predictions | Compilation and behavior of unused branches |
| Reference | 315 IDs and positions plus six startup reads, 218 shot field observations per edition | Full reader state and unsampled behavior |
| October demo | Shot 1149 camera, two teasers, 489 installer destinations, archive-to-install rename | Actual resource lookup and on-screen ending |
| Native boundary | One optional buffered read substitution at 0x004031A0 with a live shadow comparison | Remaining routines, standalone game and native playback |
| Runtime | Seven ordinary-speed checks per build, same-edition save exchange, 32 fixed-step capture pairs per edition | Audio equivalence, auxiliary timing, full manual play |

Read the [comparison report](native-reads.md), including the earlier failing branch of the experiment. The [demo evidence](demo.md) is static and independent of the retail address maps. The [local tools](testing.md) expose comparisons without enabling a game launcher or a network listener.

## Next measurable comparison

Bound the first variable list in New York shot 1091. Its prefix ends at 101498 and the camera starts at 110337. Measure which reads account for the gap, reproduce one boundary with a synthetic record and then check the other 192 linked retail shots. Retain the camera search as an independent comparison while those lists are unresolved.

Preserve the OpenDemolition separation between original data, a running reference and independently written native code. Use a shadow prediction before a live substitution. Record what was measured and include a failing test. The dispatch table contains aliases, generated stubs and library entries. Its size cannot serve as a percentage of native game code.

## Working locations

Keep the reference, original binaries, generated code, local test data, screenshots and logs outside Git. Store outputs under a fresh parent for each run. See the [reference instructions](reference.md) for version and build details and [format notes](format.md) for parser limits.
