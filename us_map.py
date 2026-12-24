"""Cuts the national map drawings.

overview.mbtiles: the whole country, zooms 0 to 8. Every phone downloads it first.
mid-N.bin: zooms 9 to 11, in zoom 8 squares, saved with a state's main roads.
drawings-N.bin: zooms 12 to 14, in zoom 10 squares, saved with every street.
"""
import json
import sqlite3
import sys
import tempfile
from collections import Counter
from pathlib import Path

import squares as sq

LAYERS = (("mid", 8, 9, 11), ("drawings", 10, 12, 14))  # name, the zoom of its squares, first and last zoom inside


def cut(tiles, zoom, first, last):
    """Yields (key, bytes) for each square. Tiles arrive zoom by zoom and are too big together for memory, so they wait in a scratch file."""
    with tempfile.TemporaryFile() as scratch:
        found = {}
        for (z, x, y), data in tiles:
            if first <= z <= last:
                found.setdefault((x >> (z - zoom), y >> (z - zoom)), []).append((z, x, y, scratch.tell(), len(data)))
                scratch.write(data)
        for (px, py), parts in sorted(found.items()):
            blob = bytearray()
            for z, x, y, offset, length in parts:
                scratch.seek(offset)
                blob += sq.TILE_HEADER.pack(z, x, y, length) + scratch.read(length)
            yield f"{zoom}/{px}/{py}", bytes(blob)


def write_overview(pmtiles, out, last=8):
    sq.write_base_map(pmtiles, out, max_zoom=last)
    db = sqlite3.connect(out)
    db.execute("update metadata set value = ? where name = 'maxzoom'", (str(last),))
    db.execute("update metadata set value = 'United States' where name = 'name'")
    db.commit()
    db.close()


if __name__ == "__main__":
    pmtiles, out = sys.argv[1], Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    size, count = Counter(), Counter()
    for (z, x, y), data in sq._tiles(pmtiles)[1]:
        size[z] += len(data); count[z] += 1
    for z in sorted(size):
        print(f"zoom {z}: {count[z]} tiles, {size[z] / 1e6:.1f} MB")
    write_overview(pmtiles, out / "overview.mbtiles")
    print(f"overview: {(out / 'overview.mbtiles').stat().st_size / 1e6:.0f} MB")
    found = {}
    for name, *zooms in LAYERS:
        found[name] = sq.pack(cut(sq._tiles(pmtiles)[1], *zooms), name, out)
        print(f"{name}: {len(found[name])} squares, {sum(e[2] for e in found[name].values()) / 1e6:.0f} MB, biggest {max(e[2] for e in found[name].values()) / 1e6:.1f} MB")
    (out / "drawings.json").write_text(json.dumps(found, separators=(",", ":")))
