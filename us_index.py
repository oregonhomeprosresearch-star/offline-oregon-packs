"""Writes index.json for a national release: every square in every file, in the order it is stored.

{"version", "overview": {name, bytes, url, sha256}, "parts": [{"name", "url", "squares": "key length checksum\\n..."}]}
A square's place in its file is the sum of the lengths before it. The checksum is the first 16 letters of its SHA-256.
Also prints how big each state is, so a surprise shows up here and not on a phone.
"""
import hashlib
import json
import sys
from pathlib import Path

import squares as sq


def big(level, size, row, col):
    """The highway (level 0, 4 degrees) or main road (level 1, 1 degree) square holding a 0.25 degree cell."""
    step = int(size * 4)
    n = f"{(row // step) * int(360 / size) + col // step:06d}"
    return f"{level}/{n[:3]}/{n[3:]}"


def wanted(rows, streets):
    """The same rule as SquarePicker.swift: roads for the cells, and drawings covering them."""
    cells = {(r, c) for r, first, last in rows for c in range(first, last + 1)}
    local = {sq._street(r, c) for r, c in cells}
    close = sq.drawings_covering(local)
    keys = {big(0, 4, *c) for c in cells} | {big(1, 1, *c) for c in cells}
    keys |= {"8/{}/{}".format(*(int(v) >> 2 for v in k.split("/")[1:])) for k in close}
    return keys | local | close if streets else keys


def make(files, base_url, version, overview):
    parts = {}
    for squares in files:
        for key, (name, offset, length, digest) in squares.items():
            parts.setdefault(name, []).append((offset, key, length, digest[:16]))
    out = []
    for name, items in sorted(parts.items()):
        at = 0
        for offset, _, length, _ in sorted(items):
            if offset != at:
                raise ValueError(f"{name} has a gap at {at}")
            at += length
        out.append({"name": name, "url": f"{base_url}/{name}", "squares": "\n".join(f"{k} {n} {d}" for _, k, n, d in sorted(items))})
    with overview.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    return {"version": version, "overview": {"name": overview.name, "bytes": overview.stat().st_size, "url": f"{base_url}/{overview.name}", "sha256": digest}, "parts": out}


if __name__ == "__main__":
    folder, version, base_url = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
    files = [squares for name in ("roads.json", "drawings.json") for squares in json.loads((folder / name).read_text()).values()]
    index = make(files, base_url, version, folder / "overview.mbtiles")
    for part in index["parts"]:
        size = sum(int(line.split()[1]) for line in part["squares"].split("\n"))
        if (folder / part["name"]).stat().st_size != size:
            raise SystemExit(f"{part['name']} should be {size} bytes")
    (folder / "index.json").write_text(json.dumps(index, separators=(",", ":")))
    sizes = {k: v[2] for squares in files for k, v in squares.items()}
    print(f"{len(sizes)} squares, {sum(sizes.values()) / 1e9:.1f} GB, index {(folder / 'index.json').stat().st_size / 1e6:.1f} MB")
    print(f"highways everywhere: {sum(n for k, n in sizes.items() if k.startswith('0/')) / 1e6:.0f} MB")
    for state in json.loads(Path("places/states.json").read_text()):
        main, full = (sum(sizes.get(k, 0) for k in wanted(state["rows"], s)) / 1e6 for s in (False, True))
        print(f"{state['name']}: main roads {main:.0f} MB, every street {full:.0f} MB")
        if state["id"] not in ("PR", "VI") and main == 0:
            raise SystemExit("nothing for this state")
