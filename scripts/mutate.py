#!/usr/bin/env python3
"""Fault-injection run: the reviewer's 24 planted faults (~/review-sense/mut.py), adapted to the v4 source where the
code moved, each applied to a copy of src/ and run through the cocotb test in RTL (behavioural cells) and with the
PDK cell models (CELLS=yes, which behaves as the gate level).  A fault is caught when a test fails or the run hangs.
   python3 scripts/mutate.py [M01 M02 ...]      -> out/mut/<id>/{rtl,cells}.log, summary on stdout
Needs PDK_ROOT (source ~/ttsetup/env.sh).  JOBS (default 3; use 1 for cell-model runs), WALL (s), MEM_KB caps.
M19 (fighting drivers) does not apply to v5 / v6: the oddities are not built in.  v6: M11 (statistics mode) removed
with that mode; M12 adapted (the retiming flops clocked by channel B's source instead of the board clock); N01-N10
are the faults of the v6 parts (counter-limit probe, 64 leaky nodes, status bit 1).  v7: T01-T12 are the faults of
the side-channel target and DL_HOLD.  An edit (file, None, function) rewrites the file with that function (T02 flips
a bit of the key in src/sp_secret.vh without reading the value out; nothing here prints the key)."""
import os, re, shutil, subprocess, sys
from concurrent.futures import ThreadPoolExecutor


