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
   - protected nets with several drivers (fighting drivers, comparator) keep all of them;
   - v7: the side-channel target's structure (target_signature); antenna diodes on its amplifier's dummy wires are
     allowed and counted, on any other protected net they are findings.
"""
import hashlib, os, re, subprocess, sys, tempfile
from collections import defaultdict

# v7: published commitment of the side-channel target's key: SHA-256 of "sxa1-key:" + the key as two lowercase hex
# digits (docs/REGISTERS.md section 8).  The signature derives the key from the key stage's tie connections in the
# netlist, compares its hash with this, and prints only whether they match (never the key).
KEY_COMMIT = "eb8805df4707798d214571102c3410598a47f1a1c0e488f8c8cb050f04c52145"
PRESENT = [0xC, 0x5, 0x6, 0xB, 0x9, 0x0, 0xA, 0xD, 0x3, 0xE, 0xF, 0x8, 0x4, 0x7, 0x1, 0x2]
# sp_sbox: cell -> (type, output pin, input pins), and which S-box cell pins each input bit x[k] reaches
SBOX = {"pk_g1": ("xor2_1", "X", "AB"), "pk_g2": ("nand2_1", "Y", "AB"), "pk_g3": ("xnor2_1", "Y", "AB"),
        "pk_g4": ("xor2_1", "X", "AB"), "pk_g5": ("nand2_1", "Y", "AB"), "pk_g6": ("xor2_1", "X", "AB"),
        "pk_g7": ("xnor2_1", "Y", "AB"), "pk_g8": ("nor2_1", "Y", "AB"), "pk_g9": ("xnor2_1", "Y", "AB"),
        "pk_g10": ("xnor2_1", "Y", "AB"), "pk_g11": ("xor2_1", "X", "AB"), "pk_g12": ("nor2_1", "Y", "AB"),
        "pk_g13": ("xnor2_1", "Y", "AB")}
SBOX_IN = {0: {("pk_g4", "A"), ("pk_g8", "A"), ("pk_g10", "B")}, 1: {("pk_g1", "A")},
           2: {("pk_g1", "B"), ("pk_g2", "A"), ("pk_g7", "B")}, 3: {("pk_g3", "A")}}
FUNC = {"xor2": lambda a, b: a ^ b, "xnor2": lambda a, b: 1 - (a ^ b), "nand2": lambda a, b: 1 - (a & b),
        "nor2": lambda a, b: 1 - (a | b), "and2": lambda a, b: a & b, "or2": lambda a, b: a | b}
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def top_default(name, dflt):
    """A default define of the top module (src/tt_um_kyrylo_nazarevych_sense.v), e.g. SP_NAGE."""
    p = os.path.join(sys.argv[1], "tt_um_kyrylo_nazarevych_sense.v")
    m = re.search(r"`define\s+%s\s+(\d+)" % name, open(p).read()) if os.path.exists(p) else None
    return int(m.group(1)) if m else dflt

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
    ring (v7: rings 14 and 15 absent), ring 11's loads, long-wire and coupled-ring lengths, the ageing rings (v7: the
    number built is the top's SP_NAGE default), latch cells, heater cells, (v6) the counter-limit probe: cells of
    each probe ring and divider and, with pins, its connectivity (the loop of N stages, the device under test clocked
    by the loop's feedback node, the divider chain to the output buffer), and (v7) the side-channel target
    (target_signature).  Returns findings."""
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
        # v7: rings 14 and 15 are not built
        chk(f"ring {r} stage cells", (sorted(set(st)), len(st)), ([types[rt[r]]], rl[r]) if r < 14 else ([], 0))
    ld = [t for n, t in c.items() if re.search(r"u_rings\.g_r\[11\]\..*pk_ld$", n)]
    chk("ring 11 stage loads", (sorted(set(ld)), len(ld)), (["inv_8"], 10))
    nage = top_default("SP_NAGE", 4)    # v7: ageing rings built (4: both pairs; 2: pair 0/1 only)
    for r in range(4):
        st = [t for n, t in c.items() if re.search(rf"u_age\.g_r\[{r}\]\.u_ring\.g_conv\.g_st\[\d+\]\..*pk_c$", n)]
        chk(f"ageing ring {r} stage cells", (sorted(set(st)), len(st)), (["inv_1"], 18) if r < nage else ([], 0))
    for name, pat, n in (("long-wire victim stages", r"u_lwire\.u_v\.g_conv\.g_st\[\d+\]\..*pk_c$", 24),
                         ("coupled ring X stages", r"u_odd\.g_st\[\d+\]\.pk_cx$", 24 if co else 0),
                         ("coupled ring Y stages", r"u_odd\.g_st\[\d+\]\.pk_cy$", 24 if co else 0)):
        chk(name, len([1 for k in c if re.search(pat, k)]), n)
    target_signature(c, pins, chk, co)
    nl = [t for n, t in c.items() if re.search(r"u_lat\.u_(st|os)\.g_c\[\d+\]\..*pk_[ab]$", n)]
    chk("latch cells", (sorted(set(nl)), len(nl)), (["nand3_1"], 80))
    hp = sorted(t for n, t in c.items() if re.search(r"u_qh\.pk_h[pn]$", n))
    chk("quiet heater drivers", hp, (["einvn_8"] * 12 + ["einvp_8"] * 12) if md else [])
    nh = sorted(t for n, t in c.items() if re.search(r"u_nh\.pk_n[e12]$", n))
    chk("noisy heater cells", nh, ["inv_4"] * 16 + ["nand2_4"] * 8)
    return bad


