# Optional picture, texture, sound and movie enhancements

These tools run with a local copy of the **Italian or UK English PC 1.00** edition. The C11 picture, movie and mix routines build on Windows and Linux. For **Windows x64**, use the [disc setup and player](setup.md). For **Linux x86-64**, the commands below link an owner's local FFmpeg-enabled [reference build](reference.md). This includes Ubuntu under WSL with a working display and audio server. The native reader remains independent. OpenMIB still needs the reference for gameplay, the original 3D renderer, timing and saves.

The checkout contains tools and synthetic tests. The Windows launcher prepares the reference locally from your disc. On Linux supply your own installation, disc, reference objects and optional artwork. Keep all binaries, packs, scaled images, diagnostic frames and audio outside Git. Even a pack compiled from original fan art can contain original palettes, reference pixels or foregrounds from a disc.

## Getting started on Linux

The [reference guide](reference.md) defines the paths and pinned revisions. Use the matching edition's external generated directory containing `mib_build.h` for `GEN` and the matching `build-linux/obj` for `OBJ`. `REF` is the separate reference source checkout. `GAME` should be an installation with `MiB.exe`, `RWL21.DLL` and `RWDL8D21.DLL` together, plus `Audio`, `Art`, `Data`, `MIB.bin`, the palette and settings. `DISC` is that edition's disc root containing `Movies`. When the only DLLs are in the disc's `Program DLLs`, the guest can fail during driver selection after the opening movies.

Use absolute paths and a new external directory for `OUT`. Building requires GCC, pkg-config, the reference dependencies and zlib development files with `uncompress2`. The linker checks hashes for five handwritten sources, edits temporary copies and never edits the other projects. Keep the generated inputs from a verified build of the same revision. A marker in a header alone cannot authenticate the objects.

```bash
mkdir -p "$OUT"
python3 -B "$OM/tools/link_media.py" "$REF" "$PCRECOMP" "$GEN" "$OBJ" "$OUT/play"
python3 -B "$OM/tools/play_media.py" --game-dir "$GAME" --host "$OUT/play" \
  --save-dir "$OUT/saves" --picture detail --movies --mix48 -- \
  --cd-dir "$DISC" --scale 2 --lang auto
```

Flags before `--` control OpenMIB. After it come options for the reference. Add `--inventory` to the link command for [experimental native reads](inventory-reads.md) during normal play. Omit it for the reference readers. With no enhancement flags, the new host uses the original picture, WAVs, movie scaler and 44.1 kHz mixer. Remove individual flags to disable features. Use the untouched reference for an exact baseline. In the optional host, a real flip on the 640×480 indexed primary with a back buffer can reclaim presentation from an idle, unbuffered primary. This also fixes a windowed X11 stall with the enhancements off.

| Option | Effect |
| --- | --- |
| `--picture detail` | Present the indexed picture at 1280×960. Blend small color steps at quarter-pixel offsets and keep high-contrast edges, including UI strokes. |
| `--picture shadows` | Also lift dark colors with a shared RGB gain. Black stays black. Saturated highlights stay put. |
| `--textures DIR` | Use matching replacement pages, backdrops and eligible animation layers. Missing art stays original. |
| `--movies` | Reconstruct 320×240 movie frames at 1280×960 in real time, keeping the source frame timing. |
| `--mix48` | Use 48 kHz output, interpolation for rate changes, and a stereo-linked limiter. Includes AVI audio. |
| `--audio DIR` | Load a verified 48 kHz WAV bank and turn on `--mix48`. |
| `--check-only` | Verify the edition and any packs, including full scene decompression, without launching a host. |

Use `--scale 2` or a larger display at 4:3 to see all the new pixels. The host respects the original 640×480 mouse coordinates. The picture filter works on the final indexed image. It does not increase the polygon count or the resolution of the game's software rasterizer. The movie filter works before presentation and avoids a second pass through the picture filter.

## Make an optional sound bank

The Linux command-line player and verifier use the Python standard library. For the optional pack builders, create a virtual environment outside all checkouts. Use Python 3.10 or newer and compatible wheels.

```bash
python3 -m venv "$OUT/env"
PY="$OUT/env/bin/python"
"$PY" -m pip install "numpy>=1.26,<3" "soxr>=0.5,<2" "Pillow>=10,<14"
"$PY" -B "$OM/tools/hd_audio.py" "$DISC" "$OUT/audio"
python3 -B "$OM/tools/play_media.py" --game-dir "$GAME" --audio "$OUT/audio" --check-only
```

