"""Cuts one West Coast road network and map into small squares, so a phone downloads only what it needs.

Street squares are Valhalla level 2 tiles, 0.25 degrees on each side. Drawing squares are zoom 10 map
squares holding every map tile below them at zooms 12 to 14. index.json says where each one starts.
"""
import argparse
import hashlib
import json
import math
import sqlite3
import struct
import tarfile
import tempfile
from pathlib import Path

from pmtiles.reader import MmapSource, Reader, all_tiles

PART_LIMIT = 1_900_000_000  # GitHub allows a little over 2 GB per release file
CELL = 0.25
BASE_MAX_ZOOM = 11
MAX_ZOOM = 14
TILE_HEADER = struct.Struct(">BIII")  # zoom, column, row, length
CREDIT = "© OpenStreetMap contributors"


def _row_col(lat, lon):
    return math.floor((lat + 90) / CELL), math.floor((lon + 180) / CELL)


def _street(row, col):
    n = f"{row * 1440 + col:09d}"
    return f"2/{n[:3]}/{n[3:6]}/{n[6:]}"


def street_key(lat, lon):
    return _street(*_row_col(lat, lon))


def streets_in(box):
    west, south, east, north = box
    (r0, c0), (r1, c1) = _row_col(south, west), _row_col(north, east)
    return {_street(r, c) for r in range(r0, r1 + 1) for c in range(c0, c1 + 1)}


def streets_along(points):
    touched = {_row_col(*p) for p in points}
    for (lat1, lon1), (lat2, lon2) in zip(points, points[1:]):
        steps = math.ceil(max(abs(lat2 - lat1), abs(lon2 - lon1)) / (CELL / 5))
        touched |= {_row_col(lat1 + (lat2 - lat1) * i / steps, lon1 + (lon2 - lon1) * i / steps) for i in range(1, steps)}
    return {_street(r + a, c + b) for r, c in touched for a in (-1, 0, 1) for b in (-1, 0, 1)}


def _tile(lat, lon, z=10):
    n = 2 ** z
    return int((lon + 180) / 360 * n), int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)


def drawing_key(lat, lon):
    return "10/{}/{}".format(*_tile(lat, lon))


def drawings_covering(streets):
    keys = set()
    for key in streets:
        row, col = divmod(int(key[2:].replace("/", "")), 1440)
        south, west = row * CELL - 90, col * CELL - 180
        x0, y0 = _tile(south + CELL, west)
        x1, y1 = _tile(south, west + CELL)
        keys |= {f"10/{x}/{y}" for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)}
    return keys


def pack(items, prefix, out, limit=PART_LIMIT):
    """Writes (key, bytes) pairs into numbered parts. Returns {key: [part, offset, length, sha256]}."""
    index, part, used, f = {}, 0, 0, None
    try:
        for key, blob in items:
            if len(blob) > limit:
                raise ValueError(f"{key} is bigger than one part")
            if f is None or used + len(blob) > limit:
                if f:
                    f.close()
                part, used = part + 1, 0
                f = (Path(out) / f"{prefix}-{part}.bin").open("wb")
            f.write(blob)
            index[key] = [f"{prefix}-{part}.bin", used, len(blob), hashlib.sha256(blob).hexdigest()]
            used += len(blob)
    finally:
        if f:
            f.close()
    return index


def _tiles(pmtiles):
    f = Path(pmtiles).open("rb")
    return Reader(MmapSource(f)).metadata(), all_tiles(MmapSource(f))


def write_base_map(pmtiles, out, max_zoom=BASE_MAX_ZOOM):
    """The low zooms as one MBTiles file. The phone adds drawing squares to this same file later."""
    metadata, tiles = _tiles(pmtiles)
    Path(out).unlink(missing_ok=True)
    db = sqlite3.connect(out)
    db.execute("create table metadata (name text, value text)")
    db.execute("create table tiles (zoom_level integer, tile_column integer, tile_row integer, tile_data blob)")
    db.executemany("insert into metadata values (?, ?)", {
        "name": "West Coast", "format": "pbf", "minzoom": "0", "maxzoom": str(MAX_ZOOM), "attribution": CREDIT,
        "json": json.dumps({"vector_layers": metadata.get("vector_layers", [])})}.items())
    db.executemany("insert into tiles values (?, ?, ?, ?)",
                   ((z, x, 2 ** z - 1 - y, data) for (z, x, y), data in tiles if z <= max_zoom))
    db.execute("create unique index tile_index on tiles (zoom_level, tile_column, tile_row)")
    db.commit()
    db.close()


