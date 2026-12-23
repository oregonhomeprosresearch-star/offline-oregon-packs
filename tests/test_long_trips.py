"""Drives the finished release the way the phone would, and compares it with the full road network.

Set RELEASE_DIR to the release files and FULL_TILES to the uncut Valhalla tile folder. Without them these fail, never skip.
"""
import json
import os
from pathlib import Path

import pytest
from valhalla import Actor, get_config
from valhalla.utils import decode_polyline

import squares as sq

EUGENE, SEATTLE, LA = (44.0521, -123.0868), (47.6062, -122.3321), (34.0522, -118.2437)
MEDFORD, REDDING = (42.3265, -122.8756), (40.5865, -122.3917)
TRIPS = {"Seattle to LA": (SEATTLE, LA), "LA to Seattle": (LA, SEATTLE), "Eugene to LA": (EUGENE, LA),
         "Seattle to Medford": (SEATTLE, MEDFORD), "Redding to LA": (REDDING, LA)}
LOST = {"I-5 near Weed": (41.4226, -122.3861), "side street in Weed": (41.4240, -122.3840),
        "I-5 near Red Bluff": (40.1785, -122.2358), "downtown Red Bluff": (40.1776, -122.2380),
        "10 miles off I-5 near Corning": (39.9277, -122.0300), "Kettleman City": (35.9880, -119.9615)}
LOCAL = {"University of Oregon": (44.0448, -123.0726), "Springfield": (44.0462, -123.0220), "Eugene Airport": (44.1246, -123.2120),
         "Veneta": (44.0488, -123.3512), "Junction City": (44.2193, -123.2056), "Creswell": (43.9179, -123.0245),
         "Cottage Grove": (43.7976, -123.0595), "Oakridge": (43.7465, -122.4617), "Corvallis": (44.5646, -123.2620), "Salem": (44.9429, -123.0351)}


def engine(folder):
    c = get_config(tile_extract=str(folder), tile_dir=str(folder), verbose=False)
    c["mjolnir"].pop("tile_extract", None)
    c["mjolnir"].update(max_cache_size=120_000_000, use_lru_mem_cache=True)
    c["loki"]["use_connectivity"] = False  # it refuses trips between saved areas
    return Actor(c)


def drive(actor, a, b):
    r = actor.route(json.dumps({"locations": [{"lat": p[0], "lon": p[1]} for p in (a, b)], "costing": "auto", "units": "miles",
                                "format": "osrm", "voice_instructions": True, "banner_instructions": True}))
    r = json.loads(r) if isinstance(r, str) else r
    assert r["code"] == "Ok"
    return r["routes"][0]


release = Path(os.environ["RELEASE_DIR"])
index = json.loads((release / "index.json").read_text())


def saved_areas():
    return set().union(*(sq.streets_in(a["box"]) for a in index["areas"]))


@pytest.fixture(scope="session")
def full():
    return engine(Path(os.environ["FULL_TILES"]))


@pytest.fixture(scope="session")
def trip_streets(tmp_path_factory):
    """Planned on main roads and saved areas first, as the app will, then widened to every road along the way."""
    first = tmp_path_factory.mktemp("first")
    sq.fill_phone(release, index["streets"], saved_areas(), first)
    actor = engine(first)

    def streets(a, b):
        return sq.streets_along([(lat, lon) for lon, lat in decode_polyline(drive(actor, a, b)["geometry"])])
    return streets


@pytest.fixture(scope="session")
def phone(tmp_path_factory, trip_streets):
    folder = tmp_path_factory.mktemp("phone")
    sq.fill_phone(release, index["streets"], saved_areas() | trip_streets(SEATTLE, LA) | trip_streets(EUGENE, LA), folder)
    return engine(folder)


def same(a, b):
    assert abs(a["distance"] - b["distance"]) < 1609
    assert any(s.get("voiceInstructions") for leg in a["legs"] for s in leg["steps"])


@pytest.mark.parametrize("name", TRIPS)
def test_long_trip_matches_the_full_network(phone, full, name):
    same(drive(phone, *TRIPS[name]), drive(full, *TRIPS[name]))


@pytest.mark.parametrize("name", LOST)
def test_wrong_turn_gets_a_new_route(phone, full, name):
    same(drive(phone, LOST[name], LA), drive(full, LOST[name], LA))


@pytest.mark.parametrize("name", LOCAL)
def test_local_route_from_downtown_eugene(phone, full, name):
    same(drive(phone, EUGENE, LOCAL[name]), drive(full, EUGENE, LOCAL[name]))


def _bytes(entries, keys):
    return sum(entries[k][2] for k in keys & entries.keys())


def test_first_download_is_under_500_mb():
    size = sum(f["bytes"] for f in index["base"])
    print(f"\nFirst download: {size / 1e6:.0f} MB")
    for a in index["areas"]:
        s = sq.streets_in(a["box"])
        print(f"{a['name']}: {_bytes(index['streets'], s) / 1e6:.0f} MB roads, {_bytes(index['drawings'], sq.drawings_covering(s)) / 1e6:.0f} MB drawings")
    assert size < 500_000_000


def test_saving_eugene_to_la_adds_at_most_500_mb(trip_streets):
    have, trip = saved_areas(), trip_streets(EUGENE, LA)
    roads = _bytes(index["streets"], trip - have)
    maps = _bytes(index["drawings"], sq.drawings_covering(trip) - sq.drawings_covering(have))
    print(f"\nEugene to LA adds {roads / 1e6:.0f} MB roads + {maps / 1e6:.0f} MB drawings")
    assert roads + maps <= 500_000_000


def test_every_part_fits_in_a_github_release():
    assert all(p["bytes"] <= sq.PART_LIMIT for p in index["parts"])
