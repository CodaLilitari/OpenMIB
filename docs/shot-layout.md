# Following a shot through the file

The first OpenMIB camera test searched the bytes between two index entries for a likely camera. It had a useful weakness. A second plausible camera anywhere in that interval made the test fail. We kept that test and wrote a reader that follows the records from the other direction.

```sh
"$PROBE" --layout "$IT/Data/NEWYORK.mib"
"$PROBE" --details "$IT/Data/NEWYORK.mib"
```

The [portable walker](../src/layout.c) starts at a shot ID. It advances by counts, tags and record sizes. It checks the camera only at the position it reaches and returns the byte just past the shot, including an optional trailing structure. The [old search](../src/shot.c) runs separately in the verifier. Both modes use the same camera value checks. The outer [level index](format.md#level-index) still discovers scene and shot candidates by scanning.

## Where 8,839 bytes went

In both New York retail files the first shot ID, 1091, starts at 101486. The camera begins at 110337. File offsets are zero-based. Ends are exclusive.

| Section | Start | End | Bytes |
| --- | ---: | ---: | ---: |
| ID, parent and flags | 101486 | 101498 | 12 |
| Entry script, one command | 101498 | 101591 | 93 |
| Empty exit script | 101591 | 101631 | 40 |
| Count and 14 tagged triggers | 101631 | 106911 | 5,280 |
| First list, one object | 106911 | 107238 | 327 |
| Second list, eight objects | 107238 | 110337 | 3,099 |
| Camera and marker | 110337 | 110378 | 41 |

The five rows between the prefix and the camera add up to **8,839**. This shot contains 22 scripts in total. The other 20 are inside triggers or animation frames. The shot returns at 110378, exactly 8,892 bytes after its ID.

## What the two retail readers did

We used Vespera's symbols to observe nine reader functions in each PC executable. For every call within a shot the observer recorded the stream position on entry and return. A child completes before its parent. We required the C walker's ordered sequence of (type, start, end) to match exactly. No original functions or game files are part of the portable library.

| Record | 193 level shots | Three standalone shots |
| --- | ---: | ---: |
| Script | 2,264 | 23 |
| Trigger | 1,619 | 0 |
| Object2D | 680 | 22 |
| Cel2D | 1,290 | 18 |
| Anim2D | 1,159 | 58 |
| Brain | 11 | 2 |
| Control | 33 | 17 |
| TextBox | 1 | 0 |
| SoundStatic | 21 | 4 |
| **Total** | **7,078** | **144** |

The totals above count each file once per edition. The two runs per edition also load New York a second time and read the standalone files twice. The first run yielded 3,771 ranges and the second 4,212. All **7,983** matched per edition, along with 218 exact shot return positions. These were ordinary-speed Linux runs with the native buffered read enabled. They retained the clean transfer counts reported in [the comparison](native-reads.md). Both saved log pairs also verified on Windows.

The walker delimits 6,387 commands and 2,398 frames across the 193 level shots. These two counts come from the native framing rules. Their enclosing scripts and animations received independent runtime measurements. We measured these reader calls only on retail. The [October demo playback](demo.md#what-happened-by-the-van) recorded a file lookup and screenshots.

## Framing rules observed so far

All counts are four-byte little-endian integers. A range omits a leading class tag. A command includes its four-byte opcode. `--layout` includes the fields from `--details`, the exit script start, trigger list start, both object list starts, shot end and the ordered `ranges` array. Individual ranges use the form `["Script",101498,101591]`.

* Two scripts follow the prefix. Each has a 32-byte name slot, a word observed as one and a command count. Commands have fixed payload widths or carry a prefix expression. Nested expressions use tags to select fixed-width leaves or subexpressions. The reader caps recursion at 32. It only measures lengths and never evaluates commands.
* Each trigger starts with tag 0x22. After 136 bytes, a count gives the number of pairs of 48 bytes and one variable script. A 12-byte suffix follows the pairs. A trigger with zero scripts occupies 152 bytes plus its tag.
* Two counted lists of untagged objects follow. An object has a four-byte field, a list of tagged cels (0x27, 29 bytes), a list of animations (0x26) and five trailing bytes. Each animation has 16 leading bytes, a counted list of frames and five trailing bytes.
* Each frame has tag 0x28, 37 bytes, a one-byte script indicator, a script if set and two trailing bytes. This accounts for the observed animation size of 25 bytes plus 41 per frame plus the embedded script sizes.
* After the [camera](format.md#shot-details), a one-byte marker of one introduces a brain. The observed form contains a leading word, a one-byte indicator, an object, controls with their own tagged objects, an optional text box and a counted list of static sound descriptors. The single observed text box is opaque and fixed at 1,009 bytes in this reader. Other variants remain unmeasured.

A successful walk establishes a boundary under these rules. Skipped fields, identifiers, event conditions, control behavior and expression semantics remain unverified. A level can contain additional data between a shot's end and the next indexed scene. Treating the next tag as the shot end would include that data.

## What the Italian text predicts

The verifier reads uncommented trigger declarations in the 193 linked Italian shot files, keeping point indexes 0 through 3. A later assignment to an index replaces the earlier one. The four triples, packed as twelve little-endian binary32 values, match the 48 bytes at trigger offsets 36–83. In both retail builds **all 1,619 names and all 19,428 coordinates** match in order. Two details matter when repeating the comparison.

* In Arctic `1211.sht`, point zero occurs twice in each of two declarations. Using the last values at lines 149 and 160 matches the binary. Taking the first four lines in each group produces two mismatches.
* In Arctic `1236.sht`, line 43 declares `PICTURE1231`. The compiled shot has zero triggers in both editions. We report the extra declaration explicitly. The text above that line has two unmatched opening braces when # comments are excluded. The original compiler's response to that input remains unknown.

The [demo comparison](demo.md#the-turn-in-shot-1141) checks a commented and active pair separately. It does not assume the demo was built from the entire Italian tree.

## Repeat the live check

Follow the [reference setup](reference.md). Append `ranges` to the link command for a fresh binary. Use its two complete route logs.

```sh
bash "$OM/tools/link_reference.sh" "$edition" native "$OBJ" "$PCRECOMP" "$out/native" ranges
# Run both scripts as in reference.md, using this native binary.
python3 -B "$OM/tools/verify.py" --root "$ROOT" --sources "$IT" --probe "$PROBE" \
  --traces "$out/part1.trace" "$out/part2.trace" --copy-mode native --require-ranges --json
```

The optional [observer](../tools/trace.c) records offsets only. The [link script](../tools/link_reference.sh) lists edition-specific reader addresses. Missing, duplicated, reordered or inconsistent ranges fail. The strict flag also rejects logs with no ranges. The verifier reports a digest over each ordered array of shot ID, ID position, exclusive end and SHA-256 of that byte slice. Hashes allow comparison without publishing data.

The C fixtures check every shortened window of an unaligned synthetic shot. Other tests cover unsupported tags, incomplete scripts, excessive nesting, a second camera pattern after a valid record, malformed range logs and mismatched coordinates. The CLI validates every shot before writing a JSON document.
