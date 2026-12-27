# OpenMIB handoff · 27 December 2026 (UTC)

## Current checkpoint

The standalone C11 reader and probe build with GCC, Clang and MSVC x64. The 70 synthetic Python cases, stream and layout tests and four smoke-report cases passed on all three build paths. A further 28 media cases ran on Linux. Windows ran 26 of those with two filesystem skips. Linux also exercised the compressed scene loader, both modes of both mock guest adapters, the callback schedule fixture and Clang address and undefined behavior sanitizers. The optional runtime work used Vespera’s recompilation on Linux x86-64. Windows reproduced the static and saved-trace results.

| Boundary | Demonstrated | Still open |
| --- | --- | --- |
| Edition | 35 pinned inputs per retail edition | Other regions and instrumented demo readers |
| Binary data | [Forward walk](file-walk.md) of 32 compiled files per retail edition and eight demo files, independent index comparison, Arctic save framing | Fixed opaque regions, event meanings, other save states, object behavior |
| Source | 733-file inventory, manifest graph, 38 scene and shot path repairs, one weapon path repair, 312 object placements, 193 linked shots, 1,619 trigger names and all four points each, 42,700 bytes of transforms and lighting | Compilation and behavior of unused branches |
| Reference | 315 IDs and positions plus six startup reads, 218 shot and 103 scene returns, 7,983 shot ranges, 1,458 transform and lighting ranges and 11,597 scene prefix ranges plus 2,194 file ranges per edition | Full reader state and unsampled behavior |
| October demo | Shot 1149 camera, extra NYGREY2 actor in 114, the 1141 trigger change, both J variants, timer field, shared manager image reference, two teasers, ten extra options controls, 489 installer destinations, separate Wine file trace and visible ending | Complete package, unabridged movies and sound, MBnet identity |
| Presentation | [Optional Linux host](media.md), 269 auto-filtered 3D pages among 1,180 candidate replacements per edition, 1,799 WAVs and 88 AVI audits across both editions | Player hardware, other releases, remaining sprite layouts and a standalone renderer |
| Native boundary | [Typed inventory reads](inventory-reads.md) at 0x00411BA0 and the underlying buffer copy at 0x004031A0 | Remaining routines, standalone game and native playback |
| Runtime | Seven ordinary-speed checks per build, same-edition save exchange, [32 fixed-step capture pairs, controlled reloads and exact synchronized saves](replay-audio.md) per edition | Speaker output, auxiliary timing, full manual play |

Read the [comparison report](native-reads.md), including the earlier failing branch of the experiment. The [demo comparison](demo.md) and [separate Wine playback](demo.md#what-happened-by-the-van) are independent of the retail address maps. The [local tools](testing.md) expose comparisons without enabling a game launcher or a network listener.

The [source inventory](unlinked-shots.md) accounts for 193 linked shots, three standalone files and 32 additional level scripts. The [inventory checker](file-walk.md#which-inventory-files-did-the-reference-read) matches the five item and ten weapon records to their declarations, including 30 icons, 31 animations and 20 additional effect animations.

The [icon observer](file-walk.md#what-reached-the-icon-objects) matched 320 assignments per edition and copy mode across the two routes, travel to the save point and reload. The Arctic save has four player icons and 26 unchanged scene icons. A separate comparison identifies K by all 6,031 bytes of the player's own animation block.

Each edition has [66 weapon records](weapon-settings.md). The verifier matched their settings to the Italian text, plus eight demo records. Each retail comparison mode matched 87 actual reader assignments across all four phases. A deliberate change from 20 rounds to 21 failed on the first receipt.

The Italian declarations also predict 201 player animations, eight starting poses, 107 local values, 17 movie entries and 82 sound references. HQ has two numeric sound exceptions. A strict comparison of the original Italian file-traced run correctly fails on a two-byte save difference. Retain that control. Local agents can recheck the outputs in a saved replay directory along with the original smoke reports.

## Next measurable comparison

Preserve the search-based index as a cross-check. The two narrow substitutions handled the measured load paths. Compare the installed weapon state before and after one fixed input. Check active player, weapon identity, impact on ammunition and the next save. Treat loading and later gameplay as separate claims.

Preserve the OpenDemolition separation between original data, a running reference and independently written native code. Use a shadow prediction before a live substitution. Record what was measured and include a failing test. The dispatch table contains aliases, generated stubs and library entries. Its size cannot serve as a percentage of native game code.

## Working locations

Keep the reference, original binaries, generated code, local test data, screenshots and logs outside Git. Store outputs under a fresh parent for each run. See the [reference instructions](reference.md) for version and build details and [format notes](format.md) for parser limits.
