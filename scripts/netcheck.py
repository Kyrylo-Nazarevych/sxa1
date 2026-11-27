#!/usr/bin/env python3
"""Structural check of a laid-out netlist against the source.

   python3 netcheck.py <src dir> <final netlist .pnl.v or .nl.v> [run dir] [phase]

1. Elaborates the source with Yosys (flattened, no optimisation) and lists every hand-instantiated
   sky130_fd_sc_hd cell (instance name and type) and the connectivity of every pin of those cells.
2. Parses the final netlist and checks
   - every hand-instantiated cell is present with the same type (protected pk_* cells must not change;
     unprotected u_* interface cells may be resized: reported as information);
   - every group of hand-cell pins that shares one net in the source still shares one net;
   - every net that carries a protected (pk_*) pin has no extra pins in the final netlist (inserted buffers,
     diodes, tie cells, resizer cells); extra pins are listed;
   - protected nets with several drivers (fighting drivers, comparator) keep all of them.
"""
import os, re, subprocess, sys, tempfile
from collections import defaultdict

src, net = sys.argv[1], sys.argv[2]
run = sys.argv[3] if len(sys.argv) > 3 else None
phase = sys.argv[4] if len(sys.argv) > 4 else None
if phase is None and run:
    cfg = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(run))), "src", "config.json")).read()
    phase = re.search(r'SP_PHASE=(\d)', cfg).group(1)
    probe = 'SP_PROBE' in cfg
    nomd = 'SP_NO_MULTIDRIVE' in cfg
else:
    probe = nomd = False
phase = phase or "1"
YOSYS = os.path.expanduser("~/oss-cad-suite/bin/yosys")

OUTPUTS = {"X", "Y", "Z", "Q", "Q_N", "HI", "LO"}

INST_RE = re.compile(r"^\s*(sky130_fd_sc_hd__\w+)\s+(\\\S+|[\w$.\[\]]+)\s*\((.*?)\);", re.S | re.M)
PIN_RE = re.compile(r"\.(\w+)\s*\(\s*([^()]*?)\s*\)")


def norm(n):
    n = n.strip()
    if n.startswith("\\"):
        n = n[1:]
    return n.strip()


def parse(path):
    txt = open(path).read()
    cells, pins = {}, {}
    for typ, name, body in INST_RE.findall(txt):
        name = norm(name)
        cells[name] = typ
        for p, nn in PIN_RE.findall(body):
            if p in ("VPWR", "VGND", "VPB", "VNB"):
                continue
            pins[(name, p)] = norm(nn) if nn.strip() else None
    return cells, pins


# ---------------------------------------------------------------- source elaboration
tmp = tempfile.mkdtemp()
elab = os.path.join(tmp, "elab.v")
lib = subprocess.run("ls ~/ttsetup/pdk/ciel/sky130/versions/*/sky130A/libs.ref/sky130_fd_sc_hd/lib/"
                     "sky130_fd_sc_hd__tt_025C_1v80.lib | head -1", shell=True, capture_output=True,
                     text=True).stdout.strip()
ys = f"""read_liberty -lib {lib}
read_verilog -DSP_PHASE={phase} {'-DSP_PROBE' if probe else ''} {'-DSP_NO_MULTIDRIVE' if nomd else ''} {src}/sp_cells.v {src}/sp_core.v {src}/tt_um_kyrylo_nazarevych_sense.v
hierarchy -check -top tt_um_kyrylo_nazarevych_sense
proc
flatten
opt_clean -purge
write_verilog -noattr -noexpr {elab}
"""
open(os.path.join(tmp, "e.ys"), "w").write(ys)
r = subprocess.run([YOSYS, "-q", "-s", os.path.join(tmp, "e.ys")], capture_output=True, text=True)
if r.returncode:
    print(r.stdout[-2000:], r.stderr[-2000:])
    sys.exit(1)
scells, spins = parse(elab)
fcells, fpins = parse(net)

prot = {n for n in scells if "pk_" in n.split(".")[-1] or ".pk_" in n or n.startswith("pk_")}
print(f"phase {phase}: source has {len(scells)} hand-instantiated cells ({len(prot)} protected pk_*), "
      f"final netlist has {len(fcells)} cells")

# ---------------------------------------------------------------- 1. presence and type
bytype = defaultdict(lambda: [0, 0])
missing, changed, resized = [], [], []
for n, t in scells.items():
    bytype[t][0] += 1
    if n not in fcells:
        missing.append((n, t))
    elif fcells[n] != t:
        (changed if n in prot else resized).append((n, t, fcells[n]))
    else:
        bytype[t][1] += 1
print("\nHand-instantiated cells by type: source / found unchanged in final netlist")
for t in sorted(bytype):
    s, f = bytype[t]
    print(f"  {t:36s} {s:5d} {f:5d}{'' if s == f else '   <-- differs'}")
