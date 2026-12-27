# The second shot

**The starting pistol spent a round after loading a save in another build.** A fresh game began with 20. A short press left 19. The other host loaded that slot, fired once and wrote 18 to the next slot. Loading the second slot in a new process left both files intact. We checked the UK English and Italian PC 1.00 editions separately.

This is an opt-in experiment on main, after [v0.1.0](https://github.com/CodaLilitari/OpenMIB/releases/tag/v0.1.0). It extends the [first-shot comparison](new-york.md). The portable C routine now handles an accepted weapon activation. Vespera's [reference](reference.md) still chooses when to fire, produces the effects, handles impacts and runs the rest of the game.

## What changed

* [om_weapon_use](../src/inventory.c) updates the count and marks a nonempty weapon active. A nonzero unlimited flag preserves the count. With zero rounds the reference returns success only for an unlimited weapon and leaves the active marker alone. This API models the routine after the caller's decision. It does not accept input, choose an animation or clear the marker.
* The [host adapter](../tools/weapon_bridge.c) accepts a call from the measured actor routine with a player, its equipped weapon, a finite count of 1–20, the measured settings and effect identity, and distinct mapped objects. Unrecognized calls go to the PC routine. Matching an internal name alone would confuse the two [pistol declarations](weapon-settings.md).
* The shadow link predicts the state and runs the original. The native link handles the outer call in C and uses the original clump attachment, effect start and effect display calls. Both check the return value, ammunition, active marker, saved registers and stack. They also record the order of the nested calls and a fingerprint of register, flag, stack and selected object state on both sides of each call and at return. This fingerprint samples selected state. It cannot establish full memory equivalence.
* The [probe](../src/probe.c) re-encodes each settings block it walks and checks all 54 bytes against the input. It never opens the input for writing.

| PC edition | Caller | Activation | Attach | Start | Display |
| --- | --- | --- | --- | --- | --- |
| UK English | `0042CF50` | `0042F930` | `00443982` | `00423C60` | `00425870` |
| Italian | `0042CF40` | `0042F920` | `00443A62` | `00423C80` | `00425870` |

## What the comparisons measured

The [runner](../tools/compare_weapon.py) starts fresh processes for each phase. Whenever it loads a save, it uses the opposite mode's output. The controls leave out the Up press and keep the rest of the schedule identical.

| Route | Result in each edition | Capture pairs |
| --- | --- | ---: |
| New game, aim with and without firing, load each first slot | 20 vs 19 | 22 |
| Load the 19-round slot, aim with and without firing, save and reload slot two | 19 vs 18 | 26 |
| Hold the trigger until empty, press again, save | 20 activations and zero remaining | 9 |
| Load the empty slot, aim with and without pressing Up, save and reload slot two | 0 on both routes | 26 |
| **Total per edition** | **13 process pairs, 22 activations per mode** | **83** |

The 83 capture pairs, corresponding whole saves, mixer fingerprints, event clocks, cursor queries, timer callbacks and field observations agreed. Each tested activation produced the same three effects in the same order with matching state fingerprints. There were no delegated activations or postcondition mismatches on these routes. Repeating the comparison in both editions gave the same slot digests. As a third control, linking without any activation hook also matched the 83 captures and 21 slot comparisons per edition. As in the [earlier timing work](replay-audio.md), incidental clock polling varied. The action ticks and final virtual times agreed.

* The first use occurred at tick 214131, then every 25960 ticks through 707371 on the held route. The second press in the fresh reload process reached the routine at tick 220311. Each tick represents 50 µs on the controlled clock. Real-time firing rates can differ.
* The empty press never reached the weapon routine. It still changed the audio. The two empty-load routes made 14 vs 21 cursor queries and produced different PCM fingerprints, identical images and identical saves. A [separate caller comparison](empty-trigger.md) traced both calls after a short empty press and substituted that branch in C.
* The runner checked New York shot 1091, Agent J's complete animation block, 30 icons and all ten settings records. The loaded second slot had two preview opens and one full read. Movement changed 86,578 pixels on the 640×480 capture in every second-slot reload.

| Save | Bytes | SHA-256 |
| --- | ---: | --- |
| UK second shot | 528,751 | `c621e27d7a56c00d84f74b99117592c468ee10a027982b1374fd313bd5faa1d1` |
| Italian second shot | 528,751 | `d7e7513bf2bb181b61001800d405f31231d0e4f7a13578d01aa76cbab1e83d99` |
| UK held to empty | 528,643 | `c98c7374d0465c6c857c85bf54adcf39dc6b9487415cac2bc7d5013dbecccfb0` |
| Italian held to empty | 528,643 | `689a6f1b7835e6ce1bdec0e2675fd42d02426211f90d214769071f38a8fdd296` |

The separate [isolated check](../tests/linked_weapon.c) called each edition's actual translated routine on 192 synthetic states. It varied 12 counts including values above the maximum and the high bit, and four values each for the unlimited and active flags. It compared the result, stack balance, actor and memory outside 32 bytes of stack scratch. The count routine matched the same states and an additional unarmed case. There was no input or effect object. These checks do not show that a player can reach those states.

On the separate enhanced Linux route, both links used 48 kHz sound, 2× texture pages and the Detail filter. Each edition matched all seven first-shot images, all save bytes and the mixer fingerprint. The host recorded 28 audio replacements and 35 page applications. Output peaked at 30,800 with zero full-scale samples.

The separate [settings write experiment](weapon-writes.md) repeats these routes with the eight settings transfers in C. The two experiments share the activation and save checks.

## Reproduce on Linux x86-64

Prepare the [reference paths](reference.md) and the pinned smoke scripts. Use a fresh external directory for each edition.

```bash
set -eu
out=$(mktemp -d)
bash "$OM/tools/link_reference.sh" "$edition" shadow "$OBJ" "$PCRECOMP" "$out/isolated" check-use
"$out/isolated"
for mode in shadow native; do
  bash "$OM/tools/link_reference.sh" "$edition" "fixed-sync-$mode" \
    "$OBJ" "$PCRECOMP" "$out/$mode" actions
done
python3 -B "$OM/tools/compare_weapon.py" --game-dir "$GAME" --probe "$PROBE" \
  --shadow-bin "$out/shadow" --native-bin "$out/native" \
  --load-script "$SCRIPTS/saveload_load.script" --out "$out/run" > "$out/report.json"
python3 -B "$OM/tools/compare_weapon.py" --game-dir "$GAME" --probe "$PROBE" \
  --out "$out/run" --recheck > "$out/rechecked.json"
```

The recheck reads the scripts, logs, captures and saves. It does not run either host. Keep these outputs private. To use the action with the [Linux media player](media.md), add `--actions` to `tools/link_media.py`. It includes the typed inventory reads. Omit the flag to keep the existing player behavior.

## Windows source builds

The [source installer](../tools/first_run.py) accepts `--actions` for `install` or `rebuild`. Test in a separate home with a prepared Windows kit. For example, in PowerShell with `$kit`, `$disc` and a fresh `$testHome` set to absolute paths, run the following from the checkout.

```powershell
& "$kit\python\python.exe" -B tools\first_run.py install --edition en --source $disc --sdk $kit --home $testHome --actions
& "$kit\python\python.exe" -B tools\first_run.py play --edition en --home $testHome
```

Use `it` for Italian. This is a build choice. A normal rebuild omits the experimental action. The setup GUI retains its normal defaults.

Both Windows x64 builds passed the movie and menu check with locally generated sound and texture banks. With the ordinary clock, software rendering and dummy display and sound devices, each edition fired once, saved 19, loaded that save, fired again and wrote 18 to slot two. A third process loaded slot two and moved, changing 477,991 pixels in each 1280×960 test while preserving both files. On the held route the two Windows players also recorded all 20 native uses, zero fallbacks and zero rounds in the resulting 528,643-byte files. These runs verify the input and save path on Windows. Speaker output and completion of the game remain untested.
