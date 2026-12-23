"""Checks a finished road file. Set ROADS_TAR to its path; without it these tests fail, never skip."""
import json
import math
import os
from pathlib import Path

import pytest
from valhalla import Actor, get_config

EUGENE = (44.0521, -123.0868)
DESTINATIONS = {
    "University of Oregon": (44.0448, -123.0726),
    "Springfield": (44.0462, -123.0220),
    "Eugene Airport": (44.1246, -123.2120),
    "Veneta": (44.0488, -123.3512),
    "Junction City": (44.2193, -123.2056),
    "Creswell": (43.9179, -123.0245),
    "Cottage Grove": (43.7976, -123.0595),
    "Oakridge": (43.7465, -122.4617),
    "Corvallis": (44.5646, -123.2620),
    "Salem": (44.9429, -123.0351),
}


def straight_line_m(a, b):
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371000 * math.asin(math.sqrt(h))


@pytest.fixture(scope="session")
def engine(tmp_path_factory):
    tar = Path(os.environ["ROADS_TAR"])
    return Actor(get_config(tile_extract=str(tar), tile_dir=str(tmp_path_factory.mktemp("t")), verbose=False))


@pytest.mark.parametrize("name", DESTINATIONS)
def test_route_from_downtown_eugene(engine, name):
    end = DESTINATIONS[name]
    answer = engine.route(json.dumps({
        "locations": [{"lat": p[0], "lon": p[1]} for p in (EUGENE, end)],
        "costing": "auto", "units": "miles", "format": "osrm",
        "voice_instructions": True, "banner_instructions": True,
    }))
    answer = json.loads(answer) if isinstance(answer, str) else answer
    assert answer["code"] == "Ok"
    route = answer["routes"][0]
    assert any(s.get("voiceInstructions") for leg in route["legs"] for s in leg["steps"])
    ratio = route["distance"] / straight_line_m(EUGENE, end)
    assert 0.9 <= ratio <= 2.5, f"{name}: road distance is {ratio:.2f}x the straight line"


def test_road_file_is_under_1_gb():
    assert Path(os.environ["ROADS_TAR"]).stat().st_size < 1_000_000_000
