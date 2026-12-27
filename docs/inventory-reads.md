# Native icon and weapon transfers

The [Windows hybrid](setup.md) and optional Linux x86-64 build use OpenMIB's C11 readers for two groups of calls to the PC stream routine at `0x00411BA0`. It also uses the earlier [buffered copy](native-reads.md) at `0x004031A0` for other eligible reads. The reference still runs the enclosing objects, handles input and writes saves. The separate [pistol test](new-york.md) follows the first ammunition field through an action, save and load.

## What qualifies

* During a measured `Sprite2D` read, the adapter takes six fields from [the 37-byte body](file-walk.md#what-reached-the-icon-objects). It leaves the first four bytes alone. It reads the 13-byte name and the five words at offsets 17 through 33.
* During a `Weapon` read, the first nested `Item` must have the same owner, stream and file position. The next eight calls read [54 bytes of settings](weapon-settings.md). The two single-byte transfers must use the same temporary. Sound records and the second item fall outside that group.
* In both cases the observer checks the receiver, destination, sequence, width and file offset. The adapter normally needs a complete contiguous record, including the preceding fields. It checks both the descriptor limit and the most recent actual fill. The guest stack, destination, stream, descriptor and input must occupy disjoint ranges. Short fills, unfamiliar state and overlaps fall back to the reference. There is one narrowly checked exception to the contiguous-record rule.

During a [campaign reload](campaign.md#why-the-uk-count-differs), a 13-byte name can straddle two fills. The reference still handles that name. If both fragments match the destination, the new fill starts at the recorded boundary, the cursor is immediately after the suffix, and the five subsequent words fit, those five transfers qualify again. Each checks the suffix and remaining bounds. A change in any of these observations returns control to the reference.

The adapter asks the portable reader for a value before it changes guest state. It never treats a compiler's C struct layout as the file format. The shadow build predicts the field and runs the original call. The native build installs the field and returns directly. Both check the bytes, descriptor cursor, stream contents, arguments, general registers, flag operands and ten observed scratch words below the entry stack pointer. The enclosing observer also checks persistence of values when the reader returns. The comparison covers these observations only.

## Reproduce the comparison

Use the [reference setup](reference.md) and the [synchronized replay inputs](replay-audio.md#repeat-with-local-files). Set `edition` to `it` or `en`. Use separate matching objects, game files and scripts for each run.

```bash
set -eu
out=$(mktemp -d)
for mode in shadow native; do
  bash "$OM/tools/link_reference.sh" "$edition" "fixed-sync-$mode" \
    "$OBJ" "$PCRECOMP" "$out/$mode" inventory
done
python3 -B "$OM/tools/compare_replay.py" --game-dir "$GAME" --probe "$PROBE" \
  --shadow-bin "$out/shadow" --native-bin "$out/native" --scripts "$SCRIPTS" \
  --out "$out/replay" --require-typed --require-sync --save-controls > "$out/result.json"
```

For the optional [media build](media.md), add `--inventory` to each `link_media.py --compare` command. For ordinary play use `link_media.py` with `--inventory` and omit `--compare`. This experimental build keeps the normal clock, audio callback and input. Only the three inventory object readers, stream and buffer paths need the extra hooks during play. Use a fresh save directory. Omit `--inventory` to leave all these reads to the reference.

The replay tool and the read-only `check_replay` hook accept `--require-typed`. This requires inventory fingerprints, icon and weapon assignments and both adapter summaries in every phase. The check rejects mixed modes, nonzero fallback or mismatch counts, missing or duplicate summaries and totals inconsistent with the actual assignments. Older replay logs still work without this flag.

## Results per edition

Each Italian and UK English run gave the same counts. One phase includes one save or one reload. Additional controls use fresh overlays and are excluded from these totals.

| Phase | Icon fields | Weapon fields | Inner calls skipped | Bytes handled directly |
| --- | ---: | ---: | ---: | ---: |
| First route | 720 | 296 | 1,016 | 5,958 |
| Second route | 648 | 280 | 928 | 5,454 |
| Save | 372 | 104 | 476 | 2,748 |
| Reload | 180 | 16 | 196 | 1,098 |
| Total | 1,920 | 696 | 2,616 | 15,258 |

The reference makes one inner buffer call per field. Shadow therefore recorded 2,250,362 inner calls and 36,694,660 bytes. Native recorded 2,247,746 calls and 36,679,402 bytes. The raw figures remain in `copy.calls` and `copy.bytes`. The `copy.inventory` object records the typed work. Only the native side adds it back into `copy.transfers` for the comparison.

All four phases ran with zero fallback and zero mismatches in both modes. A second pair of builds with the 48 kHz SoXR bank, seven test artwork entries and the detail filter also matched for each edition. In a separate ordinary-clock check, each language reached New York on virtual X11 with sound sent to a dummy device. Each recorded 240 icon fields and 120 weapon fields with no fallback or mismatch. That check limited startup movies to three seconds. All 32 paired frames per edition matched. The same builds also matched the earlier buffer-only runs on frames, logged inputs, file and object observations, synchronized timer, mixed PCM and save hashes. The [482,345-byte saves](replay-audio.md) passed exchanges and same-input controls. Raw clock polling counts can vary even with matching timer ticks.

Synthetic tests use an unaligned guest fixture, deliberately perturb eight kinds of postcondition, and send eighteen ineligible requests to the original routine in each mode. Additional checks reject altered field totals and incomplete or mixed receipts. Local measurements and game data stay outside the repository.
