#!/usr/bin/env python3
"""Area table of the version-6 design per block against version 5, from the Yosys stat -json files of
scripts/synth_area_v6.sh.  Writes results/areas_v6.txt and results/areas_v6.csv.
Variants: v5 (tag v5-verified, re-synthesised), v6 (main build), v6fb (fallback without quiet heaters), v6noprb (v6
without the counter-limit probe, accounting only).  The v5 layout figures (ARCHITECTURE.md section 17): 10,966 um2
flattened, 81.4 % utilisation."""
import json, os, re, sys

OUT = sys.argv[1]
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(OUT)))
RES = os.path.join(ROOT, "results")
VARIANTS = ["v5", "v6", "v6fb", "v6noprb"]

ROWS = [  # (label, module base names)
    ("Counter A (16-bit ripple + gate sync)", ["sp_ripple#0"]),
    ("Counter B (16-bit ripple + gate sync)", ["sp_ripple#1"]),
    ("Counter C (16-bit ripple + gate sync; removed in v6)", ["sp_ripple#2"]),
    ("Configuration chain (63 flops + clock gate)", ["sp_chain"]),
    ("Oscillator multiplexers (2 x 32:1)", ["sp_omux"]),
    ("Read multiplexer (32 bytes, + raw bit)", ["sp_rdmux"]),
    ("Beat flop (v5: + previous-sample flop of the statistics mode)", ["sp_beat"]),
    ("Glue (toggles, gate / latch logic, divided outputs, raw pin; v5: statistics)", ["tt_um_kyrylo_nazarevych_sense", "sp_core"]),
    ("  READ-OUT TOTAL", ["sp_ripple#0", "sp_ripple#1", "sp_ripple#2", "sp_chain", "sp_omux", "sp_rdmux", "sp_beat",
                         "tt_um_kyrylo_nazarevych_sense", "sp_core"]),
    ("Rings (oscillator set)", ["sp_ringset"]),
    ("Ageing pairs (4 rings)", ["sp_ageset"]),
    ("Delay-line sampler", ["sp_dline"]),
    ("Heaters (quiet + noisy)", ["sp_qheats", "sp_nheats"]),
    ("Leaky nodes (4 variants; v5 48, v6 64)", ["sp_leakarr"]),
    ("Latch arrays (32 static + 8 oscillating)", ["sp_latarr"]),
    ("Long-wire pair", ["sp_lwire"]),
    ("Chaotic network + oddities (not built in v5 / v6)", ["sp_chaos", "sp_odd"]),
    ("Galois ring (15a)", ["sp_garo"]),
    ("GHz counter-limit probe (4 rings + / 16 dividers; v6)", ["sp_probes"]),
]


def base(name):
    n = name.lstrip("\\")
    if n.startswith("$paramod"):
        n = n.split("\\")[1]
    return n


def load(path):
    j = json.load(open(path))
    mods = {}
    for k, v in j["modules"].items():
        v = dict(v)
        v["num_cells_by_type"] = {t.lstrip("\\"): c for t, c in v["num_cells_by_type"].items()}
        mods[k.lstrip("\\")] = v
    return mods


def block_rows(mods):
    def own(m):
        a = mods[m].get("area", 0.0)
        o = a
        for t, c in mods[m]["num_cells_by_type"].items():
            if t in mods:
                o -= c * mods[t].get("area", 0.0)
        return a, o
    row = {}
    core = [m for m in mods if base(m) == "sp_core"][0]
    for m in mods:
        b = base(m)
        tot, ow = own(m)
        if b in ("tt_um_kyrylo_nazarevych_sense", "sp_core"):
            row[b] = row.get(b, 0.0) + ow
            continue
        n = mods[core]["num_cells_by_type"].get(m, 0)
        if n == 0:
            continue   # not instantiated directly by sp_core: counted in its parent
        if b == "sp_ripple":
            for k in range(n):
                row[f"sp_ripple#{k}"] = tot
        else:
            row[b] = row.get(b, 0.0) + n * tot
    top = [m for m in mods if base(m) == "tt_um_kyrylo_nazarevych_sense"][0]
    return row, mods[top]["area"]


rows, hier, flat = {}, {}, {}
for v in VARIANTS:
    hp, fp = os.path.join(OUT, f"{v}_hier.json"), os.path.join(OUT, f"{v}_flat.json")
    if not os.path.exists(hp):
        continue
    rows[v], hier[v] = block_rows(load(hp))
    if os.path.exists(fp):
        fm = load(fp)
        ft = [m for m in fm if base(m) == "tt_um_kyrylo_nazarevych_sense"][0]
        cells = fm[ft]["num_cells_by_type"]
        seq = sum(c for t, c in cells.items() if re.search(r"__(df|dl|sdf|edf)", t))
        flat[v] = (fm[ft]["area"], fm[ft]["num_cells"], seq)

vs = [v for v in VARIANTS if v in rows]
dv = "v6" in vs and "v5" in vs
lines = [f"{'Block (um2, cell area, hierarchical synthesis)':78s}" + "".join(f"{v:>10s}" for v in vs)
         + (f"{'v6 - v5':>10s}" if dv else "")]
csv = ["block," + ",".join(vs) + (",v6-v5" if dv else "")]
for label, keys in ROWS:
    vals = {v: sum(rows[v].get(k, 0.0) for k in keys) for v in vs}
    lines.append(f"{label:78s}" + "".join(f"{vals[v]:10.1f}" for v in vs)
                 + (f"{vals['v6'] - vals['v5']:+10.1f}" if dv else ""))
    csv.append(f"\"{label}\"," + ",".join(f"{vals[v]:.1f}" for v in vs) + (f",{vals['v6'] - vals['v5']:.1f}" if dv else ""))
lines.append(f"{'TOTAL (hierarchical synthesis)':78s}" + "".join(f"{hier[v]:10.1f}" for v in vs)
             + (f"{hier['v6'] - hier['v5']:+10.1f}" if dv else ""))
lines.append(f"{'TOTAL (flattened synthesis, as the layout flow does)':78s}" +
             "".join(f"{flat[v][0]:10.1f}" if v in flat else f"{'':10s}" for v in vs)
             + (f"{flat['v6'][0] - flat['v5'][0]:+10.1f}" if dv and 'v6' in flat and 'v5' in flat else ""))
lines.append(f"{'  cells / sequential cells (flattened)':78s}" +
             "".join(f"{str(flat[v][1]) + '/' + str(flat[v][2]):>10s}" if v in flat else f"{'':10s}" for v in vs))
lines.append(f"{'  flattened total / 11,500 um2 comfortable limit':78s}" +
             "".join(f"{flat[v][0] / 11500 * 100:9.1f}%" if v in flat else f"{'':10s}" for v in vs))
lines.append("")
lines.append("v5 reference (ARCHITECTURE.md section 17): 10,966 um2 flattened, 81.4 % utilisation after layout.")
csv.append("TOTAL hierarchical," + ",".join(f"{hier[v]:.1f}" for v in vs))
csv.append("TOTAL flattened," + ",".join(f"{flat[v][0]:.1f}" if v in flat else "" for v in vs))
os.makedirs(RES, exist_ok=True)
open(os.path.join(RES, "areas_v6.txt"), "w", newline="\n").write("\n".join(lines) + "\n")
open(os.path.join(RES, "areas_v6.csv"), "w", newline="\n").write("\n".join(csv) + "\n")
print("\n".join(lines))
