#!/usr/bin/env python3
"""How far did the steered cells move?  Compares MANUAL_GLOBAL_PLACEMENTS of src/config.json with the positions in
the run's DEF after a given step (default: final), per ring / heater group: cells found, mean and max displacement.
   python3 place_check.py <run dir (runs/wokwi)> <config.json> [step dir name substring]"""
import glob, json, math, os, re, sys
from collections import defaultdict

run, cfgp = sys.argv[1], sys.argv[2]
step = sys.argv[3] if len(sys.argv) > 3 else None
txt = open(cfgp).read()
mp = json.loads(re.sub(r'"//":\s*"[^"]*",?', "", txt))["MANUAL_GLOBAL_PLACEMENTS"]
if step:
    d = [p for p in sorted(glob.glob(os.path.join(run, f"*{step}*"))) if os.path.isdir(p)][0]
    defs = glob.glob(os.path.join(d, "*.def"))
else:
    defs = glob.glob(os.path.join(run, "final", "def", "*.def"))
dt = open(defs[0]).read()
units = int(re.search(r"UNITS DISTANCE MICRONS (\d+)", dt).group(1))
comp = re.search(r"COMPONENTS \d+ ;(.*?)END COMPONENTS", dt, re.S).group(1)
pos = {}
for m in re.finditer(r"-\s+(\S+)\s+(\S+)\s+\+\s+(?:PLACED|FIXED)\s+\(\s*(-?\d+)\s+(-?\d+)\s*\)", comp):
    pos[m.group(1).replace("\\", "")] = (int(m.group(3)) / units, int(m.group(4)) / units)
grp = defaultdict(list)
missing = []
for name, p in mp.items():
    key = re.sub(r"\.g_st\[\d+\].*|\.g_u\[(\d+)\].*", lambda m: f".unit{int(m.group(1)) // 4}" if m.group(1) else "", name)
    key = re.sub(r"\.g_r\[\d\]\.(pk_\w+)$", r".g_r[0-7].\1", key)    # v7 target: R flops, drivers, loads
    if name not in pos:
        missing.append(name)
        continue
    grp[key].append(math.dist(p["location"], pos[name]))
print(f"{os.path.basename(defs[0])} ({step or 'final'}): {len(mp)} steered cells, {len(missing)} not found")
for m in missing[:5]:
    print("  not found:", m)
for k, v in sorted(grp.items()):
    print(f"  {k:60s} {len(v):3d} cells  mean move {sum(v) / len(v):6.1f} um  max {max(v):6.1f} um")
