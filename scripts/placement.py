#!/usr/bin/env python3
"""Where did the flow place the structures?  Bounding box and centroid of each ring's protected cells and of each
heater group, from the final DEF; for the thermometer pairs (ring 0 inverter / ring 2 NAND4, and ring 2 NAND4 /
ring 6 NOR4) the centroid distance, shared rows and the mean distance from a cell to the nearest cell of the other
ring (interleaving measure); for every heater group its distance to the thermometer pair.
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
    name, x, y = m.group(1).replace("\\", ""), int(m.group(3)) / units, int(m.group(4)) / units
    r = re.search(r"g_r\[(\d+)\]\.g_on\.u_ring\..*pk_", name)
    if r:
        pos[f"ring {int(r.group(1)):2d}"].append((x, y))
        continue
    q = re.search(r"u_qheat\.g_u\[(\d+)\]\.u_qh\.pk_h[pn]", name)
    if q:
        pos[f"quiet heater group {int(q.group(1)) // 4}"].append((x, y))
        continue
    q = re.search(r"u_nheat\.g_u\[(\d+)\]\.u_nh\.pk_n", name)
    if q:
        pos[f"noisy heater group {int(q.group(1)) // 4}"].append((x, y))
        continue
    for key, pat in (("leaky nodes", r"u_leak.*pk_w"), ("ageing rings", r"u_age.*pk_"), ("latches", r"u_lat.*pk_[ab]\b"),
                     ("delay line", r"u_dl.*pk_[di]"), ("chain", r"u_chain\.")):
        if re.search(pat, name):
            pos[key].append((x, y))
cent = {}
for k in sorted(pos):
    xs = [p[0] for p in pos[k]]; ys = [p[1] for p in pos[k]]
    cent[k] = (sum(xs) / len(xs), sum(ys) / len(ys))
    print(f"{k:22s} {len(xs):4d} cells  x {min(xs):6.1f}-{max(xs):6.1f}  y {min(ys):6.1f}-{max(ys):6.1f}  "
          f"centroid ({cent[k][0]:.1f}, {cent[k][1]:.1f})")


def nn(a, b):
    return sum(min(math.dist(p, q) for q in pos[b]) for p in pos[a]) / len(pos[a])


print()
for a, b in (("ring  0", "ring  2"), ("ring  2", "ring  6"), ("ring  0", "ring  1")):
    if a in cent and b in cent:
        d = math.dist(cent[a], cent[b])
        rows_a = {round(p[1], 2) for p in pos[a]}; rows_b = {round(p[1], 2) for p in pos[b]}
        print(f"{a} / {b}: centroid distance {d:.1f} um, shared rows {len(rows_a & rows_b)} of "
              f"{len(rows_a | rows_b)}, mean nearest-cell distance {nn(a, b):.1f} / {nn(b, a):.1f} um")
pair = [cent[k] for k in ("ring  0", "ring  2") if k in cent]
if pair:
    pc = (sum(p[0] for p in pair) / len(pair), sum(p[1] for p in pair) / len(pair))
    for k in sorted(cent):
        if "heater" in k:
            print(f"{k:22s}: centroid distance to the thermometer pair {math.dist(cent[k], pc):.1f} um")
