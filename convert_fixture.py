"""Turns the West Coast build's tiny Eugene release into the national layout, for the app's tests. Run once; the result is kept on the "us" release.

python convert_fixture.py eugene-fixture.zip out.zip
"""
import json
import sqlite3
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

import squares as sq
import us_index
import us_map

with tempfile.TemporaryDirectory() as work, zipfile.ZipFile(sys.argv[1]) as z:
    old, new = Path(work) / "old", Path(work) / "new"
    z.extractall(old); new.mkdir()
    index = json.loads((old / "index.json").read_text())
    found = {}
    with tarfile.open(old / "base-roads.tar") as t:
        roads = {m.name.removesuffix(".gph"): t.extractfile(m).read() for m in t.getmembers() if m.isfile()}
    for level, name in enumerate(("highways", "mainroads")):
        found[name] = sq.pack(sorted((k, v) for k, v in roads.items() if k.startswith(f"{level}/")), name, new)
    for name in ("streets", "drawings"):
        def read(entry):
            part, offset, length, _ = entry
            with (old / part).open("rb") as f:
                f.seek(offset)
                return f.read(length)
        found[name] = sq.pack(((k, read(e)) for k, e in sorted(index[name].items())), name, new)
    overview = new / "overview.mbtiles"
    overview.write_bytes((old / "base-map.mbtiles").read_bytes())
    db = sqlite3.connect(overview)
    tiles = [((zoom, x, 2 ** zoom - 1 - y), data) for zoom, x, y, data in db.execute("select * from tiles where zoom_level > 8 order by 1, 2, 3")]
    found["mid"] = sq.pack(us_map.cut(tiles, 8, 9, 11), "mid", new)
    db.execute("delete from tiles where zoom_level > 8")
    db.execute("update metadata set value = '8' where name = 'maxzoom'")
    db.commit(); db.execute("vacuum"); db.close()
    made = us_index.make(found.values(), "https://fixture.invalid", index["version"], overview)
    (new / "index.json").write_text(json.dumps(made))
    print({k: len(v) for k, v in found.items()}, [list(v) for k, v in found.items() if k != "drawings"])
    with zipfile.ZipFile(sys.argv[2], "w", zipfile.ZIP_DEFLATED) as out:
        for path in sorted(new.iterdir()):
            out.write(path, path.name)
