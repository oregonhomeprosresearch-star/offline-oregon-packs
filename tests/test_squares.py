import hashlib
import json
import sqlite3
import tarfile

import pytest
from pmtiles.tile import Compression, TileType, zxy_to_tileid
from pmtiles.writer import Writer

import squares as sq

EUGENE = (44.0521, -123.0868)


def test_eugene_keys():
    assert sq.street_key(*EUGENE) == "2/000/772/067"
    assert sq.drawing_key(*EUGENE) == "10/161/372"


def test_trip_skips_no_square_between_far_apart_points():
    keys = sq.streets_along([(44.0, -123.1), (42.5, -123.1)])
    for step in range(151):
        assert sq.street_key(44.0 - step / 100, -123.1) in keys


def test_trip_includes_the_eight_neighbors():
    keys = sq.streets_along([EUGENE])
    assert len(keys) == 9
    assert sq.street_key(EUGENE[0] + .25, EUGENE[1] - .25) in keys


def test_box_covers_its_corners_and_stops_at_its_edge():
    keys = sq.streets_in((-123.8, 43.55, -121.8, 45.3))
    assert sq.street_key(43.55, -123.8) in keys and sq.street_key(45.29, -121.81) in keys
    assert sq.street_key(45.6, -122.6) not in keys


def test_drawings_cover_every_corner_of_a_street_square():
    keys = sq.drawings_covering({"2/000/772/067"})
    for lat in (44.0, 44.2499):
        for lon in (-123.25, -123.0001):
            assert sq.drawing_key(lat, lon) in keys


def test_packed_squares_read_back_exactly_and_parts_stay_small(tmp_path):
    blobs = {f"k{i}": bytes([i]) * (40 + i) for i in range(10)}
    index = sq.pack(((k, b) for k, b in blobs.items()), "streets", tmp_path, limit=100)
    parts = sorted(tmp_path.glob("streets-*.bin"))
    assert len(parts) > 1 and all(p.stat().st_size <= 100 for p in parts)
    for key, blob in blobs.items():
        name, offset, length, digest = index[key]
        assert (tmp_path / name).read_bytes()[offset:offset + length] == blob
        assert digest == hashlib.sha256(blob).hexdigest()


def test_square_bigger_than_a_part_is_refused(tmp_path):
    with pytest.raises(ValueError):
        sq.pack([("big", b"x" * 101)], "streets", tmp_path, limit=100)


@pytest.fixture
def coast(tmp_path):
    """A tiny real PMTiles file: the tiles above Eugene at zooms 0, 11, 12 and 14, plus one far away."""
    tiles = {(0, 0, 0): b"world", (11, 323, 744): b"z11", (12, 646, 1489): b"z12", (14, 2586, 5956): b"z14", (14, 2800, 6500): b"far"}
    path = tmp_path / "coast.pmtiles"
    with path.open("wb") as f:
        w = Writer(f)
        for zxy in sorted(tiles, key=lambda t: zxy_to_tileid(*t)):
            w.write_tile(zxy_to_tileid(*zxy), tiles[zxy])
        w.finalize({"tile_type": TileType.MVT, "tile_compression": Compression.GZIP, "min_lon_e7": 0, "min_lat_e7": 0, "max_lon_e7": 0,
                    "max_lat_e7": 0, "center_zoom": 0, "center_lon_e7": 0, "center_lat_e7": 0}, {"vector_layers": []})
    return path


def test_base_map_holds_only_low_zooms_with_mbtiles_row_order(coast, tmp_path):
    out = tmp_path / "base-map.mbtiles"
    sq.write_base_map(coast, out)
    rows = sqlite3.connect(out).execute("select zoom_level, tile_column, tile_row, tile_data from tiles order by 1").fetchall()
    assert rows == [(0, 0, 0, b"world"), (11, 323, 2 ** 11 - 1 - 744, b"z11")]
    meta = dict(sqlite3.connect(out).execute("select name, value from metadata"))
    assert meta["format"] == "pbf" and meta["maxzoom"] == "14" and "OpenStreetMap" in meta["attribution"]


def test_drawing_squares_unpack_to_their_own_tiles(coast, tmp_path):
    index = sq.pack(sq.drawing_squares(coast), "drawings", tmp_path)
    assert set(index) == {"10/161/372", "10/175/406"}
    name, offset, length, _ = index["10/161/372"]
    blob = (tmp_path / name).read_bytes()[offset:offset + length]
    assert list(sq.unpack_drawing(blob)) == [((12, 646, 1489), b"z12"), ((14, 2586, 5956), b"z14")]


def test_phone_folder_gets_base_plus_chosen_streets_only(tmp_path):
    tiles = tmp_path / "tiles"
    for key, body in {"0/000/001": b"hwy", "1/000/002": b"main", "2/000/772/067": b"eugene", "2/000/772/068": b"other"}.items():
        p = tiles / f"{key}.gph"; p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(body)
    out = tmp_path / "out"; out.mkdir()
    index = sq.build_roads(tiles, out)
    with tarfile.open(out / "base-roads.tar") as t:
        assert sorted(t.getnames()) == ["0/000/001.gph", "1/000/002.gph"]
    phone = tmp_path / "phone"
    sq.fill_phone(out, index, {"2/000/772/067", "2/999/999/999"}, phone)
    assert sorted(str(p.relative_to(phone)) for p in phone.rglob("*.gph")) == ["0/000/001.gph", "1/000/002.gph", "2/000/772/067.gph"]
    assert (phone / "2/000/772/067.gph").read_bytes() == b"eugene"


def test_index_lists_sizes_checksums_and_addresses(tmp_path):
    for name in ("base-roads.tar", "base-map.mbtiles", "streets-1.bin", "drawings-1.bin"):
        (tmp_path / name).write_bytes(name.encode())
    areas = [{"id": "a", "name": "A", "box": [0, 0, 1, 1]}]
    index = sq.make_index(tmp_path, "2026-12-23", "https://x/y", areas, {"s": 1}, {"d": 2})
    base = {f["name"]: f for f in index["base"]}
    assert base["base-roads.tar"] == {"name": "base-roads.tar", "bytes": 14, "url": "https://x/y/base-roads.tar",
                                      "sha256": hashlib.sha256(b"base-roads.tar").hexdigest()}
    assert {p["name"] for p in index["parts"]} == {"streets-1.bin", "drawings-1.bin"}
    assert index["areas"] == areas and index["version"] == "2026-12-23"
    json.dumps(index)


def test_index_refuses_a_missing_base_file(tmp_path):
    (tmp_path / "base-roads.tar").write_bytes(b"x")
    with pytest.raises(FileNotFoundError):
        sq.make_index(tmp_path, "v", "https://x", [], {}, {})
