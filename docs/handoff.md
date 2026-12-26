# OpenMIB handoff · 26 December 2026

## Current checkpoint

The standalone C11 reader and probe build with GCC, Clang and MSVC x64. The 39 synthetic Python cases, stream and layout tests and four smoke-report cases passed on all three build paths. Linux also exercised two mock guest adapters. The optional runtime work used Vespera’s recompilation on Linux x86-64. Windows reproduced the static and saved-trace results.

| Boundary | Demonstrated | Still open |
| --- | --- | --- |
| Edition | 35 pinned inputs per retail edition | Other regions and instrumented demo readers |
| Binary data | Header families, scene and shot order, shot bodies, entry transforms, lights and level footers | Outer index search, early scene payload, event meanings, object bindings |
| Source | 733-file inventory, manifest graph, 38 path substitutions, 193 linked shots, 1,619 trigger names and all four points each, 42,700 bytes of transforms and lighting | Compilation and behavior of unused branches |
| Reference | 315 IDs and positions plus six startup reads, 218 shot and 103 scene returns, 7,983 shot ranges and 1,458 scene ranges per edition | Full reader state and unsampled behavior |
| October demo | Shot 1149 camera, the 1141 trigger change, two teasers, ten extra options controls, 489 installer destinations, separate Wine file trace and visible ending | Complete package, unabridged movies and sound, MBnet identity |
| Native boundary | One optional buffered read substitution at 0x004031A0 with a live shadow comparison | Remaining routines, standalone game and native playback |
| Runtime | Seven ordinary-speed checks per build, same-edition save exchange, 32 fixed-step capture pairs per edition | Audio equivalence, auxiliary timing, full manual play |

Read the [comparison report](native-reads.md), including the earlier failing branch of the experiment. The [demo comparison](demo.md) and [separate Wine playback](demo.md#what-happened-by-the-van) are independent of the retail address maps. The [local tools](testing.md) expose comparisons without enabling a game launcher or a network listener.

## Next measurable comparison

The [shot walk](shot-layout.md) accounts for all 8,839 bytes between the 1091 prefix and camera. The [scene check](scene-layout.md) also accounts for the 558 bytes after the demo's 1149. Next, measure the **earlier** scene payload between the scene ID and the entry list. New York 109 has a small example without an actor block. Test it against a scene with actors before depending on a fixed position. Keep the outer tag index as a separate measurement.

Preserve the OpenDemolition separation between original data, a running reference and independently written native code. Use a shadow prediction before a live substitution. Record what was measured and include a failing test. The dispatch table contains aliases, generated stubs and library entries. Its size cannot serve as a percentage of native game code.

## Working locations

Keep the reference, original binaries, generated code, local test data, screenshots and logs outside Git. Store outputs under a fresh parent for each run. See the [reference instructions](reference.md) for version and build details and [format notes](format.md) for parser limits.
