# PC data observations

Measured on two extracted European PC releases, Italian 1.00 and UK English 1.00. [editions.json](../data/editions.json) pins input and index SHA-256 values. The root executable selects the edition. The two additional executables in the Italian Data directory are never used as retail edition identifiers.

## File envelope

The first 128 bytes contain the studio and product banner, a file type, padding, and three version bytes 1, 0, 37 at offsets 125–127. Names and numeric suffixes are checked together. The recognized set per edition comprises one Game Manager file at the root, eight Level files, three standalone Shot files, five Player files, five Item files and ten Weapon files. Of these 32 files, 14 are byte-identical across the two releases.

Standalone Shot files have a four-byte little-endian identifier at byte 128, with no tag. The probe returns its ID and position. It rejects a truncated identifier. Other non-level types currently receive header classification only. The probe reports the textual version for every file. To keep the original retail index digest stable, the verifier checks the version independently and removes that field before hashing the index.

The [October demo](demo.md) uses a capital I in the product banner and data version 1.00.26 for the observed Game Manager, Shot, Level, Player and Weapon headers. The separate `AGENTJNY.BIN` is version 1.00.22. Only the Player type is accepted at that earlier version. In all cases the banner and numeric version must agree.

## Level index

Offsets are zero-based. All multibyte integers in this index are unsigned little-endian values. The implementation uses explicit byte reads.

| Location | Observation |
| --- | --- |
| 128 | Uppercase level name, 1–8 characters followed by a zero byte |
| 77136 | Four-byte starting shot ID for each of the 16 examined level files |
| Four bytes before the first matching scene tag | Number of scenes |
| Scene tag 0x2A | Four-byte scene ID follows the tag |
| Four bytes before the first shot tag in each scene | Number of shots in that scene |
| Shot tag 0x2C | Shot ID, parent scene ID and a field observed as 1, 5 or 7, each four bytes |

A byte search for scene tags alone gives false matches in unrelated payloads. The indexer first admits shot groups whose four-digit IDs divided by ten identify their parent. For each new group it checks for a unique matching scene marker since the previous group's last shot. It then checks declared counts, uniqueness, order and inclusion of the starting shot. The reader caps the input at 16 MiB, 128 scenes and 512 shots. These bounds and the tag search are specific to the two retail editions and the measured New York demo.

This is a structural index. It skips variable-length bodies, so arbitrary corruption or truncation outside the indexed fields can go undetected in single-file mode. Use the pinned verifier to establish exact file identity. Treat other revisions as unmeasured.

## Independent script comparison

The Italian Data tree contains 733 text files in the selected families. There are 8 level manifests, 92 scenes, 228 shots, 384 DAT definitions or backups, 10 weapon definitions, 6 item definitions and 5 player definitions. The English Data tree contains none of those script families. The Italian release also contains an older release executable and a debug executable with C++ path strings. Paths help identify code and do not provide the corresponding source files.

The verifier checks an aggregate digest over all 733 files. Its input is the sorted sequence of case-folded root-relative POSIX paths, each followed by a tab, its lowercase SHA-256, then LF. It only parses level, scene and shot declarations needed for the graph. It strips # comments, preserves order and reads identifiers from the files themselves. The 8 manifests reach 91 distinct scene files and 193 distinct shot files. The remaining files include standalone UI shots and unused material. Reachability here refers only to manifest links.

Two historical directory names persist in the scripts. After an exact case-insensitive lookup fails, these are the only substitutions used.

| Referencing level | Declared directory | Actual directory | Changes |
| --- | --- | --- | ---: |
| Gallery | Data/HQ | Data/Gallery | 6 shots |
| Undergnd | Data/Arctic | Data/Undergnd | 10 scenes and 22 shots |

The original files remain unchanged. Any other missing path fails the comparison. The substitutions reconcile these discs and do not establish how the original studio's compiler resolved paths.

For the first reference measurement, an independent Python pass took IDs from the text tree, searched for each specific scene and shot in order and checked the counts. The C indexer instead discovers candidates directly from the binary without a list of expected IDs. The graph digest covers starts and ordered identifiers. The index digest also includes byte offsets and level identity. Both use JSON serialized with Python's default separators and sorted keys.
