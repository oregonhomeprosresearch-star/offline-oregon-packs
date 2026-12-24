"""Makes the small national lists that ship inside the app: states, counties and towns.

states.json: [{id, name, box, rows}], where rows are [row, first column, last column] of the 0.25 degree squares each state touches.
counties.json: [[name, state, west, south, east, north], ...]   towns.json: [[name, lat, lon, people, state], ...]
Shapes: Census Bureau cartographic boundary files. Towns: 2020 census places, plus the towns already chosen for the West Coast.
"""
import csv
import io
import json
import re
import sys
import zipfile
from pathlib import Path

from shapely.geometry import box, shape
from shapely.prepared import prep
from shapely import STRtree, Point

import search_data as sd
import squares as sq

CB = "https://www2.census.gov/geo/tiger/GENZ2024/shp"
KEEP = {"AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "DC", "FL", "GA", "HI", "ID", "IL", "IN", "IA", "KS", "KY", "LA", "ME", "MD", "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH",
        "NJ", "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY", "PR", "VI"}


def parts(geometry):
    return list(geometry.geoms) if geometry.geom_type == "MultiPolygon" else [geometry]


def rows_of(geometry):
    cells = set()
    for part in parts(geometry):  # Alaska's islands cross the 180th meridian, so each piece is handled alone
        ready = prep(part)
        w, s, e, n = part.bounds
        (r0, c0), (r1, c1) = sq._row_col(s, w), sq._row_col(n, min(e, 179.999))
        for r in range(r0, r1 + 1):
            for c in range(c0, c1 + 1):
                west, south = c * sq.CELL - 180, r * sq.CELL - 90
                if ready.intersects(box(west, south, west + sq.CELL, south + sq.CELL)):
                    cells.add((r, c))
    rows = []
    for r, c in sorted(cells):
        if rows and rows[-1][0] == r and rows[-1][2] == c - 1:
            rows[-1][2] = c
        else:
            rows.append([r, c, c])
    return rows


def main(work, out, west_towns):
    work.mkdir(exist_ok=True); out.mkdir(exist_ok=True)
    states, shapes, by_fips = [], [], {}
    for item in sd.read_shapes(sd.fetch(f"{CB}/cb_2024_us_state_500k.zip", work / "states.zip")).iterShapeRecords():
        r = item.record.as_dict()
        if r["STUSPS"] not in KEEP:
            continue
        g = shape(item.shape.__geo_interface__)
        big = max(parts(g), key=lambda p: p.area) if r["STUSPS"] == "AK" else g
        states.append(dict(id=r["STUSPS"], name=r["NAME"], box=[round(v, 3) for v in big.bounds], rows=rows_of(g)))
        shapes.append(g); by_fips[r["STATEFP"]] = r["STUSPS"]
    order = [s["id"] for s in states]
    states.sort(key=lambda s: s["name"])
    print(len(states), "states and territories,", sum(c1 - c0 + 1 for s in states for _, c0, c1 in s["rows"]), "squares")
    counties = []
    for item in sd.read_shapes(sd.fetch(f"{CB}/cb_2024_us_county_500k.zip", work / "counties.zip")).iterShapeRecords():
        r = item.record.as_dict()
        if r["STATEFP"] in by_fips:
            g = shape(item.shape.__geo_interface__)
            w, s, e, n = g.bounds
            if e - w > 180:
                w, s, e, n = max(parts(g), key=lambda p: p.area).bounds
            counties.append([r["NAMELSAD"], by_fips[r["STATEFP"]], *(round(v, 3) for v in (w, s, e, n))])
    counties.sort()
    print(len(counties), "counties")

    tree = STRtree(shapes)
    def state_at(lat, lon):
        hits = tree.query(Point(lon, lat), predicate="within")
        return order[hits[0]] if len(hits) else ""
    towns = [[n, lat, lon, people, state_at(lat, lon)] for n, lat, lon, people in (t[:4] for t in json.loads(west_towns.read_text()))]
    print(len(towns), "towns kept from the West Coast list,", sum(1 for t in towns if not t[4]), "outside the US or offshore")
    # Head counts: 2024 estimates for cities, and the 2010 census for places that aren't cities.
    people = {}
    with zipfile.ZipFile(io.BytesIO(sd.get("https://www2.census.gov/geo/docs/maps-data/data/gazetteer/Gaz_places_national.zip"))) as z:
        for r in csv.DictReader(io.StringIO(z.read(z.namelist()[0]).decode("latin-1")), delimiter="\t"):
            people[r["GEOID"].strip()] = int(r["POP10"])
    for r in csv.DictReader(io.StringIO(sd.get("https://www2.census.gov/programs-surveys/popest/datasets/2020-2024/cities/totals/sub-est2024.csv").decode("latin-1"))):
        if r["SUMLEV"] in ("162", "170", "172") and r["PLACE"] != "00000":
            people[r["STATE"] + r["PLACE"]] = int(r["POPESTIMATE2024"])
    for fips, st in sorted(by_fips.items()):
        if st in ("CA", "OR", "WA"):
            continue
        if st == "VI":  # the Census has no places file for the Virgin Islands
            towns += [["Charlotte Amalie", 18.342, -64.931, 0, st], ["Cruz Bay", 18.331, -64.794, 0, st], ["Christiansted", 17.747, -64.703, 0, st], ["Frederiksted", 17.713, -64.883, 0, st]]
            continue
        spots = {}
        for r in csv.DictReader(io.StringIO(sd.get(f"https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2024_Gazetteer/2024_gaz_place_{fips}.txt").decode("utf-8")), delimiter="\t"):
            r = {k.strip(): (v or "").strip() for k, v in r.items() if k}
            spots[r["GEOID"]] = (r["NAME"], float(r["INTPTLAT"]), float(r["INTPTLONG"]))
        for geoid, (name, lat, lon) in spots.items():
            plain = re.sub(r" (city and borough|consolidated government.*|metropolitan government.*|unified government.*|metro government.*|urban county|city|town|village|borough|CDP|municipality|comunidad|zona urbana)( \(balance\))?$", "", name)
            towns.append([plain, round(lat, 3), round(lon, 3), people.get(geoid, 0), st])
    towns.sort()
    print(len(towns), "towns;", sum(1 for t in towns if t[3] == 0), "with no head count")
    for name, data in (("states", states), ("counties", counties), ("towns", towns)):
        path = out / f"{name}.json"
        path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")))
        print(path, path.stat().st_size)


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]))
