#!/usr/bin/env bash
# A separate, instrumented Linux x86-64 link using the reference QA objects.
# The executable measures the same typed reads as the regular hybrid player.
set -euo pipefail
if [[ $# != 5 || ( $2 != native && $2 != shadow ) ]]; then
    echo "Usage: bash link_campaign.sh {en|it} {shadow|native} REF_BUILD PCRECOMP OUTPUT" >&2
    exit 2
fi
case "$1" in
    en) item=0043A1E0 weapon=0042FB70 sprite=0043FA80 seed=00444770 ;;
    it) item=0043A1D0 weapon=0042FB60 sprite=0043FB60 seed=00444850 ;;
    *) echo "Choose en or it." >&2; exit 2 ;;
esac
root=$(cd "$(dirname "$0")/.." && pwd -P)
build=$(realpath -e "$3")
chain=$(realpath -e "$4")
out=$(realpath -m "$5")
if [[ $out == "$root"/* || -e $5 || -L $5 || ! -d $(dirname "$out") ]]; then
    echo "Choose a fresh file in an existing external build directory." >&2
    exit 2
fi
# Accept only relative object paths and named wrapper symbols. In particular
# do not source a file from a build tree or glob stale translation units.
mapfile -t entries < "$build/campaign-obj/link.txt"
[[ ${entries[0]} == "mib-campaign-v1 ${1^^}" ]] || { echo "Wrong campaign build." >&2; exit 2; }
declare -A seen=()
inputs=()
for entry in "${entries[@]:1}"; do
    if [[ $entry =~ ^(obj|campaign-obj)/[a-zA-Z0-9_]+\.o$ && -f "$build/$entry" ]]; then
        inputs+=("$build/$entry")
    elif [[ $entry =~ ^-Wl,--wrap=[A-Za-z0-9_]+$ ]]; then
        inputs+=("$entry")
    else
        echo "Unexpected link entry." >&2
        exit 2
    fi
    [[ ! -v seen[$entry] ]] || { echo "Duplicate link entry." >&2; exit 2; }
    seen[$entry]=1
done
for entry in campaign-obj/{update,dsound,mib_campaign,mib_campaign_time}.o "-Wl,--wrap=sub_$seed"; do
    [[ -v seen[$entry] ]] || { echo "Incomplete campaign link." >&2; exit 2; }
done
libs=$(pkg-config --libs sdl2 SDL2_ttf libavcodec libavformat libavutil libswscale libswresample)
read -r -a libraries <<< "$libs"
gcc -std=gnu11 -O2 -Wall -Wextra -Werror -I"$root/include" -isystem "$chain/runtime/recomp32" \
    -DOM_CAMPAIGN -DOM_FILES -DOM_INVENTORY -DOM_PLAY_READS "-DOM_${1^^}" "-DOM_${2^^}" \
    "-DOM_Item=sub_$item" "-DOM_Weapon=sub_$weapon" "-DOM_Sprite2D=sub_$sprite" \
    "$root/tools/trace.c" "$root/tools/buffer_bridge.c" "$root/tools/inventory_bridge.c" \
    "$root/src/stream.c" "$root/src/inventory.c" "${inputs[@]}" \
    "-Wl,--wrap=sub_$item" "-Wl,--wrap=sub_$weapon" "-Wl,--wrap=sub_$sprite" \
    -Wl,--wrap=sub_00411BA0 -Wl,--wrap=sub_004031A0 -Wl,--wrap=read -Wl,--wrap=_exit \
    -Wl,--wrap=mib_qa_clock "${libraries[@]}" -lpthread -lm -ldl -o "$out"
