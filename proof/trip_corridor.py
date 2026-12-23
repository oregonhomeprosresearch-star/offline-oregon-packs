"""Experiment 2: saved areas + every road along the planned trip, then drive it and get lost on purpose."""
import json, math, shutil, subprocess, sys
from pathlib import Path

src = Path(__file__).with_name("joined_areas.py").read_text().split('print("## Road file sizes')[0]
exec(src.replace("c['mjolnir'].pop('logging',None)", "c['mjolnir'].pop('logging',None); c['loki']['use_connectivity']=False"))


def local_tile(lat, lon):  # Valhalla level 2: quarter-degree cells, 1440 per row
    n = f"{int((lat + 90) / .25) * 1440 + int((lon + 180) / .25):09d}"
    return Path("2") / n[:3] / n[3:6] / f"{n[6:]}.gph"


def shape(folder, stops):
    code = """
import json,sys
from valhalla import Actor
from valhalla.utils import decode_polyline
c=json.load(open(sys.argv[2])); c['mjolnir'].pop('tile_extract',None); c['mjolnir']['tile_dir']=sys.argv[1]
s=json.loads(sys.argv[3]); r=Actor(c).route(json.dumps({'locations':[{'lat':x,'lon':y} for x,y in s],'costing':'auto'})); r=json.loads(r) if isinstance(r,str) else r
print(json.dumps([[y,x] for l in r['trip']['legs'] for x,y in decode_polyline(l['shape'])]))
"""
    p = subprocess.run([sys.executable, "-c", code, str(folder), str(ROOT / "valhalla.json"), json.dumps(stops)], capture_output=True, text=True)
    if p.returncode: raise SystemExit(p.stderr[-800:])
    return json.loads(p.stdout.splitlines()[-1])


def save_trip(points, dest, full):
    cells = {local_tile(lat + a * .25, lon + b * .25) for lat, lon in points for a in (-1, 0, 1) for b in (-1, 0, 1)}
    added = 0
    for c in cells:
        if (full / c).exists() and not (dest / c).exists():
            (dest / c).parent.mkdir(parents=True, exist_ok=True); shutil.copy(full / c, dest / c); added += (full / c).stat().st_size
    return added / 1e6


def main():
    phone = ROOT / "phone2"; shutil.rmtree(phone, ignore_errors=True); phone.mkdir()
    for level in "01": shutil.copytree(FULL / level, phone / level)
    for name in ("Seattle & Puget Sound", "Willamette Valley", "Los Angeles"): cut(name, phone)
    print("\n## Fix 1: connectivity check off, no trip saved"); print("Seattle -> Los Angeles", trip(phone, [P["Seattle"], P["Los Angeles"]]))
    print("near Weed, CA -> Los Angeles", trip(phone, [(41.4226, -122.3861), P["Los Angeles"]]))
    print("\n## Fix 2: also save every road along the trip")
    print(f"Seattle -> Los Angeles trip adds {save_trip(shape(FULL, [P['Seattle'], P['Los Angeles']]), phone, FULL):.0f} MB; folder is now {size(phone)/1e6:.0f} MB")
    ok = True
    for a, b in [("Seattle", "Los Angeles"), ("Los Angeles", "Seattle"), ("Eugene", "Los Angeles"), ("Seattle", "Medford"), ("Redding (not saved)", "Los Angeles")]:
        f, p = trip(FULL, [P[a], P[b]]), trip(phone, [P[a], P[b]]); same = "error" not in p and abs(p["miles"] - f["miles"]) < 1
        ok &= same; print(f"{a} -> {b}: {'SAME ROUTE as full data' if same else 'DIFFERENT'} full={f.get('miles')} phone={p}")
    print("\n## Lost on purpose, heading for Los Angeles")
    for label, pt in {"I-5 near Weed": (41.4226, -122.3861), "side street in Weed": (41.4240, -122.3840), "I-5 near Red Bluff": (40.1785, -122.2358), "downtown Red Bluff": (40.1776, -122.2380),
                      "about 10 mi off I-5, Corning area": (39.9277, -122.0300), "Kettleman City": (35.9880, -119.9615)}.items():
        f, p = trip(FULL, [pt, P["Los Angeles"]]), trip(phone, [pt, P["Los Angeles"]]); same = "error" not in p and abs(p["miles"] - f["miles"]) < 1
        ok &= same; print(f"{label}: {'NEW ROUTE FOUND, same as full data' if same else 'FAILED'} {p}")
    print("\nALL TRIPS WORKED" if ok else "\nSOME TRIPS FAILED"); sys.exit(0 if ok else 1)


if __name__ == "__main__": main()
