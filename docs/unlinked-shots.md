# The shots outside the level lists

The Italian disc has 228 `.sht` files. Calling the difference between that number and 193 retail shots “35 cut shots” would miss the startup files, duplicate IDs and reused material.

| Relationship to the eight retail level manifests | Files |
| --- | ---: |
| Referenced by the active scene lists | 193 |
| At the root of Data, matching standalone 9000, 9800 and 9805 | 3 |
| Other shot files in level directories | 32 |

The [inventory check](../tools/disc_evidence.py) counts actual files. For example, two extra files in HQ declare 1081, and `Amazon/X1641.sht` declares 1641. Both IDs also appear in the retail shot lists. For the three standalone files we compared the ID, flags, camera fields and marker with the compiled records.

## What a camera match means

Each comparison uses the same [single-precision conversion](format.md#shot-details) as the 193 linked shots. A missing camera never counts as a match. Of the other 32 files, 20 have an exact camera match in retail, seven have no active camera declaration and four have a complete camera that differs from every linked shot. Those four are **1149, 1313, 1622 and 2891**. The remaining file, Arctic 1256, gives eight numbers after the camera name. We left its extra number uninterpreted. Both discs have the two BMPs named by that file, `Art/Arctic/12560000.bmp` and `Art/Arctic/12561001.bmp`.

Fifteen of the twenty matches are unique by camera. Five Arctic files match the same three compiled cameras, 1102, 1103 and 1233. To look for a second signal we compared each trigger's four ordered points as twelve single-precision numbers. Each compiled polygon can be counted at most once per comparison. We found at least one shared polygon in nine of the twenty cases.

| Unlinked file | Retail shot with the same camera | Shared polygons | Why this is interesting |
| --- | ---: | ---: | --- |
| `HQ/1033.sht` | Gallery 2031 | 7 | A match across level directories |
| `HQ/1034.sht` | Gallery 2041 | 7 | The neighboring pair follows the same pattern |
| `Frales/2823.sht` | Frales 2851 | 9 | A different number in the same level |
| `Amazon/X1641.sht` | Amazon 1641 | 9 | A separate file reuses a live ID |
| `Arctic/1293.sht` | Arctic 1301 | 0 | The camera agrees and every polygon differs |

The comparison ignores trigger labels and command behavior when counting polygons. We cannot infer a date, a migration direction or the existence of a playable build from these matches. [New York 1149](demo.md) has additional evidence in the October demo.

## The extra scene and its neighboring numbers

There are 92 scene files. Only **`Frales/289.scn`** falls outside the level manifests. Two different kinds of records point back and forth. The compiled entry list for 288 contains the ID 289. The extra scene file declares an entry for 288 and a link to `2891.sht`. Neither 289 nor its shot 2891 occurs in the compiled retail index.

In the 91 linked scene files we counted 163 uncommented player placements. Six name shots absent from their level's compiled index. Arctic 1293 and 1313 have matching text files. Frales 2883 through 2886 have no such shot files. Their numbers survive on artwork referenced by **four other retail shots**. We checked the cel names in the source against the 29-byte records in both retail editions.

| Filename prefix | Retail shot | Matching cel records |
| --- | ---: | ---: |
| 2883 | 2971 | 3 |
| 2884 | 2972 | 2 |
| 2885 | 2973 | 1 |
| 2886 | 2981 | 8 |

### Three placements, one background, different exits

The placement for 2886 in `288.scn` has the same three coordinates and angle as 2891 in `289.scn` and 2981 in `298.scn`. The unlinked 2891 text and the compiled 2981 shot both name `28860000.BMP`. In each retail `FRALES.MIB` the corresponding 640 × 480 cel begins at byte **978,523**. The bitmap on both discs has SHA-256 `6dad1893b49b06b20737ad0e805cd156b8a3a1bdd6bc8897ab1989a04c45d6c1`.

Only the sixth of the ten stored camera words differs from the prediction from 2891. The last target coordinate changes from 64.2047 to 62.2047. The scene-manager messages in 2891 refer to 2885. In retail 2981, the paired 652 and 851 messages name 2973 at bytes 977,196 and 977,369 and 2901 at 977,780 and 977,953. These are zero-based command offsets. The shared picture and placement make a strong connection between the files. The camera change, triggers and different exits limit that inference.

## Reproduce

Use [the disc verifier](../README.md#check-a-disc) with `--sources` and `--json`. The report's `source_inventory` section contains a row for every extra file, the camera candidates and polygon counts, the six unused placement references and the Frales offsets. The text inventory and compiled data must match the pinned digests. The presence and hashes of individual BMPs above were separate read-only checks on the extracted discs. The verifier can repeat the script and record comparisons without access to those BMPs.
