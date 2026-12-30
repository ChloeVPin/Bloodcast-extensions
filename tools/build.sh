#!/bin/bash
# Builds the extensions that are programs into out/SYSTEM/NAME/run: `tools/build.sh` for this computer, or on a Mac also
# `tools/build.sh macos-x64` for one with an Intel processor. Names behind the system build only those. What did not change stays.
# One that does not build is named at the end, and the script ends with 1.
# `tools/build.sh test [NAME...]` runs their tests instead, and those of the kit.
set -euo pipefail
cd "$(dirname "$0")/.."
root=$PWD
case "$(uname -sm)" in
    "Darwin arm64") here=macos-arm64 ;;
    "Linux x86_64") here=linux-x64 ;;
    "Linux aarch64") here=linux-arm64 ;;
    *) echo "build.sh: Blood does not run on $(uname -sm)" >&2; exit 1 ;;
esac
system=$here
case "${1:-}" in macos-* | linux-* | test) system=$1; shift ;; esac
how=(--opt z)
# Relocations that are packed need a newer Linux (glibc 2.36).
export BLOOD_NO_RELR=1
if [ "$system" = macos-x64 ] && [ "$here" = macos-arm64 ]; then
    # Blood 0.0.23 can only link this as one piece.
    how+=(--target x86_64-apple-macosx15.0 --lto=full)
elif [ "$system" != "$here" ] && [ "$system" != test ]; then
    echo "build.sh: $system can't be built on $here" >&2; exit 1
fi
export MACOSX_DEPLOYMENT_TARGET=15.0
names=("$@")
[ $# -gt 0 ] || for one in extensions/*/package.blood; do one=${one%/package.blood}; names+=("${one##*/}"); done
if [ "$system" = test ]; then
    all=$root/.build/all
    rm -rf "$all"
    mkdir -p "$all"
    cp -Rp kit "$all/kit"
    members='"kit"'
    for name in "${names[@]}"; do
        [ -f "extensions/$name/package.blood" ] || continue
        cp -Rp "extensions/$name" "$all/$name"
        members+=", \"$name\""
    done
    echo "Workspace { members: [$members] }" > "$all/workspace.blood"
    cd "$all" && exec blood test
fi
bad=()
for name in "${names[@]}"; do
    [ -f "extensions/$name/package.blood" ] || continue
    to=$root/out/$system/$name
    case $system in linux-*) ! grep -qx "only macos" "extensions/$name/about.txt" || continue ;; esac
    [ ! -f "$to/run" ] || [ -n "$(find "extensions/$name" kit -name '*.blood' -newer "$to/run" | head -1)" ] || continue
    # A folder of its own with only the kit beside it, so that nothing else has to be right.
    alone=$root/.build/$name
    mkdir -p "$alone"
    rm -rf "$alone/kit" "${alone:?}/$name"
    cp -Rp kit "$alone/kit"
    cp -Rp "extensions/$name" "$alone/$name"
    echo "Workspace { members: [\"kit\", \"$name\"] }" > "$alone/workspace.blood"
    mkdir -p "$to"
    # What it calls itself may differ from its folder.
    itself=$(sed -n 's/^ *name: *"\([^"]*\)".*/\1/p' "extensions/$name/package.blood" | head -1)
    if ! (cd "$alone" && blood build "$itself.main" -o "$to/run.new" "${how[@]}" >&2); then
        rm -f "$to/run.new"
        bad+=("$name")
        continue
    fi
    if [ "$(uname)" = Darwin ]; then
        strip -x "$to/run.new" 2>/dev/null
        codesign --force --sign - "$to/run.new" 2>/dev/null
    else
        strip "$to/run.new"
    fi
    mv "$to/run.new" "$to/run"
    echo "$system $name: $(($(wc -c < "$to/run") / 1024)) KB"
done
[ ${#bad[@]} -eq 0 ] || { echo "not right: ${bad[*]}" >&2; exit 1; }
