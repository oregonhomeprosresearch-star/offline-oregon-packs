import importlib.util, json, shutil
from pathlib import Path
s = importlib.util.spec_from_file_location("tc", Path(__file__).with_name("trip_corridor.py")); m = importlib.util.module_from_spec(s); s.loader.exec_module(m)
pts = m.shape(m.FULL, [m.P["Eugene"], m.P["Los Angeles"]])
d = m.ROOT / "p3"; shutil.rmtree(d, ignore_errors=True); d.mkdir()
for n in ("Willamette Valley", "Los Angeles"): m.cut(n, d)
print("TRIPMB", round(m.save_trip(pts, d, m.FULL)))
keep, last = [], None
for i, p in enumerate(pts):
    if last is None or abs(p[0] - last[0]) + abs(p[1] - last[1]) > .012 or i == len(pts) - 1: keep.append([round(p[0], 4), round(p[1], 4)]); last = p
j = json.dumps(keep, separators=(",", ":"))
for i in range(0, len(j), 3000): print("GEO", j[i:i + 3000])
