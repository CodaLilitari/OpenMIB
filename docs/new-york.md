# One shot in New York

The starting pistol has **20 rounds**. Two runs make the same trip to New York, equip the weapon, aim and save. One adds a short Up press while aiming. The control save has **20** rounds. The other has **19**. The difference survives a fresh load in the other host. This is one tested input with Agent J and the starting pistol.

## How we checked it

[The action test](../tools/compare_action.py) uses the same closed set of inputs in both languages. It clicks New Game, taps Home at 9 s and holds Alt from 10.5 to 12.5 s. The firing run presses Up from 11.300 to 11.430 s. Arrival and aim captures must agree across the two routes. The capture immediately after the press must differ. Each route opens the save screen with F10 and writes the first slot. There is no edit to gameplay memory or to the save file.

* The two hosts are separately linked from the same local reference. Shadow lets the reference transfer each field and checks the result. Native handles eligible transfers with the [C reader](inventory-reads.md).
* The script checks the ordered key presses, New York read, one slot write and two preview reads. It checks 213 file ranges during startup and 153 on a full load, plus 30 icon and ten weapon assignments on each path.
* The [save inspector](../tools/save_evidence.py) must find New York shot 1091. The 5,434-byte block of 39 player animations must uniquely match `AGENTJNY.BIN`. The first two icons and first settings match `PISTOL.BIN` in the original level. The checker compares all 30 icon bodies and all ten saved weapon settings. Changing any weapon field apart from that single round fails the prediction.
* A fresh process loads the peer host's slot after selecting its preview and takes a step. The loaded field observations are checked against the incoming bytes. Each mode produces seven captures during the trip and four on reload. Two routes give **22 compared pairs per edition**.

Both languages passed twice. Within each route the two builds and the repeats agreed on the captures, mixer output, timer events, inspected fields and all 528,751 saved bytes. The hashes are specific to this controlled test. Other actions change other parts of the save too.

| Edition | Control SHA-256 | Fired SHA-256 |
| --- | --- | --- |
| Italian | `1a97232cb1ff8820e74d0f68c746bd0774d1b8df5e1ae6e60dac06fdc8f3c291` | `14afc06402be05bc79237cde2602001a25cb96100b41413d635ce09ec55f3cd3` |
| UK English | `00477292c378fa87b3736c6d156a2bc3f84ba23af944eda0f463b3213e062efa` | `a6cec9b0e6c2326fbd2bfc62d6ed16d5c56c4ffcecc040c2ab4ec623dd283a06` |

## One byte the clocks missed

The [earlier replay](replay-audio.md) synchronized mixer blocks and the periodic timer. A New York pair still differed at file offset 99,343, 43 bytes into the saved sound manager. Its interval here was [99,300, 99,422). The first list contains two slots, one with an extra 106 bytes. The [C reader](../src/file.c) now follows the flag, the nested 36-byte Sound return and the other 70 bytes. It rejects invalid flags and short records. Most of that payload remains opaque.

The DirectSound adapter interpolates the play cursor between mixer callbacks with a performance counter. Only a temporary copy of its Linux object now uses the fixed counter in `fixed-sync` comparisons. Sampling the counter reads the existing virtual time without advancing it. The screen pacing loop, watchdog and ordinary builds keep their normal clocks. This isolates the cursor timing change. We did not mask the byte or relax the save comparison.

Each controlled trip logged 56 cursor queries and each reload logged 39. The checker accounts for one counter sample per mixed block plus one per cursor query. It still reports variation in auxiliary clock polling separately.

## Repeat on Linux x86-64

Use the [reference guide](reference.md) to prepare the paths and the edition's smoke scripts. Pick a fresh output directory and use `inventory` for both links.

```bash
set -eu
out=$(mktemp -d)
for mode in shadow native; do
  bash "$OM/tools/link_reference.sh" "$edition" "fixed-sync-$mode" \
    "$OBJ" "$PCRECOMP" "$out/$mode" inventory
done
python3 -B "$OM/tools/compare_action.py" --game-dir "$GAME" --probe "$PROBE" \
  --shadow-bin "$out/shadow" --native-bin "$out/native" \
  --load-script "$SCRIPTS/saveload_load.script" --out "$out/action" > "$out/result.json"
python3 -B "$OM/tools/compare_action.py" --game-dir "$GAME" --probe "$PROBE" \
  --out "$out/action" --recheck > "$out/rechecked.json"
```

The second command reads the saved evidence without executing a game. Keep all outputs private. The [Windows builds](setup.md) separately reached the same shot, saved 19 rounds and loaded and moved in a new process in both editions with the enhanced presentation. Those runs used ordinary clocks and simulated display and audio devices. They carry no claim of fixed-clock equality. These original comparisons left the action, impact logic and save writer in the reference. The [next experiment](weapon-use.md) substitutes the activation itself and follows a second shot through two save slots.