def drawing_squares(pmtiles):
    """Yields (key, bytes) for each zoom 10 square: its tiles above the base zoom, each behind a TILE_HEADER."""
    with tempfile.TemporaryFile() as scratch:  # tiles arrive zoom by zoom, and are too big together for memory
        found = {}
        for (z, x, y), data in _tiles(pmtiles)[1]:
            if BASE_MAX_ZOOM < z <= MAX_ZOOM:
                found.setdefault((x >> (z - 10), y >> (z - 10)), []).append((z, x, y, scratch.tell(), len(data)))
                scratch.write(data)
        for (px, py), tiles in sorted(found.items()):
            blob = bytearray()
            for z, x, y, offset, length in tiles:
                scratch.seek(offset)
                blob += TILE_HEADER.pack(z, x, y, length) + scratch.read(length)
            yield f"10/{px}/{py}", bytes(blob)


def unpack_drawing(blob):
    at = 0
    while at < len(blob):
        z, x, y, length = TILE_HEADER.unpack_from(blob, at)
        at += TILE_HEADER.size
        yield (z, x, y), blob[at:at + length]
        at += length


def build_roads(tiles, out):
    tiles, out = Path(tiles), Path(out)
    with tarfile.open(out / "base-roads.tar", "w") as t:
        for path in sorted([*(tiles / "0").rglob("*.gph"), *(tiles / "1").rglob("*.gph")]):
            t.add(path, arcname=str(path.relative_to(tiles)))
    streets = sorted((tiles / "2").rglob("*.gph"))
    return pack(((str(p.relative_to(tiles).with_suffix("")), p.read_bytes()) for p in streets), "streets", out)


def fill_phone(release, streets_index, keys, phone):
    """Does what the app does: main roads everywhere, plus the chosen street squares that exist."""
    release, phone = Path(release), Path(phone)
    if not (phone / "0").exists():
        phone.mkdir(parents=True, exist_ok=True)
        with tarfile.open(release / "base-roads.tar") as t:
            t.extractall(phone, filter="data")
    for key in sorted(keys & streets_index.keys()):
        name, offset, length, digest = streets_index[key]
        with (release / name).open("rb") as f:
            f.seek(offset)
            blob = f.read(length)
        if hashlib.sha256(blob).hexdigest() != digest:
            raise ValueError(f"{key} does not match its checksum")
        path = phone / f"{key}.gph"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(blob)


def make_index(out, version, base_url, areas, streets, drawings):
    out = Path(out)

    def entry(path):
        with path.open("rb") as f:
            digest = hashlib.file_digest(f, "sha256").hexdigest()
        return {"name": path.name, "bytes": path.stat().st_size, "url": f"{base_url}/{path.name}", "sha256": digest}

    return {"version": version, "base": [entry(out / n) for n in ("base-roads.tar", "base-map.mbtiles")],
            "parts": [entry(p) for p in sorted(out.glob("*.bin"))], "areas": areas, "streets": streets, "drawings": drawings}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for name in ("--tiles", "--coast", "--out", "--areas", "--version", "--base-url"):
        p.add_argument(name, required=True)
    a = p.parse_args()
    Path(a.out).mkdir(parents=True, exist_ok=True)
    street_index = build_roads(a.tiles, a.out)
    write_base_map(a.coast, Path(a.out) / "base-map.mbtiles")
    drawing_index = pack(drawing_squares(a.coast), "drawings", a.out)
    index = make_index(a.out, a.version, a.base_url, json.loads(Path(a.areas).read_text()), street_index, drawing_index)
    (Path(a.out) / "index.json").write_text(json.dumps(index, separators=(",", ":")))
