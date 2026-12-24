"""Asks one state's finished file for real addresses and places. Run after search_data.py, with STATE set."""
import glob
import os
import sqlite3

import pytest

import search_data as s

STATE = os.environ.get("STATE", "")
found = glob.glob("out-search/*.sqlite")
pytestmark = pytest.mark.skipif(not found, reason="no search file built")
BUILDINGS = {
    "OR": [("125 E 8th Ave", "Eugene", 44.0509, -123.0913), ("900 Court St NE", "Salem", 44.9387, -123.0301), ("411 W 8th St", "Medford", 42.3243, -122.8773)],
    "WA": [("600 4th Ave", "Seattle", 47.6040, -122.3300)], "CA": [("200 N Spring St", "Los Angeles", 34.0537, -118.2430), ("1021 O St", "Sacramento", 38.5757, -121.4954)],
    "TX": [("1100 Congress Ave", "Austin", 30.2747, -97.7404)], "NY": [("350 5th Ave", "New York", 40.7484, -73.9857)], "IL": [("233 S Wacker Dr", "Chicago", 41.8789, -87.6359)],
    "CO": [("200 E Colfax Ave", "Denver", 39.7393, -104.9848)], "DC": [("1600 Pennsylvania Ave NW", "Washington", 38.8977, -77.0365)], "HI": [("530 S King St", "Honolulu", 21.3045, -157.8556)]}


@pytest.fixture(scope="module")
def db():
    return sqlite3.connect(f"file:{found[0]}?mode=ro", uri=True)


@pytest.mark.parametrize("address, town, lat, lon", BUILDINGS.get(STATE, []))
def test_public_buildings_land_close(db, address, town, lat, lon):
    spot = s.geocode(db, address, town)
    assert spot, address
    away = s.meters(lat, lon, *spot)
    print(address, town, round(away), "m")
    assert away < 400


def test_has_the_places_people_need(db):
    counts = dict(db.execute("select kind, count(*) from places group by 1"))
    streets, towns = (db.execute(f"select count(*) from {t}").fetchone()[0] for t in ("streets", "towns"))
    print(STATE, os.path.getsize(found[0]) // 1_000_000, "MB", streets, "streets", towns, "towns", counts)
    assert {r[0] for r in db.execute("select distinct state from places")} == {STATE}
    if STATE == "VI":
        return
    for kind, least in {"hospital": 5, "pharmacy": 50, "food": 100, "fuel": 50, "police": 5, "fire": 15}.items():
        assert counts.get(kind, 0) >= least, kind
    assert streets > 2000


def test_fits_comfortably_on_a_phone(db):
    assert os.path.getsize(found[0]) < 200_000_000
