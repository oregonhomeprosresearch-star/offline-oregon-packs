"""Writes manifest.json: what is in a pack, how big it is, and how to check it arrived intact."""
import argparse
import hashlib
import json
from pathlib import Path

KINDS = {".pmtiles": "map", ".tar": "roads"}


def _sha256(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def make_manifest(files: list[Path], version: str, region: str, base_url: str) -> dict:
    entries = []
    for path in files:
        size = path.stat().st_size
        if size == 0:
            raise ValueError(f"{path.name} is empty")
        entries.append({
            "name": path.name,
            "kind": KINDS[path.suffix],
            "bytes": size,
            "sha256": _sha256(path),
            "url": f"{base_url}/{path.name}",
        })
    missing = set(KINDS.values()) - {e["kind"] for e in entries}
    if missing:
        raise ValueError(f"pack has no {' or '.join(sorted(missing))} file")
    return {"version": version, "region": region, "files": entries}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--version", required=True)
    p.add_argument("--region", required=True)
    p.add_argument("--base-url", required=True)
    p.add_argument("files", nargs="+", type=Path)
    a = p.parse_args()
    print(json.dumps(make_manifest(a.files, a.version, a.region, a.base_url), indent=2))
