import hashlib
import pytest
from make_manifest import make_manifest

BASE = "https://example.com/releases/download/v1"


@pytest.fixture
def pack(tmp_path):
    roads, area = tmp_path / "roads-oregon.tar", tmp_path / "map-willamette-valley.pmtiles"
    roads.write_bytes(b"roads" * 1000)
    area.write_bytes(b"map" * 700)
    return [roads, area]


def test_sizes_and_checksums_match_files_on_disk(pack):
    m = make_manifest(pack, "2026-12-22", "willamette-valley", BASE)
    assert (m["version"], m["region"]) == ("2026-12-22", "willamette-valley")
    for path, entry in zip(pack, m["files"], strict=True):
        assert entry["name"] == path.name
        assert entry["bytes"] == path.stat().st_size
        assert entry["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
        assert entry["url"] == f"{BASE}/{path.name}"


def test_both_kinds_are_labelled(pack):
    m = make_manifest(pack, "2026-12-22", "willamette-valley", BASE)
    assert [f["kind"] for f in m["files"]] == ["roads", "map"]


def test_missing_file_raises(pack):
    pack[0].unlink()
    with pytest.raises(FileNotFoundError):
        make_manifest(pack, "2026-12-22", "willamette-valley", BASE)


def test_pack_without_a_map_is_refused(pack):
    with pytest.raises(ValueError, match="map"):
        make_manifest(pack[:1], "2026-12-22", "willamette-valley", BASE)


def test_empty_file_is_refused(pack):
    pack[1].write_bytes(b"")
    with pytest.raises(ValueError, match="empty"):
        make_manifest(pack, "2026-12-22", "willamette-valley", BASE)
