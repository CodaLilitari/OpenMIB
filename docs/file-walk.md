# From the file header to the last byte

The [native C reader](../src/file.c) can now reach every scene and shot by consuming the records in file order. No search for the next ID, camera or plausible tag is involved. Run `openmib-probe --walk FILE` or pass binary input on stdin. `om_walk_file` has no dependency on a game executable or a platform adapter.

| Pinned data | Files | Input bytes | Ranges outside the scene and shot readers |
| --- | ---: | ---: | ---: |
| Italian retail | 32 | 5,251,249 | 2,222 |
| UK English retail | 32 | 5,251,249 | 2,222 |
| October demo | 8 | 416,926 | 428 |

Every walk ended at the exact file size. Ranges nest, so adding their lengths would double-count bytes. Several payloads have known widths but unknown meanings. A structural match cannot establish file identity. The [verifier](../tools/verify.py) pins each input by SHA-256 and compares the forward index against the original [search-based index](format.md). The synthetic tests include a false shot marker inside a variable. It misleads the search and leaves the forward walk unchanged.

## Where the first scene starts

All offsets below are zero-based. A range includes its start and excludes its end. The JSON `tables` values point to count words unless specified below.

| Field | Observed encoding |
| --- | --- |
| Before `player` | 128-byte file header, ten bytes for the level name, 76,800 opaque bytes and tag 0x18 |
| `player` | Player body starts at 76,939. An optional-reference flag at +196 is set. The next four bytes give the starting shot at 77,136. |
| `globals`, `global_scripts` | Tagged 37-byte variables and a list of script objects |
| `movies` | Records of 72 bytes including the tag. A common 62-byte movie body is followed by a nine-byte agent field. Three zero sound-list counts and a nine-byte name follow the list. |
| `palette` | Start of the Level reader. The 32-byte level name precedes the 978-byte palette. |
| `variables`, `scripts`, `sounds` | Local variable, script object and 51-byte tagged sound lists |
| `loading` | Optional image tag. Zero means no object. |
| `intro`, `outro`, `third` | Two movie lists, then a four-byte zero in every inspected file. Other values are unsupported. |
| `scenes` | Count, then the first scene tag at +4 |

The reader follows the [scene objects](scene-objects.md), entry transforms, [shot bodies](shot-layout.md), lights and [26-byte footer](scene-layout.md). It requires the start shot to occur in the level. The six compiled file types also include untagged standalone shots and players, tagged inventory items and weapons, and the manager with its movie and font lists, images, palette and five effects. [Test saves](replay-audio.md) have a separate 1.00 header and variable sound lists.

## Why the demo starts 305 bytes later

| New York measurement | Demo | Retail | Demo minus retail |
| --- | ---: | ---: | ---: |
| Embedded player body | 20,720 | 20,234 | +486 |
| Global variables, excluding count | 259 | 296 | −37 |
| Intro and outro records, excluding counts | 0 | 144 | −144 |
| First scene tag offset | **101,543** | **101,238** | **+305** |

The seven global names in the demo appear in the same order in retail, which appends `DEBRIEF`. The sound list and loading-image field are byte-identical after alignment. The twelve local variable names are the same. Only `BOMBTIMER` has a different initial value, **40 at byte 100,875** in the demo and **30 at 100,426** in both retail editions. `BOMBDELAY` starts at 40 and `DEMO` at zero in all three. These are serialized integers. A script can assign another value during play. These bytes alone do not establish an extra ten seconds of gameplay.

## Which J is in the level?

[Compare the player bodies](../tools/player_evidence.py) using their independently measured ends. The first 32 bytes and bytes 60–195 match the corresponding standalone file. In the standalone body, bytes 32–59 are zero and byte 196 is zero. The level fills the placement area and changes the single-byte field to a set flag and four-byte shot ID. Everything from embedded byte 201 to the end matches the standalone body from byte 197 onward.

* The demo's New York level matches its `AGENTJ.BIN` by this test.
* Every one of the eight retail levels in each language matches `AGENTJNY.BIN`. This is the embedded state, before any runtime character switch.
* The **entire 20,230-byte player body** in the demo's `AGENTJNY.BIN` (1.00.22) matches the body in both retail files (1.00.37). Their versioned headers differ. The demo therefore already carries the variant embedded in the later retail levels.
* The demo and retail standalone `AGENTJ.BIN` bodies differ. Their 40 animation records match byte for byte.

The 486-byte difference is measurable inside the player's own animation list, before any inventory animations. The regular list has 40 records occupying 5,920 bytes. The New York list has 39 occupying 5,434 bytes. In both lists the tenth record refers to `P250M033.cea`. It is 486 bytes in the demo level and 66 bytes in retail. Two nested scripts of 295 and 125 bytes account for 420 bytes. The net additional animation contributes the remaining 66. Comparing filename counts, regular J has one more occurrence each of `P250M324` and `P250M364`. New York J has a second occurrence of `P250M190`. Other records also change without affecting total length.

