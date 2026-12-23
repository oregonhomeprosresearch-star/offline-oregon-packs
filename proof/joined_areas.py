"""Experiment: one West Coast road graph, cut into areas, put back together the way a phone would."""
import json, math, os, resource, shutil, subprocess, sys, tarfile, time
from pathlib import Path

ROOT = Path("out"); FULL = ROOT / "tiles"
AREAS = {  # west,south,east,north
    "Seattle & Puget Sound": "-123.3,46.9,-121.3,49.05",
    "Portland": "-123.6,45.1,-121.9,46.3",
    "Willamette Valley": "-123.8,43.5,-121.8,45.3",
    "Southern Oregon": "-124.0,41.95,-121.7,43.6",
    "Sacramento": "-122.6,38.0,-120.2,39.7",
    "Bay Area": "-123.2,36.9,-121.2,38.4",
    "Los Angeles": "-119.3,33.3,-116.6,34.9",
    "San Diego": "-117.7,32.4,-116.0,33.6",
}
P = {
    "Seattle": (47.6062, -122.3321), "Portland": (45.5152, -122.6784), "Eugene": (44.0521, -123.0868),
    "Medford": (42.3265, -122.8756), "Sacramento": (38.5816, -121.4944), "San Francisco": (37.7749, -122.4194),
    "Los Angeles": (34.0522, -118.2437), "San Diego": (32.7157, -117.1611), "Redding (not saved)": (40.5865, -122.3917),
}


def size(p): return sum(f.stat().st_size for f in Path(p).rglob("*.gph"))


def cut(name, dest):
    tar = ROOT / "cut.tar"; tar.unlink(missing_ok=True)
    subprocess.run(["valhalla_build_extract", "-c", "out/valhalla.json", "-e", str(tar), "-O", f"-b={AREAS[name]}"], check=True, capture_output=True)
    with tarfile.open(tar) as t:
        members = [m for m in t.getmembers() if m.name.endswith(".gph")]
        local = [m for m in members if m.name.startswith("2/") or "/2/" in m.name]
        t.extractall(dest, members=local or members, filter="data")
        return sum(m.size for m in local or members)


def trip(folder, stops, mode="auto"):
    code = """
import json,sys,time,resource
from valhalla import Actor
folder,stops,mode=json.loads(sys.argv[1])
c=json.load(open(sys.argv[2])); c['mjolnir'].pop('tile_extract',None); c['mjolnir']['tile_dir']=folder; c['mjolnir'].pop('logging',None); c['mjolnir']['max_cache_size']=120000000; c['mjolnir']['use_lru_mem_cache']=True
a=Actor(c); base=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
t=time.time()
r=a.route(json.dumps({'locations':[{'lat':x,'lon':y} for x,y in stops],'costing':mode,'units':'miles','format':'osrm','voice_instructions':True,'banner_instructions':True}))
first=time.time()-t; r=json.loads(r) if isinstance(r,str) else r
q=r['routes'][0]
print(json.dumps({'miles':q['distance']/1609.344,'hours':q['duration']/3600,'seconds':first,'peak_mb':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,'steps':sum(len(l['steps']) for l in q['legs']),'spoken':sum(len(s.get('voiceInstructions',[])) for l in q['legs'] for s in l['steps'])}))
"""
    p = subprocess.run([sys.executable, "-c", code, json.dumps([str(folder), stops, mode]), str(ROOT / 'valhalla.json')], capture_output=True, text=True)
    return json.loads(p.stdout.splitlines()[-1]) if p.returncode == 0 else {"error": p.stderr.strip().splitlines()[-1][:200]}


print("## Road file sizes, all three states")
levels = {l: size(FULL / l) / 1e6 for l in "012" if (FULL / l).exists()}
print("Highways {0:.0f} MB, main roads {1:.0f} MB, local streets {2:.0f} MB".format(*[levels[l] for l in "012"]))

phone = ROOT / "phone"; shutil.rmtree(phone, ignore_errors=True); phone.mkdir()
for level in "01": shutil.copytree(FULL / level, phone / level)
print("\n## Local streets per saved area")
for name in ("Seattle & Puget Sound", "Willamette Valley", "Los Angeles"):
    print(f"{name}: {cut(name, phone)/1e6:.0f} MB")
print("Phone folder: highways and main roads everywhere, local streets in three areas only:", round(size(phone) / 1e6), "MB")

print("\n## Trips: phone folder vs. everything")
ok = True
for a, b in [("Seattle", "Los Angeles"), ("Los Angeles", "Seattle"), ("Eugene", "Los Angeles"), ("Seattle", "Eugene"), ("Seattle", "San Diego"), ("Redding (not saved)", "Los Angeles")]:
    f, p = trip(FULL, [P[a], P[b]]), trip(phone, [P[a], P[b]])
    print(f"{a} -> {b}\n   everything: {f}\n   phone:      {p}")
    ok &= "error" not in p

print("\n## Rerouting mid-trip, far from any saved area (points beside I-5)")
for label, pt in {"near Weed, CA": (41.4226, -122.3861), "near Red Bluff, CA": (40.1785, -122.2358), "near Kettleman City, CA": (35.9880, -119.9615)}.items():
    r = trip(phone, [pt, P["Los Angeles"]]); print(label, r); ok &= "error" not in r

print("\n## After also saving Portland and Southern Oregon")
for name in ("Portland", "Southern Oregon"): cut(name, phone)
print("Seattle -> Medford", trip(phone, [P["Seattle"], P["Medford"]])); print("Medford walk 2 km", trip(phone, [P["Medford"], (42.3400, -122.8850)], "pedestrian"))
print("\nALL TRIPS WORKED" if ok else "\nSOME TRIPS FAILED"); sys.exit(0 if ok else 1)
