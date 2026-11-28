# Generates test/tb.v, the cocotb testbench with its probe lists for RTL and gate level.
#   python3 scripts/gen_tb.py test/tb.v
import os, re, sys
out = sys.argv[1]
C = "user_project.u_core"
# v7: ageing rings built = the top module's SP_NAGE default (4: both pairs; 2: pair 0/1 only)
_top = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src", "tt_um_kyrylo_nazarevych_sense.v")).read()
NAGE = int(re.search(r"`define\s+SP_NAGE\s+(\d+)", _top).group(1))
rtl, gl, cl, names = [], [], [], []
ertl, egl, ecl = [], [], []   # enable as delivered to the structure (before the bypass), p_en


def ref(path, pin=None, mode="gl"):
    """Reference to a net (pin None) or an instance pin below u_core, at gate level (flat, escaped names) or in
    the cell-model RTL (hierarchical)."""
    if mode == "gl":
        return "user_project." + chr(92) + f"u_core.{path} " + (f".{pin}" if pin else "")
    return f"{C}.{path}" + (f".{pin}" if pin else "")


def add(name, r, f, er=None, ef=None):
    """f(mode) gives the structural expression for mode gl / cells; er / ef the enable before the bypass (default:
    the same as the on-expression)."""
    names.append(name); rtl.append(r); gl.append(f("gl")); cl.append(f("cells"))
    ertl.append(er or r); egl.append((ef or f)("gl")); ecl.append((ef or f)("cells"))


md = []   # indices only present with EN_MD
for u in range(12):
    md.append(len(names))
    q = f"g_qh.u_qheat.g_u[{u}].u_qh"
    # on = the einvp_8 enabled AND the einvn_8 enabled (TE_B low): sees the polarity of both drivers
    add(f"quiet heater {u}", f"{C}.{q}.en",
        lambda m, q=q: f"({ref(q + '.pk_hp', 'TE', m)} & ~{ref(q + '.pk_hn', 'TE_B', m)})")
for u in range(8):
    q = f"g_nh.u_nheat.g_u[{u}].u_nh"
    add(f"noisy heater {u}", f"{C}.{q}.en", lambda m, q=q: ref(q + ".pk_ne", "A", m))
md.append(len(names))
add("fighting drivers", f"{C}.g_odd.u_odd.fen",
    lambda m: f"({ref('g_odd.u_odd.g_fight.pk_fa', 'TE', m)} & {ref('g_odd.u_odd.g_fight.pk_fb', 'TE', m)})")
md.append(len(names))
add("ring-pair coupling", f"{C}.g_odd.u_odd.ce",
    lambda m: f"({ref('g_odd.u_odd.g_cpl.pk_kxy', 'TE', m)} & {ref('g_odd.u_odd.g_cpl.pk_kyx', 'TE', m)})")
add("threshold-biased inverter", f"{C}.g_odd.u_odd.ten", lambda m: ref("g_odd.u_odd.pk_tb", "A", m))
add("chaotic network", f"{C}.g_ch.u_chaos.en", lambda m: ref("g_ch.u_chaos.pk_en", None, m))
GONE = []   # v7: structures not built any more (rings 14, 15; ageing rings >= NAGE): their probe bit reads 0
for r in range(16):
    base = f"u_rings.g_r[{r}].g_on.u_ring"
    if r >= 14:
        GONE.append(len(names))
        add(f"ring {r} (not built in v7)", "1'b0", lambda m: "1'b0")
    elif r == 3:
        add(f"ring {r} (self-timed)", f"{C}.{base}.run", lambda m, b=base: ref(b + ".g_str.pk_go", None, m),
            f"{C}.{base}.en", lambda m, b=base: ref(b + ".g_str.u_go", "B", m))
    else:
        add(f"ring {r}", f"{C}.{base}.run", lambda m, b=base: "~" + ref(b + ".g_conv.pk_hd", "S", m),
            f"{C}.{base}.en", lambda m, b=base: ref(b + ".g_conv.u_sn", "B", m))
for r in range(4):
    b = f"g_age.u_age.g_r[{r}].u_ring"
    if r >= NAGE:
        GONE.append(len(names))
        add(f"ageing ring {r} (not built)", "1'b0", lambda m: "1'b0")
        continue
    add(f"ageing ring {r}", f"{C}.{b}.run", lambda m, b=b: "~" + ref(b + ".g_conv.pk_hd", "S", m),
        f"{C}.{b}.en", lambda m, b=b: ref(b + ".g_conv.u_sn", "B", m))
add("long-wire victim ring", f"{C}.g_lw.u_lwire.u_v.run", lambda m: "~" + ref("g_lw.u_lwire.u_v.g_conv.pk_hd", "S", m),
    f"{C}.g_lw.u_lwire.u_v.en", lambda m: ref("g_lw.u_lwire.u_v.g_conv.u_sn", "B", m))
