#!/usr/bin/env python3
"""Where did the flow place the rings?  Bounding box and centroid of each ring's protected cells, and the
centroid distance of the thermometer pair (ring 0 inverter / ring 2 nand4) from the final DEF.
   python3 placement.py <run dir>"""
import glob, math, os, re, sys
from collections import defaultdict

run = sys.argv[1]
defs = glob.glob(os.path.join(run, "final", "def", "*.def"))
txt = open(defs[0]).read()
units = int(re.search(r"UNITS DISTANCE MICRONS (\d+)", txt).group(1))
comp = re.search(r"COMPONENTS \d+ ;(.*?)END COMPONENTS", txt, re.S).group(1)
pos = defaultdict(list)
for m in re.finditer(r"-\s+(\S+)\s+(\S+)\s+\+\s+(?:PLACED|FIXED)\s+\(\s*(-?\d+)\s+(-?\d+)\s*\)", comp):
    name, cell, x, y = m.group(1).replace("\\", ""), m.group(2), int(m.group(3)) / units, int(m.group(4)) / units
    r = re.search(r"g_r\[(\d+)\]\.g_on\.u_ring\..*pk_", name)
    if r:
        pos[f"ring {r.group(1)}"].append((x, y))
        continue
    for key, pat in (("quiet heater", r"u_qheat.*pk_h[pn]"), ("noisy heater", r"u_nheat.*pk_n"),
                     ("leaky nodes", r"u_leak.*pk_w"), ("ageing", r"u_age.*pk_")):
        if re.search(pat, name):
            pos[key].append((x, y))
cent = {}
for k in sorted(pos):
    xs = [p[0] for p in pos[k]]; ys = [p[1] for p in pos[k]]
    cent[k] = (sum(xs) / len(xs), sum(ys) / len(ys))
    print(f"{k:14s} {len(xs):4d} cells  x {min(xs):6.1f}-{max(xs):6.1f}  y {min(ys):6.1f}-{max(ys):6.1f}  "
          f"centroid ({cent[k][0]:.1f}, {cent[k][1]:.1f})")
for a, b in (("ring 0", "ring 2"), ("ring 2", "ring 6"), ("ring 0", "ring 1")):
    if a in cent and b in cent:
        d = math.dist(cent[a], cent[b])
        rows_a = {round(p[1], 2) for p in pos[a]}; rows_b = {round(p[1], 2) for p in pos[b]}
        print(f"{a} / {b}: centroid distance {d:.1f} um, shared rows {len(rows_a & rows_b)} of {len(rows_a | rows_b)}")
