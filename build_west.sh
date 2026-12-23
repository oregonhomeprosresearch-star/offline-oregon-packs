#!/usr/bin/env bash
# Usage: build_west.sh <work folder>
# Builds one road network for three states (kept if already there) and one map file for the whole coast.
set -euo pipefail
work=${1:?work folder}; mkdir -p "$work/roads/tiles"; work=$(realpath "$work")
if [ ! -f "$work/roads/done" ]; then
  for s in washington oregon california; do
    curl -fsSL --retry 3 -o "$work/$s.osm.pbf" "https://download.geofabrik.de/north-america/us/$s-latest.osm.pbf"
  done
  valhalla_build_config --mjolnir-tile-dir "$work/roads/tiles" --mjolnir-admin "$work/admins.sqlite" > "$work/valhalla.json"
  valhalla_build_admins -c "$work/valhalla.json" "$work"/*.osm.pbf > "$work/admins.log" 2>&1 || { tail -40 "$work/admins.log"; exit 1; }
  valhalla_build_tiles -c "$work/valhalla.json" "$work"/*.osm.pbf > "$work/tiles.log" 2>&1 || { tail -40 "$work/tiles.log"; exit 1; }
  touch "$work/roads/done"
fi
url=""
for days in 0 1 2 3 4 5 6 7; do
  try="https://build.protomaps.com/$(date -u -d "-$days days" +%Y%m%d).pmtiles"
  if curl -sfI "$try" > /dev/null; then url=$try; break; fi
done
[ -n "$url" ] || { echo "No Protomaps build found in the last 7 days" >&2; exit 1; }
go-pmtiles extract "$url" "$work/coast.pmtiles" --bbox=-125,32.3,-114,49.1 --maxzoom=14
