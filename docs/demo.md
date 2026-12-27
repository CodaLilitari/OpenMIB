# The New York shot that survived as a comment

The Windows demo and two retail releases of *Men in Black: The Game* start New York at shot **1091**. They part ways in scene 114. The demo contains shots 1141 and **1149**, followed by scene 119. The retail builds contain 1141 and **1142**, followed by scene 115.

| New York | October demo | Italian retail | UK English retail |
| --- | ---: | ---: | ---: |
| Level file bytes | 324,809 | 528,625 | 528,625 |
| File version | 1.00.26 | 1.00.37 | 1.00.37 |
| Scenes | 7 | 12 | 12 |
| Shots | 11 | 19 | 19 |
| First scene tag offset | 101,543 | 101,238 | 101,238 |

Ten shot identifiers are shared in the same relative order. The demo alone indexes 1149. Retail alone indexes 1142, 1151, 1152, 1161, 1171, 1172, 1181, 1185 and 1201. Matching IDs say nothing about identical scripts or graphics.

## The evidence for 1149

1. In the demo's `NEWYORK.MIB`, the shot tag is at byte **280281**. Its four-byte ID starts at 280282. The next indexed scene tag is at 281944. Inside that interval the filenames `GIGAWATT.AVI` and `DEMO1.BMP` start at 281163 and 281244. All positions are zero-based.
2. In the [Italian retail source material](disc-research.md), line 12 of `Data/NewYork/114.scn` comments out the link to `1149.sht`. That file still declares shot 1149 and names `Demo1.bmp`. Vespera [documented the abandoned shot](https://github.com/CodaLilitari/mib-recomp/blob/3963467152f9a5cbca0f23337156df0b8ec4675f/docs/dev-leftovers.md#L113). The actual demo binary supplies independent evidence that this ID shipped in a playable build.
3. Both retail New York indexes omit the ID. Neither level file contains the bitmap filename. The Italian script names an Art/NewYork path. On both retail discs the bitmap is in Art/Common. The installer metadata below resolves the demo destination. The reason for the script’s different path remains open.

## Beyond a shared filename

In the compiled demo the 12-byte prefix at 280282 gives ID 1149, scene 114 and flags 1. The camera starts at **281345**. Seven numbers from the surviving Italian camera directive, converted to binary32, match all seven corresponding words. Inserting the observed up vector `(0, 1, 0)` predicts the entire 40-byte block. The following byte at 281385 is zero, consistent with the absence of an active `brain` directive. The other ten demo shots share their parent, flags, ten camera words and following marker with both retail levels.

The [native reader](format.md#shot-details) finds this block independently of the text file. Run with `--sources` to check the script prediction. This comparison covers particular fields. The structural check below locates the enclosing records. The [playback test](#what-happened-by-the-van) supplies separate evidence for the resource lookup and the screen seen by the player.

## The turn in shot 1141

The sequence in the index alone could not tell us what connected the shots. The strongest evidence is in the previous shot, **1141**. On the Italian disc, `Data/NewYork/1141.sht` lines 273–288 preserve a commented trigger named `SHOT1149`. The active trigger at line 246 is `SHOT1142`. Four points define the same area in each block. All twelve coordinates agree bit for bit with the compiled demo and both compiled retail builds after binary32 conversion.

The trigger names and messages below come from [walking the records](shot-layout.md). The leading trigger tag is one byte before each listed trigger start. Message offsets include the four-byte opcode.

| Field in shot 1141 | October demo | Both retail builds |
| --- | ---: | ---: |
| Trigger record | 278201 | 262413 |
| Trigger name | SHOT1149 | SHOT1142 |
| Message 652 | 278429 | 262811 |
| Message 851 | 278514 | 262984 |
| Destination in both messages | 1149 | 1142 |

Within each pair of **85-byte scene-manager messages**, only byte 81 differs, using zero-based offsets. It is the low byte of the final four-byte shot number. The demo contains 0x7D and retail contains 0x76 there. The corresponding source messages are commented out on lines 285 and 286 and active on lines 259 and 264. This comparison concerns these two messages. The enclosing triggers also differ in script count and other contents. In particular, the demo's own shot 1149 still contains a trigger *named* `SHOT1142`. Finding a label alone would have been misleading.

Shot 1149 itself runs from its ID at 280282 to byte 281386, end excluded. It contains four scripts, eight command records, one trigger and two 2D objects. One animation frame contains a script at [281029, 281215). Its message 805 at 281122 names `GIGAWATT.AVI`. The second object contains a cel record at [281240, 281269) with the name `DEMO1.BMP` at 281244. The editable file also has these two references on lines 51 and 31 respectively. These observations narrow the references to particular records. The playback setup contained the bitmap and lacked the movie.

Of the ten shared New York shots, **1102, 1103, 1111, 1131 and 1191** have identical bytes from ID to reader return in the demo and each retail edition. The other five differ despite the matching camera fields. The demo's 1091 entry script is empty. Retail adds a 53-byte command.

## Which player shipped in the demo?

New York starts with shot 1091 in all three files. Its first scene tag is 305 bytes farther into the demo. The [sequential reader](file-walk.md) accounts for that difference. The embedded player takes 486 more bytes, the demo has one fewer 37-byte global variable and its two movie lists lack the two 72-byte records in retail.

After allowing for placement and the shot reference, the demo embeds the regular `AGENTJ.BIN`. Both retail levels embed `AGENTJNY.BIN`. The demo also includes a separate copy of that second player. **Every byte of its 20,230-byte body matches retail**, even though its header says 1.00.22. This identifies the stored starting data. A runtime agent change is a different observation.

The twelve local variables have the same names. `BOMBTIMER` is the only changed starting value, 40 in the demo and 30 in retail. `BOMBDELAY` is 40 and `DEMO` is zero throughout. We have no timing measurement showing an extra ten seconds.

## An actor in the same scene

The [scene object reader](scene-objects.md) found a fourth actor in the demo's scene 114. Its 13,149-byte record starts at byte 251049. The actor name `NYGREY2`, angle, two copies of the position and shot ID 1141 agree with the definition and commented lines 24–25 of the Italian `114.scn`. Both retail versions omit the actor from that list. The eleven other top-level objects in the seven shared scenes have matching names and positions. The demo omits a shot field for NYTHUG8 where retail assigns 1142.

## A retained entry for scene 116

The 558 bytes from the end of 1149 to the next scene tag contain two zero bytes and a counted list of eight lights. The same 558 bytes follow 1142 in retail. The [scene reader](scene-layout.md) checks all seven shared New York scenes. Both the entry-position lists and the light lists match byte for byte. That includes an entry in scene 114 for **scene 116**, which exists in the retail level and is missing from the demo. This record does not prove that the demo can reach 116.

## Ten extra volume controls

There is a separate difference in `9800.BIN`. Counting the serialized controls gives **21 in the demo and 11 in each retail release**. All three files contain ten sound-effect volume controls and a help control. The demo has an additional ten named `MUSICVOL1` through `MUSICVOL10`. The shot itself is 4,090 bytes longer there. The names establish a difference in the options data. Visibility, input handling and audio behavior remain untested.

## The installer supplies the missing folders

The magazine copy's central ZIP directory lists **515 names** and no folders. An unnamed local record starts at installer byte 28241, before the first listed member. Its 30-byte header declares 9,828 bytes of raw DEFLATE data. The result is 44,932 bytes with CRC-32 `d59b134b`. The [setup checker](../tools/demo_setup.py) verifies the record, the directory and the inflated metadata by SHA-256, then checks each proposed destination independently of the spelling of its filename.

For each printable, zero-terminated `%MAINDIR%\` path at position P in the inflated data, read two little-endian 32-bit offsets at P−40 and P−36. Add **141549**, the local header position of `W32INST.DLL`, to each. The resulting range must begin at a member's local header and end at the next physical header. Also match the DOS date at P−32, time at P−30 and uncompressed length at P−28 against that same member. A path without this evidence earns no mapping.

We get **489 distinct matches**. There are 400 under Art, 64 under Audio, seven under Data, seven under DLLs, six under Movies and five at the root. Exactly one basename changed after ignoring case. The archive's `MIB.EXE` maps to **MiBDemo.exe**.

| Archive name | Range in installer, end excluded | Path position in setup data | Destination relative to main folder |
| --- | --- | ---: | --- |
| `DEMO1.BMP` | 3075496–3162567 | 25256 | `Art\Common\Demo1.bmp` |
| `NEWYORK.MIB` | 12764485–12786434 | 41037 | `Data\NEWYORK.mib` |
| `GIGAWATT.AVI` | 15927050–16708825 | 41982 | `Movies\Gigawatt.avi` |
| `MIB.EXE` | 17540078–17724221 | 42256 | `MiBDemo.exe` |

The installer places the teaser in the same relative directory as both retail copies. The playback test below also recorded the file that the demo opened.

The ZIP directory timestamps put the bitmap on 2 October 1997, the New York level on 6 October and the executable on 7 October. These are DOS times with no time zone. Keep them distinct from the PE timestamp and the catalogue date.

```sh
python3 -B tools/demo_setup.py --installer "$DEMO_INSTALLER"
python3 -B tools/demo_setup.py --ranges "$LOCAL_PREFIX" "$LOCAL_SUFFIX"
```

Use either the 17,789,266-byte local installer or its first 38,099 bytes and final 29,789 bytes. Longer prefix and suffix samples work if they include the true endpoints. The checker reads only bytes [28241, 38099) and [17759477, 17789266). It never executes setup, uses the target names as local paths or validates the entire installer. The separate member checks below verify the selected file contents.

## Two different teaser pictures

The demo picture congratulates the player, advertises three agents and three missions and gives November 1997 as the release window. Blue outlines frame three agents. Both retail pictures show the same three-by-three montage of locations with a red “COMING SOON” across the middle. Their first row shows a bright interior, a dark corridor and a snowy landing pad.

| DEMO1.BMP | October demo | Italian and UK retail |
| --- | --- | --- |
| CRC-32 | `dcc741de` | `6e48cfe1` |
| SHA-256 | `8fddc229ac2795014c0e2ec40185a6856119e094c5874e4621e9a37be3c0c836` | `d5d4ece1ee4dc233c06f274914d6a86a2fc34c3c48dc1c3cd164c2c2283304c5` |
| Distinct colors used | 213 | 246 |
| Exact black pixels | 36,609 | 0 |

All three files are 308,278 bytes with identical first 54 bytes. The two retail files are byte-identical. Each uncompressed 640 × 480 picture uses one byte per pixel to index its own color table. Of 256 palette entries, **237** have different RGB values. Counting unequal pixel indices gives 306,360 differences. Comparing the colors at matching coordinates instead gives **306,665 of 307,200 pixels** different (99.826%).

| Same position | Equal palette index | Different palette index |
| --- | ---: | ---: |
| Equal RGB | 29 | 506 |
| Different RGB | 811 | 305,854 |

These are direct, unscaled comparisons. The portable C reader accounts for row padding and storage order and ignores the reserved byte of a palette entry. A separate Pillow decode agreed with all four counts. The smaller set of 535 matching positions does not imply shared artwork. [The Shot They Left on the Disc](https://richard-pemberton-research.darkahn.chatgpt.site/research/the-shot-they-left-on-the-disc) includes a local browser check for owners of both files.

### How the same reference leads to different pictures

The second image object in `MIB.BIN` is **identical in all three files**. The 115 bytes at [1558, 1673) have SHA-256 `acbfb138814a8f80e9ec49d4d8c579d145a2d57c75b76847443826dfc6d8f30a`. The 29-byte cel at [1568, 1597) names `DEMO1.BMP` and gives dimensions of 640 × 480. It matches the cel in demo shot 1149 at [281240, 281269) byte for byte. Comparing the enclosing 114-byte bodies, offsets 0, 47 and 51 each hold one in the manager and zero in the shot.

The [comparison](../tools/file_evidence.py) checks both structures even when the optional BMPs are absent. The image files supply the actual pixels. A matching reference in retail leaves open whether retail ever displays the montage.

## What happened by the van

A separate [Hidden Palace playback test](https://hiddenpalace.org/w/index.php?title=Men_in_Black:_The_Game_%28Oct_7%2C_1997_demo%29&oldid=184381) used the original October demo executable under Wine 10.0 and cnc-ddraw 7.1 on a 640 × 480 Xvfb display. Walking toward the front of the van after climbing out of the dumpster brought up the congratulations screen. The red health bar remained visible. The file trace showed a failed `Art\NewYork\DEMO1.BMP` lookup followed by a successful open in `Art\Common`. This explains how the game found the file in this setup. The old script's choice of path remains unexplained.

A replay from an alley save produced the same PNG digest after the graphics libraries and palette were moved to their installer destinations. The replay used 485 of the 489 resolved files. All 485 matched the recorded sizes and CRCs, including 62 matches from local discs. `DXTEST.EXE`, `11110201.WAV`, `GIGAWATT.AVI` and `PUB.AVI` were absent. This leaves the movie sequence, sound and complete installation untested. Neither the OpenMIB reader nor the retail recompilation produced the demo screenshots.

We checked the full-resolution alley, ending and retail montage PNGs against the local bitmaps. The montage matches all 307,200 retail pixels. The captured ending matches **301,644** demo pixels and **525** retail pixels. That last figure compares a displayed frame with the retail disc, while 535 compares the two original files.

| Change from the demo bitmap to the captured ending | Pixels |
| --- | ---: |
| Every use of palette index 247 changed from RGB (160, 160, 164) to (162, 150, 126) | 4,338 |
| Changes in the health bar, each matching the alley screenshot at that position | 1,196 |
| Other differences in the first four rows, cause unknown | 22 |
| **Total changed** | **5,556** |

The health bar occupies x = 7–134 and y = 6–15. The remaining 22 changes fall within x = 450–470 and y = 0–3. Coordinates are inclusive from the upper left. This partitions the measured changes without assigning the residual pixels to a particular rendering operation.

The optional [frame checker](../tools/ending_evidence.py) uses Python with Pillow. Supply both local bitmaps and the original PNGs for the alley, ending and retail montage linked from the cited revision. Resized gallery thumbnails and re-encoded files will fail the SHA-256 checks. The checker does no downloading and writes only counts and digests to standard output.

```sh
python3 -B tools/ending_evidence.py --demo "$DEMO_BMP" --retail "$RETAIL_BMP" \
  --alley "$ALLEY_PNG" --ending "$ENDING_PNG" --montage "$MONTAGE_PNG"
```

## Which demo was examined

The [Apaja catalogue](https://apajalista.net/id?id=34904) dates the multipart MBnet entry to **8 October 1997**. It explicitly labels its current file an alternative from the *Komputer for Alle* 1998-07 disc. That provenance matters. Equivalence to the original six-part download remains unproven.

The installer is named `mibdemo.exe`. The internal executable is `MIB.EXE`, 419,840 bytes, with fixed file version 1.0.0.26, a PE timestamp of 1997-10-07 04:58:02 UTC and entry point 0x00443C60. It imports 83 RWL21 ordinals. The two inspected RenderWare DLLs match both retail editions by SHA-256. Seven compiled data files report 1.00.26. The plainclothes player file `AGENTJNY.BIN` still reports **1.00.22**.

We read the ZIP directory and selected members by byte range, checked member CRCs and recorded [individual SHA-256 values](../data/demo.json). The readme identifies a SouthPeak demo. The complete installer checksum remains unverified. The Windows retail host's `--demo` mode is separate from the Wine playback above. The correspondence between fields does not establish a byte-for-byte recompilation of the surviving script.

## Reproduce the comparison

Supply the local self-extracting ZIP as `DEMO`, or put the eleven named files from the manifest in one flat directory. The verifier reads only those members. It checks their sizes and digests before calling the native probe. No installer execution or extraction is needed.

```sh
python3 -B tools/verify.py --probe "$PROBE" --root "$IT" --sources "$IT" --demo "$DEMO" --json
python3 -B tools/verify.py --probe "$PROBE" --root "$EN" --sources "$IT" --demo "$DEMO" --json
```

Omit `--sources` to compare the compiled data alone. The verifier checks the level graph, teaser filename interval, data revisions, standalone IDs, the two DLLs and, when supplied, both trigger blocks, the source comment and the shot file. The JSON includes `demo.initial_state` for starting values, `demo.players` for the agent comparison, `demo.manager_image` for the shared image object, `demo.scene_prefixes` for objects, `demo.scene_layout` for the entry and light lists and `demo.branch` for the target changes, message offsets, identical bodies and options comparison. For the image comparison, include the twelfth input `DEMO1.BMP` in the demo folder or use the same installer. Keep the retail `Art/Common` tree intact. The verifier checks both file digests and sends the two BMPs to the C reader over standard input. It compares the full result to the [pinned table](../data/demo.json).

```sh
python3 -B tools/verify.py --probe "$PROBE" --root "$IT" --demo "$DEMO" --teasers --json
python3 -B tools/verify.py --probe "$PROBE" --root "$EN" --demo "$DEMO" --teasers --json
```

The optional `openmib-probe --bitmaps` mode consumes two consecutive complete BMP files, with the first file's length delimiting the second. It accepts the classic 40-byte information header and a full 256-color table. No image, audio, script text or executable is distributed here.
