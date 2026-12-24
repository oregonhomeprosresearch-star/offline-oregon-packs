"""Builds one file per state that the phone searches with no signal: street addresses, towns and useful places.

Addresses come from the Census Bureau's address ranges, so a house number is placed along its block
rather than on its exact roof. Places come from OpenStreetMap and US government lists. Parts of the
places step follow Harbor's pipeline (MIT License, Copyright (c) 2026 Harbor contributors).
"""
import argparse
import csv
import gzip
import hashlib
import io
import json
import math
import re
import sqlite3
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

ALL = {"01": "AL", "02": "AK", "04": "AZ", "05": "AR", "06": "CA", "08": "CO", "09": "CT", "10": "DE", "11": "DC", "12": "FL", "13": "GA", "15": "HI", "16": "ID", "17": "IL",
       "18": "IN", "19": "IA", "20": "KS", "21": "KY", "22": "LA", "23": "ME", "24": "MD", "25": "MA", "26": "MI", "27": "MN", "28": "MS", "29": "MO", "30": "MT", "31": "NE",
       "32": "NV", "33": "NH", "34": "NJ", "35": "NM", "36": "NY", "37": "NC", "38": "ND", "39": "OH", "40": "OK", "41": "OR", "42": "PA", "44": "RI", "45": "SC", "46": "SD",
       "47": "TN", "48": "TX", "49": "UT", "50": "VT", "51": "VA", "53": "WA", "54": "WV", "55": "WI", "56": "WY", "72": "PR", "78": "VI"}
STATES = {}  # the one state being built, set in main
TIGER = "https://www2.census.gov/geo/tiger/TIGER2025"
AGENT = {"User-Agent": "offline-oregon-packs (github.com/oregonhomeprosresearch-star/offline-oregon-packs)"}

# The app has the same table in SearchText.swift. Change both together.
SHORT = {
    "street": "st", "avenue": "ave", "av": "ave", "boulevard": "blvd", "drive": "dr", "road": "rd", "lane": "ln", "court": "ct",
    "circle": "cir", "place": "pl", "highway": "hwy", "parkway": "pkwy", "terrace": "ter", "trail": "trl", "square": "sq",
    "route": "rte", "loop": "lp", "alley": "aly", "north": "n", "south": "s", "east": "e", "west": "w", "northeast": "ne", "northwest": "nw",
    "southeast": "se", "southwest": "sw", "saint": "st", "mount": "mt", "fort": "ft", "first": "1st", "second": "2nd", "third": "3rd",
    "fourth": "4th", "fifth": "5th", "sixth": "6th", "seventh": "7th", "eighth": "8th", "ninth": "9th", "tenth": "10th",
}


def words(text):
    plain = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower().replace("'", "")
    return [SHORT.get(w, w) for w in re.findall(r"[a-z0-9]+", plain)]


def key(text):
    return " ".join(words(text))


# MARK: packing address ranges

def put(out, n):
    while n > 127:
        out.append(n & 127 | 128)
        n >>= 7
    out.append(n)


def zig(n):
    return n * 2 if n >= 0 else -n * 2 - 1


def simplify(points, tolerance=1.0e-4):
    """Keeps the bends that matter, so a number on a curved road still lands on it."""
    if len(points) < 3:
        return points
    (x0, y0), (x1, y1) = points[0], points[-1]
    dx, dy = x1 - x0, y1 - y0
    size = math.hypot(dx, dy)
    def off(p):
        return abs(dy * (p[0] - x0) - dx * (p[1] - y0)) / size if size else math.hypot(p[0] - x0, p[1] - y0)
    far = max(range(1, len(points) - 1), key=lambda i: off(points[i]))
    if off(points[far]) <= tolerance:
        return [points[0], points[-1]]
    return simplify(points[:far + 1], tolerance)[:-1] + simplify(points[far:], tolerance)


def pack_blocks(blocks, lat, lon):
    """Each block: flags (1 left, 2 right, points << 2), number ranges, then points as steps of 0.00001 degrees."""
    out = bytearray()
    y, x = round(lat * 1e5), round(lon * 1e5)
    for left, right, points in blocks:
        put(out, (1 if left else 0) | (2 if right else 0) | len(points) << 2)
        for side in (left, right):
            if side:
                put(out, side[0])
                put(out, zig(side[1] - side[0]))
        for plon, plat in points:
            ny, nx = round(plat * 1e5), round(plon * 1e5)
            put(out, zig(ny - y))
            put(out, zig(nx - x))
            y, x = ny, nx
    return bytes(out)


