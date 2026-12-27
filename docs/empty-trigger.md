# When the pistol is empty

**A short press with zero rounds reaches the player twice and the firing routine zero times.** After loading an empty slot, the press and no-press controls produced identical saves and identical sampled frames. The sound mixer differed. Tracing the call to the weapon's sound object explains why an ammunition counter alone misses a real input response.

This opt-in Linux experiment extends the [pistol action](weapon-use.md) on main after [v0.1.0](https://github.com/CodaLilitari/OpenMIB/releases/tag/v0.1.0). Use the `triggers` link only for a synchronized comparison. The ordinary Windows and Linux players retain the original attack decision.

## What the actor does

The [portable functions](../src/inventory.c) model the available count and the empty branch. An unlimited weapon reports its maximum. Otherwise it reports the stored count, even above the maximum. A missing weapon also reads as zero, but the actor takes a separate unarmed path. The empty branch requires an equipped weapon, the actor's `0x02` bit and zero available rounds.

The [test adapter](../tools/empty_trigger.c) substitutes only the observed player and finite starting pistol with zero rounds, the measured flags, callback, settings, effect identity and sound method. It checks the stack and distinct guest regions. The shadow build predicts this case and runs the entire reference routine. The native build takes the outer branch in C and calls three existing guest routines in order.

1. Invoke the sound method on the equipped weapon's second sound object.
2. Request a player state change with arguments 32 and 0. The state change replaces the callback.
3. Read and invoke the **new** callback, then read the current animation again. Record its frame, clear the `0x02` bit and set `0x04`.

A [synthetic test](../tests/empty_trigger.c) changes the animation pointer and an unrelated flag during the callback. A cached pointer would read frame 55 instead of 92. On the observed retail route the final frame was 4.

| PC 1.00 | Available count | Player attack | Sound method | State change | Callback before → after |
| --- | --- | --- | --- | --- | --- |
| UK English | `0042C4B0` | `0042CF50` | `00402870` | `0043A8D0` | `0040FBD0` → `0040FCC0` |
| Italian | `0042C4A0` | `0042CF40` | `00402870` | `0043A8C0` | `0040FBD0` → `0040FCC0` |

## Which sound did it request?

The [standalone pistol and the first New York weapon](weapon-settings.md#firing-and-empty-sounds) have identical firing and empty filename fields. The two fields differ from one another. The [runner](../tools/compare_action.py) requires the same 13-byte values for all ten New York weapons in each save. At the sound call, the adapter checks the receiver at weapon offset 5172 and fingerprints 13 bytes at offset 60 within that object. On all 42 calls per edition, that fingerprint matched the second slot. The mixer changed in the short press control even though the paired saves and captures did not.

The comparison uses the full field bytes for file-to-file checks and a 64-bit FNV-1a fingerprint for the live object. It does not extract the sample, prove the output waveform or count audible clicks.

## Controlled results

Each row below is per edition and per mode. The [comparison](../tools/compare_weapon.py) checks individual 50 µs test-clock ticks, the last live shot, the split between presses, ordered calls and a fingerprint of registers, lazy flags, stack and selected object fields at each boundary. All 42 empty responses matched, with zero excluded empty attempts and zero postcondition mismatches.

| Input | Empty checks | First tick | Last tick |
| --- | ---: | ---: | ---: |
| Keep holding after shot 20 | 34 | 732151 | 771091 |
| Release and press again on that route | 6 | 788791 | 794691 |
| Load the empty slot and press once | 2 | 219131 | 220311 |
| Load the same slot with no press | 0 | — | — |

The other 66 attack calls on these routes stayed with the reference. They included the 22 [weapon activations](weapon-use.md) covered by a separate adapter. The [settings writer](weapon-writes.md) was enabled throughout. Each edition matched the earlier build without the empty branch on 83 New York captures and 21 slot comparisons across 13 process pairs. The 32 captures on the Arctic and level routes also matched between modes.

The [linked count test](../tests/linked_weapon.c) compares 192 synthetic weapon states and one unarmed case against the original count routine in each edition. Its separate activation comparison still covers 192 states. Synthetic extremes do not establish which states a player can reach. These runs used simulated sound and video devices. Real-time cadence and speaker output remain untested here.

The [separate media comparison](media.md#holding-the-trigger-with-different-sound-settings) covers full-scale output and exchanges these saves between original and enhanced settings.

## Repeat the check

Set the [reference paths](reference.md) and use a fresh directory for each edition. Keep all outputs outside the checkout.

```bash
set -eu
out=$(mktemp -d)
bash "$OM/tools/link_reference.sh" "$edition" shadow "$OBJ" "$PCRECOMP" "$out/count" check-use
"$out/count"
for mode in shadow native; do
  bash "$OM/tools/link_reference.sh" "$edition" "fixed-sync-$mode" \
    "$OBJ" "$PCRECOMP" "$out/$mode" triggers
done
python3 -B "$OM/tools/compare_weapon.py" --game-dir "$GAME" --probe "$PROBE" \
  --shadow-bin "$out/shadow" --native-bin "$out/native" \
  --load-script "$SCRIPTS/saveload_load.script" --out "$out/actions" \
  --require-writes --require-triggers > "$out/result.json"
python3 -B "$OM/tools/compare_weapon.py" --game-dir "$GAME" --probe "$PROBE" \
  --out "$out/actions" --recheck --require-writes --require-triggers > "$out/recheck.json"
```

The [read-only hook](testing.md) `check_actions` can verify the same evidence. Old action runs report `null` for empty checks. Zero means a hook was present and observed no empty calls in that phase. The rechecker rejects a mixture of instrumented and uninstrumented phases.