add("coupled ring X", f"{C}.g_odd.u_odd.u_x.run", lambda m: "~" + ref("g_odd.u_odd.pk_hx", "S", m),
    f"{C}.g_odd.u_odd.u_x.en", lambda m: ref("g_odd.u_odd.u_snx", "B", m))
add("coupled ring Y", f"{C}.g_odd.u_odd.u_y.run", lambda m: "~" + ref("g_odd.u_odd.pk_hy", "S", m),
    f"{C}.g_odd.u_odd.u_y.en", lambda m: ref("g_odd.u_odd.u_sny", "B", m))
add("Galois ring", f"{C}.g_garo.u_garo.run", lambda m: "~" + ref("g_garo.u_garo.pk_hd", "S", m),
    f"{C}.g_garo.u_garo.en", lambda m: ref("g_garo.u_garo.u_sn", "B", m))
# v6: the four rings of the counter-limit probe (absent with SP_CHAOS_ODD, which owns their chain bits):
# on = the enable NAND's run input (en & !byp), enable = u_en's en input
PRB = []
for k in range(4):
    PRB.append(len(names))
    b = f"g_prb.u_prb.g_p[{k}].u_p"
    add(f"probe {k} ({3 + 2 * k} stages)", f"{C}.{b}.run", lambda m, b=b: ref(b + ".pk_hd", "B", m),
        f"{C}.{b}.en", lambda m, b=b: ref(b + ".u_en", "B", m))
# v7: the side-channel target (absent with SP_CHAOS_ODD, which owns its chain bits): on = the enable at the target's
# clock gate (its GATE pin); leak amplifier on = the enable at the and2_4 drivers' B pins (all eight)
TGT = []
TGT.append(len(names))
add("side-channel target", f"{C}.g_tgt.u_tgt.en", lambda m: ref("g_tgt.u_tgt.u_icg.u_icg", "GATE", m))
TGT.append(len(names))
add("leak amplifier", f"{C}.g_tgt.u_tgt.amp",
    lambda m: "(" + " & ".join(ref(f"g_tgt.u_tgt.g_r[{i}].pk_ad", "B", m) for i in range(8)) + ")")
N = len(names)
# hand-instantiated flops with escaped names that test_flops_known cannot look up from cocotb: (v7) the target's clock
# gate, the delay-line capture flops, the chain's clock gate and (v6) the 16 probe divider flops.  The target's R
# flops are NOT here: p_handq is dumped into tb.fst, and R must not appear in any dump (tb_peek below)
HANDQ = ([ref("g_tgt.u_tgt.u_icg.u_icg", "GCLK", "gl"), ref("u_chain.u_icg.u_icg", "GCLK", "gl")]
         + [ref(f"g_dl.u_dl.g_c[{i}].u_cap", "Q", "gl") for i in range(23, -1, -1)]
         + [ref(f"g_prb.u_prb.g_p[{k}].u_p." + ("pk_f0" if j == 0 else f"g_d[{j}].pk_f"), "Q", "gl")
            for k in range(3, -1, -1) for j in range(3, -1, -1)])

