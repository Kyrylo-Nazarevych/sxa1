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
    q = re.search(r"u_prb\.g_p\[(\d+)\]\.u_p\.(.*\.)?pk_(hd|bs|c|f0|f|i0|i)$", name)   # v6 counter-limit probe
    if q:
        pos[f"probe {int(q.group(1))} ({3 + 2 * int(q.group(1))} st.)"].append((x, y))
        continue
    # v7 side-channel target
    for key, pat in (("target R flops", r"u_tgt\.g_r\[\d\]\.pk_r$"), ("target amplifier drivers", r"u_tgt\.g_r\[\d\]\.pk_ad$"),
                     ("target amplifier loads", r"u_tgt\.g_r\[\d\]\.pk_al$"), ("target S-boxes", r"u_tgt\.g_s\[\d\]\.u_sb\.pk_g"),
                     ("delay line start (pre-delay 0-5)", r"u_dl\.g_p\[[0-5]\]\.pk_d$")):
        if re.search(pat, name):
            pos[key].append((x, y))
    if "u_tgt." in name:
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
# v6 counter-limit probe: how compact each ring is (its nets are protected and unbuffered) and how far the device
# under test (first divider flop) sits from the ring's last stage
pp = {}
for m in re.finditer(r"-\s+(\S+)\s+(\S+)\s+\+\s+(?:PLACED|FIXED)\s+\(\s*(-?\d+)\s+(-?\d+)\s*\)", comp):
    name = m.group(1).replace("\\", "")
    q = re.search(r"u_prb\.g_p\[(\d+)\]\.u_p\.(.*)$", name)
    if q:
        pp[(int(q.group(1)), q.group(2))] = (int(m.group(3)) / units, int(m.group(4)) / units)
for k in range(4):
    nst = 3 + 2 * k
    ring = [pp.get((k, n)) for n in ["pk_hd", "pk_bs"] + [f"g_st[{i}].pk_c" for i in range(2, nst)]]
    if None in ring or (k, "pk_f0") not in pp:
        continue
    xs = [p[0] for p in ring]; ys = [p[1] for p in ring]
    last = ring[-1]
    print(f"probe {k} ({nst} stages): ring cells within {max(xs) - min(xs):.1f} x {max(ys) - min(ys):.1f} um, loop "
          f"length (cell to cell) {sum(math.dist(ring[i], ring[(i + 1) % nst]) for i in range(nst)):.1f} um, "
          f"device under test {math.dist(last, pp[(k, 'pk_f0')]):.1f} um from the last stage")
# v7 side-channel target: how close R and its amplifier drivers are to the start of the delay line (self-listening:
# the launched edge is in the first pre-delay cells while R switches), how long the amplifier wires are, and their
# extracted capacitance against R's own output nets (the amplification of the leak)
tp = {}
for m in re.finditer(r"-\s+(\S+)\s+(\S+)\s+\+\s+(?:PLACED|FIXED)\s+\(\s*(-?\d+)\s+(-?\d+)\s*\)", comp):
    name = m.group(1).replace("\\", "")
    q = re.search(r"u_tgt\.g_r\[(\d)\]\.pk_(r|ad|al)$", name)
    if q:
        tp[(int(q.group(1)), q.group(2))] = (int(m.group(3)) / units, int(m.group(4)) / units)
if "target R flops" in cent and "delay line start (pre-delay 0-5)" in cent:
    ds = cent["delay line start (pre-delay 0-5)"]
    print(f"\ntarget R flops: centroid {math.dist(cent['target R flops'], ds):.1f} um from the delay line's first six "
          f"pre-delay cells; amplifier drivers {math.dist(cent['target amplifier drivers'], ds):.1f} um")
    if "delay line" in cent:
        print(f"target R flops: centroid {math.dist(cent['target R flops'], cent['delay line']):.1f} um from the whole delay line's centroid")
    wl = [abs(tp[(i, 'ad')][0] - tp[(i, 'al')][0]) + abs(tp[(i, 'ad')][1] - tp[(i, 'al')][1]) for i in range(8)
          if (i, "ad") in tp and (i, "al") in tp]
    if wl:
        print(f"amplifier wires, driver to dummy load (Manhattan): {min(wl):.0f} to {max(wl):.0f} um, mean {sum(wl) / len(wl):.0f} um")
spefs = glob.glob(os.path.join(run, "final", "spef", "nom", "*.spef"))
if spefs:
    st = open(spefs[0]).read()
    nm = dict(re.findall(r"^\*(\d+)\s+(\S+)\s*$", st.split("*PORTS")[0].split("*NAME_MAP")[-1], re.M))
    caps = {}
    for idx, c in re.findall(r"^\*D_NET\s+\*(\d+)\s+([\d.eE+-]+)", st, re.M):
        n = nm.get(idx, "").replace("\\", "")
        if "u_tgt." in n:
            caps[n] = float(c)
    unit = 1000.0 if re.search(r"\*C_UNIT\s+1\s+PF", st) else 1.0     # report fF
    aw = [v * unit for n, v in caps.items() if re.search(r"pk_aw\[\d\]$", n)]
    qq = [v * unit for n, v in caps.items() if re.search(r"pk_q\[\d\]$", n)]
    if aw and qq:
        print(f"wire capacitance (extracted, nominal): amplifier wires {min(aw):.1f} to {max(aw):.1f} fF (mean "
              f"{sum(aw) / len(aw):.1f}); R output nets {min(qq):.1f} to {max(qq):.1f} fF (mean {sum(qq) / len(qq):.1f}); "
              f"pins not included")
pair = [cent[k] for k in ("ring  0", "ring  2") if k in cent]
if pair:
    pc = (sum(p[0] for p in pair) / len(pair), sum(p[1] for p in pair) / len(pair))
    for k in sorted(cent):
        if "heater" in k or "probe" in k:   # v6: a running probe ring also heats and disturbs the supply
            print(f"{k:22s}: centroid distance to the thermometer pair {math.dist(cent[k], pc):.1f} um")
