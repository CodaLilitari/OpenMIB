# A fourth actor in the alley

On the Italian disc a line in `Data/NewYork/114.scn` disables [shot 1149](demo.md). Twelve lines farther down, lines 24 and 25 disable a reference to `Data/Common/NYGrey2.dat` and its placement in shot 1141. The definition file survives. The October demo records an additional actor at precisely that position in the object list.

All offsets refer to uncompressed `NEWYORK.MIB`. The one-byte type tag precedes each start. Ends are exclusive.

| Actor in scene 114 | Demo body | Demo shot field | Italian and UK retail body | Retail shot field |
| --- | ---: | ---: | ---: | ---: |
| NYHENCH2 | 211767–233951 | 1141 | 211299–232427 | 1141 |
| NYGUNR4 | 233952–251048 | 1141 | 232428–248732 | 1141 |
| **NYGREY2** | **251049–264198** | **1141** | absent | absent |
| NYTHUG8 | 264199–275667 | absent | 248733–260205 | 1142 |

At offset 211762 the demo stores a count of four. The retail count at 211294 is three. Tag 3 at 251048 introduces the extra **13,149-byte** record. Its object type, name, signed angle, two copies of the position vector and optional shot field agree with the commented placement and the surviving definition. The [checker](../tools/prefix_evidence.py) converts the three text coordinates to little-endian binary32 and checks both copies without a tolerance.

Across all seven shared New York scenes, the other eleven objects agree in class and the first 60 bytes. The only different shot assignment is on NYTHUG8. The demo has a zero marker and no following ID. Retail supplies 1142. That change accounts for four bytes of length. It does not explain all the changes inside the two objects.

This is evidence of a stored actor. The [observed ending by the van](demo.md#what-happened-by-the-van) confirms the image lookup and sales screen. It does not tell us whether the actor was active or visible.

## Two ways to locate the same list

```sh
"$PROBE" --prefixes "$IT/Data/NEWYORK.mib"
"$PROBE" --scenes "$IT/Data/NEWYORK.mib"
```

The [first reader](../src/prefix.c) starts after each scene ID. It consumes the records in file order. The first shot supplies an upper bound. The entry list's expected offset is never given to this reader. The [second reader](../src/scene.c) searches backwards from the first shot for a unique counted transform list. The probe rejects disagreement before printing any JSON.

- The first count gives the number of tagged object scripts. Gallery uses them at scene scope. Each has a script and a count of abort conditions. The following 17 bytes are a word of value three and 13 zero bytes in every sample.
- Two optional scripts precede the top-level object count. Each optional script is a zero byte or 0x1A and a script body. The probe calls these positions `enter` and `leave` in file order. Their execution is untested.
- Each top-level tag selects a family of records. Actor and platform records begin with a creature. A creature begins with an object, whose first 72 bytes are an element. Actors also have counted items and weapons. Nested items count as reader calls but have no separate place in the scene's outer count.
- In each object, the optional shot field begins at byte 196 relative to its name. Counted object scripts follow. The reader skips a fixed 4,415-byte region after the next optional block. Each following animation has 20 slots for optional scripts. Tagged models and optional sprite records have separate boundaries.
- The [script reader](../src/script.c) advances over expressions and commands without executing them. A depth bound and byte limits apply. The measured command lengths inside a script have less independent support than the enclosing script boundary.

The original tag-based level index still supplies the first scene and shot locations. The probe establishes record boundaries inside those windows. It has no model loader, object simulation or script interpreter.

## Independent text checks

Each retail edition has **312 top-level objects**. Matching only the filename stem would give wrong answers. The checker reads the object name and type from each linked definition, checks the order, and separately checks each `set sobject` placement. In each object the 32-byte name, four-byte angle, two 12-byte vectors and five-byte shot field account for 65 bytes. The 312 placements account for 20,280 bytes per edition. The last token on the placement line remains uninterpreted.

| Text type | Binary tag | Reader | Top-level count |
| ---: | ---: | --- | ---: |
| 22 | 0x03 | Actor | 82 |
| 1 | 0x04 | Ammo | 23 |
| 24 | 0x08 | Creature | 152 |
| 10 or 11 | 0x0D | Health | 19 |
| 40 | 0x0F | Item | 19 |
| 42 | 0x17 | Platform | 16 |
| 41 | 0x24 | Weapon | 1 |

Amazon scene 151 names `Data/Common/ConGun.wpn`. The matching weapon definition is in `Data/ConGun.wpn`. This single substitution is counted separately from the 38 scene and shot path repairs. In scene 152 the two assignments to GUARD04 at lines 31 and 32 have different coordinates. Both retail builds match the second. The checker limits that exception to the observed pair. A repeated assignment elsewhere fails the check.

## Verification

For each retail build the 91 scene prefixes occupy **3,024,285 bytes** and contain 15,074 command records including counted abort conditions. The prefixes have 10,321 nested reader calls, including 2,975 scripts. The demo's seven scene prefixes occupy 165,313 bytes, with 12 top-level objects, 552 commands and 621 nested records. Only the retail calls have runtime offsets.

Use the [reference procedure](reference.md) with `prefixes` as the last link argument instead of `ranges`. Pass `--require-prefixes` to the [verifier](../tools/verify.py). This requires the complete ordered list of reader names and input intervals, including child returns before the enclosing call, in addition to the older shot and scene checks.

| Measured per retail edition | Route 1 | Route 2 | Total |
| --- | ---: | ---: | ---: |
| Prefix calls | 3,230 | 8,367 | 11,597 |
| Transforms and lighting | 597 | 861 | 1,458 |
| Nested shot calls | 3,771 | 4,212 | 7,983 |
| Scene returns | 46 | 57 | 103 |
| Shot returns | 102 | 116 | 218 |

Both routes load New York. Its 1,276 extra prefix calls explain the difference between the unique total and the runtime count. The [buffered copy](native-reads.md) ran in native mode without a fallback or detected copy difference. One ordinary-speed Italian run missed the final AGENTJ.BIN load after the level reads. Its first route made 773,716 copy calls versus 819,258 in the UK run, even though all listed positions agreed. The verifier reports each route's agent loads separately. Matching scene positions alone cannot certify that last agent change.

We replayed the same inputs in `fixed-shadow` and `fixed-native` with the prefix checks enabled. Both editions reached all five agent loads, ending with AGENTJ. Within each pair all 32 sampled RGB images, saved bytes, logged inputs, timer ticks and ordered reader observations agreed. The two level routes made 1,786,938 buffered copies totaling 28,907,939 bytes in each mode. Auxiliary clock queries still differed on the second route in both editions. The [comparison](native-reads.md) does not cover audio or unsampled frames.
