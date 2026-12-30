#!/usr/bin/env bash
# Shallow-fetches the official repositories at the versions in config.json. Nothing inside them is executed.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
out="${1:?usage: fetch.sh <empty data directory>}"
mkdir -p "$out"
python3 -I - "$here/config.json" <<'PY' | while read -r name url ref; do
import json, sys
for name, (url, ref) in json.load(open(sys.argv[1]))["repos"].items():
    print(name, url, ref)
PY
  [ -d "$out/$name" ] && continue
  git init -q "$out/$name"
  git -C "$out/$name" -c core.hooksPath=/dev/null fetch -q --depth 1 "$url" "$ref"
  git -C "$out/$name" -c core.hooksPath=/dev/null -c advice.detachedHead=false checkout -q FETCH_HEAD
  echo "$name $ref"
done
