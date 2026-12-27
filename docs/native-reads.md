# Replacing one buffered read

This is OpenMIB’s first opt-in native substitution inside the separate retail recompilation. It is a small file I/O routine. The host, game logic and rendering still come from the reference. All comparisons below used the [pinned Linux builds](reference.md) with local copies of the Italian and UK English PC releases. The October demo was examined separately as data.

## What changed

The standalone [C11 stream reader](../src/stream.c) either transfers the full request and advances the cursor or fails without a partial write. It supports overlapping memory for its own callers. The [Linux adapter](../tools/buffer_bridge.c) has a narrower job. At guest address 0x004031A0 it admits only observed, contiguous, non-overlapping copies within the current buffer, with no overlap into the descriptor or stack arguments. It assumes valid mapped guest memory in the pinned reference. An unsupported request delegates to the reference and counts as a fallback.

| Link mode | Behavior |
| --- | --- |
| `observe` | Original readers run. Observe IDs, flags, camera words, marker and stream positions. |
| `shadow` | Predict the transfer into private memory, run the original routine, then compare its results to the prediction. |
| `native` | Use the native transfer for eligible calls and update the guest interface. Check postconditions. |
| `fixed-shadow` and `fixed-native` | Repeat the last two modes with the same test clock and random seed. |

The shadow check covers the destination bytes, descriptor’s base, new cursor and limit, all eight general registers, last function, recorded addition operands, carry and two scratch stack words. The native build checks these postconditions and the copied bytes against the input. Only the shadow run compares a prediction with a live original call. There is no claim about arbitrary guest state or the behavior of unsupported inputs. Linker wrapping measures calls that cross the linked boundary.

Synthetic tests use a 512-byte mock machine with misaligned addresses. They include exact-end and zero-length reads, refusals, overlap, and deliberate corruption of a byte, register, arithmetic operand or stack word. The ordinary library build needs no toolkit headers.

## Ordinary-speed results per edition

| Reference route | Buffered calls | Bytes copied | Shot records checked |
| --- | ---: | ---: | ---: |
| New York, HQ, Arctic, Amazon | 819,258 | 16,351,863 | 102 |
| New York, Gallery, Frales, Undergnd, Temple | 967,680 | 12,556,076 | 116 |
| Total | **1,786,938** | **28,907,939** | **218** |

The table holds separately for both shadow runs and both native runs. Fallbacks and detected mismatches were zero. The observer, shadow and native builds produced identical ordered reader observations on these routes, including repeated New York and the standalone startup shots. A missing receipt, an incomplete transfer count, a fallback, or one detected difference fails verification.

Both native builds also passed all seven checks in the reference smoke suite. The six scripted logs per edition included the two routes, save, reload, the retail host's demo mode and the movie test. Their combined native read count was 2,429,870, covering 39,291,030 bytes.

### Can each host open the other’s save?

Yes, for this fixture. The suite started in New York, visited the Arctic, chose K and wrote slot zero. Each ordinary-speed save was 489,481 bytes. For each edition the stock host loaded the hybrid save and the hybrid loaded the stock save. These were **four same-edition cross-loads**. The save bytes differed between the ordinary-speed runs.

The [cross-load check](../tools/cross_load.py) verifies the creating run's sequence, copies the other host’s save to a fresh overlay, observes a further read after the preview and rejects any other level or save read. It requires captures before and after a logged Up press, at least 100 colors in each, over 1,000 changed pixels and the original save bytes still in place. All four passed. This demonstrates a working reload with visible change. It does not isolate movement from animation or establish compatibility for arbitrary saves.

## Why the first image comparison failed

Wall-clock runs varied, even when the executable was unchanged. Controlling the seed and advancing a test clock at every direct monotonic query helped, but one comparison still matched only 29 of 32 UK captures. Two HQ images and one Arctic image differed by 46, 472 and 175 pixels. Repeating the **same shadow binary** reproduced those three differences. All 17 images in that repeat matched the disputed native run exactly, as did its clock-order diagnostic. This points to sensitivity to timer polling. It cannot identify a single cause.

