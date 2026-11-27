#!/usr/bin/env python3
"""Expected frequencies of the v6 counter-limit probe rings (ARCHITECTURE.md section 18), all ESTIMATED:
1. Schematic: stage delays from the circuit simulation (spice/results/rings.csv: inv_2 rings of 2 and 4 inverters with
   a nand2_2 enable gate, every corner, temperature and supply; no layout).  From the two ring lengths the inverter
   delay d and the NAND delay dn; a probe of N stages has two nand2_2 (enable, bypass) and N - 2 inv_2:
   f = 1 / (2 (2 dn + (N - 2) d)).
2. Layout factor: the probe's own extracted wire capacitance per ring node (final SPEF of a layout run, nominal RC)
   plus the device-under-test clock pin on the last node, against the bare ring of the simulation, through the
   liberty delay tables of inv_2 / nand2_2 (tt, ss, ff libraries).  f(layout) = f(schematic) x factor.
3. Toggle-flop limit: spice/results/counter.csv (dfxtp_1 + inv_1 toggle stage, no wiring; the probe's flop is a
   dfrtp_2, assumed alike).  Ratio f / f_limit > 1: the first flop is not expected to divide correctly.
4. Pin check: the fastest probe output at the pin is f / 16 (probe divider) / 32 (counter bit 4, the smallest DIV
   setting); it must stay below 33 MHz at the fast corner.
   python3 probe_freq.py [run dir (runs/wokwi), for the layout factor]"""
import csv, glob, math, os, re, sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
run = sys.argv[1] if len(sys.argv) > 1 else None
rings = list(csv.DictReader(open(os.path.join(ROOT, "spice", "results", "rings.csv"))))
flop = list(csv.DictReader(open(os.path.join(ROOT, "spice", "results", "counter.csv"))))
STAGES = [3, 5, 7, 9]


def key(r):
    return (r["corner"], int(float(r["temp"])), round(float(r["vdd"]), 2))


f2 = {key(r): float(r["f_MHz"]) for r in rings if r["type"] == "inv_2" and r["N"] == "2"}
f4 = {key(r): float(r["f_MHz"]) for r in rings if r["type"] == "inv_2" and r["N"] == "4"}
fl = {key(r): float(r["fmax_GHz"]) * 1000 for r in flop}


def schematic(k, n):
    h2, h4 = 1e6 / (2 * f2[k]), 1e6 / (2 * f4[k])    # half periods (ps): dn + 2 d, dn + 4 d
    d = (h4 - h2) / 2
    dn = h2 - 2 * d
    return 1e6 / (2 * (2 * dn + (n - 2) * d))


# ------------------------------------------------------------------ liberty tables and the layout factor
def lib_path(c):
    return glob.glob(os.path.expanduser(f"~/ttsetup/pdk/ciel/sky130/versions/*/sky130A/libs.ref/sky130_fd_sc_hd/lib/"
                                        f"sky130_fd_sc_hd__{c}.lib"))[0]


def block(t, start):
    i = t.index("{", start)
    depth = 0
    for j in range(i, len(t)):
        if t[j] == "{":
            depth += 1
        elif t[j] == "}":
            depth -= 1
            if depth == 0:
                return t[i:j + 1]


def table(b, name):
    m = re.search(name + r'\s*\("[^"]*"\)\s*\{(.*?)\}', b, re.S)
    nums = lambda s: [float(x) for x in s.replace("\\", "").replace('"', "").replace(",", " ").split()]
    i1 = nums(re.search(r'index_1\s*\(\s*"([^"]*)"', m.group(1)).group(1))
    i2 = nums(re.search(r'index_2\s*\(\s*"([^"]*)"', m.group(1)).group(1))
    v = nums(re.search(r'values\s*\((.*?)\)\s*;', m.group(1), re.S).group(1))
    return i1, i2, [v[r * len(i2):(r + 1) * len(i2)] for r in range(len(i1))]


def interp(tb, x, y):
    i1, i2, v = tb

    def seg(a, q):
        k = max(0, min(len(a) - 2, next((i for i in range(len(a) - 1) if q <= a[i + 1]), len(a) - 2)))
        return k, (q - a[k]) / (a[k + 1] - a[k])
    i, fx = seg(i1, x)
    j, fy = seg(i2, y)
    return ((1 - fx) * (1 - fy) * v[i][j] + fx * (1 - fy) * v[i + 1][j] + (1 - fx) * fy * v[i][j + 1]
            + fx * fy * v[i + 1][j + 1])


LIB = {}


def cell_lib(corner, cell, pin_in, pin_out):
    if (corner, cell) in LIB:
        return LIB[(corner, cell)]
    t = open(lib_path(corner)).read()
    cb = block(t, t.index(f'cell ("sky130_fd_sc_hd__{cell}")'))
    caps = {p: float(re.search(r"\bcapacitance\s*:\s*([\d.]+)", block(cb, m.start())).group(1))
            for m in re.finditer(r'pin \("(\w+)"\)', cb) for p in [m.group(1)] if p not in ("VPWR", "VGND", "VPB", "VNB")
            and re.search(r"\bcapacitance\s*:", block(cb, m.start()))}
    ob = block(cb, cb.index(f'pin ("{pin_out}")'))
    arcs = None
    for m in re.finditer(r"timing\s*\(\s*\)", ob):
        tb = block(ob, m.start())
        if re.search(rf'related_pin\s*:\s*"{pin_in}"', tb):
            arcs = {n: table(tb, n) for n in ("cell_rise", "cell_fall", "rise_transition", "fall_transition")}
            break
    LIB[(corner, cell)] = (caps, arcs)
    return LIB[(corner, cell)]


