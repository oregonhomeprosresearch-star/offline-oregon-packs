"""Checks the national index and square rules on small made-up data."""
import squares as sq
import us_index as ui
import us_map


def test_big_squares_around_eugene():
    row, col = sq._row_col(44.0521, -123.0868)
    assert ui.big(0, 4, row, col) == "0/002/984" and ui.big(1, 1, row, col) == "1/048/296"


def test_main_roads_leave_out_streets():
    row, col = sq._row_col(44.0521, -123.0868)
    main, full = ui.wanted([[row, col, col]], False), ui.wanted([[row, col, col]], True)
    assert {k[:2] for k in main} == {"0/", "1/", "8/"} and "8/40/93" in main
    assert main < full and "2/000/772/067" in full and "10/161/372" in full


def test_offsets_come_back_from_lengths(tmp_path):
    index = sq.pack([("2/a", b"abc"), ("2/b", b"defgh")], "streets", tmp_path)
    (tmp_path / "overview.mbtiles").write_bytes(b"map")
    made = ui.make([index], "https://x", "2027-01-01", tmp_path / "overview.mbtiles")
    lines = [l.split() for l in made["parts"][0]["squares"].split("\n")]
    assert [(k, int(n)) for k, n, _ in lines] == [("2/a", 3), ("2/b", 5)]
    assert index["2/b"][3].startswith(lines[1][2])


def test_cut_puts_each_tile_in_its_square():
    tiles = [((8, 40, 93), b"no"), ((9, 81, 186), b"a"), ((11, 327, 751), b"b"), ((12, 646, 1488), b"no")]
    out = dict(us_map.cut(tiles, 8, 9, 11))
    assert set(out) == {"8/40/93"}
    assert [k for k, _ in sq.unpack_drawing(out["8/40/93"])] == [(9, 81, 186), (11, 327, 751)]
