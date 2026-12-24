"""Cuts the national road network into squares, the same way squares.py does for the West Coast.

The main roads are cut too, because all of them together are too big for a phone:
level 0 (highways) in 4 degree squares, level 1 (main roads) in 1 degree squares, level 2 (streets) in 0.25 degree squares.
"""
import json
import sys
from pathlib import Path

import squares as sq


def cut_roads(tiles, out):
    tiles, found = Path(tiles), {}
    for level, prefix in enumerate(("highways", "mainroads", "streets")):
        paths = sorted((tiles / str(level)).rglob("*.gph"))
        found[prefix] = sq.pack(((str(p.relative_to(tiles).with_suffix("")), p.read_bytes()) for p in paths), prefix, out)
        print(f"{prefix}: {len(paths)} squares, {sum(e[2] for e in found[prefix].values()) / 1e6:.0f} MB, biggest {max(e[2] for e in found[prefix].values()) / 1e6:.0f} MB")
    return found


if __name__ == "__main__":
    tiles, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    (out / "roads.json").write_text(json.dumps(cut_roads(tiles, out), separators=(",", ":")))