Each source WAV is keyed by its case-folded path and SHA-256. The builder processes all PCM8/PCM16 mono and stereo clips, including music and effects. It resamples to PCM16 at 48,000 Hz with SoXR VHQ. It preserves channel count and rounds the total frame count once. It converts inclusive sampler endpoints using the start and the **exclusive** end before restoring the inclusive convention. Full-span loops receive periodic padding. Checks cover frame counts, channels, loop chunks, source hashes and output hashes.

A 4× intersample estimate sets local, linked attenuation only when needed. The bank targets −0.5 dBFS before quantization, with a 5 ms attack, 50 ms release and deterministic triangular dither. If that curve reduces RMS by more than 1 dB on a nonperiodic clip, the builder also tries a 1 ms attack and 3 ms release. It uses the shorter response only when both level and normalized waveform agreement improve at the same ceiling. Full-span loops retain the original continuous envelope. Silence stays silent. A separate playback limiter protects summed voices with a shared gain across channels. Its peak and over-range counts refer to discrete samples at the output or input of that stage. They do not certify an analog true-peak limit.

On the two measured PC discs the shorter curve improved ten files per edition. The worst loss from limiting alone fell from 2.46 dB to 0.96 dB. Across both editions the other 1,779 output WAVs kept the same hashes. A second reader checked speaker channels, rounded frame counts and 20 loops. A separate 4× polyphase check found a maximum estimated peak below 0.945 of full scale. This is a signal check. Listening can still reveal artifacts.

For a separately mastered clip, pass `--masters DIR` to `hd_audio.py`. The optional file is `<sha256-of-entire-source-wav>.wav`, mono or stereo to match the original, PCM16 at 48 kHz with the exact output frame count. Source loop metadata wins. An unchanged integer master is never dithered twice. Missing masters use SoXR. Replacing a recording with a same-duration master remains an editorial choice. Listen to the result. Resampling alone cannot recover lost frequencies.

The [optional restoration recipe](restoration.md) can supply hash-keyed masters for eligible voices and effects. Windows **Local masters** and the command-line `--masters` option both use the same bank builder.

The two discs contain **896** and **903** WAVs. Only 208 of 861 common paths have byte-identical contents. Keep language banks separate. Some Italian installations lack the disc-only `Audio/BBBBBB.wav`. That exception is for the older command-line player. The Windows setup and pack recipes require the complete disc. The reader accepts the four measured outer RIFF size overcounts of 12, 14, 66 or 78 bytes on retail input only. The inner chunks must still fit. The builder logs each correction and the Italian sample loop whose end extends past the available PCM.

## Filter the original 3D pages

There is a ready-to-build option for the 3D models even without custom artwork.

```bash
"$PY" -B "$OM/tools/hd_textures.py" "$GAME" "$OUT/pages" --auto-pages
python3 -B "$OM/tools/play_media.py" --game-dir "$GAME" --textures "$OUT/pages" --check-only
python3 -B "$OM/tools/play_media.py" --game-dir "$GAME" --host "$OUT/play" \
  --save-dir "$OUT/saves" --textures "$OUT/pages" -- --cd-dir "$DISC" --scale 2 --lang auto
```

Each supported 128×128 page becomes 256×256. At each quarter-texel offset the builder blends nearby colors, rejecting transitions into or out of index zero and across strong contrast. A diagonal must also pass both side tests. It selects only nonzero colors used on the original page, and keeps the old index on ties. The zero mask doubles exactly. There are no new UV coordinates. A subtle change is expected on faces and cloth, and some pages look identical. The game still shades and draws the model at its original resolution.

To combine the two methods, add `--auto-pages` to the custom build below. The builder fills in missing 3D pages after processing your artwork. It never overwrites a custom page. Backdrops and animation layers require supplied artwork.

## Supply your own HD artwork

```bash
python3 -B "$OM/tools/texture_catalog.py" "$GAME" --probe "$PROBE" --json > "$OUT/art-list.json"
"$PY" -B "$OM/tools/hd_textures.py" "$GAME" "$MY_ART" "$OUT/textures" --probe "$PROBE"
python3 -B "$OM/tools/play_media.py" --game-dir "$GAME" --audio "$OUT/audio" \
  --textures "$OUT/textures" --check-only
python3 -B "$OM/tools/play_media.py" --game-dir "$GAME" --host "$OUT/play" --save-dir "$OUT/saves" \
  --audio "$OUT/audio" --textures "$OUT/textures" --picture detail --movies -- \
  --cd-dir "$DISC" --scale 2 --lang auto
```

