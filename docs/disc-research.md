# What the Italian PC disc preserved

An Italian retail image of *Men in Black: The Game* retains **733 editable game scripts and data files** beside the compiled data. The UK English image we examined contains none of these seven source families. We have not checked every region or pressing.

| Kind | Files | What we verified |
| --- | ---: | --- |
| Level manifests | 8 | All eight starting shots and scene lists |
| Scene scripts | 92 | 91 reached from the level manifests |
| Shot scripts | 228 | 193 linked, three standalone, [32 other level files](unlinked-shots.md) |
| DAT files | 384 | Definitions and at least one backup with a different extension |
| Weapon, item and player definitions | 10, 6, 5 | [Animation and inventory checks](file-walk.md), one duplicated weapon definition |

The scripts describe game content and behavior. The Italian Data directory also contains two earlier executables. `MiBd.exe` retains debug information, including names of C++ implementation files and a path to a symbol database. We did not find the C++ engine source or the referenced PDB.

[Vespera's original audit](https://github.com/CodaLilitari/mib-recomp/blob/3963467152f9a5cbca0f23337156df0b8ec4675f/docs/dev-leftovers.md) identified the scripts and development material. Andrei Kiralv initiated the independent OpenMIB comparison with Coda. The native index agrees with both releases on all 91 scenes and 193 shots. The source comparison resolves [38 stale path references](format.md). The online demo supplies a specific link between unused retail material and an earlier build through [shot 1149](demo.md).

## Earlier evidence, checked 26 December 2026

- A [DxWnd profile](https://github.com/DxWnd/DxWnd.reloaded/blob/cad6787a939976a94565d8bc49dee845ddb24bfc/build/exports/Men%20in%20Black.dxw#L1-L7) already used the filename `MiBd.exe`. The [commit](https://github.com/DxWnd/DxWnd.reloaded/commit/cad6787a939976a94565d8bc49dee845ddb24bfc) predates the project. It supplies no edition, hash or discussion of source files.
- An [Internet Archive record](https://archive.org/details/image_20200127) published 27 January 2020 credits Games from arena 80. Its [metadata](https://archive.org/metadata/image_20200127) matches the examined raw image at **721,758,240 bytes**, SHA-1 `75056511ae1fe2efaeb09484260c2d63ae966c74`. The catalogue text does not discuss the scripts.
- A [September 2026 wiki text export](https://archive.org/details/tcrf-mirror-wikitext) records [a Windows article](https://tcrf.net/Men_in_Black:_The_Game) dated 16 November 2025, page 837228. That revision describes a programmers' dedication in a volume descriptor. It does not mention the Italian scripts. The inspected Italian image has 111 spaces at offsets 702 through 812 of the primary volume descriptor. The descriptor starts at byte 37648, or sector 16 of a 2352-byte raw image plus 16. Its application identifier is NERO - BURNING ROM. This observation applies to that image alone.
- The earliest explicit public inventory we located is [Vespera's 24 December 2026 commit](https://github.com/CodaLilitari/mib-recomp/commit/3963467152f9a5cbca0f23337156df0b8ec4675f). Earlier private finds, unindexed sources and other wiki revisions remain possible.

The evidence supports independent documentation and verification. We make no claim to worldwide priority. For reproduction use [the native probe, input digests and verifier](../README.md). For a correction, identify the release, file digest, observed result and any earlier dated source. Keep all game files outside the repository.
