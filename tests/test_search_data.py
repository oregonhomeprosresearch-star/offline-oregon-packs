"""Checks address packing, place rules and merging on small made-up data."""
import sqlite3

import search_data as s


def test_words_shorten_the_same_way_for_people_and_for_the_census():
    assert s.key("125 East Eighth Avenue") == "125 e 8th ave" == s.key("125 E 8th Ave")
    assert s.key("Cañon Dr.") == "canon dr"
    assert s.key("O'Farrell Street") == "ofarrell st"


def test_house_numbers_survive_packing():
    line = [(-123.0900, 44.0500), (-123.0880, 44.0500)]
    blob = s.pack_blocks([((101, 199), (100, 198), line), (None, (298, 200), [(-123.0880, 44.05), (-123.0860, 44.05)])], 44.05, -123.09)
    lat, lon = s.place_number(blob, 44.05, -123.09, 150)
    assert abs(lat - 44.05) < 1e-5 and abs(lon + 123.08898) < 3e-5
    assert s.place_number(blob, 44.05, -123.09, 298)[1] < s.place_number(blob, 44.05, -123.09, 202)[1]  # numbers that run backward
    assert s.place_number(blob, 44.05, -123.09, 999) is None


def test_finds_an_address_by_town_and_by_zip():
    db = sqlite3.connect(":memory:")
    line = [(-123.0900, 44.0500), (-123.0880, 44.0500)]
    s.write_addresses(db, [("Eugene", "OR", 44.05, -123.09), ("Salem", "OR", 44.94, -123.03)],
                      {("E 8th Ave", 0, "97401", "OR"): [((101, 199), (100, 198), line)], ("E 8th Ave", 1, "97301", "OR"): [((101, 199), None, [(-123.0, 44.9), (-123.1, 44.9)])]})
    assert abs(s.geocode(db, "125 East 8th Avenue, Suite 4", "Eugene")[0] - 44.05) < 1e-4
    assert abs(s.geocode(db, "125 E 8TH AVE", zipcode="97301-1234")[0] - 44.9) < 1e-4
    assert s.geocode(db, "125 Nowhere St", "Eugene") is None


def test_picnic_shelters_and_nursing_homes_are_not_shelters():
    assert s.osm_kind({"amenity": "shelter", "name": "Picnic Shelter 2"}) is None
    assert s.osm_kind({"amenity": "social_facility", "social_facility": "nursing_home"}) is None
    assert s.osm_kind({"amenity": "social_facility", "social_facility": "shelter", "social_facility:for": "homeless"}) == "shelter"


def test_never_lists_domestic_violence_shelters():
    assert s.osm_kind({"amenity": "social_facility", "social_facility": "shelter", "social_facility:for": "abused"}) is None
    assert s.osm_kind({"amenity": "social_facility", "social_facility": "shelter", "name": "Harbor House Women's Shelter"}) is None


def test_merge_joins_the_same_store_and_keeps_different_ones():
    def p(name, source, lat=44.05, lon=-123.09, **more):
        return {**dict(name=name, kind="pharmacy", address="", town="", state="OR", phone="", hours="", note="", lat=lat, lon=lon, source=source), **more}
    out = s.merge([p("Walgreens", "osm"), p("Walgreens #1234", "nppes", lat=44.0508, phone="541"), p("Bi-Mart Pharmacy", "nppes", lat=44.06)])
    assert [(x["name"], x["phone"]) for x in out] == [("Walgreens", "541"), ("Bi-Mart Pharmacy", "")]
