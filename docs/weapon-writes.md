# Writing saved weapon settings

**The Linux comparison build can now write all eight fields of a weapon settings record.** This experiment is confined to the `writes` and [`triggers`](empty-trigger.md) links and fresh, private test saves. The Windows installer, ordinary Linux player and [v0.1.0 release](https://github.com/CodaLilitari/OpenMIB/releases/tag/v0.1.0) continue to use the reference save writer.

## Scope of the substitution

[The adapter](../tools/weapon_store.c) recognizes calls to `00411CD0` from the weapon serializer at `0042FC70` in UK English or `0042FC60` in Italian. It checks the receiver, stream, owner, buffer descriptor, stack, field addresses, widths and sequence. The verified file layout has a 128-byte header followed by fills of 133,120 bytes. For a settings block at file offset `p`, the first field has buffer offset `(p - 128) % 133120`.

The [standalone writer](../src/inventory.c) encodes a complete 54-byte block from the live weapon. The PC serializer presents eight fields of 4, 4, 4, 1, 1, 4, 4 and 32 bytes. The two bytes use a shared stack temporary. Before applying a transfer, the adapter checks that the argument matches the encoded field and that preceding bytes in the buffer still match.

The shadow build runs the reference transfer. The native build uses the encoded value, moves the descriptor cursor and returns to the caller. Each checks the stored data, source, descriptor bounds, stream, stack, registers and flags after the transfer. The host retains the file handle, surrounding objects, other fields and disk operations. The adapter delegates a split block before its first byte. It also delegates unfamiliar state and overlapping ranges.

The [rechecker](../tools/store_evidence.py) requires the expected slot, one receipt per complete record in file order and all eight calls per receipt. It compares the buffer offset, ammunition and a 64-bit FNV-1a fingerprint with the actual settings bytes in the final save. The existing comparison independently checks the full slot's SHA-256 and reloads the slot in another process. A match on a few fields cannot waive a whole-file difference.

## Results per edition and mode

| Route | Saves written | Records | Fields | Settings bytes | Capture pairs per edition |
| --- | ---: | ---: | ---: | ---: | ---: |
| [New York](weapon-use.md) | 7 | 70 | 560 | 3,780 | 83 |
| [Arctic plus two level routes](replay-audio.md) | 1 | 2 | 16 | 108 | 32 |
| **Total** | **8** | **72** | **576** | **3,888** | **115** |

Both editions matched with zero delegated settings writes and zero postcondition mismatches. New York's 19- and 18-round saves each occupied 528,751 bytes. The depleted saves occupied 528,643. The Arctic save occupied 482,345. The hashes linked above still apply. Changing how the weapon settings were written left the complete saves, captured images and corresponding mixer output identical between the two modes. Direct file comparisons with earlier builds retaining the original writer also matched all 115 primary images per edition and the corresponding slots.

The [mock guest](../tests/weapon_store.c) covers the exact end of a fill, a one-byte shortfall, disjointness, bad arguments, late source changes, interrupted sequences and deliberately perturbed postconditions. Separately, each edition's real second-shot evidence rejected eleven in-memory changes or missing checks. These included an altered settings byte, shifted cursor, wrong slot, missing and extra records, fallback, changed effect order and a one-tick timing difference.

## Repeat the experiment

Use the paths from [the reference instructions](reference.md). Set `SCRIPTS` to the smoke directory for the selected edition. Use only the matching local objects and a new output directory. The commands use the Linux fixed clock and do not use your play saves.

```bash
set -eu
out=$(mktemp -d)
for mode in shadow native; do
  bash "$OM/tools/link_reference.sh" "$edition" "fixed-sync-$mode" \
    "$OBJ" "$PCRECOMP" "$out/$mode" writes
done
common=(--game-dir "$GAME" --probe "$PROBE" --shadow-bin "$out/shadow"
        --native-bin "$out/native" --require-writes)
python3 -B "$OM/tools/compare_weapon.py" "${common[@]}" \
  --load-script "$SCRIPTS/saveload_load.script" --out "$out/actions" > "$out/actions.json"
python3 -B "$OM/tools/compare_replay.py" "${common[@]}" --scripts "$SCRIPTS" \
  --out "$out/replay" --require-typed --require-sync --save-controls > "$out/replay.json"
```

To recheck without launching a game, use `compare_weapon.py --recheck` with `--game-dir`, `--probe`, `--require-writes` and `--out "$out/actions"`. The [read-only testing tools](testing.md) can recheck both sets of evidence, including via MCP. Keep all captures, game logs, generated hosts and saves local.