L = []
w = L.append
w("""// tb.v - cocotb testbench of tt_um_kyrylo_nazarevych_sense (the platform's test: test/test.py drives it).
// It instantiates the design and adds two kinds of instrumentation, both read-only except where marked:
//  - p_on: one bit per heater, fighting driver and free-running loop, 1 = that structure is on (heater drivers
//    enabled, ring loop closed).  RTL: the enables of the behavioural models; cell-model RTL (SP_CELLS) and gate
//    level: the enable and select pins of the protected pk_* cells themselves (their names survive the flow,
//    scripts/netcheck.py checks that), so a wrong polarity inside a cell shows.  p_aggr: the aggressor level.
//  - SP_BEHAV (the RTL test): behavioural knobs that the Verilog testbench test/tb_selfcheck.v sets by
//    hierarchical assignment (leaky-node decay time, latch bias) and edge counters on the two oscillator
//    multiplexer outputs.
//  - leak_frc / leak_pat (v6, every level): a distinct value per leaky node for the read-map test.  RTL: written
//    into the behavioural nodes on the rising edge of leak_frc; cell models and gate level: forced onto the node
//    nets while leak_frc = 1 (the writers are off then; their names survive the flow).
//  - u_peek (v7): the side-channel target's register R and its amplifier wires, read by the target tests.  It is a
//    sub-instance so that R is not in tb.fst (only tb's own signals are dumped); the tests never print R.  p_on /
//    p_en carry the target's and the amplifier's enables (bits 52, 53), not R.
// Generated by scripts/gen_tb.py (python3 scripts/gen_tb.py test/tb.v); edit the generator, not this file.
`default_nettype none
`timescale 1ns / 1ps

module tb ();

  // Only the pins are dumped (a full gate-level dump of the 65,500-cycle wrap test would be very large).
  initial begin
    $dumpfile("tb.fst");
    $dumpvars(1, tb);
    #1;
  end

  reg clk;
  reg rst_n;
  reg ena;
  reg [7:0] ui_in;
  reg [7:0] uio_in;
  wire [7:0] uo_out;
  wire [7:0] uio_out;
  wire [7:0] uio_oe;
`ifdef GL_TEST
  wire VPWR = 1'b1;
  wire VGND = 1'b0;
`endif

  tt_um_kyrylo_nazarevych_sense user_project (
`ifdef GL_TEST
      .VPWR(VPWR),
      .VGND(VGND),
`endif
      .ui_in  (ui_in),
      .uo_out (uo_out),
      .uio_in (uio_in),
      .uio_out(uio_out),
      .uio_oe (uio_oe),
      .ena    (ena),
      .clk    (clk),
      .rst_n  (rst_n)
  );

  // single-bit views of the output pins (cocotb waits on their edges)
  wire div_a   = uio_out[5];
  wire div_b   = uio_out[6];
  wire raw_pin = uio_out[7];
""")
w(f"  // ---------------------------------------------------------------- structure-on probes ({N} bits)")
w("  // bit: " + "; ".join(f"{i} {n}" for i, n in enumerate(names)))
w(f"  wire [{N-1}:0] p_on;")
w(f"  wire [{N-1}:0] p_en;   // the same structures' enables as they reach them, before the bypass (rings: the head's")
w("                        // enable pin; noisy heaters, chaotic network, threshold inverter: gated by the bypass)")
w("  wire       p_bsrc;   // ring 0's bypass input (board clock / 2 while the loop is open): 0 = static")
CO = {i for i, n in enumerate(names) if n in ("fighting drivers", "ring-pair coupling", "threshold-biased inverter",
                                              "chaotic network", "coupled ring X", "coupled ring Y")}


def emit(exprs, bsrc, aggr, eexprs=None):
    for vec, ex in (("p_on", exprs), ("p_en", eexprs)):
        for i in range(N):
            # absent unless: quiet heaters need !SP_NO_MULTIDRIVE; chaos and oddities need SP_CHAOS_ODD (v5: off);
            # fighting drivers and coupling need both; the probes (v6) need SP_CHAOS_ODD off
            conds = []
            if i in CO:
                conds.append("`ifndef SP_CHAOS_ODD")
            if i in PRB or i in TGT:
                conds.append("`ifdef SP_CHAOS_ODD")
            if i in md:
                conds.append("`ifdef SP_NO_MULTIDRIVE")
            if not conds:
                w(f"  assign {vec}[{i}] = {ex[i]};")
                continue
            # nested: absent if any condition says so
            for cnd in conds:
                w(cnd)
                w(f"  assign {vec}[{i}] = 1'b0;   // {names[i]}: absent in this build")
                w("`else")
            w(f"  assign {vec}[{i}] = {ex[i]};")
            for _ in conds:
                w("`endif")
    w(f"  assign p_bsrc = {bsrc};")
    w(f"  assign p_aggr = {aggr};")


w("  wire       p_aggr;   // the aggressor level (AG_MODE) as the long-wire aggressor buffers see it")
w(f"  wire [{len(HANDQ) - 1}:0] p_handq;  // GCLK of the target's (v7) and the chain's clock gates, Q of the 24 delay-line capture")
w("                        // flops and of the 16 probe divider flops (hand cells, whose escaped names the simulator")
w("                        // cannot look up from cocotb): test_flops_known")
w("`ifdef GL_TEST")
w("`ifdef SP_CHAOS_ODD")
w("  assign p_handq = {1'b0, " + ", ".join(HANDQ[1:26]) + f", {len(HANDQ) - 26}'d0}};   // no target, no probe in this build")
w("`else")
w("  assign p_handq = {" + ", ".join(HANDQ) + "};")
w("`endif")
w("`else")
w(f"  assign p_handq = {len(HANDQ)}'d0;")
w("`endif")
w("`ifdef GL_TEST")
emit(gl, ref("u_rings.g_r[0].g_on.u_ring.g_conv.pk_hd", "A1", "gl"), ref("g_lw.u_lwire.pk_al0", "A", "gl"), egl)
w("`elsif SP_CELLS")
emit(cl, ref("u_rings.g_r[0].g_on.u_ring.g_conv.pk_hd", "A1", "cells"), ref("g_lw.u_lwire.pk_al0", "A", "cells"), ecl)
w("`else")
emit(rtl, f"{C}.bsrc & {C}.byp", f"{C}.aggr", ertl)
w("`endif")
# v7: the target's R and amplifier wires, for the target tests only, inside the instance u_peek: $dumpvars(1, tb) dumps
# tb's own signals only, so R never reaches tb.fst (the CI uploads it); test.py never prints R or anything computed
# from it and the key
w("""
  // ---------------------------------------------------------------- side-channel target (v7): R and the amplifier
  // wires, seen by the target tests through u_peek (a sub-instance: not in the dump, which holds tb's own signals)""")
