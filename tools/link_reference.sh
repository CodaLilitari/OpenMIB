#!/usr/bin/env bash
# Link an optional Linux x86-64 experiment from an existing reference build.
set -euo pipefail
media=
if [[ $# == 7 && ( $6 == files || $6 == inventory || $6 == actions ) ]]; then
    media=$(realpath -e "$7")
    set -- "$1" "$2" "$3" "$4" "$5" "$6"
fi
check_use=
if [[ $# == 6 && $6 == check-use && $2 == shadow ]]; then
    check_use=1
    set -- "$1" "$2" "$3" "$4" "$5" inventory
fi
triggers=
if [[ $# == 6 && $6 == triggers ]]; then
    triggers=1
    set -- "$1" "$2" "$3" "$4" "$5" writes
fi
writes=
if [[ $# == 6 && $6 == writes ]]; then
    if [[ $2 != fixed-sync-shadow && $2 != fixed-sync-native ]]; then
        echo "Use fixed-sync-shadow or fixed-sync-native for the save comparison." >&2
        exit 2
    fi
    writes=1
    set -- "$1" "$2" "$3" "$4" "$5" actions
fi
actions=
if [[ $# == 6 && $6 == actions ]]; then
    actions=1
    set -- "$1" "$2" "$3" "$4" "$5" inventory
fi
inventory=
if [[ $# == 6 && $6 == inventory ]]; then
    if [[ $2 == observe ]]; then
        echo "Choose a shadow or native build to test inventory reads." >&2
        exit 2
    fi
    inventory=1
    set -- "$1" "$2" "$3" "$4" "$5" files
fi
if [[ $# != 5 && ( $# != 6 || ( $6 != ranges && $6 != prefixes && $6 != files ) ) ]]; then
    echo "Usage: bash link_reference.sh {it|en} {observe|shadow|native|fixed-shadow|fixed-native|fixed-mix-shadow|fixed-mix-native|fixed-sync-shadow|fixed-sync-native} OBJ PCRECOMP OUTPUT [ranges|prefixes|files|inventory|actions|check-use|writes|triggers]" >&2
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
if [[ -n $triggers ]]; then
    extra+=(-DOM_TRIGGERS "$root/tools/empty_trigger.c" -Wl,--wrap=sub_00402870 -Wl,--wrap=sub_0040FCC0)
    case $1 in
        it) extra+=(-Wl,--wrap=sub_0042CF40 -Wl,--wrap=sub_0043A8C0) ;;
        en) extra+=(-Wl,--wrap=sub_0042CF50 -Wl,--wrap=sub_0043A8D0) ;;
    esac
fi
if [[ -n $writes ]]; then
    extra+=(-DOM_WRITES -Wl,--wrap=sub_00411CD0 "$root/tools/weapon_store.c")
fi
if [[ -n $check_use ]]; then
    extra+=(-Wl,--wrap=main "$root/tests/linked_weapon.c")
fi
play=
if [[ -n $inventory && -n $media && $mode == native ]]; then
    play=1
    extra+=(-DOM_PLAY_READS)
else
    extra+=("-Wl,--wrap=sub_$scene" -Wl,--wrap=sub_00405D60 -Wl,--wrap=sub_004114E0)
fi
if [[ -n $inventory ]]; then
    extra+=(-DOM_INVENTORY "$root/tools/inventory_bridge.c" "$root/src/inventory.c")
fi
if [[ -n $actions ]]; then
    extra+=(-DOM_ACTIONS "$root/tools/weapon_bridge.c" -Wl,--wrap=sub_00425870)
    case $1 in
        it) extra+=(-Wl,--wrap=sub_0042F920 -Wl,--wrap=sub_00443A62 -Wl,--wrap=sub_00423C80) ;;
        en) extra+=(-Wl,--wrap=sub_0042F930 -Wl,--wrap=sub_00443982 -Wl,--wrap=sub_00423C60) ;;
    esac
fi
# Only the DirectSound object may read the test counter. The screen pacing
# loop must keep using real elapsed time or it can wait forever.
cursor_obj=
if [[ $mode == fixed-sync-* ]]; then
    cursor_obj=$(mktemp "${TMPDIR:-/tmp}/openmib-dsound.XXXXXXXX")
    trap 'rm -f -- "$cursor_obj"' EXIT
    extra+=(-DOM_TEST_CURSOR)
fi
objects=()
for object in "$obj"/{hle_,gen_,runtime_}*.o; do
    case ${object##*/} in
        hle_ddraw.o|hle_screen.o|hle_dsound.o|runtime_mib_host.o|runtime_mib_avi.o)
            if [[ -n $media ]]; then object="$media/${object##*/}"; fi
            ;;
    esac
    if [[ -n $cursor_obj && ${object##*/} == hle_dsound.o ]]; then
        objcopy --redefine-sym SDL_GetPerformanceCounter=om_replay_counter \
                --redefine-sym SDL_GetPerformanceFrequency=om_replay_frequency "$object" "$cursor_obj"
        object=$cursor_obj
    fi
    objects+=("$object")
done
if [[ -n $media ]]; then
    extra+=(-DOM_LINK_MEDIA -Wl,--wrap=main -Wl,--wrap=hle_host_path
            "$media/om_media.o" "$media/om_movie.o" "$media/om_host.o")
fi
if [[ $# == 6 ]]; then
    names=(Script Trigger Object2D Cel2D Anim2D Brain Control TextBox SoundStatic SceneTransform Light LightCon)
    case $1 in
        it) addresses=(00418150 00421FE0 00439EF0 00418270 00436010 0041FB50 0041CDA0 00433F10 00436800 00418330 0042EDA0 00438870) ;;
        en) addresses=(00418140 00421FD0 00439F00 00418260 00436020 0041FB40 0041CD90 00433F20 00436810 00418320 0042EDB0 00438880) ;;
    esac
    extra+=(-DOM_RANGES)
    if [[ $6 == prefixes || $6 == files ]]; then
        # Two readers already used for shots also appear here (Script and SoundStatic).
        names+=(Anim Model Sound Health Ammo Weapon Item Element Actor ScrptObj Object Platform Creature Sprite2D)
        case $1 in
            it) addresses+=(00416810 00420FB0 004336C0 00410BB0 0041FF50 0042FB60 0043A1D0 0041D670 0042D2E0 0042A140 00426C10 00427E60 0043EE60 0043FB60) ;;
            en) addresses+=(00416800 00420FA0 004336D0 00410BB0 0041FF40 0042FB70 0043A1E0 0041D660 0042D2F0 0042A150 00426C10 00427E70 0043EE70 0043FA80) ;;
        esac
        extra+=(-DOM_PREFIXES)
    fi
    if [[ $6 == files ]]; then
        names+=(Game PlayerMovie Frame2D Player Palette Movie SoundMgr Level Variable Font)
        case $1 in
            it) addresses+=(004046E0 00408A20 00408B60 0040FF50 00410320 00417330 0041F4C0 00432340 0043F220 0043F7B0) ;;
            en) addresses+=(004046E0 00408A20 00408B60 0040FF50 00410320 00417320 0041F4B0 00432350 0043F230 0043F6D0) ;;
        esac
        extra+=(-DOM_FILES)
    fi
    for i in "${!names[@]}"; do
        if [[ -n $play ]]; then
            case ${names[i]} in
                Item|Weapon|Sprite2D) ;;
                *) continue ;;
            esac
        fi
        extra+=("-DOM_${names[i]}=sub_${addresses[i]}" "-Wl,--wrap=sub_${addresses[i]}")
    done
fi
case "$mode" in
    observe) ;;
    shadow|native|fixed-shadow|fixed-native|fixed-mix-shadow|fixed-mix-native|fixed-sync-shadow|fixed-sync-native)
        kind=${mode##*-}
        extra+=("-DOM_${kind^^}" -isystem "$chain/runtime/recomp32"
                "$root/tools/buffer_bridge.c" "$root/src/stream.c"
                -Wl,--wrap=sub_004031A0 -Wl,--wrap=_exit)
        if [[ $mode == fixed-* ]]; then
            extra+=(-DOM_TEST_CLOCK "-Wl,--wrap=sub_$seed" -Wl,--wrap=clock_gettime
                    -Wl,--wrap=hle_mono_ns "$root/tools/replay_clock.c")
            if [[ $mode == fixed-sync-* ]]; then
                extra+=(-DOM_TEST_TIMER -isystem "$chain/runtime/win32hle" -Wl,--wrap=win32hle_register
                        "$root/tools/replay_timer.c")
            fi
            if [[ $mode == fixed-mix-* || $mode == fixed-sync-* ]]; then
                read -r -a flags <<< "$(pkg-config --cflags sdl2)"
                extra+=(-DOM_TEST_MIX "${flags[@]}" -Wl,--wrap=SDL_OpenAudioDevice
                        -Wl,--wrap=SDL_PauseAudioDevice "$root/tools/replay_audio.c")
            fi
        fi
        ;;
    *) echo "Unknown mode." >&2; exit 2 ;;
esac
libs=$(pkg-config --libs sdl2 SDL2_ttf libavcodec libavformat libavutil libswscale libswresample)
read -r -a libraries <<< "$libs"
if [[ -n $media ]]; then libraries+=(-lz); fi
gcc -std=gnu11 -O2 -g -Wall -Wextra -Werror "-D$flag" -I"$root/include" \
    "$root/tools/trace.c" "${extra[@]}" "${objects[@]}" \
    -Wl,--wrap=sub_00411BA0 -Wl,--wrap=read -Wl,--wrap=hle_gdi_surface_dc \
    -Wl,--wrap=hle_gdi_release_dc -Wl,--wrap=hle_gdi_make_dib -Wl,--wrap=hle_dd_frame \
    "${libraries[@]}" -lpthread -lm -ldl -o "$out"
