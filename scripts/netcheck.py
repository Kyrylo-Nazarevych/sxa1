#!/usr/bin/env python3
"""Structural check of a laid-out netlist against the source.

   python3 netcheck.py <src dir> <final netlist .pnl.v or .nl.v> [run dir] [phase]
   python3 netcheck.py <src dir> --signature [defines]     only the structural signature of the elaborated source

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
# with --signature the further arguments are defines, not a run directory (v6 fix)
run = sys.argv[3] if len(sys.argv) > 3 and net != "--signature" else None
phase = sys.argv[4] if len(sys.argv) > 4 and net != "--signature" else None
if phase is None and run:
    cfg = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(run))), "src", "config.json")).read()
    cfg = re.search(r'"VERILOG_DEFINES":\s*\[[^\]]*\]', cfg).group(0)   # the defines only (comments name them too)
    phase = re.search(r'SP_PHASE=(\d)', cfg).group(1)
    probe = 'SP_PROBE' in cfg
    nomd = 'SP_NO_MULTIDRIVE' in cfg
    chod = 'SP_CHAOS_ODD' in cfg
else:
    probe = nomd = chod = False
phase = phase or "4"
SIG_ONLY = net == "--signature"
if SIG_ONLY:
    nomd = "SP_NO_MULTIDRIVE" in " ".join(sys.argv[3:])
    chod = "SP_CHAOS_ODD" in " ".join(sys.argv[3:])
YOSYS = os.path.expanduser("~/oss-cad-suite/bin/yosys")

OUTPUTS = {"X", "Y", "Z", "Q", "Q_N", "HI", "LO"}

INST_RE = re.compile(r"^\s*(sky130_fd_sc_hd__\w+)\s+(\\\S+|[\w$.\[\]]+)\s*\((.*?)\);", re.S | re.M)
PIN_RE = re.compile(r"\.(\w+)\s*\(\s*([^()]*?)\s*\)")


def norm(n):
    n = n.strip()
    if n.startswith("\\"):
        n = n[1:]
    return n.strip()


def signature(cells, md=True, pins=None):
    """Fixed expectations (not taken from the source) for structures that logic simulation cannot tell apart:
    leaky-node reader per variant (v6: 16 nodes per variant), Galois-ring taps, the stage cells and counts of every
    ring, ring 11's loads, long-wire and coupled-ring lengths, latch cells, heater cells, and (v6) the counter-limit
    probe: cells of each probe ring and divider and, with pins, its connectivity (the loop of N stages, the device
    under test clocked by the loop's feedback node, the divider chain to the output buffer).  Returns findings."""
    c = {n: t.replace("sky130_fd_sc_hd__", "") for n, t in cells.items()}
    bad = []
    co = any(".u_odd." in n for n in c)     # oddities built in (SP_CHAOS_ODD; off in v5, v6)

    def chk(what, got, exp):
        if got != exp:
            bad.append(f"{what}: {got} expected {exp}")
    for var, exp in enumerate(["inv_1", "nand4_1", "nor4_1", "inv_1"]):
        rd = [t for n, t in c.items() if re.search(rf"u_leak\.g_v\[{var}\]\.u_lk\.g_n\[\d+\]\..*pk_r$", n)]
        chk(f"leaky variant {var} readers", (sorted(set(rd)), len(rd)), ([exp], 16))
        wr = [t for n, t in c.items() if re.search(rf"u_leak\.g_v\[{var}\]\.u_lk\.g_n\[\d+\]\.pk_w$", n)]
        chk(f"leaky variant {var} writers", (sorted(set(wr)), len(wr)), (["einvp_1"], 16))
    # v6 counter-limit probe (not built with SP_CHAOS_ODD, which owns its chain bits)
    for k in range(4):
        nst = 3 + 2 * k
        p = f"u_core.g_prb.u_prb.g_p[{k}].u_p."
        if co:
            chk(f"probe {k} cells (absent with SP_CHAOS_ODD)", len([n for n in c if n.startswith(p)]), 0)
            continue
        chk(f"probe {k} enable / bypass NAND", (c.get(p + "pk_hd"), c.get(p + "pk_bs")), ("nand2_2", "nand2_2"))
        st = {int(m.group(1)): t for n, t in c.items() for m in [re.fullmatch(re.escape(p) + r"g_st\[(\d+)\]\.pk_c", n)] if m}
        chk(f"probe {k} inverter stages", (sorted(st), sorted(set(st.values()))), (list(range(2, nst)), ["inv_2"]))
        ff = [p + "pk_f0"] + [p + f"g_d[{j}].pk_f" for j in range(1, 4)]
        iv = [p + "pk_i0"] + [p + f"g_d[{j}].pk_i" for j in range(1, 4)]
        chk(f"probe {k} divider flops", [c.get(n) for n in ff], ["dfrtp_2"] * 4)
        chk(f"probe {k} divider toggle inverters", [c.get(n) for n in iv], ["inv_1"] * 4)
        nd = len([n for n in c if n.startswith(p) and re.search(r"pk_(f0|f)$", n)])
        chk(f"probe {k} divider stages", nd, 4)
        if pins is None:
            continue
        net = lambda cell, pin: pins.get((cell, pin))
        # the loop: head -> bypass NAND -> inverters -> back to the head; the device under test on its last node
        loop = [p + "pk_hd", p + "pk_bs"] + [p + f"g_st[{i}].pk_c" for i in range(2, nst)]
        ok = all(net(loop[i], "Y") is not None and net(loop[i], "Y") == net(loop[i + 1], "A") for i in range(len(loop) - 1))
        fb = net(loop[-1], "Y")
        chk(f"probe {k} ring loop of {nst} stages closed through the head", ok and fb is not None and fb == net(loop[0], "A"), True)
        chk(f"probe {k} device-under-test clock on the ring's last node (tap)", fb is not None and net(ff[0], "CLK") == fb, True)
        okd = all(net(iv[j], "A") == net(ff[j], "Q") and net(ff[j], "D") == net(iv[j], "Y") for j in range(4))
        okd = okd and all(net(ff[j + 1], "CLK") == net(iv[j], "Y") for j in range(3))
        chk(f"probe {k} divider: toggle flops chained (ripple / 16)", okd, True)
        chk(f"probe {k} output buffer on the last divider flop", net(p + "u_ob", "A") == net(ff[3], "Q"), True)
    garo = {int(m.group(1)): t for n, t in c.items() for m in [re.search(r"u_garo\.g_st\[(\d+)\]\..*pk_c$", n)] if m}
    chk("Galois ring stage cells", [garo.get(i) for i in range(10)],
        ["xnor2_1" if i in (2, 4, 5, 7) else "inv_1" for i in range(10)])
    types = {0: "inv_1", 1: "nand2_1", 2: "nor2_1", 3: "nand4_1", 4: "nor4_1", 5: "dlygate4sd3_1", 6: "clkdlybuf4s50_1",
             7: "einvp_1", 8: "xor2_1", 9: "maj3_1", 10: "nand4_1", 11: "nor4_1", 14: "inv_1"}
    rt = [0, 0, 3, 9, 1, 2, 4, 5, 6, 7, 8, 14, 10, 11, 0, 0]
    rl = [28, 28, 10, 8, 20, 14, 4, 3, 3, 16, 8, 10, 10, 4, 28, 20]
    for r in range(16):
        st = [t for n, t in c.items() if re.search(rf"u_rings\.g_r\[{r}\]\.g_on\.u_ring\.g_\w+\.g_st\[\d+\]\.(.*\.)?pk_c$", n)]
        chk(f"ring {r} stage cells", (sorted(set(st)), len(st)), ([types[rt[r]]], rl[r]))
    ld = [t for n, t in c.items() if re.search(r"u_rings\.g_r\[11\]\..*pk_ld$", n)]
    chk("ring 11 stage loads", (sorted(set(ld)), len(ld)), (["inv_8"], 10))
    for name, pat, n in (("long-wire victim stages", r"u_lwire\.u_v\.g_conv\.g_st\[\d+\]\..*pk_c$", 24),
                         ("coupled ring X stages", r"u_odd\.g_st\[\d+\]\.pk_cx$", 24 if co else 0),
                         ("coupled ring Y stages", r"u_odd\.g_st\[\d+\]\.pk_cy$", 24 if co else 0),
                         ("ageing ring stages", r"u_age\.g_r\[\d+\]\.u_ring\.g_conv\.g_st\[\d+\]\..*pk_c$", 72)):
        chk(name, len([1 for k in c if re.search(pat, k)]), n)
    nl = [t for n, t in c.items() if re.search(r"u_lat\.u_(st|os)\.g_c\[\d+\]\..*pk_[ab]$", n)]
    chk("latch cells", (sorted(set(nl)), len(nl)), (["nand3_1"], 80))
    hp = sorted(t for n, t in c.items() if re.search(r"u_qh\.pk_h[pn]$", n))
    chk("quiet heater drivers", hp, (["einvn_8"] * 12 + ["einvp_8"] * 12) if md else [])
    nh = sorted(t for n, t in c.items() if re.search(r"u_nh\.pk_n[e12]$", n))
    chk("noisy heater cells", nh, ["inv_4"] * 16 + ["nand2_4"] * 8)
    return bad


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
read_verilog -DSP_PHASE={phase} {'-DSP_PROBE' if probe else ''} {'-DSP_NO_MULTIDRIVE' if nomd else ''} {'-DSP_CHAOS_ODD' if chod else ''} {src}/sp_cells.v {src}/sp_core.v {src}/tt_um_kyrylo_nazarevych_sense.v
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
sig = signature(scells, not nomd, spins)
print(f"STRUCTURE SIGNATURE (source): {'PASS' if not sig else 'FINDINGS'}")
for s in sig:
    print("  SIGNATURE", s)
if SIG_ONLY:
    sys.exit(1 if sig else 0)
fcells, fpins = parse(net)
fsig = signature(fcells, not nomd, fpins)
print(f"STRUCTURE SIGNATURE (final netlist): {'PASS' if not fsig else 'FINDINGS'}")
for s in fsig:
    print("  SIGNATURE", s)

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
read_buffered = []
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
    # protected: a pk_* net, or a net with a protected cell's input on it.  The output net of a protected reader
    # (e.g. a leaky node's reader, rdn) carries only the read path: buffering it is allowed (counted below)
    is_prot = any(c in prot and p not in OUTPUTS for c, p in members) or "pk_" in snet
    if not is_prot and any(c in prot for c, p in members) and fnets:
        fn0 = next(iter(fnets))
        src0 = {(c, p) for (c, p), nn in spins.items() if nn == snet}
        if any(not re.fullmatch(r"_\d+_", c) for (c, p) in fg_all.get(fn0, ()) if (c, p) not in src0):
            read_buffered.append(snet)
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
print(f"Read-path output nets of protected readers buffered by the flow (allowed): {len(read_buffered)}")
for x in read_buffered[:10]:
    print("  read path buffered", x)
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
ok = not missing and not changed and not split and not extra_prot and not sig and not fsig
print("\nSTRUCTURAL CHECK:", "PASS" if ok else "FINDINGS (see above)")