def ring_period(corner, n, loads):
    """Period (ns) of the probe ring with the given external load (pF) on each node, from the liberty tables.
    Node 0 = enable NAND output, 1 = bypass NAND output, 2 .. n-1 = inverter outputs."""
    cells = [("nand2_2", "A")] * 2 + [("inv_2", "A")] * (n - 2)
    per = 0.0
    for first in ("rise", "fall"):
        slew, edge, trip = 0.05, first, 0.0
        for _ in range(6):                       # iterate the slews around the loop to convergence
            trip, e, s = 0.0, first, slew
            for i, (c, p) in enumerate(cells):
                _, arcs = cell_lib(corner, c, p, "Y")
                trip += interp(arcs[f"cell_{e}"], s, loads[i])
                s = interp(arcs[f"{e}_transition"], s, loads[i])
                e = "fall" if e == "rise" else "rise"
            slew = s
        per += trip
    return per


def spef_wire_caps(path):
    t = open(path).read()
    nm = dict(re.findall(r"^\*(\d+)\s+(\S+)$", t.split("*PORTS")[0].split("*NAME_MAP")[1], re.M))
    caps = {}
    for m in re.finditer(r"^\*D_NET\s+\*(\d+)\s+([\d.eE+-]+)", t, re.M):
        caps[nm.get(m.group(1), m.group(1)).replace("\\", "")] = float(m.group(2))
    return caps


LIBC = {"tt": "tt_025C_1v80", "ss": "ss_100C_1v60", "ff": "ff_n40C_1v95"}
factor = {}
wires = {}
if run:
    sp = glob.glob(os.path.join(run, "final", "spef", "nom", "*.spef"))[0]
    wc = spef_wire_caps(sp)
    for k, n in enumerate(STAGES):
        p = f"u_core.g_prb.u_prb.g_p[{k}].u_p.pk_n"
        wires[k] = [wc.get(f"{p}[{i}]", float("nan")) for i in range(n)]
    for proc, lc in LIBC.items():
        caps_n, _ = cell_lib(lc, "nand2_2", "A", "Y")
        caps_i, _ = cell_lib(lc, "inv_2", "A", "Y")
        caps_f, _ = (cell_lib(lc, "dfrtp_2", "CLK", "Q")[0], None)
        for k, n in enumerate(STAGES):
            nxt = [caps_n["A"]] + [caps_i["A"]] * (n - 2) + [caps_n["A"]]   # load of node i: input of stage i + 1
            bare = nxt[:n]
            lay = [bare[i] + wires[k][i] + (caps_f["CLK"] if i == n - 1 else 0.0) for i in range(n)]
            factor[(proc, k)] = ring_period(lc, n, bare) / ring_period(lc, n, lay)

# ------------------------------------------------------------------ tables
out = []
w = out.append
w("Counter-limit probe: expected ring frequencies (ESTIMATED; see the docstring of scripts/probe_freq.py)")
w("")
if run:
    w(f"Layout: wire capacitance per ring node from {os.path.relpath(sp, run)} of the run (nominal RC), fF:")
    for k, n in enumerate(STAGES):
        w(f"  probe {k} ({n} stages): " + " ".join(f"{1000 * c:5.2f}" for c in wires[k])
          + f"   (last node also carries the dfrtp_2 clock pin)")
    w("  layout factor f(layout) / f(schematic), liberty tables: " + "; ".join(
        f"{proc}: " + " ".join(f"{factor[(proc, k)]:.2f}" for k in range(4)) for proc in LIBC))
    w("")
w(f"{'corner':16s}" + "".join(f"{f'{n} st. sch / lay':>18s}" for n in STAGES) + f"{'flop limit':>12s}" + "   f(layout) / limit")
for proc in ("tt", "ss", "ff"):
    for t, v in ((25, 1.8), (-20, 1.6), (-20, 1.95), (125, 1.6), (125, 1.95)):
        k = (proc, t, v)
        if k not in f2 or k not in f4 or k not in fl:
            continue
        sch = [schematic(k, n) for n in STAGES]
        lay = [sch[i] * factor.get((proc, i), 1.0) for i in range(4)]
        w(f"{proc} {t:4d} C {v:.2f} V " + "".join(f"{s:8.0f} /{l:6.0f} MHz" for s, l in zip(sch, lay))
          + f"{fl[k]:8.0f} MHz   " + " ".join(f"{l / fl[k]:5.2f}" for l in lay))
w("")
w("Temperature and supply at the typical corner, ratio f(layout) / flop limit (3, 5, 7, 9 stages):")
for t in (-20, 25, 85, 125):
    w(f"  {t:4d} C: " + "   ".join(f"{v:.2f} V " + " ".join(f"{schematic(('tt', t, v), n) * factor.get(('tt', i), 1.0) / fl[('tt', t, v)]:.2f}"
                                                         for i, n in enumerate(STAGES)) for v in (1.6, 1.8, 1.95)))
fast = max(schematic(k, 3) for k in f2 if k[0] == "ff" and k in f4)
w("")
w(f"Fastest probe (3 stages) at the fast corner, any temperature and supply, schematic (no wiring): {fast:.0f} MHz; at the pin "
  f"after / 16 and the smallest DIV setting (/ 32): {fast / 512:.1f} MHz (limit 33 MHz).  Into counter A / B: {fast / 16:.0f} MHz.")
w("Flop limit: dfxtp_1 + inv_1 without wiring (spice/results/counter.csv); the circuit-simulation agent estimated about 30 % "
  "lower on silicon.")
print("\n".join(out))
