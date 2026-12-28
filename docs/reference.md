# Comparing native reads with mib-recomp

The portable library runs without an executable. For a fresh optional Linux x86-64 reference build use [mib-recomp da401d2](https://github.com/CodaLilitari/mib-recomp/commit/da401d22994a96a0b50da1287ceddc291597d5af) and [PCRecomp 1e52b91](https://github.com/CodaLilitari/pcrecomp/commit/1e52b912c765e875af082d49f9aef6f91f95cbce). Keep the reference, toolkit, original files, generated objects and outputs in separate external locations. Never mix editions.

## Select the reference

Use a clean, FFmpeg-enabled build and a disposable installation for each edition. The original ID-only comparison used [3963467](https://github.com/CodaLilitari/mib-recomp/tree/3963467152f9a5cbca0f23337156df0b8ec4675f). That earlier revision could reuse cached artifacts across editions. Compare the hash of the root executable against the cached input and the [edition manifest](../data/editions.json) before linking. Check the actual dispatch count and entry point too.

The [new baseline](https://github.com/CodaLilitari/mib-recomp/blob/da401d22994a96a0b50da1287ceddc291597d5af/docs/bringup.md#integration-checkpoint) has nine fewer dispatch entries per edition. The reference still contains all nine addresses inside larger functions. Log checks accept the two measured counts for the correct edition and require its matching startup address. New builds must use the current counts. Historical comparisons used [mib-recomp 17945e3](https://github.com/CodaLilitari/mib-recomp/tree/17945e3c667bf4ae18430f633f257d3b98e6c47c) and [PCRecomp 0498c7f](https://github.com/sp00nznet/pcrecomp/tree/0498c7fa5c2ddfbdca7243185c75f9be851d62bd).

| PC 1.00 | Current entries | Previous entries | Startup | Scene_Read | Shot_Read | CRT_srand |
| --- | ---: | ---: | --- | --- | --- | --- |
| Italian | 8,939 | 8,948 | 0x00445480 | 0x00442D80 | 0x00405D60 | 0x00444850 |
| UK English | 8,932 | 8,941 | 0x00445390 | 0x00442CA0 | 0x00405D60 | 0x00444770 |

Credit for the named functions goes to Vespera's [Italian](https://github.com/CodaLilitari/mib-recomp/blob/17945e3c667bf4ae18430f633f257d3b98e6c47c/symbols/mib-it-1.00.csv) and [English](https://github.com/CodaLilitari/mib-recomp/blob/17945e3c667bf4ae18430f633f257d3b98e6c47c/symbols/mib-en-1.00.csv) maps. The roles of the two additional addresses 0x00411BA0 and 0x004031A0 are observations from this comparison. The optional adapter assumes the same little-endian guest layout, calling convention and mapped guest memory. Keep the demo outside these address maps.

## Run an observer

Use absolute paths. `OM` is this checkout, `OBJ` the selected reference's `build-linux/obj`, `PCRECOMP` the pinned toolkit root and `GAME` a disposable installation. `PROBE` points to the CMake-built probe. `SCRIPTS` is a finished smoke suite directory with the reference's generated scripts. Set `edition` to `it` or `en`. The link helper uses GCC, pkg-config, SDL2, SDL2_ttf and the same FFmpeg libraries as the reference.

```bash
set -eu
out=$(mktemp -d)
bash "$OM/tools/link_reference.sh" "$edition" observe "$OBJ" "$PCRECOMP" "$out/observe"
export SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy
for part in part1 part2; do
  mkdir "$out/$part-saves" "$out/$part-caps"
  timeout 110 "$out/observe" --game-dir "$GAME" --skip-movies --headless \
    --save-dir "$out/$part-saves" --capture-dir "$out/$part-caps" --lang en \
    --script "$SCRIPTS/$part.script" --max-sec 95 > "$out/$part.trace" 2>&1
done
python3 -B "$OM/tools/verify.py" --root "$GAME" --probe "$PROBE" \
  --traces "$out/part1.trace" "$out/part2.trace" --require-fields
```

## What the observer measures

The [observer](../tools/trace.c) delegates every call. At `Numbered_Read` (0x004114E0) on the same receiver, the stream argument is at ESP + 4. The descriptor at stream + 0x12C gives a base and cursor. The latest matching POSIX read gives the position after the fill and the number of bytes actually supplied. Subtract the latter and add the cursor displacement to recover the file position before consuming the ID. A missing fill is a failed observation.

The assigned ID comes from receiver + 0x10. In `Shot_Read`, calls through 0x00411BA0 assign the parent at +0x1C, flags at +0x18 and ten camera words at +0x10C through +0x130. The wrapper checks widths, actual values and cursor movement. It tracks the one-byte marker after the camera and the cursor on return. The field observer skips unrelated destinations. For nested positions, append `ranges` as the sixth argument to `link_reference.sh` and pass `--require-ranges` to `verify.py`. The [nine shot reader wrappers](shot-layout.md) collect stream positions around calls on the same shot. Three [scene reader wrappers](scene-layout.md) cover entry positions, common lights and conical lights. Use `--require-scenes` to check those twelve and scene returns. These records complete from the inside out.

For the [first part of each scene](scene-objects.md), use the final link argument `prefixes` in place of `ranges` and pass `--require-prefixes` to the verifier. This adds 14 wrappers from the same edition maps. Script and SoundStatic also serve both contexts. The observer emits `prefix-range` only during a scene outside a nested shot. Even a single such line requires the complete prefix sequence in both logs. The verifier also reports the ordered agent file reads independently of the level sequence.

For the [file walk](file-walk.md), append `files` as the sixth argument and use `--require-files` in the verification command. This includes the earlier wrappers and adds ten for the manager, level and related records. Compare each file's header and reader sequence across the two routes. The verifier distinguishes a stored record boundary from a separately observed call. Equal layouts can leave several possible inventory filenames.

Use `--require-inventory` in place of `--require-files` to reject older traces lacking the inventory fingerprints. With `files` selected, the observer measures the first 128 payload bytes of weapon and item reads on route 1. The [inventory comparison](file-walk.md#which-inventory-files-did-the-reference-read) requires the complete sequence.

Use `--require-icons` for the current `files` observer. This includes the inventory check and verifies the [assigned name fingerprint, dimensions, flag and coordinates](file-walk.md#what-reached-the-icon-objects) at each `Sprite2D` return. The observer runs the original reader. The optional native substitution remains confined to the buffered copy.

To compare the two buffered-copy modes with fixed input and audio scheduling, see [the replay procedure](replay-audio.md). That experiment uses the same `files` argument and a separate build directory.

| New York example | File position, both retail editions |
| --- | ---: |
| Scene ID 109 | 101239 |
| Shot ID 1091 | 101486 |
| Parent 109 | 101490 |
| Flags 1 | 101494 |
| After prefix | 101498 |
| Camera | 110337 |
| After marker | 110378 |

Embedded IDs start one byte past the tag reported in the index. Standalone 9000, 9800 and 9805 start at byte 128. The two routes record 145 and 170 level IDs including a second pass through New York. This gives 91 scenes + 193 shots + 31 repeated IDs = 315 per edition. There are six more standalone startup reads. Shot field totals are 102 and 116 including the startup reads.

The strict verifier requires the expected edition, start click, three startup records, ordered level and reader sequences, field values, positions and a normal stop. It rejects missing values, swapped records, one-bit camera differences, inconsistent ends, bad copy summaries and watchdog exits. Omitting `--require-fields` allows legacy ID-only observations. Any body, range or copy receipt triggers the full field check, including the exact shot return position calculated by the native walker. If either log contains ranges, both routes must provide all of them. Use `--require-ranges` to reject a pair containing no nested shot ranges. Earlier traces with only nested shot ranges still work. A pair containing any scene range or return requires both routes to match every scene measurement. See the [native experiment](native-reads.md) for the two later test modes.