The catalog lists candidate names and required sizes without extracting pictures. `MY_ART` contains an `Art` directory. Provide as few or as many PNG or BMP replacements as desired. Match the relative path, with either extension. Avoid duplicate paths that differ only in case or extension, linked directories and partial transparency. Each output directory must be new. Only a successful build creates `pack.json`.

| Type | Input example under `MY_ART` | How it reaches the picture |
| --- | --- | --- |
| 3D texture page | `Art/3D/Textures/P253T020.png`, 256×256 | A 128×128 square page becomes a 256×256 indexed replacement loaded by the game. It uses the source palette. Binary alpha uses index zero where transparent. |
| Backdrop | `Art/NewYork/10910000.png`, 1280×960 | A full-color replacement for a 640×480 background. Original pixels drive matching and gameplay. |
| Opaque animation cel | `Art/NewYork/10910301.png`, 772×844 | Supply the corresponding backdrop too. The native placement for this example is (254, 58) at original resolution. Other cels can have different sizes and positions. |

Use `--probe` for animation layers and foreground protection. OpenMIB reads the fixed fields in 29-byte Cel2D records and the leading fields in Frame2D records. The scene reader accepts a unique opaque placement with matching dimensions on one unambiguous base. A matching nonzero indexed foreground reserves its pixels when at least 98% of its visible mask agrees. Two conflicting foreground footprints use conservative reserved rectangles. The final test compares every candidate pixel and its surrounding 3×3 neighborhood. A fade, changed lighting, moving character or interface can therefore reveal the original picture. Untested compositions can still produce gaps or ambiguous matches.

An external scene pair holds losslessly compressed BGRA pixels and optional masks, plus a 32×24 recognition grid. The host reads the grid at startup and decodes matches on demand. Four decoded scenes stay cached. It requires at least 55% agreement and a five percentage-point lead over other candidates, with a minimum number of nonblack points and color transitions. Ambiguous scenes fall back to the base presentation. The plan permits 1,024 scene pairs and 4,096 other assets combined. Keep packs unchanged during play.

The inspected installations each yielded **1,180 candidates**. Both include 269 eligible square pages. The Italian layout has 234 full-size images and 677 opaque layers. English has 233 and 678. Existing 256-square pages, tall strips, arbitrary sprites and ambiguous positions are outside this first replacement path. Candidate counts say which inputs the compiler accepts structurally. Only a gameplay observation proves an image was actually used.

## Why the movie clock matters

The two editions share a 320×240 movie format. A single decoded frame can last several intervals. On the Italian disc the opening Amazon clip in one route decodes to 749 frames. The UK clip decodes to 605, yet both cover 749 intervals. Treating a missing frame as a cut would accelerate the picture. The movie scaler uses clamped separable cubic interpolation in space and retains the original time stamps. It holds the final picture to the end of the stream, including a measured tail of 32 intervals in one case. The skip and test timeout still take precedence. No motion interpolation or intermediate movie files are needed.

With 48 kHz audio, streaming conversion retains one or two source channels, flushes its residual samples at EOF and limits peaks before integer conversion. The stream buffer has room for 262,143 frames. The observed maximum was 204,748, above the old capacity at this rate. The 44.1 kHz path keeps its original queue size.

To run the offline audit, install `ffprobe` alongside the FFmpeg development libraries. Use a new report name for each pass.

```bash
python3 -B "$OM/tools/check_movies.py" "$REF" "$PCRECOMP" "$DISC" "$OUT/movie-report.json"
```

This compiles the patched decoder and attaches a simulated clock and audio sink. It compares decoded frame counts and the order and sum of presentation time stamps against `ffprobe`, checks the end time, stream queue, duration and channel layout, and records a pixel fingerprint. Two complete passes produced identical reports for each disc.

| Edition | AVI files | Decoded frames | Held intervals | Soundtracks | 48 kHz sample frames |
| --- | ---: | ---: | ---: | ---: | ---: |
| Italian | 44 | 15,111 | 873 | 43 | 50,533,999 |
| UK English | 44 | 13,823 | 2,183 | 43 | 50,604,209 |

