# The last 558 bytes of scene 114

The demo's New York shot 1149 returns at 281386. Scene 119 begins at 281944. The missing **558 bytes** are part of the surrounding scene. They contain two zero bytes, a four-byte count of eight and eight tagged conical lights of 69 bytes each. The corresponding 558 bytes after shot 1142 in both retail copies are identical. The first light tag in the demo is at 281392.

This is useful when comparing versions. The next scene tag is too late to use as the end of a shot. Including those lights would have assigned scene data to the demo teaser.

## Reading the surrounding records

```sh
"$PROBE" --scenes "$IT/Data/NEWYORK.mib"
"$PROBE" --scenes "$DEMO_FILES/NEWYORK.MIB"
```

The [C11 reader](../src/scene.c) accepts the measured Level files. It uses the [existing index](format.md) to bound its work. All offsets are zero-based and ends are exclusive. This pass skips the data before the entry list. The independent [scene prefix reader](scene-objects.md) walks that part forwards from the scene ID.

1. Work back from the first shot tag. The preceding word counts shots. Require a unique preceding list consisting of a count and that many 21-byte entries. Each carries tag 0x2B and a 20-byte scene transform. The reader considers counts 1 through 128. The measured range was 1 through 6.
2. Start at the first shot tag and [walk the records](shot-layout.md) in sequence. Every subsequent shot must start precisely where its predecessor returned, with the expected ID and parent. `shots_end` is the return position of the last shot.
3. In the scene containing the starting shot, expect a one byte followed by the starting shot ID. Elsewhere expect a zero byte. The next byte is zero in every observed case. File order alone is insufficient. Gallery stores scene 104 first and starts at shot 2011 in scene 201.
4. The word at `light_list` counts lights. Each tag 0x12 precedes a 52-byte light body. Each 0x13 precedes a 68-byte conical light body. The scene ends immediately after its last light, or after the count if empty.
5. Require the next indexed scene tag at that position. After the final scene expect the 26-byte level footer. It stores byte 1, the starting scene ID, byte 0, the starting shot ID and 16 zero bytes.

The probe reports the three measured record kinds in `ranges`, excluding tags. `entry_ids` are the first words of the transforms. They can name scenes outside the level. Their presence alone does not establish a usable route.

## Reconstructing the data from the Italian text

With `--sources`, the [independent Python checker](../tools/scene_evidence.py) predicts the payload of every measured entry and light in both retail editions. The native reader locates the records without the text. It takes no floating-point decisions to determine the record lengths.

| Record | Count per edition | Bytes per body | Total payload |
| --- | ---: | ---: | ---: |
| Scene transform | 171 | 20 | 3,420 |
| Light | 27 | 52 | 1,404 |
| Conical light | 557 | 68 | 37,876 |
| **Total** | **755** | | **42,700** |

An `entrypos` declaration gives an ID, three single-precision coordinates and an angle. For the measured angles, truncating toward zero and subtracting 360 when the resulting integer exceeds 180 reproduces the final signed word. A value of 320 gives −40.

The common light body holds an uppercase name in a 32-byte field, a word of flags, three position coordinates and a scalar. There are two observed text forms. Numeric types 30 and 31 correspond to tags 0x12 and 0x13. Three lights in New York scene 109 use a separate spelling with an explicit on/off setting. The observed on and off values correspond to flags 3 and 1.

The extra 16 bytes of a conical light hold a three-component difference and a signed angle. A direct subtraction of the decimal coordinates in double precision followed by one conversion to binary32 disagrees with **492 of the 554 numeric-form conical records**. Rounding both endpoints to binary32 first, subtracting and storing the result as binary32 matches every one. The same rule also works for the three alternate declarations. The comparison covers all 42,700 payload bytes, with no rendering or evaluation of game events.

## The entry for a missing scene

The [demo](demo.md) and retail releases have seven New York scenes in common. For each of them both counted lists are byte-identical across builds. That covers 11 transforms and 32 conical lights. The shot counts and the records between the lists can differ.

In particular, scene 114 retains entries for **119 and 116**. Scene 116 exists in both retail versions and is absent from the demo index. The Italian script for scene 114 has the matching `entrypos` declarations on lines 35 and 37. This is evidence of a retained entry, with no demonstration that the demo contains a playable scene 116. The missing scene ID is independent of the [trigger change in shot 1141](demo.md#the-turn-in-shot-1141).

## Checking the live reference

Use the [reference instructions](reference.md) with the final `ranges` link argument. Collect the two complete routes in a fresh directory. Then use `--require-scenes` to require the shot comparisons, entry and light reads, and the exact positions at which the scene readers returned.

```sh
python3 -B "$OM/tools/verify.py" --root "$ROOT" --sources "$IT" --probe "$PROBE" \
  --traces "$out/part1.trace" "$out/part2.trace" --copy-mode native --require-scenes --json
```

Each conical light invokes the common light reader on the first 52 bytes before completing the 68-byte body. The observer reports both events in return order. The verifier checks the shorter call and the containing call separately, so an extra call is not counted as a second light.

| Per edition, including the repeated New York load | Route 1 | Route 2 | Total |
| --- | ---: | ---: | ---: |
| Scene returns | 46 | 57 | 103 |
| Transform and light calls, including nested calls | 597 | 861 | 1,458 |
| Shot returns, including standalone reads | 102 | 116 | 218 |
| Nested shot calls | 3,771 | 4,212 | 7,983 |

These tests exercise the Italian and UK Linux reference builds using the native buffered copy. The independent input comparisons also run on Windows. The demo scene comparisons use static data. The separate [October demo playback](demo.md#what-happened-by-the-van) confirmed the picture and the lookup path. It did not record reader offsets.