def unpack_blocks(blob, lat, lon):
    at = 0
    def get():
        nonlocal at
        n = shift = 0
        while True:
            b = blob[at]
            at += 1
            n |= (b & 127) << shift
            if b < 128:
                return n
            shift += 7
    def zag():
        n = get()
        return n >> 1 if n & 1 == 0 else -(n + 1 >> 1)
    y, x = round(lat * 1e5), round(lon * 1e5)
    while at < len(blob):
        flags = get()
        sides = []
        for bit in (1, 2):
            if flags & bit:
                start = get()
                sides.append((start, start + zag()))
        points = []
        for _ in range(flags >> 2):
            y += zag()
            x += zag()
            points.append((x / 1e5, y / 1e5))
        yield sides, points


def along(points, part):
    scale = math.cos(math.radians(points[0][1]))
    steps = [math.hypot((b[0] - a[0]) * scale, b[1] - a[1]) for a, b in zip(points, points[1:])]
    left = sum(steps) * part
    for (a, b), step in zip(zip(points, points[1:]), steps):
        if left <= step and step:
            return a[1] + (b[1] - a[1]) * left / step, a[0] + (b[0] - a[0]) * left / step
        left -= step
    return points[-1][1], points[-1][0]


def place_number(blob, lat, lon, number):
    """(lat, lon) for a house number, or None. The side of the street with the same odd or even numbers wins."""
    second = None
    for sides, points in unpack_blocks(blob, lat, lon):
        for start, end in sides:
            if min(start, end) <= number <= max(start, end):
                spot = along(points, 0.5 if start == end else (number - start) / (end - start))
                if number % 2 == start % 2:
                    return spot
                second = second or spot
    return second


# MARK: downloads

def get(url, data=None, tries=5):
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=AGENT), timeout=300) as r:
                return r.read()
        except Exception as error:
            print(f"retry {attempt + 1} of {url[:110]}: {error}", file=sys.stderr)
            if attempt == tries - 1:
                raise
            time.sleep(4 * 2 ** attempt)


def fetch(url, path):
    path = Path(path)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(".part")
        for attempt in range(5):
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=300) as r, part.open("wb") as f:
                    while chunk := r.read(1 << 20):
                        f.write(chunk)
                break
            except Exception as error:
                print(f"retry {attempt + 1} of {url}: {error}", file=sys.stderr)
                if attempt == 4:
                    raise
                time.sleep(4 * 2 ** attempt)
        part.rename(path)
    return path


# MARK: addresses

def number(text):
    text = (text or "").strip()
    return int(text) if text.isdigit() and 0 < int(text) < 1_000_000 else None


def span(a, b):
    a, b = number(a), number(b)
    return (a, b) if a and b else None


def read_shapes(path):
    import shapefile
    with zipfile.ZipFile(path) as z:
        stem = next(n[:-4] for n in z.namelist() if n.endswith(".shp"))
        parts = {ext: io.BytesIO(z.read(f"{stem}.{ext}")) for ext in ("shp", "shx", "dbf")}
    return shapefile.Reader(**parts, encoding="utf-8", encodingErrors="replace")


def read_towns(work):
    from shapely.geometry import shape
    towns, shapes = [], []
    for fips, state in STATES.items():
        for item in read_shapes(fetch(f"{TIGER}/PLACE/tl_2025_{fips}_place.zip", work / f"place-{fips}.zip")).iterShapeRecords():
            r = item.record.as_dict()
            towns.append((r["NAME"], state, float(r["INTPTLAT"]), float(r["INTPTLON"])))
            shapes.append(shape(item.shape.__geo_interface__))
    return towns, shapes


