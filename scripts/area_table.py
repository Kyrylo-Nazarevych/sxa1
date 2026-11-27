#!/usr/bin/env python3
"""Area table per block and per build phase from the Yosys stat -json files of scripts/synth_area.sh.
Writes results/areas.csv and results/areas.txt (next to the out/ folder's parent: the project root)."""
import json, os, re, sys

OUT = sys.argv[1]
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(OUT)))
RES = os.path.join(ROOT, "results")
os.makedirs(RES, exist_ok=True)

ROWS = [  # (label, module base names, section-7/4 estimate in um2 or None)
    ("Interface and registers (incl. syncs, read mux, gate logic)", ["tt_um_sense_playbench", "sp_core"], None),
    ("Counter A (24-bit ripple)", ["sp_ripple#0"], None),
    ("Counter B (24-bit ripple)", ["sp_ripple#1"], None),
    ("Counter C (24-bit + self-ending gate)", ["sp_ccnt"], None),
    ("Oscillator multiplexer (2 x 32:1)", ["sp_omux"], None),
    ("Scan multiplexer", ["sp_smux"], None),
    ("Flip time-stamp", ["sp_tstamp"], None),
    ("Heater watchdog", ["sp_wdog"], None),
    ("Oscillator set (rings)", ["sp_ringset"], 1300),
    ("Ageing pairs (4 rings)", ["sp_ageset"], 400),
    ("Delay-line sampler", ["sp_dline"], 1100),
    ("Quiet heaters", ["sp_qheats"], None),
    ("Noisy heaters", ["sp_nheats"], None),
    ("  Heaters together", ["sp_qheats", "sp_nheats"], 750),
    ("Leaky nodes (4 variants)", ["sp_leakarr"], 1200),
    ("Latch arrays (48 static + 16 oscillating)", ["sp_latarr"], 1150),
    ("Leakage comparator (removed in v2)", ["sp_lcmp"], None),
    ("Long-wire pair", ["sp_lwire"], 200),
    ("Chaotic networks (2)", ["sp_chaos"], 250),
    ("Oddities", ["sp_odd"], 200),
]


def base(name):
    n = name.lstrip("\\")
    if n.startswith("$paramod"):
        n = n.split("\\")[1]
    return n


def load(path):
    # module keys may carry a leading backslash while cell-type keys do not: normalise both
    j = json.load(open(path))
    mods = {}
    for k, v in j["modules"].items():
        v = dict(v)
        v["num_cells_by_type"] = {t.lstrip("\\"): c for t, c in v["num_cells_by_type"].items()}
        mods[k.lstrip("\\")] = v
    return mods


def areas(mods):
    memo = {}

    def area(m):
        # Yosys 0.71 stat -json: "area" of a module includes its submodules
        if m in memo:
            return memo[m]
        a = mods[m].get("area", 0.0)
        own = a
        for t, c in mods[m]["num_cells_by_type"].items():
            if t in mods:
                own -= c * mods[t].get("area", 0.0)
        memo[m] = (a, own)
        return memo[m]

    return {m: area(m) for m in mods}


phase_rows = {}
totals = {}
flat = {}
for p in (1, 2, 3, 4):
    hp = os.path.join(OUT, f"p{p}_hier.json")
    fp = os.path.join(OUT, f"p{p}_flat.json")
    if not os.path.exists(hp):
        continue
    mods = load(hp)
    ar = areas(mods)
    row = {}
    seen = {}
    # instance counts of each module (from the parent's cell list), to split sp_ripple into A and B
    inst = {}
    for m in mods:
        for t, c in mods[m]["num_cells_by_type"].items():
            if t in mods:
                inst[t] = inst.get(t, 0) + c
    for m in mods:
        b = base(m)
        tot, own = ar[m]
        if b in ("tt_um_sense_playbench", "sp_core"):
            row.setdefault(b, 0.0)
            row[b] += own
            continue
        # top-level blocks only: modules instantiated by sp_core or by block wrappers are counted in their parent
        parents = [base(q) for q in mods if m in mods[q]["num_cells_by_type"]]
        if "sp_core" not in parents:
            continue
        n = inst.get(m, 1)
        if b == "sp_ripple":
            for k in range(n):
                row[f"sp_ripple#{k}"] = tot
        else:
            row[b] = row.get(b, 0.0) + n * tot
    phase_rows[p] = row
    top = [m for m in mods if base(m) == "tt_um_sense_playbench"][0]
    totals[p] = ar[top][0]
    if os.path.exists(fp):
        fm = load(fp)
        ft = [m for m in fm if base(m) == "tt_um_sense_playbench"][0]
        cells = fm[ft]["num_cells_by_type"]
        seq = sum(c for t, c in cells.items() if re.search(r"__(df|dl|sdf|edf)", t))
        flat[p] = (fm[ft]["area"], fm[ft]["num_cells"], seq, cells)

lines = []
csv = ["block," + ",".join(f"phase{p}" for p in sorted(phase_rows)) + ",section7_estimate"]
hdr = f"{'Block':62s}" + "".join(f"{'P' + str(p):>10s}" for p in sorted(phase_rows)) + f"{'est.':>8s}"
lines.append(hdr)
for label, keys, est in ROWS:
    vals = []
    for p in sorted(phase_rows):
        vals.append(sum(phase_rows[p].get(k, 0.0) for k in keys))
    if all(v == 0 for v in vals):
        continue
    lines.append(f"{label:62s}" + "".join(f"{v:10.1f}" for v in vals) + (f"{est:8d}" if est else f"{'':8s}"))
    csv.append(f"\"{label}\"," + ",".join(f"{v:.1f}" for v in vals) + f",{est if est else ''}")
lines.append(f"{'TOTAL (hierarchical synthesis)':62s}" + "".join(f"{totals[p]:10.1f}" for p in sorted(phase_rows)))
csv.append("TOTAL hierarchical," + ",".join(f"{totals[p]:.1f}" for p in sorted(phase_rows)) + ",")
if flat:
    lines.append(f"{'TOTAL (flattened synthesis, as the layout flow does)':62s}" +
                 "".join(f"{flat[p][0]:10.1f}" for p in sorted(flat)))
    lines.append(f"{'  cells / sequential cells (flattened)':62s}" +
                 "".join(f"{str(flat[p][1]) + '/' + str(flat[p][2]):>10s}" for p in sorted(flat)))
    csv.append("TOTAL flattened," + ",".join(f"{flat[p][0]:.1f}" for p in sorted(flat)) + ",")
open(os.path.join(RES, "areas.txt"), "w").write("\n".join(lines) + "\n")
open(os.path.join(RES, "areas.csv"), "w").write("\n".join(csv) + "\n")
print("\n".join(lines))
