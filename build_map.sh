#!/usr/bin/env bash
# Usage: build_map.sh <output folder>
# Cuts each region in regions.json out of the newest Protomaps daily map.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd); out=$1; mkdir -p "$out"

source_url=""
for days in 0 1 2 3 4 5 6 7; do
  url="https://build.protomaps.com/$(date -u -d "-$days days" +%Y%m%d).pmtiles"
  if curl -sfI "$url" > /dev/null; then source_url=$url; break; fi
done
[ -n "$source_url" ] || { echo "No Protomaps build found in the last 7 days" >&2; exit 1; }
echo "Cutting from $source_url"

bbox() { python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))[sys.argv[2]]["bbox"])' "$here/regions.json" "$1"; }
go-pmtiles extract "$source_url" "$out/map-willamette-valley.pmtiles" --bbox="$(bbox willamette-valley)"
go-pmtiles extract "$source_url" "$out/eugene-fixture.pmtiles" --bbox="$(bbox eugene-fixture)"