### Which placement is stored?

The 28 bytes at player +32 consist of a signed angle followed by two identical XYZ triples of little-endian single-precision values. Select the `set wobject Player` line **by starting shot** in that shot's scene file. Normalize angles as for [scene entries](scene-layout.md). This predicts all 224 bytes in the eight starting records of each retail edition. The demo and retail placements for New York are identical even though the player bodies differ.

Six starts match the entry for their own scene. Gallery starts in scene 201 but matches the entry labeled 101. HQ starts at 1013. None of the six entries in scene 101 has that pose. Line 25 in `HQ/101.scn` predicts it exactly. Using the first entrance would silently select the pose for 1012 there. The checker compares the starting shot independently of the list, including when the declarations are out of order.

## What the Italian text predicts

For the two retail editions, the [manifest check](../tools/file_evidence.py) verifies eight palette references, 107 local variable names and values, 17 intro or outro records, and 82 sound names, filenames and loop flags. **Two numeric fields differ.** The HQ declarations for `VWALKL` and `VWALKR` each contain −1000. Both compiled editions store zero. The verifier requires these exact two exceptions and reports them.

The five Italian player files predict 201 ordered animation filenames and 1,005 integer values per retail edition. The two corresponding demo files match 79 declarations. For each declaration, compare the `.rwv` basename to the stored `.cea` field, preserving repetitions. Read five little-endian integers at start +0, start +21, end −21, end −13 and end −9. No referenced art is loaded. This checks the declaration fields, leaving the original assets, script effects and animation playback outside the test.

### Items and weapons

The [inventory checker](../tools/item_evidence.py) compares the names, scales, model references and 31 animation declarations for five standalone items and ten weapons. `SHOTGUN.ITM` and `SHOTGUN.WPN` are byte-identical. The single compiled `SHOTGUN.BIN` is a weapon. A count of six separate compiled items would be wrong.

Each item body contains two tagged icons. The checker predicts all 37 bytes of each icon body from the filename, dimensions, flag and signed coordinates, including their stored order. The ten weapons also agree on initial and maximum ammunition, the kickback value (zero when omitted), attack variation, two sound filenames and the referenced effect file. The six bytes between the four measured numeric fields and the effect reference include two bytes after kickback and four after attack variation. We leave those six bytes uninterpreted.

Eight distinct effect definitions supply ten embedded objects, each with two more animations. An optional 12-byte block follows the count at the end of some of those animations. The reader measures the twenty script markers and their payloads first, then checks the trailer and any extension. This keeps the numeric comparison aligned. All checks use the local text and fixed-width names without loading any artwork or sounds.

## What the reference actually read

Use the [reference instructions](reference.md) with `files` as the last link argument and `--require-files` when verifying both routes. The [trace checker](../tools/file_trace.py) compares the order and sizes of opened files and the ordered reader returns against the native walk. The earlier shot, scene and object checks still run.

| Per edition and mode | Route 1 | Route 2 | Total |
| --- | ---: | ---: | ---: |
| Compiled header reads | 19 | 9 | 28 |
| Reader returns outside scenes and shots | 1,323 | 871 | 2,194 |

These are calls on two routes, with repeated inputs and a subset of the inventory. The outer `Game` call occurs on the first level of each route. Subsequent transitions have the `Level` call alone. The native `PlayerMovie` and `Frame2D` boundaries have no separate observed return. The common `Movie` body has one. Level and agent names come from the host's open events. The demo has no matching retail address trace.

### Which inventory files did the reference read?

Length and return positions alone leave nine candidates for each of four weapon loads and four candidates for the item load. Two distinct weapon files even share the same internal name. The two differ at byte 225. Older observations without further evidence still report those ambiguities.

For new `files` builds the observer also takes a 64-bit FNV-1a fingerprint of bytes [128, 256) of each weapon or item already in the first read buffer. There are no extra reads, no calls to open paths and no filenames in that trace field. All 15 fingerprints are distinct within each retail edition. The verifier starts from the SHA-256 pinned files, then requires matching type, size, ordered returns and fingerprint. It rejects a missing member, a collision among candidates or a changed sequence.

On the first route the six matches in order were `CRICKET.BIN`, `D4ATOM.BIN`, `TRIBAREL.BIN`, `BIGBLAST.BIN`, `CONGUN.BIN` and `AMULET.BIN`. The second route has no inventory reads. Use `--require-inventory` to require this additional measurement. The names denote matches within the pinned set. The fingerprint alone cannot authenticate an arbitrary file.
