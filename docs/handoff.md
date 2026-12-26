# OpenMIB handoff · 26 December 2026

## Current checkpoint

The standalone C11 reader and probe build with GCC, Clang and MSVC x64. The 34 synthetic Python cases, stream and layout tests and four smoke-report cases passed on all three build paths. Linux also exercised two mock guest adapters. The optional runtime work used Vespera’s recompilation on Linux x86-64. Windows reproduced the static and saved-trace results.

| Boundary | Demonstrated | Still open |
| --- | --- | --- |
| Edition | 35 pinned inputs per retail edition | Other regions and a running October demo |
| Binary data | Header families, scene and shot order, boundaries through the entire shot body | Outer index search, event meanings, object bindings |
| Source | 733-file inventory, manifest graph, 38 path substitutions, 193 linked shots, 1,619 trigger names and all four points each | Compilation and behavior of unused branches |
| Reference | 315 IDs and positions plus six startup reads, 218 shot return positions and 7,983 nested ranges per edition | Full reader state and unsampled behavior |
| October demo | Shot 1149 camera, the 1141 trigger change, two teasers, ten extra options controls, 489 installer destinations | Actual resource lookup and on-screen ending |
| Native boundary | One optional buffered read substitution at 0x004031A0 with a live shadow comparison | Remaining routines, standalone game and native playback |
| Runtime | Seven ordinary-speed checks per build, same-edition save exchange, 32 fixed-step capture pairs per edition | Audio equivalence, auxiliary timing, full manual play |

Read the [comparison report](native-reads.md), including the earlier failing branch of the experiment. The [demo evidence](demo.md) is static and independent of the retail address maps. The [local tools](testing.md) expose comparisons without enabling a game launcher or a network listener.

## Next measurable comparison

The [shot walk](shot-layout.md) accounts for all 8,839 bytes between the 1091 prefix and camera. Next measure where each enclosing scene actually returns. In the demo, shot 1149 ends at 281386 and the next scene tag is at 281944. Keep those 558 bytes separate until the surrounding record structure is established. Test the hypothesis against both retail editions, independent of the existing tag search.

Preserve the OpenDemolition separation between original data, a running reference and independently written native code. Use a shadow prediction before a live substitution. Record what was measured and include a failing test. The dispatch table contains aliases, generated stubs and library entries. Its size cannot serve as a percentage of native game code.

## Working locations

Keep the reference, original binaries, generated code, local test data, screenshots and logs outside Git. Store outputs under a fresh parent for each run. See the [reference instructions](reference.md) for version and build details and [format notes](format.md) for parser limits.
