# Comparing a complete campaign

On 27 December 2026, the UK and Italian retail campaigns reached the ending with three Linux x86-64 builds each. Every comparison used the same edition's files, from New Game through the final duel. Each of the six runs earned its own 32 saves and reloaded them in new processes. None loaded another run's saves or selected a level directly.

| Build | What runs |
| --- | --- |
| Reference | [Vespera's mib-recomp with Coda's optional campaign controls](https://github.com/CodaLilitari/mib-recomp/blob/main/docs/campaign.md) |
| Shadow | OpenMIB predicts the buffered copies and typed icon and weapon reads. The reference performs them. |
| Native reads | OpenMIB performs eligible calls. The remaining game runs in the recompiled reference. |

**All 222 sampled frame hashes, 32 save hashes, state observations, timing and ending checks matched within each edition.** The player finished with 11 health in each run. The route required the ending request and return to the title before selecting Credits separately. The Italian opponent turned 39 updates later in the final exchange. The runner waits for that turn, with a limit of 240 updates.

| Observed in the native reads build | UK | Italy |
| --- | ---: | ---: |
| Game updates | 52,575 | 52,614 |
| Buffered copies | 11,149,128 | 11,149,270 |
| Bytes copied by those calls | 239,343,204 | 239,344,379 |
| Typed icon transfers | 6,863 | 6,864 |
| Typed weapon transfers | 2,808 | 2,808 |
| Bytes transferred by those fields | 56,693 | 56,706 |
| Typed calls left to the reference | 1 | 0 |
| Numeric fields handled after a name refill | 5 | 0 |
| Copy fallbacks, copy mismatches or field mismatches | 0 | 0 |

The HQ checkpoint waits until the shooting range appears. Sampling 12 updates earlier could capture the animated loading screen in the save thumbnail. With the later save, `briefing` made 13 more buffered copies totaling 108 bytes on the Italian disc. A second clean run through `station` repeated those counts in both modes. The transfer profile is tied to this exact route.

## Why the UK count differs

During the reload for `mirror-room`, the 133,120-byte input buffer had **one byte** left at the start of a 13-byte icon name. The earlier comparison delegated that name and the five following numbers. Their final values matched, but all six calls had silently left the native path.

The current [observer](../tools/trace.c) records the prefix before the reference fills the buffer. It verifies the actual file position, cursor, prefix and remaining name bytes against the destination. Only then can the [adapter](../tools/inventory_bridge.c) use the name with the following five complete 32-bit fields. The split name itself still goes through the reference. The checks cover every possible nonempty split in synthetic fixtures. A missing or inconsistent witness disqualifies this path.

Each native field removes one inner copy. The [checker](../tools/check_campaign.py) requires the difference between shadow and native copy counts and bytes to equal the actual field counts and bytes in each section. It rejects unexpected fallbacks, missing native activity, unpaired saves and a changed reference. The checker also verifies a digest of all transfer counters in order for every section in both modes. A change that moves one copy to the next section on both sides would keep the totals and pictures identical, but now fails the check.

## Reproduce on Linux

Follow [the reference build instructions](https://github.com/CodaLilitari/mib-recomp/blob/main/docs/campaign.md#build-the-test-host) with `MIB_CAMPAIGN=1 WITH_FFMPEG=1` using the shell build. The CMake target does not produce the object list used here. Start in this checkout. Point `REF` at the [pinned source](reference.md), `BUILD` at its external `build-linux` directory, and `PCRECOMP` at the pinned toolkit. Use an empty external `OUT` directory per edition, an installed `GAME` directory and the `DISC` directory containing Movies.

```bash
set -eu
edition=en    # use it for the Italian build
mkdir -p "$OUT"
args=(--game-dir "$GAME" --cd-dir "$DISC" --edition "retail-$edition-1.00")
python3 -B "$REF/tools/campaign.py" "${args[@]}" \
  --host "$BUILD/mib-campaign" > "$OUT/reference.json"
for mode in shadow native; do
  bash tools/link_campaign.sh "$edition" "$mode" "$BUILD" "$PCRECOMP" "$OUT/$mode"
  python3 -B "$REF/tools/campaign.py" "${args[@]}" \
    --host "$OUT/$mode" > "$OUT/$mode.json"
done
python3 -B tools/check_campaign.py "$edition" \
  "$OUT/reference.json" "$OUT/shadow.json" "$OUT/native.json"
```

The reference's `tools/check_campaign_mcp.py --full` can also drive a run over stdio. Its full Windows x64 and Linux x64 reports matched for each edition. The bridge builds in the table were tested on Linux. Use the same edition and paths. The [OpenMIB MCP](testing.md) exposes `check_campaign` for saved reports only. Configure the three paths at startup with `--en-campaign` or `--it-campaign` in the order above. No tool accepts a path from a client.

## Checking the normal player

In a separate test on each disc, the ordinary Linux media player with `--inventory` loaded a victory save earned by the reference. It decoded the three intro AVIs, the entire ending (593 UK or 626 Italian frames) and all 1,059 Credits frames. After each movie return, 306,176 menu pixels matched the corresponding reference picture. Only the animated 32 × 32 cursor was excluded from this real-time comparison. The player recorded 144 icon fields and 112 weapon fields per edition in these runs with zero fallbacks and zero mismatches.

To repeat from New Game, follow [the normal-player check](https://github.com/CodaLilitari/mib-recomp/blob/main/docs/campaign.md#check-the-ordinary-player). Set `--host` to the separate reference campaign build, and `--player` to the [regular OpenMIB media player](media.md) for the same edition. Use the unmodified picture, sound and movies. The test earns a new victory save in a temporary directory.

## Limits

The [reference pins](../data/campaign.json) cover compact JSON with sorted keys, including frame and save hashes, and the exact route file. A saved report can be copied. Run the three executables locally to establish their provenance. The additional OpenMIB counters describe only the observed before-and-after states of these transfers. This does not prove all memory, frames, alternative routes, native rendering or standalone gameplay.

The route uses controlled time, dummy devices, the original random generator with a fixed seed and skipped movies. It enters seven campaign level files. Gallery, actual movie decoding, enhanced media and [other native substitutions](weapon-use.md) have separate tests. The released v0.1.0 launcher predates this comparison.