def flip_key_bit0(t):
    """T02: flip bit 0 of the key constant in src/sp_secret.vh (the value is never printed)."""
    m = re.search(r"SP_TGT_KEY\s*=\s*8'h([0-9a-fA-F]{2})", t)
    return t[:m.start(1)] + f"{int(m.group(1), 16) ^ 1:02x}" + t[m.end(1):]



ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OUT = os.path.join(ROOT, "out", "mut")
M = [
    ("M00", "no fault (baseline: must pass)", []),
    ("M01", "osc mux: sources 23/24 (coupled X/Y) swapped (v4 source; in v5 / v6 the pair is not built in)", [("sp_core.v", "osc_y, osc_x, osc_lw", "osc_x, osc_y, osc_lw")]),
    ("M01b", "v5 adaptation of M01: sources 25/26 (chaotic, Galois) swapped", [("sp_core.v", "osc_garo, osc_ch,", "osc_ch, osc_garo,")]),
    ("M02", "SEL_A and SEL_B chain fields swapped", [("sp_core.v", "sel_a    = cfg[5:1]", "sel_a    = cfg[10:6]"),
                                                     ("sp_core.v", "sel_b    = cfg[10:6]", "sel_b    = cfg[5:1]")]),
    ("M03", "quiet-heater field off by one (cfg[42:40])", [("sp_core.v", "cfg[41:39]", "cfg[42:40]")]),
    ("M04", "counter bit 15 never toggles", [("sp_core.v", "        else c[i] <= nc[i];", "        else c[i] <= (i == 15) ? c[i] : nc[i];")]),
    ("M05", "ring enable polarity inverted", [("sp_core.v", "cfg[34:19] & RMASK", "~cfg[34:19] & RMASK")]),
    ("M06", "quiet heater enable polarity inverted", [("sp_cells.v", ".TE(pk_en), .Z(pk_h));", ".TE(pk_enb), .Z(pk_h));"),
                                                      ("sp_cells.v", ".TE_B(pk_enb), .Z(pk_h));", ".TE_B(pk_en), .Z(pk_h));")]),
    ("M07", "quiet heater groups rotated", [("sp_core.v", "sp_qheat u_qh (.en(grp[u / 4]));", "sp_qheat u_qh (.en(grp[(u / 4 + 1) % 3]));")]),
    ("M08", "DIV_A top select bit not connected", [("sp_core.v", "cnt_a[4'd4 + {1'b0, div_a}]", "cnt_a[4'd4 + {2'b00, div_a[1:0]}]")]),
    ("M09", "gate synchroniser removed", [("sp_core.v", "else if (s2) c[0] <= nc[0];", "else if (gate) c[0] <= nc[0];")]),
    ("M10", "raw-pin bit select reversed", [("sp_core.v", "assign bit_o  = byte_o[bsel];", "assign bit_o  = byte_o[{bsel[0], bsel[1], bsel[2]}];")]),
    ("M12", "beat flop not retimed to the board clock (v6: retiming flops on channel B's source)",
     [("sp_core.v", "always @(posedge clk or posedge rst) begin\n    if (rst) begin\n      qr1 <= 1'b0;",
       "always @(posedge c or posedge rst) begin\n    if (rst) begin\n      qr1 <= 1'b0;")]),
    ("M13", "chain one flop longer (64)", [("sp_core.v", "sp_chain #(.CL(CL), .ARST(CFG_ARST))", "sp_chain #(.CL(CL + 1), .ARST(CFG_ARST))")]),
    ("M14", "noisy heaters not stopped by BYP", [("sp_core.v", "(.grp(nh_grp & {2{~byp}}))", "(.grp(nh_grp))")]),
    ("M15", "leaky variants 1 and 2 readers swapped", [("sp_cells.v", "if (VAR == 1) begin : g_v", "if (VAR == 77) begin : g_v"),
                                                       ("sp_cells.v", "end else if (VAR == 2) begin : g_v", "end else if (VAR == 1) begin : g_v"),
                                                       ("sp_cells.v", "if (VAR == 77) begin : g_v", "if (VAR == 2) begin : g_v")]),
    ("M16", "reset does not open the chain clock gate", [("sp_core.v", ".gate(shift | rst)", ".gate(shift)")]),
    ("M17", "ring bypass not forced while shifting / in reset", [("sp_core.v", "byp      = cfg[0] | cfg_sh | rst;", "byp      = cfg[0];")]),
    ("M18", "Galois ring tap moved (stage 2 -> 3)", [("sp_cells.v", "TAPS = 10'b00_1011_0100", "TAPS = 10'b00_1011_1000")]),
    ("M19", "fighting driver B data from driver A's bit", [("sp_core.v", ".fb(odd[2])", ".fb(odd[1])")]),
    ("M20", "glitch flag trip parity wrong", [("sp_cells.v", "(((TRIP + 1) % 2) == 1)", "(((TRIP) % 2) == 1)")]),
    ("M21", "latch force value inverted (force inputs swapped)", [("sp_core.v", "sp_latarr u_lat (.rel(rel), .fs(fs), .fr(fr)", "sp_latarr u_lat (.rel(rel), .fs(fr), .fr(fs)")]),
    ("M22", "counter A/B bytes visible while GATE = 1", [("sp_core.v", "wire        ab_vis = ~gate_pin;", "wire        ab_vis = 1'b1;")]),
    ("M23", "AG_MODE bits swapped", [("sp_core.v", "ag_mode[1] ? (tog ^ ag_mode[0]) : ag_mode[0]", "ag_mode[0] ? (tog ^ ag_mode[1]) : ag_mode[1]")]),
    ("M24", "delay-line pre-delay select inverted", [("sp_cells.v", ".S(sel_hi), .X(pk_t[0]));", ".S(~sel_hi), .X(pk_t[0]));"),
                                                     ("sp_cells.v", "assign pk_t[0] = sel_hi ? pk_p[PRE] : pk_p[PRE_LO];", "assign pk_t[0] = sel_hi ? pk_p[PRE_LO] : pk_p[PRE];")]),
    # ---------------------------------------------------------------- v6 parts
    ("N01", "probe tap moved: device-under-test clock from the ring's second-to-last node",
     [("sp_cells.v", ".CLK(pk_n[N-1]), .D(pk_d[0])", ".CLK(pk_n[N-2]), .D(pk_d[0])")]),
    ("N02", "probe enable on the wrong bit: probe 2 enabled by chain bit 60 (unused) instead of 58",
     [("sp_core.v", "prb_en   = cfg[59:56] & {4{~rst}};", "prb_en   = {cfg[59], cfg[60], cfg[57:56]} & {4{~rst}};")]),
    ("N03", "missing divider stage: probe 1 divides by 8",
     [("sp_core.v", "sp_probe #(.N(3 + 2 * k), .ND(4),", "sp_probe #(.N(3 + 2 * k), .ND((k == 1) ? 3 : 4),")]),
    ("N04", "leaky node read bits swapped: nodes 3 and 4 of variant 2",
     [("sp_core.v", "assign q[16*v+:16] = qv;", "assign q[16*v+:16] = (v == 2) ? {qv[15:5], qv[3], qv[4], qv[2:0]} : qv;")]),
    ("N05", "the extra 16 leaky nodes (12-15 of each variant) not written",
     [("sp_cells.v", ".TE(pk_we[k / 8]), .Z(pk_nd[k]));", ".TE((k < 12) ? pk_we[k / 8] : 1'b0), .Z(pk_nd[k]));"),
      ("sp_cells.v", "    if (we) begin\n      nd = {N{dat}};", "    if (we) begin\n      nd = (nd & 16'hF000) | ({N{dat}} & 16'h0FFF);")]),
    ("N06", "status bit 1 from counter B's synchroniser",
     [("sp_core.v", "wire        cnt_a_gs;", "wire        cnt_a_gs, cnt_b_gs;"),
      ("sp_core.v", ".gs(),         .q(cnt_b)", ".gs(cnt_b_gs),  .q(cnt_b)"),
      ("sp_core.v", "glitch, cnt_a_gs, cfg_out}", "glitch, cnt_b_gs, cfg_out}")]),
    ("N06b", "status bit 1 from the gate pin itself (not synchronised)",
     [("sp_core.v", "glitch, cnt_a_gs, cfg_out}", "glitch, gate_pin, cfg_out}")]),
    ("N07", "probe ring not stopped by the bypass (runs while shifting and in bypass)",
     [("sp_cells.v", "sky130_fd_sc_hd__and2b_1 u_en (.A_N(byp), .B(en), .X(pk_run));",
       "sky130_fd_sc_hd__and2b_1 u_en (.A_N(1'b0), .B(en), .X(pk_run));"),
      ("sp_cells.v", "active low\n    output wire osc\n);\n`ifdef SP_BEHAV\n  reg ro;\n  wire run = en & ~byp;",
       "active low\n    output wire osc\n);\n`ifdef SP_BEHAV\n  reg ro;\n  wire run = en;")]),
    ("N08", "probe outputs 0 and 1 swapped at the oscillator multiplexer",
     [("sp_core.v", "{1'b0, osc_prb, osc_garo,", "{1'b0, osc_prb[3:2], osc_prb[0], osc_prb[1], osc_garo,")]),
    ("N09", "probe bypass source not gated by the probe's enable",
     [("sp_cells.v", ".B(byp), .C(en), .Y(pk_bpn));", ".B(byp), .C(1'b1), .Y(pk_bpn));"),
      ("sp_cells.v", "((byp & en) ? ~bsrc : 1'b1);", "(byp ? ~bsrc : 1'b1);")]),
    ("N10", "leaky nodes 8-15 of each variant: writer enable wired to the group's data driver (cell wiring only)",
     [("sp_cells.v", ".TE(pk_we[k / 8]), .Z(pk_nd[k]));", ".TE((k / 8 == 1) ? pk_dn[1] : pk_we[k / 8]), .Z(pk_nd[k]));")]),
    # ---------------------------------------------------------------- v7 side-channel target and DL_HOLD
    ("T01", "S-box output changed (behavioural table: entry 5, 0 -> 1; cells: the y2 gate XNOR -> XOR, y2 inverted)",
     [("sp_cells.v", "4'h5: sbox = 4'h0;", "4'h5: sbox = 4'h1;"),
      ("sp_cells.v", "sky130_fd_sc_hd__xnor2_1 pk_g13 (.A(pk_t3),  .B(pk_n6),  .Y(y[2]));",
       "sky130_fd_sc_hd__xor2_1  pk_g13 (.A(pk_t3),  .B(pk_n6),  .X(y[2]));")]),
    ("T02", "key bit 0 flipped in src/sp_secret.vh (the tests read the key from the same file)",
     [("sp_secret.vh", None, flip_key_bit0)]),
    ("T02b", "key bit 4 flipped where the core passes the key to the target (KEY ^ 0x10)",
     [("sp_core.v", "sp_target #(.KEY(SP_TGT_KEY))", "sp_target #(.KEY(SP_TGT_KEY ^ 8'h10))")]),
    ("T03", "R visible through the read multiplexer: R's parity on status bit 7 (new output port of the target)",
     [("sp_cells.v", "    input  wire [7:0] din      // = ui_in\n);", "    input  wire [7:0] din,     // = ui_in\n    output wire       rpar\n);"),
      ("sp_cells.v", "  wire [7:0] aw = r & {8{amp}};   // the amplifier wires\n",
       "  wire [7:0] aw = r & {8{amp}};   // the amplifier wires\n  assign rpar = ^r;\n"),
      ("sp_cells.v", "      (* keep *) sky130_fd_sc_hd__inv_2   pk_al (.A(pk_aw[i]), .Y());\n    end\n  endgenerate\n",
       "      (* keep *) sky130_fd_sc_hd__inv_2   pk_al (.A(pk_aw[i]), .Y());\n    end\n  endgenerate\n  assign rpar = ^pk_q;\n"),
      ("sp_core.v", "  // v7 side-channel target: no output port; ui_in is its input (the host's plaintext)\n",
       "  wire tgt_rpar;\n  // v7 side-channel target: no output port; ui_in is its input (the host's plaintext)\n"),
      ("sp_core.v", ".din(ui_in));", ".din(ui_in), .rpar(tgt_rpar));"),
      ("sp_core.v", "wire [7:0]  status = {3'd0, dl_cq,", "wire [7:0]  status = {tgt_rpar, 2'd0, dl_cq,"),
      ("sp_core.v", "32'hFFFF_FFFF, 8'h1F, 8'hFF, 8'hFF}", "32'hFFFF_FFFF, 8'h9F, 8'hFF, 8'hFF}")]),
    ("T04", "target enable on the wrong chain bit (62 instead of 60)",
     [("sp_core.v", "tgt_en   = cfg[60] & ~rst & ~cfg_sh;", "tgt_en   = cfg[62] & ~rst & ~cfg_sh;")]),
    ("T05", "R not held while the target is disabled (its clock gate always open)",
     [("sp_cells.v", "sp_icg u_icg (.clk(clk), .gate(en), .gclk(gclk));", "sp_icg u_icg (.clk(clk), .gate(1'b1), .gclk(gclk));")]),
    ("T06", "leak amplifier always on",
     [("sp_cells.v", "sky130_fd_sc_hd__buf_2  u_ae   (.A(amp), .X(pk_ae));", "sky130_fd_sc_hd__buf_2  u_ae   (.A(1'b1), .X(pk_ae));"),
      ("sp_cells.v", "wire [7:0] aw = r & {8{amp}};", "wire [7:0] aw = r;")]),
    ("T07", "R not cleared by the reset",
     [("sp_cells.v", "    if (!rstn) r <= 8'd0;\n    else r <= {sbox", "    if (1'b0) r <= 8'd0;\n    else r <= {sbox"),
      ("sp_cells.v", "(.CLK(gclk), .D(pk_d[i]), .RESET_B(pk_rb)", "(.CLK(gclk), .D(pk_d[i]), .RESET_B(1'b1)")]),
    ("T08", "S-box nibbles swapped (R[7:4] from the low input nibble)",
     [("sp_cells.v", "sp_sbox u_sb (.x(pk_x[4*i+:4]), .y(pk_d[4*i+:4]));", "sp_sbox u_sb (.x(pk_x[4*(1-i)+:4]), .y(pk_d[4*i+:4]));"),
      ("sp_cells.v", "else r <= {sbox(din[7:4] ^ KEY[7:4]), sbox(din[3:0] ^ KEY[3:0])};",
       "else r <= {sbox(din[3:0] ^ KEY[3:0]), sbox(din[7:4] ^ KEY[7:4])};")]),
    ("T09", "amplifier wires of R bits 0 and 1 swapped",
     [("sp_cells.v", "pk_ad (.A(pk_q[i]), .B(pk_ae)", "pk_ad (.A(pk_q[(i < 2) ? 1 - i : i]), .B(pk_ae)"),
      ("sp_cells.v", "wire [7:0] aw = r & {8{amp}};", "wire [7:0] aw = {r[7:2], r[0], r[1]} & {8{amp}};")]),
    ("T10", "target and amplifier enables not forced off in reset (the gating the reset-type chain bits make redundant)",
     [("sp_core.v", "tgt_en   = cfg[60] & ~rst & ~cfg_sh;", "tgt_en   = cfg[60] & ~cfg_sh;"),
      ("sp_core.v", "amp_en   = cfg[54] & ~rst;", "amp_en   = cfg[54];")]),
    # DL_HOLD is not in the submitted build (SP_HOLD 0): T11 / T12 build it (SP_HOLD 1, which the tests read too)
    ("T11", "DL_HOLD one byte off (holds bytes 8, 9, 10 instead of 7, 8, 9; build with DL_HOLD)",
     [("tt_um_kyrylo_nazarevych_sense.v", "`define SP_HOLD 0", "`define SP_HOLD 1"),
      ("sp_core.v", "(5'd6 + {3'd0, dl_hold})", "(5'd7 + {3'd0, dl_hold})")]),
    ("T12", "DL_HOLD also active while the chain shifts (breaks the chain read-back; build with DL_HOLD)",
     [("tt_um_kyrylo_nazarevych_sense.v", "`define SP_HOLD 0", "`define SP_HOLD 1"),
      ("sp_core.v", "((dl_hold != 2'd0) && !cfg_sh)", "(dl_hold != 2'd0)")]),
    ("T13", "control: DL_HOLD built (SP_HOLD 1) without a fault (must pass)",
     [("tt_um_kyrylo_nazarevych_sense.v", "`define SP_HOLD 0", "`define SP_HOLD 1")]),
]


