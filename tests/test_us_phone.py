"""Fills a pretend phone from the finished national files, the way the app does, and drives it. Set RELEASE_DIR to the folder.

Coast to coast works with every highway plus the streets around each end, so nobody has to save every state in between.
"""
import json
import os
from pathlib import Path

import pytest

import squares as sq
import us_index as ui

FOLDER = os.environ.get("RELEASE_DIR")
pytestmark = pytest.mark.skipif(not FOLDER, reason="no national files here")
TRIPS = {"Eugene to Miami": ((44.0521, -123.0868), (25.7617, -80.1918), 3100, 3700), "Los Angeles to New York": ((34.0522, -118.2437), (40.7128, -74.0060), 2600, 3000),
         "Bend to Boise": ((44.0582, -121.3153), (43.6150, -116.2023), 280, 350), "Anchorage to Fairbanks": ((61.2181, -149.9003), (64.8378, -147.7164), 340, 380)}


def around(lat, lon, reach=0.35):
    (r0, c0), (r1, c1) = sq._row_col(lat - reach, lon - reach), sq._row_col(lat + reach, lon + reach)
    return [[r, c0, c1] for r in range(r0, r1 + 1)]


@pytest.fixture(scope="module")
def phone(tmp_path_factory):
    where, squares = tmp_path_factory.mktemp("phone"), {}
    for group in json.loads((Path(FOLDER) / "roads.json").read_text()).values():
        squares.update(group)
    keys = {k for k in squares if k.startswith("0/")}
    for a, b, *_ in TRIPS.values():
        keys |= ui.wanted(around(*a), True) | ui.wanted(around(*b), True)
    total = 0
    for key in keys & squares.keys():
        name, offset, length, _ = squares[key]
        with (Path(FOLDER) / name).open("rb") as f:
            f.seek(offset)
            path = where / f"{key}.gph"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(f.read(length))
        total += length
    print(f"\n{total / 1e6:.0f} MB on the pretend phone")
    from valhalla import Actor, get_config
    c = get_config(tile_extract=str(where), tile_dir=str(where), verbose=False)
    c["mjolnir"].pop("tile_extract", None)
    c["loki"]["use_connectivity"] = False
    c["service_limits"]["auto"]["max_distance"] = 10_000_000.0
    return Actor(c)


@pytest.mark.parametrize("name", TRIPS)
def test_drive(phone, name):
    a, b, low, high = TRIPS[name]
    r = phone.route(json.dumps({"locations": [{"lat": p[0], "lon": p[1]} for p in (a, b)], "costing": "auto", "units": "miles"}))
    r = json.loads(r) if isinstance(r, str) else r
    miles = r["trip"]["summary"]["length"]
    print(f"{name}: {miles:.0f} miles")
    assert low < miles < high
