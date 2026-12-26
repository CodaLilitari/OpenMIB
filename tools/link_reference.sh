#!/usr/bin/env bash
# Link an optional Linux x86-64 experiment from an existing reference build.
set -euo pipefail
if [[ $# != 5 && ( $# != 6 || $6 != ranges ) ]]; then
    echo "Usage: bash link_reference.sh {it|en} {observe|shadow|native|fixed-shadow|fixed-native} OBJ PCRECOMP OUTPUT [ranges]" >&2
    exit 2
fi
root=$(cd "$(dirname "$0")/.." && pwd -P)
case $1 in
    it) flag=OM_IT; scene=00442D80; seed=00444850 ;;
    en) flag=OM_EN; scene=00442CA0; seed=00444770 ;;
    *) echo "Choose it or en." >&2; exit 2 ;;
esac
mode=$2
obj=$(realpath -e "$3")
chain=$(realpath -e "$4")
out=$(realpath -m "$5")
if [[ $out == "$root"/* || -e $5 || -L $5 || ! -d $(dirname "$out") ]]; then
    echo "Choose a fresh file in an existing external build directory." >&2
    exit 2
fi
extra=()
if [[ $# == 6 ]]; then
    names=(Script Trigger Object2D Cel2D Anim2D Brain Control TextBox SoundStatic SceneTransform Light LightCon)
    case $1 in
        it) addresses=(00418150 00421FE0 00439EF0 00418270 00436010 0041FB50 0041CDA0 00433F10 00436800 00418330 0042EDA0 00438870) ;;
        en) addresses=(00418140 00421FD0 00439F00 00418260 00436020 0041FB40 0041CD90 00433F20 00436810 00418320 0042EDB0 00438880) ;;
    esac
    extra+=(-DOM_RANGES)
    for i in "${!names[@]}"; do
        extra+=("-DOM_${names[i]}=sub_${addresses[i]}" "-Wl,--wrap=sub_${addresses[i]}")
    done
fi
case "$mode" in
    observe) ;;
    shadow|native|fixed-shadow|fixed-native)
        kind=${mode#fixed-}
        extra+=("-DOM_${kind^^}" -isystem "$chain/runtime/recomp32"
                "$root/tools/buffer_bridge.c" "$root/src/stream.c"
                -Wl,--wrap=sub_004031A0 -Wl,--wrap=_exit)
        if [[ $mode == fixed-* ]]; then
            extra+=(-DOM_TEST_CLOCK "-Wl,--wrap=sub_$seed" -Wl,--wrap=clock_gettime
                    -Wl,--wrap=hle_mono_ns "$root/tools/replay_clock.c")
        fi
        ;;
    *) echo "Unknown mode." >&2; exit 2 ;;
esac
libs=$(pkg-config --libs sdl2 SDL2_ttf libavcodec libavformat libavutil libswscale libswresample)
read -r -a libraries <<< "$libs"
gcc -std=gnu11 -O2 -g -Wall -Wextra -Werror "-D$flag" -I"$root/include" \
    "$root/tools/trace.c" "${extra[@]}" "$obj"/{hle_,gen_,runtime_}*.o \
    "-Wl,--wrap=sub_$scene" -Wl,--wrap=sub_00405D60 -Wl,--wrap=sub_004114E0 \
    -Wl,--wrap=sub_00411BA0 -Wl,--wrap=read -Wl,--wrap=hle_gdi_surface_dc \
    -Wl,--wrap=hle_gdi_release_dc -Wl,--wrap=hle_gdi_make_dib -Wl,--wrap=hle_dd_frame \
    "${libraries[@]}" -lpthread -lm -ldl -o "$out"
