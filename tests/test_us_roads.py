"""Drives the whole national road network. Set FULL_TILES to the Valhalla tile folder."""
import json
import os
import time

import pytest
from valhalla import Actor, get_config

TRIPS = {"Seattle to Miami": ((47.6062, -122.3321), (25.7617, -80.1918), 3000, 3700), "Los Angeles to New York": ((34.0522, -118.2437), (40.7128, -74.0060), 2600, 3000),
         "Eugene to Boise": ((44.0521, -123.0868), (43.6150, -116.2023), 400, 520), "El Paso to Bangor": ((31.7619, -106.4850), (44.8016, -68.7712), 2200, 2800),
         "Anchorage to Fairbanks": ((61.2181, -149.9003), (64.8378, -147.7164), 340, 380), "Honolulu to Haleiwa": ((21.3069, -157.8583), (21.5928, -158.1034), 25, 45),
         "Chicago to New Orleans": ((41.8781, -87.6298), (29.9511, -90.0715), 880, 980), "Duluth to Key West": ((46.7867, -92.1005), (24.5551, -81.7800), 1900, 2400)}


@pytest.fixture(scope="session")
def roads():
    folder = os.environ["FULL_TILES"]
    c = get_config(tile_extract=folder, tile_dir=folder, verbose=False)
    c["mjolnir"].pop("tile_extract", None)
    return Actor(c)


@pytest.mark.parametrize("name", TRIPS)
def test_trip(roads, name):
    a, b, low, high = TRIPS[name]
    began = time.time()
    r = roads.route(json.dumps({"locations": [{"lat": p[0], "lon": p[1]} for p in (a, b)], "costing": "auto", "units": "miles"}))
    r = json.loads(r) if isinstance(r, str) else r
    miles = r["trip"]["summary"]["length"]
    print(f"\n{name}: {miles:.0f} miles, {r['trip']['summary']['time'] / 3600:.1f} hours, found in {time.time() - began:.1f} s")
    assert low < miles < high
