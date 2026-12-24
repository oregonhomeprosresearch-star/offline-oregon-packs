"""Cuts the national road network and map into squares, the same way squares.py does for the West Coast.

The main roads are cut too, because all of them together are too big for a phone:
level 0 (highways) in 4 degree squares, level 1 (main roads) in 1 degree squares, level 2 (streets) in 0.25 degree squares.
"""
import argparse
import json
from pathlib import Path

import squares as sq


def cut_roads(tiles, out):
    tiles, found = Path(tiles), {}
    for level, prefix in enumerate(("highways", "mainroads", "streets")):
        paths = sorted((tiles / str(level)).rglob("*.gph"))
        found[prefix] = sq.pack(((str(p.relative_to(tiles).with_suffix("")), p.read_bytes()) for p in paths), prefix, out)
        print(f"{prefix}: {len(paths)} squares, {sum(e[2] for e in found[prefix].values()) / 1e6:.0f} MB, biggest {max(e[2] for e in found[prefix].values()) / 1e6:.0f} MB")
    return found


def cut_map(pmtiles, out):
    sq.write_base_map(pmtiles, Path(out) / "overview.mbtiles", max_zoom=7)
    print(f"overview: {(Path(out) / 'overview.mbtiles').stat().st_size / 1e6:.0f} MB")
    found = sq.pack(sq.drawing_squares(pmtiles), "drawings", out)
    print(f"drawings: {len(found)} squares, {sum(e[2] for e in found.values()) / 1e6:.0f} MB")
    return {"drawings": found}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--tiles"); p.add_argument("--map"); p.add_argument("--out", required=True)
    a = p.parse_args()
    Path(a.out).mkdir(parents=True, exist_ok=True)
    found = cut_roads(a.tiles, a.out) if a.tiles else cut_map(a.map, a.out)
    (Path(a.out) / ("roads.json" if a.tiles else "drawings.json")).write_text(json.dumps(found, separators=(",", ":")))