The [revised test clock](../tools/replay_clock.c) learns the timer site during the multimedia startup check, which still waits for the real callback. After calibration, a main-thread read at that site advances virtual time by 50 microseconds. Other queries see that time without advancing it. The original CRT receives seed 1. The harness checks that seeding occurred once. These test binaries leave the OS clock, shared libraries, audio timer threads and watchdog alone. A separate diagnostic counts and fingerprints direct monotonic calls on the main thread.

**Both editions matched 32 of 32 captured RGB frames**, the saved bytes within each pair, the logged inputs, ordered reader observations, timer ticks and copy totals. The fixed-step saves were 482,463 bytes and cross-loaded in both directions. A second full run reproduced every capture and save digest within each edition. Both comparisons recorded 1,506,051 and 946,051 timer ticks for the two level routes, 626,111 for the save and 242,131 for the reload. Some runs still differed in the order or number of auxiliary clock queries. Audio output, frame submission counts and unsampled frames are outside this comparison. The test establishes neither complete determinism nor a standalone game.

### A later mismatch

A [repeat with file observations](replay-audio.md) matched all 32 Italian images and failed the save comparison. Even the same host produced different lengths. The difference fell entirely within the sound manager. The original result above describes the runs we inspected then. Use the newer synchronized experiment to test repeatability with both the mixer and the periodic callback on the fixed clock.

## Reproduce with local inputs

Use the paths and build versions from the [reference procedure](reference.md). `REF` is the separate recompilation checkout, `STOCK` its executable and `CD` the appropriate local disc root with movies. Use trusted binaries, an external scratch directory, and the matching edition throughout. The smoke scripts run with `--lang en` in both editions. Language selection is independent of the executable fingerprint.

```bash
set -eu
out=$(mktemp -d)
for mode in shadow native fixed-shadow fixed-native; do
  bash "$OM/tools/link_reference.sh" "$edition" "$mode" "$OBJ" "$PCRECOMP" "$out/$mode"
done
for mode in stock native; do
  host="$out/$mode"
  if [ "$mode" = stock ]; then host="$STOCK"; fi
  timeout 250 python3 -B "$REF/tools/smoke_levels.py" --game-dir "$GAME" --cd-dir "$CD" \
    --lang en --bin "$host" --out-dir "$out/$mode-run" --json "$out/$mode-run.json"
done
python3 -B "$OM/tools/verify.py" --probe "$PROBE" --root "$GAME" --copy-mode native \
  --traces "$out/native-run/part1.log" "$out/native-run/part2.log"
python3 -B "$OM/tools/cross_load.py" --game-dir "$GAME" --stock-bin "$STOCK" \
  --native-bin "$out/native" --stock-run "$out/stock-run" --native-run "$out/native-run" \
  --out "$out/cross" > "$out/cross.json"
```

For the shadow comparison, repeat the two-route observer loop with `"$out/shadow"` as host and fresh capture and save directories. Use `--copy-mode shadow` with its two traces. The following [paired run](../tools/compare_replay.py) uses four pinned input scripts from the stock suite. It checks the installed data and output hashes, and records diagnostics separately.

```bash
python3 -B "$OM/tools/compare_replay.py" --game-dir "$GAME" --probe "$PROBE" \
  --shadow-bin "$out/fixed-shadow" --native-bin "$out/fixed-native" \
  --scripts "$out/stock-run" --out "$out/replay" > "$out/replay.json"
```

`output_match` requires all four phase comparisons and the two saved files to agree on the stated outputs. A differing image is listed by name and causes a nonzero exit. `same_clock_diagnostics` additionally checks the count and order fingerprint of all sampled calls. It can be false on an output match. Retain failures alongside successful runs and use same-build controls before attributing a difference to a code change. Keep all reports, game files and generated builds outside Git.
