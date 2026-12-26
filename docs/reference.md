# Comparing the native index with mib-recomp

The probe has no runtime dependency on the original executable. This optional Linux procedure is for testing against an existing, independently built [mib-recomp reference](https://github.com/CodaLilitari/mib-recomp/tree/3963467152f9a5cbca0f23337156df0b8ec4675f). The observed pcrecomp revision was `0498c7fa5c2ddfbdca7243185c75f9be851d62bd`.

## Select a known reference

Keep each edition in a separate external build tree. The reference's catalog step at this revision can reuse artifacts from another edition. Compare the root executable SHA-256 with the cached rebased executable before using it. Check the actual startup dispatch count and entry point too. A reported edition name or successful Windows dry run alone is insufficient.

| PC 1.00 | Dispatch entries | Startup | Scene_Read | Shot_Read |
| --- | ---: | --- | --- | --- |
| Italian | 8,948 | 0x00445480 | 0x00442D80 | 0x00405D60 |
| UK English | 8,941 | 0x00445390 | 0x00442CA0 | 0x00405D60 |

Symbol attribution comes from Vespera's [Italian](https://github.com/CodaLilitari/mib-recomp/blob/3963467152f9a5cbca0f23337156df0b8ec4675f/symbols/mib-it-1.00.csv) and [English](https://github.com/CodaLilitari/mib-recomp/blob/3963467152f9a5cbca0f23337156df0b8ec4675f/symbols/mib-en-1.00.csv) maps. Only the optional observer uses these addresses.

## Observe without replacing either routine

The following Bash example requires the objects from a clean, FFmpeg-enabled Linux build of the reference and the two scripts written by its smoke suite with an explicit output directory. Use absolute paths. Set `OM` to this checkout, `OBJ` to that build's obj folder, `SCRIPTS` to its smoke output, `GAME` to a disposable copy of the corresponding installation and `PROBE` to the built native probe. Use fresh scratch space outside Git. Select the edition explicitly.

```bash
set -eu
out=$(mktemp -d)
case "$edition" in
  en) flag=OM_EN; scene=00442CA0 ;;
  it) flag=OM_IT; scene=00442D80 ;;
  *) exit 2 ;;
esac
gcc -std=c11 -D"$flag" "$OM/tools/trace.c" "$OBJ"/{hle_,gen_,runtime_}*.o \
  -Wl,--wrap=sub_"$scene" -Wl,--wrap=sub_00405D60 \
  -Wl,--wrap=sub_004114E0 -Wl,--wrap=read \
  -Wl,--wrap=hle_gdi_surface_dc -Wl,--wrap=hle_gdi_release_dc \
  -Wl,--wrap=hle_gdi_make_dib -Wl,--wrap=hle_dd_frame \
  $(pkg-config --libs sdl2 SDL2_ttf libavcodec libavformat libavutil libswscale libswresample) \
  -lpthread -lm -ldl -o "$out/observed"
export SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy
for part in part1 part2; do
  timeout 110 "$out/observed" --game-dir "$GAME" --skip-movies --headless \
    --save-dir "$out/$part-saves" --capture-dir "$out/$part-caps" --lang en \
    --script "$SCRIPTS/$part.script" --max-sec 95 > "$out/$part.trace" 2>&1
done
python3 -B "$OM/tools/verify.py" --root "$GAME" --probe "$PROBE" \
  --traces "$out/part1.trace" "$out/part2.trace"
```

The wrappers let the real readers run. When the same receiver enters `Numbered_Read` at `0x004114E0`, the observer reads the stream pointer at ESP + 4. The buffer descriptor at stream + 0x12C gives its base and cursor. The latest matching POSIX read gives the file position immediately after the fill and the actual byte count. Subtracting that count and adding the cursor displacement gives the ID position before consumption. The observer records the assigned ID at receiver + 0x10 immediately after the numbered read, before any nested shot. A missing fill produces a failing observation.

For example, New York's first scene ID 109 was read at byte 101239 and its first shot ID 1091 at byte 101486. Each is one byte past the tag reported by the C level index. Standalone shots 9000, 9800 and 9805 have no tag and their IDs begin at byte 128.

The test requires a matching dispatch count and entry point, the click to start, three initial shot reads per run, the expected ordered level reads, exact reader sequences and a normal script stop. The first route yielded 145 entries after startup. The second yielded 170. Each includes 12 scene and 19 shot entries for New York. The observed number of level-reader entries is therefore 91 + 193 + 31 = 315 per edition.

The verifier rejects missing values, swapped shots, wrong IDs, off-by-one offsets, old order-only logs and watchdog exits. The original analysis used two scripts from the pinned revision. These results cover the observed ID assignments and positions. Remaining fields, rendering, timing, sound and the full effects of either reader remain unverified. The observer assumes the little-endian Linux reference and these two pinned object layouts.
