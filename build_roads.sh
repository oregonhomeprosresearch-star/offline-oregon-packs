#!/usr/bin/env bash
# Usage: build_roads.sh <osm.pbf> <output folder>
# Writes roads-oregon.tar (the whole input) and eugene-fixture.tar (a small cut for app tests).
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
pbf=$(realpath "$1"); mkdir -p "$2"; out=$(realpath "$2")
work=$(mktemp -d); trap 'rm -rf "$work"' EXIT
mkdir "$work/tiles"
fixture_bbox=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["eugene-fixture"]["bbox"])' "$here/regions.json")

valhalla_build_config --mjolnir-tile-dir "$work/tiles" --mjolnir-tile-extract "$out/roads-oregon.tar" \
  --mjolnir-admin "$work/admins.sqlite" > "$work/valhalla.json"
valhalla_build_admins -c "$work/valhalla.json" "$pbf"
valhalla_build_tiles -c "$work/valhalla.json" "$pbf"
valhalla_build_extract -c "$work/valhalla.json" -O
valhalla_build_extract -c "$work/valhalla.json" -e "$out/eugene-fixture.tar" -b="$fixture_bbox" -O