w("`ifdef SP_CHAOS_ODD")
w("  tb_peek u_peek (.r(8'd0), .aw(8'd0));   // no target in this build")
for mode, cond in (("gl", "`elsif GL_TEST"), ("cells", "`elsif SP_CELLS")):
    w(cond)
    rr = ", ".join(ref(f"g_tgt.u_tgt.g_r[{i}].pk_r", "Q", mode) for i in range(7, -1, -1))
    aa = ", ".join(ref(f"g_tgt.u_tgt.g_r[{i}].pk_ad", "X", mode) for i in range(7, -1, -1))
    w(f"  tb_peek u_peek (.r({{{rr}}}),\n                  .aw({{{aa}}}));")
w("`else")
w(f"  tb_peek u_peek (.r({C}.g_tgt.u_tgt.r), .aw({C}.g_tgt.u_tgt.aw));")
w("`endif")
# v6: a distinct value per leaky node (read-map test, test_leaky_nodes)
w("""
  // ---------------------------------------------------------------- leaky-node values for the read-map test (v6)
  // node k of variant v = leak_pat[16 * v + k].  RTL: written into the behavioural nodes on the rising edge of
  // leak_frc; cell models and gate level: forced onto the node nets while leak_frc = 1, released when it falls.
  reg        leak_frc = 1'b0;
  reg [63:0] leak_pat = 64'd0;""")
w("`ifdef SP_BEHAV")
w("  always @(posedge leak_frc) begin")
for vv in range(4):
    w(f"    {C}.u_leak.g_v[{vv}].u_lk.nd = leak_pat[{16 * vv + 15}:{16 * vv}];")
w("  end")
for mode, cond in (("gl", "`elsif GL_TEST"), ("cells", "`elsif SP_CELLS")):
    w(cond)
    for vv in range(4):
        for kk in range(16):
            net = ref(f"u_leak.g_v[{vv}].u_lk.pk_nd[{kk}]", None, mode)
            w(f"  always @(leak_frc or leak_pat) if (leak_frc) force {net} = leak_pat[{16 * vv + kk}]; else release {net};")
w("`endif")
w("""
`ifdef SP_BEHAV
  // ---------------------------------------------------------------- behavioural instrumentation (RTL test only)
  // edge counters of the oscillator multiplexer outputs while GATE (uio_in[2]) is 1
  integer osc_a_n = 0, osc_b_n = 0;
  always @(posedge user_project.u_core.osc_a) if (uio_in[2]) osc_a_n = osc_a_n + 1;
  always @(posedge user_project.u_core.osc_b) if (uio_in[2]) osc_b_n = osc_b_n + 1;

  // knobs written by test.py (0 = leave the model's value)
  integer knob_decay_ns = 0;          // leaky-node decay time of variant 0 (variant v: + 100 ns * v)
  integer knob_bias_st = -1;          // static latches: probability of resolving to 1, per mille
  integer knob_bias_os = -1;          // oscillating-release latches
  always @(knob_decay_ns) if (knob_decay_ns > 0) begin
    user_project.u_core.u_leak.g_v[0].u_lk.decay_ns = knob_decay_ns;
    user_project.u_core.u_leak.g_v[1].u_lk.decay_ns = knob_decay_ns + 100;
    user_project.u_core.u_leak.g_v[2].u_lk.decay_ns = knob_decay_ns + 200;
    user_project.u_core.u_leak.g_v[3].u_lk.decay_ns = knob_decay_ns + 300;
  end
  always @(knob_bias_st) if (knob_bias_st >= 0) user_project.u_core.g_lat.u_lat.u_st.bias_pm = knob_bias_st;
  always @(knob_bias_os) if (knob_bias_os >= 0) user_project.u_core.g_lat.u_lat.u_os.bias_pm = knob_bias_os;
`endif

endmodule

// tb_peek - holds the side-channel target's R and amplifier wires for test.py (v7); being a sub-instance of tb it is
// not dumped by $dumpvars(1, tb)
module tb_peek (
    input wire [7:0] r,
    input wire [7:0] aw
);
endmodule""")
open(out, "w", newline="\n").write("\n".join(L) + "\n")
print(N, "probes")
