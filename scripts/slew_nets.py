#!/usr/bin/env python3
"""Max-slew violations of a LibreLane run grouped by net and driver.
   python3 slew_nets.py <run dir (runs/wokwi)> [corner, default nom_ss_100C_1v60]
Reads <run>/*-openroad-stapostpnr/<corner>/checks.rpt (signoff STA) and the final netlist; prints the number of
violating pins per corner and, for the given corner, the violating pins grouped by net with the net's driver."""
import glob, os, re, sys
from collections import defaultdict

run = sys.argv[1]
corner = sys.argv[2] if len(sys.argv) > 2 else "nom_ss_100C_1v60"
sta = sorted(glob.glob(os.path.join(run, "*-openroad-stapostpnr")))[-1]


def violators(rpt):
    txt = open(rpt).read()
    m = re.search(r"max slew\n(.*?)(?:\n\n\n|max capacitance|max fanout|\Z)", txt, re.S)
    out = []
    if not m:
        return out
    for line in m.group(1).splitlines():
        f = line.split()
        if len(f) >= 5 and f[-1] == "(VIOLATED)":
            out.append((f[0], float(f[1]), float(f[2])))
    return out


for c in sorted(os.listdir(sta)):
    p = os.path.join(sta, c, "checks.rpt")
    if os.path.isfile(p):
        v = violators(p)
        print(f"{c:22s} max-slew violating pins {len(v):4d}" + (f"  worst slew {max(x[2] for x in v):.3f} ns (limit {v[0][1]})" if v else ""))

net = glob.glob(os.path.join(run, "final", "nl", "*.nl.v"))[0]
txt = open(net).read()
pin2net, drivers = {}, {}
for typ, name, body in re.findall(r"^\s*(sky130_fd_sc_hd__\w+)\s+(\\\S+|[\w$.\[\]]+)\s*\((.*?)\);", txt, re.S | re.M):
    name = name.lstrip("\\")
    for p, n in re.findall(r"\.(\w+)\s*\(\s*([^()]*?)\s*\)", body):
        n = n.strip().lstrip("\\").strip()
        pin2net[f"{name}/{p}"] = n
        if p in ("X", "Y", "Z", "Q", "Q_N", "GCLK", "HI", "LO"):
            drivers.setdefault(n, []).append(f"{name} ({typ.replace('sky130_fd_sc_hd__', '')})")
v = violators(os.path.join(sta, corner, "checks.rpt"))
by = defaultdict(list)
for pin, lim, sl in v:
    by[pin2net.get(pin.replace("\\", ""), "?")].append(sl)
print(f"\n{corner}: {len(v)} violating pins on {len(by)} nets")
for n, s in sorted(by.items(), key=lambda kv: -len(kv[1])):
    print(f"  {len(s):4d} pins  worst {max(s):.3f} ns  net {n}  driver {', '.join(drivers.get(n, ['?']))}")