def target_signature(c, pins, chk, co):
    """v7 side-channel target (sp_target): cells of R, the key stage, the two S-boxes, the clock gate and the leak
    amplifier; with pins: the S-box cell networks evaluated for all 16 inputs (each must be the PRESENT S-box), the
    key read from the key stage's tie connections and compared with the published commitment (only match / mismatch
    is printed), and the loads of every target net: R, the S-box nets and the amplifier wires may reach nothing but
    the target's own cells and the dummy loads (no function of R can reach a pin or the read multiplexer)."""
    p = "u_core.g_tgt.u_tgt."
    mine = [n for n in c if n.startswith(p)]
    if co:
        chk("target cells (absent with SP_CHAOS_ODD)", len(mine), 0)
        return
    base = lambda t: re.sub(r"_\d+$", "", t or "")
    R = [p + f"g_r[{i}].pk_r" for i in range(8)]
    AD = [p + f"g_r[{i}].pk_ad" for i in range(8)]
    AL = [p + f"g_r[{i}].pk_al" for i in range(8)]
    KX = [p + f"g_k[{i}].g_t.u_kx" for i in range(8)]
    SB = [{g: p + f"g_s[{s}].u_sb.{g}" for g in SBOX} for s in range(2)]
    chk("target hand cells (8 key, 26 S-box, 8 R, 8 amplifier, 8 loads, clock gate, 2 buffers, tie)", len(mine), 62)
    chk("target R flops", [c.get(n) for n in R], ["dfrtp_1"] * 8)
    chk("target amplifier drivers", [c.get(n) for n in AD], ["and2_4"] * 8)
    chk("target amplifier dummy loads", [c.get(n) for n in AL], ["inv_2"] * 8)
    chk("target key stage (xor2, may be resized)", [base(c.get(n)) for n in KX], ["xor2"] * 8)
    chk("target clock gate, tie", (c.get(p + "u_icg.u_icg"), c.get(p + "pk_tie")), ("dlclkp_1", "conb_1"))
    for s in range(2):
        chk(f"target S-box {s} cells", [c.get(SB[s][g]) for g in SBOX], [SBOX[g][0] for g in SBOX])
    if pins is None:
        return
    net = lambda cell, pin: pins.get((cell, pin))
    loads = defaultdict(set)
    for (cell, pin), nn in pins.items():
        if nn is not None and pin not in OUTPUTS:
            loads[nn].add((cell, pin))
    drv = {}
    for (cell, pin), nn in pins.items():
        if nn is not None and pin in OUTPUTS:
            drv[nn] = (cell, pin)

    def trace(nn, n=6):
        """follow a net back through buffers / clock buffers / inverter pairs inserted by the flow"""
        for _ in range(n):
            d = drv.get(nn)
            if d is None or not re.match(r"(buf|clkbuf|dlygate)", base(c.get(d[0]))):
                return nn
            nn = net(d[0], "A")
        return nn
    # key: the B pin of each key-stage xor2 on the tie's HI (1) or LO (0) net
    hi, lo = net(p + "pk_tie", "HI"), net(p + "pk_tie", "LO")
    kb = [1 if net(n, "B") == hi and hi else 0 if net(n, "B") == lo and lo else None for n in KX]
    if None in kb:
        chk("target key stage: every xor2 B pin on the target tie", False, True)
    else:
        k = sum(b << i for i, b in enumerate(kb))
        chk("target key (from the netlist ties) matches the published commitment (value not shown)",
            hashlib.sha256(f"sxa1-key:{k:02x}".encode()).hexdigest() == KEY_COMMIT, True)
    chk("target key stage inputs are ui_in[0..7]", [trace(net(n, "A")) for n in KX], [f"ui_in[{i}]" for i in range(8)])
    # S-boxes: x nets (key-stage outputs) reach exactly the expected S-box pins; y nets are R's D inputs
    for s in range(2):
        xs = [net(KX[4 * s + k], "X") for k in range(4)]
        ys = [net(R[4 * s + k], "D") for k in range(4)]
        chk(f"target S-box {s} inputs reach only their S-box pins", [loads.get(xs[k], set()) for k in range(4)],
            [{(SB[s][g], pp) for g, pp in SBOX_IN[k]} for k in range(4)])
        bad = 0
        for xv in range(16):
            val = {xs[k]: (xv >> k) & 1 for k in range(4)}
            for _ in range(len(SBOX)):
                for g, (t, op, ins) in SBOX.items():
                    a, b = net(SB[s][g], ins[0]), net(SB[s][g], ins[1])
                    o = net(SB[s][g], op)
                    f = FUNC.get(base(c.get(SB[s][g])))
                    if f and a in val and b in val and o is not None:
                        val[o] = f(val[a], val[b])
            got = sum(val.get(ys[k], 2) << k for k in range(4))
            bad += got != PRESENT[xv]
        chk(f"target S-box {s} cell network = the PRESENT S-box at R's D inputs (wrong entries)", bad, 0)
        own = {SB[s][g] for g in SBOX} | set(R)
        leak = [ln for g in SBOX for ln in loads.get(net(SB[s][g], SBOX[g][1]), set()) if ln[0] not in own]
        chk(f"target S-box {s} nets reach only the S-box and R (extra loads)", sorted(leak), [])
    rb, ae, gck = net(p + "u_rb", "X"), net(p + "u_ae", "X"), net(p + "u_icg.u_icg", "GCLK")
    chk("target R clocked by its clock gate", [trace(net(n, "CLK")) for n in R], [gck] * 8)
    chk("target R reset by its reset buffer", [net(n, "RESET_B") for n in R], [rb] * 8)
    chk("target R outputs reach only their amplifier driver", [loads.get(net(R[i], "Q"), set()) for i in range(8)],
        [{(AD[i], "A")} for i in range(8)])
    chk("target amplifier drivers enabled by the amplifier buffer", [net(n, "B") for n in AD], [ae] * 8)
    # an antenna diode the flow puts on a long amplifier wire only adds load to a dummy wire: allowed (counted below)
    nodiode = lambda s: {(cc, pp) for cc, pp in s if not (pp == "DIODE" and base(c.get(cc)).startswith("diode"))}
    chk("target amplifier wires reach only their dummy load (antenna diodes allowed)",
        [nodiode(loads.get(net(AD[i], "X"), set())) for i in range(8)], [{(AL[i], "A")} for i in range(8)])
    chk("target dummy loads drive nothing", [loads.get(net(n, "Y"), set()) if net(n, "Y") else set() for n in AL],
        [set()] * 8)