def prep(mid, edits):
    d = os.path.join(OUT, mid)
    shutil.rmtree(d, ignore_errors=True)
    for sub in ("src", "test"):
        shutil.copytree(os.path.join(ROOT, sub), os.path.join(d, sub), ignore=shutil.ignore_patterns("sim_build", "results.xml", "*.fst"))
    for f, old, new in edits:
        p = os.path.join(d, "src", f)
        t = open(p).read()
        if old is None:                     # a function edit (T02): the result is written, never printed
            open(p, "w").write(new(t))
            continue
        if old not in t:
            raise SystemExit(f"{mid}: pattern not found in {f}: {old}")
        open(p, "w").write(t.replace(old, new))
    return d


def run(mid, d, mode):
    env = dict(os.environ)
    wall = int(os.environ.get("WALL", "1500"))
    if mode == "cells":
        env["CELLS"] = "yes"
        env["SKIP_WRAP"] = "1"    # the 65,500-clock wrap is checked in the RTL run
        lim_default = "3000000"
    log = os.path.join(d, f"{mode}.log")
    tdir = os.path.join(d, "test")
    env["PWD"] = tdir        # the Makefile finds src/ through $(PWD)
    subprocess.run(["make", "clean"], cwd=tdir, capture_output=True)
    try:
        # memory cap per run: a fault that closes a zero-delay loop makes the simulator grow without bound (one such
        # run froze the WSL machine); the cap turns it into a crash, which counts as caught like a hang
        lim = int(os.environ.get("MEM_KB", "3000000"))
        pr = subprocess.Popen(["bash", "-c", f"ulimit -v {lim}; make"], cwd=tdir, env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True, start_new_session=True)
        out, _ = pr.communicate(timeout=wall)
    except subprocess.TimeoutExpired:
        import signal
        os.killpg(pr.pid, signal.SIGKILL)       # the whole group: the simulator too, not only make
        pr.communicate()
        open(log, "w").write("TIMEOUT\n")
        return mid, mode, "HANG (wall-clock limit): caught", []
    open(log, "w").write(out)
    out = re.sub(r"\x1b\[[0-9;]*m", "", out)
    fails = re.findall(r"\*\* test\.(\w+)\s+FAIL", out)
    first = re.findall(r"FAIL ([^\n]{0,110})", out)
    if "TESTS=" not in out:
        if "results.xml" in out and ("Error" in out or "Killed" in out or "memory" in out.lower()):
            return mid, mode, "simulator crashed (memory cap, runaway loop): caught", [out[-200:]]
        return mid, mode, "ERROR: the test did not run", [out[-300:]]
    return mid, mode, ("caught by " + ", ".join(fails)) if fails else "MISSED", first[:2]


if __name__ == "__main__":
    sel = sys.argv[1:] or [m[0] for m in M]
    desc = {m[0]: m[1] for m in M}
    jobs = [(mid, prep(mid, e)) for mid, _, e in M if mid in sel]
    with ThreadPoolExecutor(max_workers=int(os.environ.get('JOBS', '3'))) as ex:
        res = list(ex.map(lambda a: run(*a), [(mid, d, mode) for mid, d in jobs for mode in os.environ.get("MODES", "rtl cells").split()]))
    for mid, mode, head, first in res:
        print(f"{mid} {mode:5s} | {desc[mid]} | {head}")
        for f in first:
            print("        " + f)
    # structural signature of the elaborated mutated source (scripts/netcheck.py --signature, also run on every
    # layout): catches what logic simulation cannot see
    for mid, d in jobs:
        r = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "netcheck.py"), os.path.join(d, "src"),
                            "--signature"], capture_output=True, text=True)
        f = [l.strip() for l in r.stdout.splitlines() if "SIGNATURE " in l and "STRUCTURE" not in l]
        print(f"{mid} netcheck | {desc[mid]} | " + ("caught: " + f[0] if r.returncode else "MISSED"))
