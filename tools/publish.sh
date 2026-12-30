#!/bin/bash
# Puts what GitHub built from main online: `tools/publish.sh`. Only on the Mac that has the key of the marketplace.
#
# GitHub makes the list and the programs (.github/workflows/build.yml), and can't sign them. This looks at that list, refuses it when
# it is not what this checkout says, shows what is new, and signs it. GitHub then checks the signature and puts all of it online
# (.github/workflows/publish.yml).
set -euo pipefail
cd "$(dirname "$0")/.."
site=https://chloevpin.github.io/Bloodcast-extensions
[ -z "$(git status --porcelain)" ] || { echo "publish.sh: there are changes that are not committed" >&2; exit 1; }
commit=$(git rev-parse HEAD)
run=$(gh run list --workflow build.yml --branch main --commit "$commit" --status success --limit 1 --json databaseId --jq '.[0].databaseId // empty')
[ -n "$run" ] || { echo "publish.sh: GitHub has not built ${commit:0:8} of main" >&2; exit 1; }
at=$(mktemp -d)
trap 'rm -rf "$at"' EXIT
gh run download "$run" --name list --dir "$at"
tools/market.py same "$at/list.txt"
curl -fsS "$site/list.txt" -o "$at/online.txt" 2>/dev/null || : > "$at/online.txt"
tools/market.py news "$at/online.txt" "$at/list.txt"
read -r -p "Sign it and put it online? [y/N] " answer
[ "$answer" = y ] || exit 1
gh workflow run publish.yml --ref main -f run="$run" -f signature="$(tools/sign.py "$at/list.txt")"
echo "On its way: https://github.com/ChloeVPin/Bloodcast-extensions/actions/workflows/publish.yml"