def target_taps(txt):
    """Source elaboration only (in the final netlist all logic is library cells, which target_signature checks):
    generic logic (Yosys $ cells) that reads a protected net of the side-channel target, or an assignment that copies
    a target net to a net outside the target.  A clean target has neither: it is library cells only and has no
    output.  Returns findings."""
    T = "u_core.g_tgt.u_tgt."
    hits = []
    for m in re.finditer(r"^\s*\\\$(\w+)\b(.*?)^\s*\);", txt, re.S | re.M):
        if T + "pk_" in m.group(2) or T + "g_s[" in m.group(2):
            hits.append(f"generic ${m.group(1)} cell reads a target net")
    for m in re.finditer(r"^\s*assign\s+(.*?)\s*=\s*(.*?);", txt, re.M):
        if T in m.group(2) and T not in m.group(1):
            hits.append(f"target net copied out of the target to {m.group(1).strip()[:60]}")
    return [f"target nets read outside the target's own cells (source): {h}" for h in hits]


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
read_verilog -I{src} -DSP_PHASE={phase} {'-DSP_PROBE' if probe else ''} {'-DSP_NO_MULTIDRIVE' if nomd else ''} {'-DSP_CHAOS_ODD' if chod else ''} {src}/sp_cells.v {src}/sp_core.v {src}/tt_um_kyrylo_nazarevych_sense.v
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
sig = signature(scells, not nomd, spins) + target_taps(open(elab).read())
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

split, extra_prot, multi, amp_diodes = [], [], [], []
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
    if extra and "u_tgt.pk_aw" in snet and all(p == "DIODE" for c, p in extra):
        amp_diodes.append((snet, len(extra)))     # v7: antenna diodes on the leak amplifier's dummy wires (allowed)
    elif extra:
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
print(f"v7: antenna diodes on the leak amplifier's dummy wires (allowed: extra load on a dummy wire): "
      f"{sum(n for _, n in amp_diodes)} on {len(amp_diodes)} wires")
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