`TDL.AVI` was silent on both discs. Across the other 86 files output length was within one sample frame of the expected conversion. The maximum absolute sample value was 30,800. This measures the decoder. Playback under a real graphics driver or sound device can still differ.

## Holding the trigger with different sound settings

We replayed the [20-shot route](weapon-use.md) on separate synchronized Linux media hosts with `--actions`. Each setting used the same scripts, editions and two host modes. The nine captures, complete save, firing ticks and mixer trace agreed between modes within each setting. The last shot occurred at the same controlled tick under all three settings.

| Mode | Peak absolute output | UK full-scale samples | Italian full-scale samples |
| --- | ---: | ---: | ---: |
| Original 44.1 kHz | 32,768 | 8,080 | 8,128 |
| Original clips with `--mix48` | 30,800 | 0 | 0 |
| 48 kHz bank, 2× pages and Detail | 30,800 | 0 | 0 |

The [test mixer](../tools/replay_audio.c) counts individual output samples whose magnitude reaches 32,767 or more. The [limiter](../src/media.c) separately counts **input frames** above unity. Those counts were 971 and 985 with original clips at 48 kHz and 193 and 209 with the enhanced settings. The two counters measure different things. These figures describe a software run. They do not measure perceived quality or physical speaker output.

Changing only the mixer preserved all 528,643 save bytes. With the bank, pages and Detail enabled, 309 bytes differed per edition, all within the 76,800-byte preview area at offset 138. The [reader](file-walk.md) treats that region as opaque. The header, level name and everything from the embedded player tag at 76,938 through the end matched. We loaded each original save with enhanced settings and each enhanced save with original settings. Both editions kept the input slot intact, took no live shot on the empty press and saved zero rounds to the next slot.

## Check the integration

Build two hosts from the same inputs by adding `--compare fixed-sync-shadow` and `--compare fixed-sync-native` to the link command, with different output paths. Follow the [synchronized replay recipe](replay-audio.md#repeat-with-local-files) with those two binaries. Pass identical pack arguments to the replay tool, for example `--audio "$OUT/audio" --textures "$OUT/textures" --picture detail`. The fixed-step routes skip movies. Use the movie test above and a separate ordinary-speed run with `--movies` for the movie path.

* The complete synthetic replacement catalogs for both editions built, verified and entered the New York scene. Each test used 269 page entries and 911 compressed scene or layer entries. Synthetic patterns compressed to about 280 MB per edition. Detailed artwork can be much larger.
* In a page-only Italian test a nearest-neighbor 2× version of all 269 pages produced identical output at all five sample points. A high-contrast diagnostic pattern changed 6,100 pixels on arrival and 5,222 in combat. All three menu frames remained identical. This isolates 3D page sampling from scene replacements and picture filtering.
* With `--auto-pages` alone the same menu points stayed identical to stock on each edition. At 640×480 the arrival and combat frames changed at 1,304 and 1,314 pixels respectively on both editions. Independent checks on all 269 pages per edition found 155 distinct palettes, 249 pages using index zero and 256 with at least one color change. All output indices came from the corresponding source and every zero mask matched the nearest-neighbor baseline.
* On a virtual X11 display the SDL software renderer presented a full 1280×960 image at 2× window size. Seven readbacks, including three movie frames, matched the corresponding uploads exactly. At 1× the same test checked all seven readbacks against the nearest samples across the entire 640×480 window. This catches cropping that a pre-display capture misses.
* With seven test replacements, the detail filter and a full SoXR bank, both editions reproduced all 32 paired captures, both save exchanges and both same-input reload controls. The 482,345-byte save in each edition also retained its [original SHA-256](replay-audio.md). The four Italian control phases reached full scale on 228 samples in total, compared with zero at 48 kHz. The UK run had zero in both cases. Each count refers to one host per phase.
* The [replay checks](replay-audio.md) compare two buffered read implementations within the same presentation settings. Save digests can then be compared with the original settings. Sample fingerprints cover the output of the game mixer. They do not capture playback at the speakers.

* The final local master banks and all 269 filtered pages per edition also passed the 32-pair replay with Detail, typed transfers, synchronized mixer and save controls. Each edition passed an additional Windows movie, menu, combat, [save and reload test](new-york.md) with the same choices. The Windows tests used dummy audio and video devices. No retail bytes or generated packs ship in the build.

On Windows choose **Original** to switch off enhancements. On Linux use a fresh save directory and omit the media flags. New media packs have no effect on the original game files or a separate reference executable.
