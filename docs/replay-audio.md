# Why two matching screen sequences produced different saves

The [first fixed-clock test](native-reads.md) produced matching captures and saves. Adding [file observations](file-walk.md) and repeating the same inputs exposed an intermittent difference in the Italian edition. All **32 capture pairs matched**. The shadow save had 482,463 bytes and the native save had 482,465. The stricter test failed. Keep this result alongside the later repeats.

## What varied

The first difference was byte 109,807, counting from zero. It was the first count in `SoundMgr`, five versus six. The extra record was two bytes, `1f 00`. Everything before the manager and after its respective ends matched. The counts for the other two lists were two and one. UK English matched in this pair of runs.

Four more Italian save runs, in shadow, native, native, shadow order, wrote 482,353, 482,463, 482,463 and 482,406 bytes. The same executable could produce different saves. In all six, only the counted sound state varied. Loading the two different originals into opposite builds also changed subsequent stream offsets and buffered-copy totals. For each original we then gave **both** builds exactly that input. The read sequences, copy totals and four reload frames agreed for each input. These controls isolate the effect of the input on reload. They do not excuse the original save failure.

### What the reader checks

`openmib-probe --walk FILE` accepts the observed 1.00 Save Game envelope. It skips the ten-byte title and 76,800 opaque bytes without printing them. The saved `Game` return spans from 76,938 to EOF. In the compiled level the corresponding start is 128. [The save checker](../tools/save_evidence.py) independently checks the three count words and record tags inside the measured `SoundMgr` interval.

| In order | Count | Bytes per record | Observed prefix |
| --- | --- | ---: | --- |
| First list | Little-endian u32 | 2 empty or 108 populated | `1f 00` or `1f 01` |
| Second list | Little-endian u32 | 55 | `1d` |
| Third list | Little-endian u32 | 55 | `1d` |

All three counts are zero in the compiled levels. For the reload test use the script's Arctic save, shot 1211. The reference opens the slot twice for previews before the full read. At the full read the checker matches 199 file ranges outside the scene and shot readers, 15 scene returns, 503 object ranges and 199 transform and light ranges. Including three standalone startup shots, it checks 46 shot bodies and 1,611 nested shot ranges. The 61 earlier file ranges are checked separately. The [New York test](new-york.md) adds a populated slot and a second measured save path. OpenMIB has no independent save writer.

## Timing controls

1. **Drive the mixer from the fixed clock.** In `fixed-mix-shadow` and `fixed-mix-native`, the [test adapter](../tools/replay_audio.c) keeps SDL's dummy device paused. It calls the reference's own output callback once per 1,024 stereo frames at 44,100 Hz and discards the samples. Each Italian save ran 1,348 blocks over 626,111 counted ticks. Four trials still produced three different count triples, (3,1,1), (3,2,1), (1,0,1) and (3,2,1). Two further instrumented runs of the same shadow host counted 39 and 38 multimedia callbacks by the time it saved the sound state.
2. **Drive the observed periodic callback as well.** In `fixed-sync-shadow` and `fixed-sync-native`, the [timer adapter](../tools/replay_timer.c) also schedules the one observed 250 ms periodic WinMM request on the main thread. The first clock read after each start sets the epoch. The host calls the reference's guest function at 0x0041E9A0 (Italian) or 0x0041E990 (English). Clock reads during that callback cannot advance the schedule. The startup timer test still exercises the callback. Unsupported configurations fail. Four more Italian saves agreed byte for byte. Each had five timer starts, 139 callbacks and counts (1,0,1).

3. **Use the same clock for DirectSound cursor interpolation.** A [New York save difference](new-york.md#one-byte-the-clocks-missed) persisted after the first two controls. New `fixed-sync` builds use GNU objcopy on a temporary DirectSound object so its two SDL performance calls sample the existing test time. The output includes `[openmib-cursor]`. Total counter samples must equal mixer blocks plus cursor queries. Screen pacing keeps real time.

These experiments are opt-in Linux test links. They leave the installed reference, guest files and ordinary-speed builds alone. Thread ordering and callback delivery here are experimental choices. This is a repeatability check for sampled images, cursor movements and saved state. It says nothing about audible output.

### Checking the mix

Newly linked fixed-sync binaries also record the maximum absolute sample, the full-scale sample count and a 64-bit ordered fingerprint of each PCM sequence after mixing. The observer writes counts and fingerprints only. Audio callback counts alone cannot detect two different waveforms at the same rate. The [optional media hosts](media.md#check-the-integration) report the selected rate and asset use at the end of each run. Compare like settings within each pair. Changing from 44.1 to 48 kHz changes sample values and counts by design.

## Repeat with local files

Use the [reference build and paths](reference.md), including the four input scripts from its smoke suite. Start a separate output directory for each edition and repeat. The [comparison](../tools/compare_replay.py) pins the scripts, uses a 50 microsecond step and seed 1, skips movies and supplies isolated save and capture directories.

```bash
set -eu
out=$(mktemp -d)
for mode in shadow native; do
  bash "$OM/tools/link_reference.sh" "$edition" "fixed-sync-$mode" \
    "$OBJ" "$PCRECOMP" "$out/$mode" files
done
python3 -B "$OM/tools/compare_replay.py" --game-dir "$GAME" --probe "$PROBE" \
  --shadow-bin "$out/shadow" --native-bin "$out/native" --scripts "$SCRIPTS" \
  --out "$out/replay" --require-icons --require-sync --save-controls > "$out/result.json"
```

Use `fixed-mix-$mode` with `--require-mixer` instead of `--require-sync` for the mixer-only control. Use `fixed-$mode` without either timing requirement for the original clock experiment. Keep `files`, `--require-icons` and `--save-controls` for the same file measurements. To recheck completed directories without relaunching either binary see [local testing](testing.md).

## Synchronized results

Five full comparisons per edition with separately linked hosts gave **32/32 matching capture pairs** each time. The fourth pair included the additional [inventory fingerprints](file-walk.md#which-inventory-files-did-the-reference-read) and reproduced the earlier image and save digests. The fifth verified [icon assignments](file-walk.md#what-reached-the-icon-objects) across all four phases and reproduced those digests again. Each host also loaded each save in a fresh directory, with four additional image pairs per input. The checker requires the repeated run with the original input and host to reproduce that cross-load, even if the two controls agree with each other. The ordered inputs, reader observations, buffered totals, counted ticks, mixer blocks, callback counts and callback order fingerprints agreed in each pair. Each save was 482,345 bytes. The digests below are for the entire file, without masking sound data.

| Edition | SHA-256 in both modes and repeats |
| --- | --- |
| Italian | `927b57400a7e086f3d2b08c2128c26c131f6a2ebebbad55d495724458b71dd3f` |
| UK English | `3224825ad9ded3b281ac3ba9fec500bb68cca7d3b22b748226aedf11c3f8395a` |

These are **within-edition** comparisons. We did not swap languages. The auxiliary clock sample counts and order fingerprints sometimes varied. In the fifth UK save phase the shadow build recorded 4,267,576 samples and the native build 4,267,577. Both recorded 626,111 ticks. The report exposes that difference as `same_clock_diagnostics` separately from `output_match`. A single changed save byte, missing capture, changed input sequence or unequal reader totals still fails the output comparison. This test cannot establish identical behavior at unobserved times or in other levels.