def read_streets(work, towns, shapes):
    """{(name, town index, zip): [block, ...]}"""
    import numpy as np
    from shapely import STRtree, points as make_points
    tree = STRtree(shapes)
    listing = get(f"{TIGER}/ADDRFEAT/").decode()
    files = sorted(set(re.findall(rf"tl_2025_(?:{'|'.join(STATES)})\d{{3}}_addrfeat\.zip", listing)))
    if not files:
        raise SystemExit("The Census has no address files for this state")
    rows = []
    zips = defaultdict(Counter)
    for name in files:
        state = STATES[name[8:10]]
        blocks, middles = [], []
        for item in read_shapes(fetch(f"{TIGER}/ADDRFEAT/{name}", work / name)).iterShapeRecords():
            r = item.record.as_dict()
            left, right = span(r["LFROMHN"], r["LTOHN"]), span(r["RFROMHN"], r["RTOHN"])
            line = [(p[0], p[1]) for p in item.shape.points]
            if not r["FULLNAME"] or not (left or right) or len(line) < 2:
                continue
            blocks.append((r["FULLNAME"].strip(), state, (r["ZIPL"] or r["ZIPR"] or "").strip(), left, right, simplify(line)))
            middles.append(line[len(line) // 2])
        if not blocks:
            continue
        found = np.full(len(blocks), -1)
        who, which = tree.query(make_points(np.array(middles)), predicate="within")
        found[who] = which
        for block, town in zip(blocks, found):
            if town >= 0 and block[2]:
                zips[block[2]][int(town)] += 1
            rows.append((*block, int(town)))
    streets = defaultdict(list)
    seen = set()
    for name, state, zipcode, left, right, line, town in rows:
        if town < 0 and zips.get(zipcode):  # outside city limits: the town most of that zip code belongs to
            town = zips[zipcode].most_common(1)[0][0]
        same = (name, zipcode, left, right, line[0], line[-1])
        if same not in seen:
            seen.add(same)
            streets[(name, town, zipcode, state)].append((left, right, line))
    return streets


def write_addresses(db, towns, streets):
    db.execute("create table towns (id integer primary key, name text, state text, lat real, lon real)")
    db.executemany("insert into towns values (?, ?, ?, ?, ?)", ((i, *t) for i, t in enumerate(towns)))
    db.execute("create virtual table towns_find using fts5(name, content='')")
    db.executemany("insert into towns_find (rowid, name) values (?, ?)", ((i, f"{key(t[0])} {t[1].lower()}") for i, t in enumerate(towns)))
    db.execute("create table streets (id integer primary key, name text, town integer, state text, zip text, lat real, lon real, blocks blob)")
    db.execute("create virtual table streets_find using fts5(street, town, content='')")
    for i, ((name, town, zipcode, state), blocks) in enumerate(sorted(streets.items()), 1):
        blocks.sort(key=lambda b: min(b[0] or b[1]))
        middle = blocks[len(blocks) // 2][2]
        lon, lat = (round(v, 5) for v in middle[len(middle) // 2])
        db.execute("insert into streets values (?, ?, ?, ?, ?, ?, ?, ?)",
                   (i, name, town if town >= 0 else None, state, zipcode, lat, lon, pack_blocks(blocks, lat, lon)))
        where = f"{towns[town][0] if town >= 0 else ''} {zipcode} {state}"
        db.execute("insert into streets_find (rowid, street, town) values (?, ?, ?)", (i, key(name), key(where)))


def geocode(db, address, town="", zipcode=""):
    """Finds one address the way the app does. Used to place government lists and to check the file."""
    parts = words(re.split(r"\b(?:ste|suite|unit|apt|bldg|building|fl|floor|rm|room)\b|#", address or "", flags=re.I)[0])
    if len(parts) < 2 or not parts[0].isdigit():
        return None
    house, street = int(parts[0]), parts[1:]
    tries = []
    if zipcode:
        tries.append((street, [zipcode[:5]]))
    if town:
        tries.append((street, words(town)))
    for names, where in tries:
        find = " AND ".join([f'street:"{w}"' for w in names] + [f'town:"{w}"' for w in where])
        for row in db.execute("select s.blocks, s.lat, s.lon from streets_find f join streets s on s.id = f.rowid where streets_find match ? limit 40", (find,)):
            if spot := place_number(*row, house):
                return spot
    return None


# MARK: places

NAMES = {"hospital": "Hospital", "urgent": "Urgent care", "clinic": "Clinic", "pharmacy": "Pharmacy", "shelter": "Shelter", "foodbank": "Food bank",
         "food": "Groceries", "water": "Drinking water", "fuel": "Gas station", "gun": "Gun store", "police": "Police", "fire": "Fire station",
         "government": "Government office"}


def osm_kind(tags):
    amenity, shop, office = tags.get("amenity"), tags.get("shop"), tags.get("office")
    if any(tags.get(k) == "yes" for k in ("disused", "abandoned")) or tags.get("access") in ("private", "no"):
        return None
    if amenity == "social_facility":
        kind, people = tags.get("social_facility", ""), tags.get("social_facility:for", "")
        # Never list places that keep their address private for safety.
        if re.search(r"abuse|victim|violence|women", people + " " + tags.get("name", ""), re.I):
            return None
        if kind in ("food_bank", "soup_kitchen"):
            return "foodbank"
        # amenity=shelter is left out on purpose: it means picnic shelters, bus stops and lean-tos.
        return "shelter" if kind == "shelter" else None
    if amenity == "hospital":
        return "hospital"
    if amenity in ("clinic", "doctors"):
        return "urgent" if tags.get("urgent_care") == "yes" or "urgent care" in tags.get("name", "").lower() else "clinic"
    if amenity == "pharmacy":
        return "pharmacy"
    if shop in ("supermarket", "grocery", "convenience", "greengrocer", "farm", "general"):
        return "food"
    if shop in ("weapons", "gun", "guns", "firearms"):
        return "gun"
    if amenity == "fuel":
        return "fuel"
    if amenity in ("drinking_water", "water_point") or (tags.get("man_made") == "water_tap" and tags.get("drinking_water") == "yes"):
        return None if tags.get("drinking_water") == "no" else "water"
    if amenity == "police":
        return "police"
    if amenity == "fire_station":
        return "fire"
    if amenity in ("townhall", "courthouse", "post_office") or office == "government":
        return "government" if tags.get("name") else None
    return None


def osm_places(work):
    import osmium
    out = []
    for state in STATES.values():
        source = work / f"{state}-places.osm.pbf"  # made by the workflow with osmium tags-filter
        if not source.exists():
            print("no OpenStreetMap file for", state)
            continue
        for o in osmium.FileProcessor(str(source)).with_areas().with_filter(osmium.filter.KeyFilter("amenity", "shop", "office", "man_made")):
            tags = {t.k: t.v for t in o.tags}
            kind = osm_kind(tags)
            if not kind:
                continue
            if o.is_node():
                lat, lon = o.location.lat, o.location.lon
            elif o.is_area():
                ring = [n for outer in o.outer_rings() for n in outer if n.location.valid()]
                if not ring:
                    continue
                lat, lon = sum(n.lat for n in ring) / len(ring), sum(n.lon for n in ring) / len(ring)
            else:
                continue
            out.append(dict(name=tags.get("name") or tags.get("brand") or tags.get("operator") or NAMES[kind], kind=kind,
                            address=" ".join(filter(None, (tags.get("addr:housenumber"), tags.get("addr:street")))), town=tags.get("addr:city", ""),
                            state=state, phone=tags.get("phone") or tags.get("contact:phone") or "", hours=tags.get("opening_hours", ""),
                            note="Emergency room" if kind == "hospital" and tags.get("emergency") == "yes" else "", lat=lat, lon=lon, source="osm"))
    return out


def title(text):
    text = " ".join((text or "").split())
    return re.sub(r"[A-Za-z]+('[A-Za-z]+)?", lambda m: m.group(0).capitalize(), text) if text.isupper() else text


def official_places(db, work):
    out, missed = [], Counter()
    def add(source, kind, name, address, town, state, zipcode="", phone="", note="", lat=None, lon=None):
        if lat is None:
            spot = geocode(db, address, town, zipcode)
            if not spot:
                missed[source] += 1
                return
            lat, lon = spot
        out.append(dict(name=title(name), kind=kind, address=title(address), town=title(town), state=state, phone=phone, hours="", note=note, lat=lat, lon=lon, source=source))
    wanted = set(STATES.values())

    about = json.loads(get("https://data.cms.gov/provider-data/api/1/metastore/schemas/dataset/items/xubh-q36u"))
    sheet = next(d.get("downloadURL") or d["data"]["downloadURL"] for d in about["distribution"])
    for r in csv.DictReader(io.StringIO(get(sheet).decode("utf-8", "replace"))):
        if r["State"] in wanted:
            er = r.get("Emergency Services", "").lower().startswith("y")
            add("cms", "hospital", r["Facility Name"], r["Address"], r.get("City/Town") or r.get("City", ""), r["State"], r["ZIP Code"],
                r.get("Telephone Number") or r.get("Phone Number", ""), "Emergency room" if er else "No emergency room listed")

    sites = "https://data.hrsa.gov/DataDownload/DD_Files/Health_Center_Service_Delivery_and_LookAlike_Sites.csv"
    errors = []
    for r in csv.DictReader(io.StringIO(get(sites).decode("utf-8-sig", "replace"))):
        if r.get("Site State Abbreviation") not in wanted or r.get("Site Status Description", "Active") != "Active":
            continue
        try:
            lat, lon = float(r["Geocoding Artifact Address Primary Y Coordinate"]), float(r["Geocoding Artifact Address Primary X Coordinate"])
        except (KeyError, ValueError):
            continue
        address, town, zipcode = r.get("Site Address", ""), r.get("Site City", ""), r.get("Site Postal Code", "")
        if not address or re.search(r"shelter|mobile", r["Site Name"], re.I):
            continue
        add("hrsa", "clinic", r["Site Name"], address, town, r["Site State Abbreviation"], zipcode, r.get("Site Telephone Number", ""),
            "Community health center", lat, lon)
        if spot := geocode(db, address, town, zipcode):
            errors.append(meters(lat, lon, *spot))

    service = "https://services1.arcgis.com/RLQu0rK7h4kbsBq5/arcgis/rest/services/snap_retailer_location_data/FeatureServer/0/query?"
    keep = {"Super Store", "Supermarket", "Grocery Store", "Convenience Store", "Farmers and Markets"}
    for state in sorted(wanted):
        offset = 0
        while True:
            page = json.loads(get(service + urllib.parse.urlencode(dict(where=f"State='{state}'", outFields="*", returnGeometry="false", f="json",
                                                                        resultOffset=offset, resultRecordCount=1000, orderByFields="ObjectId"))))
            if "error" in page:
                raise SystemExit(f"USDA list failed: {page['error']}")
            for item in page["features"]:
                r = item["attributes"]
                if r.get("Store_Type") in keep and r.get("Latitude"):
                    add("usda", "food", r["Store_Name"], r.get("Store_Street_Address") or "", r.get("City") or "", state, lat=r["Latitude"], lon=r["Longitude"], note="Takes SNAP")
            offset += len(page["features"])
            if not page["features"] or not page.get("exceededTransferLimit"):
                break

    with gzip.open(work / "nppes.csv.gz", "rt", encoding="utf-8") as f:  # made once for every state by filter_nppes
        for state, kind, name, address, town, zipcode, phone in csv.reader(f):
            if state in wanted:
                add("nppes", kind, name, address, town, state, zipcode, phone)
    errors.sort()
    print(f"addresses not found: {dict(missed)}; {len(errors)} health centers checked against their official location"
          + (f", half within {errors[len(errors) // 2]:.0f} m, 90% within {errors[len(errors) * 9 // 10]:.0f} m" if errors else ""))
    return out


def filter_nppes(work):
    """The national list of health providers is about 1 GB zipped. This keeps community pharmacies and urgent care only."""
    month = re.search(r"NPPES_Data_Dissemination_\w+?_\d{4}(?:_V2)?\.zip", get("https://download.cms.gov/nppes/NPI_Files.html").decode())
    big, at, rows = fetch("https://download.cms.gov/nppes/" + month.group(0), work / "nppes.zip"), "Provider Business Practice Location Address ", 0
    with zipfile.ZipFile(big) as z, gzip.open(work / "nppes.csv.gz", "wt", encoding="utf-8", newline="") as f:
        out = csv.writer(f)
        sheet = next(n for n in z.namelist() if n.startswith("npidata_pfile") and "fileheader" not in n.lower())
        for r in csv.DictReader(io.TextIOWrapper(z.open(sheet), "utf-8", "replace")):
            if r["Entity Type Code"] != "2" or r["NPI Deactivation Date"]:
                continue
            code = next((r[f"Healthcare Provider Taxonomy Code_{i}"] for i in range(1, 16) if r[f"Healthcare Provider Primary Taxonomy Switch_{i}"] == "Y"), "")
            kind = "pharmacy" if code == "3336C0003X" else "urgent" if code == "261QU0200X" else None
            if kind:
                rows += 1
                out.writerow([r[at + "State Name"], kind, r["Provider Other Organization Name"] or r["Provider Organization Name (Legal Business Name)"],
                              r["Provider First Line Business Practice Location Address"], r[at + "City Name"], r[at + "Postal Code"][:5], r[at + "Telephone Number"]])
    big.unlink()
    print(f"{month.group(0)}: {rows} pharmacies and urgent care centers")


def meters(lat1, lon1, lat2, lon2):
    return math.hypot((lat2 - lat1) * 111_320, (lon2 - lon1) * 111_320 * math.cos(math.radians(lat1)))


RANK = {"cms": 0, "osm": 1, "hrsa": 2, "usda": 3, "nppes": 4}


def merge(places):
    """The same store often appears in two lists. Keeps the first and fills in what it lacked."""
    grid, kept = defaultdict(list), []
    for p in sorted(places, key=lambda p: RANK[p["source"]]):
        cell = (p["kind"], round(p["lat"] * 500), round(p["lon"] * 400))
        mine = set(words(p["name"]))
        twin = None
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                for q in grid[(cell[0], cell[1] + dy, cell[2] + dx)]:
                    away = meters(p["lat"], p["lon"], q["lat"], q["lon"])
                    alike = mine & q["words"] - {"the", "of", "and", "store", "market", "pharmacy", "inc", "llc"}
                    if away < 250 and alike or (away < 60 and p["source"] != q["source"] and p["kind"] != "clinic"):
                        twin = twin or q
        if twin and p["source"] != twin["source"]:
            for field in ("address", "town", "phone", "note"):
                twin[field] = twin[field] or p[field]
        elif not (twin and twin["name"] == p["name"] and meters(p["lat"], p["lon"], twin["lat"], twin["lon"]) < 60):
            p["words"] = mine
            grid[cell].append(p)
            kept.append(p)
    return kept


def write_places(db, places):
    db.execute("create table places (id integer primary key, name text, kind text, address text, town text, state text, phone text, hours text, note text, source text, lat real, lon real)")
    db.execute("create virtual table places_find using fts5(name, town, content='')")
    for i, p in enumerate(sorted(places, key=lambda p: (p["kind"], p["lat"])), 1):
        if p["kind"] == "hospital" and not p["note"]:
            p["note"] = "Emergency room not confirmed"
        state = p["state"]
        db.execute("insert into places values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                   (i, p["name"], p["kind"], p["address"], p["town"], state, p["phone"], p["hours"], p["note"], p["source"], round(p["lat"], 5), round(p["lon"], 5)))
        db.execute("insert into places_find (rowid, name, town) values (?, ?, ?)", (i, key(f"{p['name']} {NAMES[p['kind']]}"), key(f"{p['town']} {state}")))
    db.execute("create index places_near on places (kind, lat)")


def main():
    args = argparse.ArgumentParser()
    args.add_argument("--work", type=Path, default=Path("work-search"))
    args.add_argument("--out", type=Path, default=Path("out-search"))
    args.add_argument("--state", help="Two letters, or nppes to prepare the list every state shares")
    args.add_argument("--version")
    args.add_argument("--base-url")
    args = args.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    args.work.mkdir(parents=True, exist_ok=True)
    if args.state == "nppes":
        return filter_nppes(args.work)
    STATES.update({fips: state for fips, state in ALL.items() if state == args.state})
    path = args.out / f"{args.state}-{args.version}.sqlite"
    path.unlink(missing_ok=True)
    db = sqlite3.connect(path)
    db.execute("pragma journal_mode = off")
    db.execute("pragma synchronous = off")
    towns, shapes = read_towns(args.work)
    streets = read_streets(args.work, towns, shapes)
    write_addresses(db, towns, streets)
    print(f"{len(towns)} towns, {len(streets)} streets, {sum(map(len, streets.values()))} blocks")
    db.commit()
    places = merge(osm_places(args.work) + official_places(db, args.work))
    write_places(db, places)
    print("places:", dict(Counter(p["kind"] for p in places)))
    db.execute("create table about (key text primary key, value text)")
    db.executemany("insert into about values (?, ?)", {"version": args.version, "format": "1",
        "credit": "Addresses: US Census Bureau. Places: © OpenStreetMap contributors, CMS, HRSA, USDA"}.items())
    db.commit()
    for name in ("towns_find", "streets_find", "places_find"):
        db.execute(f"insert into {name}({name}) values ('optimize')")
    db.commit()
    db.execute("vacuum")
    db.close()
    digest = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1 << 22):
            digest.update(chunk)
    (args.out / f"{args.state}.json").write_text(json.dumps(dict(version=args.version, file=dict(
        name=path.name, bytes=path.stat().st_size, sha256=digest.hexdigest(), url=f"{args.base_url}/{path.name}"))))
    print(f"{path.name}: {path.stat().st_size / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
