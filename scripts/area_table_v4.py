#!/usr/bin/env python3
"""Area table of the version-4 (submission) design per block and per build variant, from the Yosys stat -json files of
scripts/synth_area_v4.sh.  Writes results/areas_v4.txt and results/areas_v4.csv (variants: p4 full, p4nomd fallback without two-driver nets, p4noC1 without chaotic network and oddities, p4noC also without Galois ring and statistics mode).
Targets: ARCHITECTURE.md section 15 table (15a: about 100 um2 more, Class C)."""
import json, os, re, sys

OUT = sys.argv[1]
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(OUT)))
RES = os.path.join(ROOT, "results")
VARIANTS = ["p4", "p4nomd", "p4noC1", "p4noC"]

ROWS = [  # (label, module base names, target um2 or None, group)
    ("Counter A (16-bit ripple + gate sync)", ["sp_ripple#0"], None),
    ("Counter B (16-bit ripple + gate sync)", ["sp_ripple#1"], None),
    ("Counter C (16-bit ripple + gate sync)", ["sp_ripple#2"], None),
    ("Configuration chain (63 flops + clock gate)", ["sp_chain"], None),
    ("Oscillator multiplexers (2 x 32:1)", ["sp_omux"], None),
    ("Read multiplexer (32 bytes, + raw bit)", ["sp_rdmux"], None),
    ("Beat flop (+ previous-sample and 2 retiming flops)", ["sp_beat"], None),
    ("Glue (toggles, gate/stat/latch logic, divided outputs, raw pin)", ["tt_um_kyrylo_nazarevych_sense", "sp_core"], None),
    ("  READ-OUT TOTAL", ["sp_ripple#0", "sp_ripple#1", "sp_ripple#2", "sp_chain", "sp_omux", "sp_rdmux", "sp_beat",
                         "tt_um_kyrylo_nazarevych_sense", "sp_core"], 4500),
    ("Rings (oscillator set)", ["sp_ringset"], 1300),
    ("Ageing pairs (4 rings)", ["sp_ageset"], 320),
    ("Delay-line sampler", ["sp_dline"], 900),
    ("Heaters (quiet + noisy)", ["sp_qheats", "sp_nheats"], 750),
    ("Leaky nodes (4 variants)", ["sp_leakarr"], 900),
    ("Latch arrays (32 static + 8 oscillating)", ["sp_latarr"], 750),
    ("Long-wire pair", ["sp_lwire"], 80),
    ("Chaotic network (1) + oddities", ["sp_chaos", "sp_odd"], 420),
    ("Galois ring (15a)", ["sp_garo"], None),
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
lines = [f"{'Block (um2, cell area)':66s}" + "".join(f"{v:>10s}" for v in vs) + f"{'target':>8s}"]
csv = ["block," + ",".join(vs) + ",target"]
for label, keys, tgt in ROWS:
    vals = [sum(rows[v].get(k, 0.0) for k in keys) for v in vs]
    lines.append(f"{label:66s}" + "".join(f"{x:10.1f}" for x in vals) + (f"{tgt:8d}" if tgt else f"{'':8s}"))
    csv.append(f"\"{label}\"," + ",".join(f"{x:.1f}" for x in vals) + f",{tgt if tgt else ''}")
lines.append(f"{'TOTAL (hierarchical synthesis)':66s}" + "".join(f"{hier[v]:10.1f}" for v in vs) + f"{9920:8d}")
lines.append(f"{'TOTAL (flattened synthesis, as the layout flow does)':66s}" +
             "".join(f"{flat[v][0]:10.1f}" if v in flat else f"{'':10s}" for v in vs))
lines.append(f"{'  cells / sequential cells (flattened)':66s}" +
             "".join(f"{str(flat[v][1]) + '/' + str(flat[v][2]):>10s}" if v in flat else f"{'':10s}" for v in vs))
lines.append(f"{'  flattened total / 11,500 um2 comfortable limit':66s}" +
             "".join(f"{flat[v][0] / 11500 * 100:9.0f}%" if v in flat else f"{'':10s}" for v in vs))
csv.append("TOTAL hierarchical," + ",".join(f"{hier[v]:.1f}" for v in vs) + ",9920")
csv.append("TOTAL flattened," + ",".join(f"{flat[v][0]:.1f}" if v in flat else "" for v in vs) + ",")
os.makedirs(RES, exist_ok=True)
open(os.path.join(RES, "areas_v4.txt"), "w").write("\n".join(lines) + "\n")
open(os.path.join(RES, "areas_v4.csv"), "w").write("\n".join(csv) + "\n")
print("\n".join(lines))
