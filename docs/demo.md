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
3. Both retail New York indexes omit the ID. Neither level file contains the bitmap filename. The Italian script names an Art/NewYork path. On both retail discs the bitmap is in Art/Common. That path discrepancy remains unresolved.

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

## Which demo was examined

The [Apaja catalogue](https://apajalista.net/id?id=34904) dates the multipart MBnet entry to **8 October 1997**. It explicitly labels its current file an alternative from the *Komputer for Alle* 1998-07 disc. That provenance matters. Equivalence to the original six-part download remains unproven.

The installer is named `mibdemo.exe`. The internal executable is `MIB.EXE`, 419,840 bytes, with fixed file version 1.0.0.26, a PE timestamp of 1997-10-07 04:58:02 UTC and entry point 0x00443C60. It imports 83 RWL21 ordinals. The two inspected RenderWare DLLs match both retail editions by SHA-256. Seven compiled data files report 1.00.26. The plainclothes player file `AGENTJNY.BIN` still reports **1.00.22**.

We read the ZIP directory and selected members by byte range, checked member CRCs and recorded [individual SHA-256 values](../data/demo.json). The readme identifies a SouthPeak demo. We did not verify a whole-installer checksum, install or execute the demo, or observe its ending. The Windows retail host's `--demo` mode is a separate test. The offsets and names above establish a static correspondence. They do not establish a byte-for-byte recompilation of the surviving script.

## Reproduce the comparison

Supply the local self-extracting ZIP as `DEMO`, or put the eleven named files from the manifest in one flat directory. The verifier reads only those members. It checks their sizes and digests before calling the native probe. No installer execution or extraction is needed.

```sh
python3 -B tools/verify.py --probe "$PROBE" --root "$IT" --sources "$IT" --demo "$DEMO" --json
python3 -B tools/verify.py --probe "$PROBE" --root "$EN" --sources "$IT" --demo "$DEMO" --json
```

Omit `--sources` to compare the compiled data alone. The verifier checks the level graph, teaser filename interval, data revisions, standalone IDs, the two DLLs and, when supplied, the source comment and shot file. For the image comparison, include the twelfth input `DEMO1.BMP` in the demo folder or use the same installer. Keep the retail `Art/Common` tree intact. The verifier checks both file digests and sends the two BMPs to the C reader over standard input. It compares the full result to the [pinned table](../data/demo.json).

```sh
python3 -B tools/verify.py --probe "$PROBE" --root "$IT" --demo "$DEMO" --teasers --json
python3 -B tools/verify.py --probe "$PROBE" --root "$EN" --demo "$DEMO" --teasers --json
```

The optional `openmib-probe --bitmaps` mode consumes two consecutive complete BMP files, with the first file's length delimiting the second. It accepts the classic 40-byte information header and a full 256-color table. No image, audio, script text or executable is distributed here.
