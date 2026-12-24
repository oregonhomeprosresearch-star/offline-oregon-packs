"""Asks the finished file for real addresses and places. Run after search_data.py."""
import glob
import sqlite3

import pytest

import search_data as s

found = glob.glob("out-search/search-*.sqlite")
pytestmark = pytest.mark.skipif(not found, reason="no search file built")


@pytest.fixture(scope="module")
def db():
    return sqlite3.connect(f"file:{found[0]}?mode=ro", uri=True)


@pytest.mark.parametrize("address, town, lat, lon", [
    ("125 E 8th Ave", "Eugene", 44.0509, -123.0913), ("900 Court St NE", "Salem", 44.9387, -123.0301), ("600 4th Ave", "Seattle", 47.6040, -122.3300),
    ("200 N Spring St", "Los Angeles", 34.0537, -118.2430), ("1021 O St", "Sacramento", 38.5757, -121.4954), ("100 N Riverside Ave", "Medford", 42.3269, -122.8716)])
def test_public_buildings_land_close(db, address, town, lat, lon):
    spot = s.geocode(db, address, town)
    assert spot, address
    away = s.meters(lat, lon, *spot)
    print(address, town, round(away), "m")
    assert away < 400


def test_every_state_has_every_kind(db):
    for state in ("CA", "OR", "WA"):
        counts = dict(db.execute("select kind, count(*) from places where state = ? group by 1", (state,)))
        print(state, counts)
        assert set(counts) == set(s.NAMES)
        assert counts["hospital"] > 40 and counts["pharmacy"] > 400 and counts["food"] > 1500


def test_places_near_eugene(db):
    near = db.execute("select name, note from places where kind = 'hospital' and lat between 43.9 and 44.2 and lon between -123.3 and -122.8").fetchall()
    print(near)
    assert len(near) >= 1


def test_fits_comfortably_on_a_phone(db):
    import os
    assert os.path.getsize(found[0]) < 400_000_000
