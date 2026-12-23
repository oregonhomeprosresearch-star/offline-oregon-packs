"""Makes eugene-fixture.zip: a complete tiny release around Eugene, for the app's own tests."""
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import squares as sq

BOX = (-123.2, 43.95, -122.9, 44.15)


def big_tile(level, size, lat, lon):
    n = f"{int((lat + 90) / size) * int(360 / size) + int((lon + 180) / size):06d}"
    return f"{level}/{n[:3]}/{n[3:]}"


if __name__ == "__main__":
    tiles, coast, out, version = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]), sys.argv[4]
    west, south, east, north = BOX
    corners = [(lat, lon) for lat in (south, north) for lon in (west, east)]
    keys = sq.streets_in(BOX) | {big_tile(0, 4, *c) for c in corners} | {big_tile(1, 1, *c) for c in corners}
    with tempfile.TemporaryDirectory() as work:
        small, release, cut = Path(work) / "tiles", Path(work) / "release", Path(work) / "eugene.pmtiles"
        release.mkdir()
        for key in keys:
            path = small / f"{key}.gph"
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(tiles / f"{key}.gph", path)
        subprocess.run(["go-pmtiles", "extract", coast, cut, "--bbox=" + ",".join(map(str, BOX))], check=True)
        streets = sq.build_roads(small, release)
        sq.write_base_map(cut, release / "base-map.mbtiles")
        drawings = sq.pack(sq.drawing_squares(cut), "drawings", release)
        areas = [{"id": "eugene", "name": "Eugene", "box": list(BOX)}]
        (release / "index.json").write_text(json.dumps(sq.make_index(release, version, "https://fixture.invalid", areas, streets, drawings)))
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for path in sorted(release.iterdir()):
                z.write(path, path.name)
