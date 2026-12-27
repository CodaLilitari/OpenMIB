# Which pistol did the reader load?

The first New York weapon starts with **20 rounds out of 99**. Several that follow use **30 out of 99**. A shared internal name made those look like conflicting versions of one setting. The Italian disc has two separate declarations, `data/pistol.wpn` and `data/common/pistol.dat`. They predict the two counts. Both counts appear in the earlier October demo as well.

## A bounded native read

`openmib-probe --walk FILE` visits each weapon's two Item intervals. The first ends at the start of a 54-byte record. The other starts 155 bytes later, after those settings, two sound records and a one-byte tag. The probe checks both items against the enclosing weapon interval. The C11 reader accepts unaligned inputs, preserves the bit patterns and leaves its output unchanged on a short read. The writer mirrors that contract and rejects a short destination before changing it. The probe re-encodes and compares each of the 54 bytes on every walk.

The JSON `weapons` entries are arrays. Their first three numbers are the weapon start, settings start and exclusive weapon end. The remaining entries follow the table. The final entry is a 64-bit FNV-1a fingerprint over all 32 bytes, including padding. It is a comparison aid within the pinned files. File identity still uses SHA-256.

| Offset | Width | JSON value | Observed target relative to the receiver |
| ---: | ---: | --- | ---: |
| 0 | 4 | Initial ammunition | 5000 |
| 4 | 4 | Maximum | 5004 |
| 8 | 4 | Kickback, raw IEEE-754 bits | 5008 |
| 12 | 1 | Matches unlimited ammunition | Temporary |
| 13 | 1 | Set to 1 by a nonempty [activation](weapon-use.md) | Same temporary |
| 14 | 4 | Attack variation | 5020 |
| 18 | 4 | Unknown | 5028 |
| 22 | 32 | Effect filename fingerprint | 5040 |

The optional Linux `files` build checks the consumer of each transfer through `0x00411BA0`. The first Item must share its receiver, stream and starting position with the weapon. The observer checks each width, destination and pair of cursor positions, reads the result immediately and checks the direct destinations again at reader return. The two one-byte values share a temporary. At return the words at 5012 and 5016 agreed with them. That does not establish how the intervening instructions used the temporary. The second byte was zero in every tested load. The [activation comparisons](weapon-use.md) later observed it set to one during firing and back at zero in the measured saves. Its exact lifetime remains open.

## Predicting the values from local sources

For each retail edition, the verifier compares **66 compiled records** in ten standalone weapons, five players and eight levels with 23 type-41 declarations in the Italian material. Matching uses the fixed-width name and effect, ammunition, maximum, kickback, the unlimited marker, attack variation and both sound filename fields. The count and the unlimited declaration can coexist. The reader also preserves a starting count above the declared maximum in one record.

The two SMG declarations differ by the presence of `takeable` after comments and spacing are removed. The standalone weapon and the three Amazon instances differ at only two bytes of the 9,901-byte body. Bit 6 at offset 76 and the word at 140 both match that declaration in all 66 records. Using these as additional observations separates the two SMG candidates. Of the 66 records, 41 match the marker and 15 match the unlimited-ammunition declaration.

That gives **65 single-path matches**. The remaining record matches three byte-identical sources, `shotgun.wpn`, `shotgun.itm` and `common/shotgun.dat` under `data`. The evidence cannot identify which copy a compiler opened. The demo's eight records split evenly between the two pistol declarations. These are static comparisons with the local material.

## Firing and empty sounds

Two 50-byte records follow the 54 settings bytes. Measured from the start of the settings, the firing filename occupies bytes 90–102 inclusive and the empty filename occupies 140–152. The [source check](../tools/item_evidence.py) compares each full 13-byte field, including padding. It reads the declarations as data and never follows their paths.

All 23 declarations specify a firing sound. The four marked unlimited omit the empty sound. In each retail edition all 66 firing slots matched, all 51 finite weapons had the declared empty slot, and the 15 unlimited weapons had 13 zero bytes there. The eight demo pistol records matched both fields. This describes the pinned inputs. Custom data may differ.

The [empty-trigger experiment](empty-trigger.md) checks which object the player actually invokes.

## Replay evidence

The [typed inventory experiment](inventory-reads.md) uses these values for eight calls per load in a separate opt-in build.

Build the [file observers](reference.md) and add `--require-weapons --require-icons` to the [synchronized comparison](replay-audio.md). Add `--sources "$IT"` to the separate [disc verifier](../README.md#check-a-disc) to check the declarations, and `--demo "$DEMO"` to include the demo. Existing logs without weapon observations can still be read when the strict option is absent.

| Phase | Weapon returns in each edition, per copy mode |
| --- | ---: |
| New York, HQ, Arctic, Amazon | 37 |
| New York, Gallery, Frales, Underground, Temple | 35 |
| Travel to the Arctic save | 13 |
| Load that save | 2 |
| **Total with repeats** | **87** |

Each of the 87 returns matched all eight transfers in shadow and native copy mode. The save test checks the actual serialized state. It does not require saved ammunition to agree with an initial declaration. Both same-input reloads and the opposite-mode reloads passed. All 32 capture pairs, per-phase mixer fingerprints, buffered totals and [save digests](replay-audio.md) agreed with the preceding synchronized controls in each edition.

In a private copy of each first-route log, changing just the first ammunition value from 20 to 21 failed at assignment 1. Removing one receipt or stripping all of them with strict checks enabled also failed. The comparison distinguishes an inventory file header from the return of its reader. Neither the declarations nor the measurements at return establish what happens during firing, reloading or selection.