print(f"missing: {len(missing)}; protected cells with changed type: {len(changed)}; "
      f"unprotected interface cells resized: {len(resized)}")
for x in missing[:20]:
    print("  MISSING", x)
for x in changed[:20]:
    print("  CHANGED", x)
for x in resized[:10]:
    print("  resized (allowed)", x)

# ---------------------------------------------------------------- 2. connectivity of hand-cell pins
def groups(pins, cellset):
    g = defaultdict(set)
    for (c, p), nn in pins.items():
        if c in cellset and nn is not None:
            g[nn].add((c, p))
    return g

sg = groups(spins, scells)
fnet_of = {k: v for k, v in fpins.items()}
fg_all = defaultdict(set)
for (c, p), nn in fpins.items():
    if nn is not None:
        fg_all[nn].add((c, p))

split, extra_prot, multi = [], [], []
n_readers = [0]
buffered = []
inserted_types = defaultdict(int)
for snet, members in sg.items():
    if snet.startswith("1'b") or snet.startswith("1'h"):
        continue
    present = {(c, p) for (c, p) in members if c in fcells}
    fnets = {fnet_of.get(m) for m in present}
    if len(fnets) > 1:
        # an unprotected input net of the structures (u_*, enables, bypass) may be fanned out by buffers or a
        # clock tree: information; a protected net split is a finding
        if "pk_" in snet or any(c in prot and p in OUTPUTS for c, p in members):
            split.append((snet, sorted(fnets, key=str)[:4]))
        else:
            buffered.append((snet, sorted(fnets, key=str)[:4]))
        continue
    is_prot = any(c in prot for c, p in members) or "pk_" in snet
    if not is_prot or not fnets:
        continue
    fn = next(iter(fnets))
    # pins on the final net that do not belong to a source pin of this net
    src_all = {(c, p) for (c, p), nn in spins.items() if nn == snet}
    # pins of synthesised logic (Yosys names _123_) are the read path of the structure (expected); anything else
    # that was not in the source (resizer buffers, hold cells, diodes, tie cells) was inserted by the flow
    new = [(c, p) for (c, p) in fg_all.get(fn, ()) if (c, p) not in src_all]
    extra = [(c, p) for (c, p) in new if not re.fullmatch(r"_\d+_", c)]
    if len(extra) < len(new):
        n_readers[0] += 1
    if extra:
        extra_prot.append((snet, fn, extra))
        for c, p in extra:
            inserted_types[fcells.get(c, "?")] += 1
    drivers = [(c, p) for (c, p) in members if p in OUTPUTS]
    if len(drivers) > 1:
        fdrv = [(c, p) for (c, p) in fg_all.get(fn, ()) if p in OUTPUTS]
        multi.append((snet, len(drivers), len(fdrv)))

print(f"\nUnprotected input nets of hand cells fanned out by the flow (buffers / clock tree, allowed): {len(buffered)}")
for x in buffered[:10]:
    print("  buffered", x)
print(f"Protected nets split over several final nets: {len(split)}")
for x in split[:10]:
    print("  SPLIT", x)
print(f"Protected nets read by synthesised logic (the read path, expected): {n_readers[0]}")
print(f"Protected nets with cells inserted by the flow: {len(extra_prot)}")
for snet, fn, extra in extra_prot[:30]:
    print(f"  {snet}: " + ", ".join(f"{c}.{p} ({fcells.get(c, '?')})" for c, p in extra[:6]))
if inserted_types:
    print("  inserted cell types on protected nets:", dict(inserted_types))
print(f"Multi-driver protected nets (source drivers -> final drivers): {len(multi)}")
for x in multi[:10]:
    print("  ", x)

# floating protected nodes: nets of leaky nodes / comparator: list their final pins (diodes, keepers would show)
print("\nCells in the final netlist by class:")
cls = defaultdict(int)
for n, t in fcells.items():
    base = re.sub(r"_\d+$", "", t.replace("sky130_fd_sc_hd__", ""))
    if n in scells:
        cls["hand-instantiated"] += 1
    elif base in ("decap", "fill", "tapvpwrvgnd", "fill_1", "fill_2"):
        cls["fill/decap/tap"] += 1
    elif base == "diode":
        cls["diode (flow)"] += 1
    elif base == "conb":
        cls["tie (flow)"] += 1
    elif base.startswith("clkbuf") or base.startswith("clkinv"):
        cls["clock tree / clock cells"] += 1
    else:
        cls["synthesised / resizer logic"] += 1
for k, v in sorted(cls.items()):
    print(f"  {k:32s} {v}")
ok = not missing and not changed and not split and not extra_prot
print("\nSTRUCTURAL CHECK:", "PASS" if ok else "FINDINGS (see above)")
