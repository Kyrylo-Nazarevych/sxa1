// sp_cells.v - the special structures of the sensor playbench (ARCHITECTURE.md section 6 and 7).
//
// Every structure is built from hand-instantiated sky130_fd_sc_hd cells marked (* keep *).
// Naming rule for the layout flow (RSZ_DONT_TOUCH_RX = "pk_"):
//   - protected cells and protected nets have names that contain "pk_"; the resizer may not resize, remove or
//     buffer them;
//   - every protected group is entered and left through ordinary kept cells named u_* (input buffers, output
//     buffers, enable gates), so that no unprotected net has only untouchable loads (the RSZ-3006 stop seen on
//     BPX-1, its docs/HANDOVER.md section 5).
//
// Simulation: define SP_BEHAV for behavioural stand-ins (rings oscillate with a per-type period, leaky nodes decay
// after a programmable time, latches resolve with a programmable bias).  Without SP_BEHAV the cells are the PDK's
// (simulate with its functional models).  With the PDK models (zero-delay combinational cells) a running ring is a
// zero-delay loop, so cell-level and gate-level tests use the ring bypass (BYP = 1: every ring's loop is opened and
// its head is driven by the board clock) and keep quiet heaters, the threshold-biased inverter, the chaotic networks
// and released oscillating latches off.
`timescale 1ns / 1ps
`default_nettype none

// ---------------------------------------------------------------------------------------------------------------
// sp_ring - one ring oscillator with enable and bypass.
//
// TYPE: 0 inv_1, 1 nand2_1 (inputs tied), 2 nor2_1 tied, 3 nand4_1 tied, 4 nor4_1 tied, 5 dlygate4sd3_1
//       (non-inverting), 6 dlymetal6s2s_1 (non-inverting), 7 einvp_1 (TE tied 1), 8 xor2_1 (B tied 1),
//       9 self-timed ring (maj3_1 Muller C-elements), 10 einvn_0 (TE_B tied 0, weakest tri-state inverter: "starved"),
//       11 a2111oi_0 tied (four-high pull-up stack, drive 0: "starved"), 12 inv_2, 13 inv_4.
// N: stages after the head.  For inverting types N must be even (head + N = odd number of inversions), for the
//    delay types any N (the head is the only inversion), for the self-timed ring a multiple of 4.
//
// Head: mux2i_1, Y = !(S ? A1 : A0), A0 = ring feedback, A1 = bsrc & byp, S = !(en & !byp).
//   en = 0, byp = 0: S = 1, A1 = 0 -> head output 1, ring static.
//   en = 1, byp = 0: S = 0 -> head inverts the feedback: the ring runs.
//   byp = 1        : head output = !bsrc, the loop is open and the ring is a delay line driven by bsrc (board
//                    clock / 2, toggled on the falling clock edge); its output is !bsrc delayed (every type has an
//                    even number of inversions after the head).  The clock net itself never enters a ring: CTS
//                    stopped with an internal error when it did (first skeleton build).
// Self-timed ring (TYPE 9): no head; en & !byp releases the stages from their initial pattern 1100 1100 ...,
//   and in bypass the ring is held in that pattern and its output is replaced by !bsrc (a mux after the output
//   buffer), so no loop runs in a zero-delay simulation.
// ---------------------------------------------------------------------------------------------------------------
module sp_ring #(
    parameter TYPE      = 0,
    parameter N         = 14,
    parameter PERIOD_PS = 4000,  // behavioural model only
    parameter OUT       = 1      // 0: no output buffer (noisy heater rings)
) (
    input  wire en,
    input  wire byp,
    input  wire bsrc,    // bypass source: board clock / 2 from a flop (never the clock net itself: CTS)
    output wire osc
);
`ifdef SP_BEHAV
  reg ro;
  wire run = en & ~byp;
  initial ro = 1'b0;
  always begin
    if (run) begin
      #(PERIOD_PS / 2000.0);
      if (run) ro = ~ro;
    end else begin
      ro = 1'b0;
      @(posedge run);
    end
  end
  assign osc = OUT ? (byp ? ~bsrc : ro) : 1'b0;
`else
  genvar i;
  generate
    if (TYPE == 9) begin : g_str
      // self-timed ring: stage i = C(F = s[i-1], R = !s[i+1]), C-element = maj3 with its output fed back
      wire pk_go, pk_gon;
      (* keep *) sky130_fd_sc_hd__and2b_1  u_go  (.A_N(byp), .B(en), .X(pk_go));
      (* keep *) sky130_fd_sc_hd__nand2b_1 u_gon (.A_N(byp), .B(en), .Y(pk_gon));
      wire [N-1:0] pk_s, pk_r, pk_f2, pk_r2;
      for (i = 0; i < N; i = i + 1) begin : g_st
        (* keep *) sky130_fd_sc_hd__inv_1 pk_ri (.A(pk_s[(i + 1) % N]), .Y(pk_r[i]));
        if (((i / 2) % 2) == 0) begin : g_i1   // initial value 1: inputs forced to 1 while stopped
          (* keep *) sky130_fd_sc_hd__or2_1 pk_gf (.A(pk_s[(i + N - 1) % N]), .B(pk_gon), .X(pk_f2[i]));
          (* keep *) sky130_fd_sc_hd__or2_1 pk_gr (.A(pk_r[i]), .B(pk_gon), .X(pk_r2[i]));
        end else begin : g_i0                  // initial value 0
          (* keep *) sky130_fd_sc_hd__and2_1 pk_gf (.A(pk_s[(i + N - 1) % N]), .B(pk_go), .X(pk_f2[i]));
          (* keep *) sky130_fd_sc_hd__and2_1 pk_gr (.A(pk_r[i]), .B(pk_go), .X(pk_r2[i]));
        end
        (* keep *) sky130_fd_sc_hd__maj3_1 pk_c (.A(pk_f2[i]), .B(pk_r2[i]), .C(pk_s[i]), .X(pk_s[i]));
      end
      wire ro;
      if (OUT) begin : g_o
        (* keep *) sky130_fd_sc_hd__buf_1 u_ob (.A(pk_s[0]), .X(ro));
        assign osc = byp ? ~bsrc : ro;
      end else begin : g_no
        assign osc = 1'b0;
      end
    end else begin : g_conv
      wire pk_s, pk_a1;
      wire [N:0] pk_n;
      (* keep *) sky130_fd_sc_hd__nand2b_1 u_sn (.A_N(byp), .B(en), .Y(pk_s));
      (* keep *) sky130_fd_sc_hd__and2_1   u_ba (.A(bsrc), .B(byp), .X(pk_a1));
      (* keep *) sky130_fd_sc_hd__mux2i_1  pk_hd (.A0(pk_n[N]), .A1(pk_a1), .S(pk_s), .Y(pk_n[0]));
      wire pk_one, pk_zero;
      if (TYPE == 7 || TYPE == 8 || TYPE == 10) begin : g_tie
        (* keep *) sky130_fd_sc_hd__conb_1 pk_tie (.HI(pk_one), .LO(pk_zero));
      end else begin : g_notie
        assign pk_one  = 1'b1;  // unused
        assign pk_zero = 1'b0;  // unused
      end
      for (i = 0; i < N; i = i + 1) begin : g_st
        if (TYPE == 0) begin : t
          (* keep *) sky130_fd_sc_hd__inv_1 pk_c (.A(pk_n[i]), .Y(pk_n[i+1]));
        end else if (TYPE == 1) begin : t
          (* keep *) sky130_fd_sc_hd__nand2_1 pk_c (.A(pk_n[i]), .B(pk_n[i]), .Y(pk_n[i+1]));
        end else if (TYPE == 2) begin : t
          (* keep *) sky130_fd_sc_hd__nor2_1 pk_c (.A(pk_n[i]), .B(pk_n[i]), .Y(pk_n[i+1]));
        end else if (TYPE == 3) begin : t
          (* keep *) sky130_fd_sc_hd__nand4_1 pk_c (.A(pk_n[i]), .B(pk_n[i]), .C(pk_n[i]), .D(pk_n[i]), .Y(pk_n[i+1]));
        end else if (TYPE == 4) begin : t
          (* keep *) sky130_fd_sc_hd__nor4_1 pk_c (.A(pk_n[i]), .B(pk_n[i]), .C(pk_n[i]), .D(pk_n[i]), .Y(pk_n[i+1]));
        end else if (TYPE == 5) begin : t
          (* keep *) sky130_fd_sc_hd__dlygate4sd3_1 pk_c (.A(pk_n[i]), .X(pk_n[i+1]));
        end else if (TYPE == 6) begin : t
          (* keep *) sky130_fd_sc_hd__dlymetal6s2s_1 pk_c (.A(pk_n[i]), .X(pk_n[i+1]));
        end else if (TYPE == 7) begin : t
          (* keep *) sky130_fd_sc_hd__einvp_1 pk_c (.A(pk_n[i]), .TE(pk_one), .Z(pk_n[i+1]));
        end else if (TYPE == 8) begin : t
          (* keep *) sky130_fd_sc_hd__xor2_1 pk_c (.A(pk_n[i]), .B(pk_one), .X(pk_n[i+1]));
        end else if (TYPE == 10) begin : t
          (* keep *) sky130_fd_sc_hd__einvn_0 pk_c (.A(pk_n[i]), .TE_B(pk_zero), .Z(pk_n[i+1]));
        end else if (TYPE == 11) begin : t
          (* keep *) sky130_fd_sc_hd__a2111oi_0 pk_c (.A1(pk_n[i]), .A2(pk_n[i]), .B1(pk_n[i]), .C1(pk_n[i]), .D1(pk_n[i]), .Y(pk_n[i+1]));
        end else if (TYPE == 12) begin : t
          (* keep *) sky130_fd_sc_hd__inv_2 pk_c (.A(pk_n[i]), .Y(pk_n[i+1]));
        end else begin : t
          (* keep *) sky130_fd_sc_hd__inv_4 pk_c (.A(pk_n[i]), .Y(pk_n[i+1]));
        end
      end
      if (OUT) begin : g_o
        (* keep *) sky130_fd_sc_hd__buf_1 u_ob (.A(pk_n[N]), .X(osc));
      end else begin : g_no
        assign osc = 1'b0;
      end
    end
  endgenerate
`endif
endmodule

// ---------------------------------------------------------------------------------------------------------------
// sp_qheat - one quiet heater unit: NC two-input NANDs, each with its output fed back to input B.  en = 1: each
// NAND is an inverter with input = output, it settles at its switching threshold with both networks conducting:
// steady current, no switching.  en = 0: output 1, no current.  SIZE: drive strength of the NANDs (1, 2, 4, 8).
// ---------------------------------------------------------------------------------------------------------------
module sp_qheat #(
    parameter NC   = 2,
    parameter SIZE = 4
) (
    input wire en
);
`ifdef SP_BEHAV
  wire _unused = en;
`else
  wire pk_en;
  wire [NC-1:0] pk_y;
  (* keep *) sky130_fd_sc_hd__buf_1 u_ib (.A(en), .X(pk_en));
  genvar j;
  generate
    for (j = 0; j < NC; j = j + 1) begin : g_c
      if (SIZE == 1) begin : s
        (* keep *) sky130_fd_sc_hd__nand2_1 pk_q (.A(pk_en), .B(pk_y[j]), .Y(pk_y[j]));
      end else if (SIZE == 2) begin : s
        (* keep *) sky130_fd_sc_hd__nand2_2 pk_q (.A(pk_en), .B(pk_y[j]), .Y(pk_y[j]));
      end else if (SIZE == 8) begin : s
        (* keep *) sky130_fd_sc_hd__nand2_8 pk_q (.A(pk_en), .B(pk_y[j]), .Y(pk_y[j]));
      end else begin : s
        (* keep *) sky130_fd_sc_hd__nand2_4 pk_q (.A(pk_en), .B(pk_y[j]), .Y(pk_y[j]));
      end
    end
  endgenerate
`endif
endmodule

// ---------------------------------------------------------------------------------------------------------------
// sp_nheat - one noisy heater unit: a short fast ring of inv_4 (with the usual enable and bypass) and NF toggle
// flops clocked by the board clock (dfxtp_1 + nand2_1: D = !(en & Q), so Q toggles while en = 1, sits at 1 else).
// ---------------------------------------------------------------------------------------------------------------
module sp_nheat #(
    parameter NS = 4,
    parameter NF = 2
) (
    input wire en,
    input wire byp,
    input wire bsrc,
    input wire clk
);
  wire _unused_osc;
  sp_ring #(.TYPE(13), .N(NS), .PERIOD_PS(600), .OUT(0)) u_r (.en(en), .byp(byp), .bsrc(bsrc), .osc(_unused_osc));
`ifdef SP_BEHAV
  reg [NF-1:0] t;
  initial t = {NF{1'b1}};
  always @(posedge clk) t <= en ? ~t : {NF{1'b1}};
`else
  genvar k;
  generate
    for (k = 0; k < NF; k = k + 1) begin : g_tf
      wire d, q;
      (* keep *) sky130_fd_sc_hd__nand2_1 u_tn (.A(en), .B(q), .Y(d));
      (* keep *) sky130_fd_sc_hd__dfxtp_1 u_tf (.CLK(clk), .D(d), .Q(q));
    end
  endgenerate
`endif
endmodule

// ---------------------------------------------------------------------------------------------------------------
// sp_leak - N leaky (floating) nodes of one variant, written together.
// Each node is the output of a tri-state inverter einvp_1 (writer, enabled by we) and is read by an inv_1.  After we
// falls the node floats and keeps its charge until leakage takes it.
// VAR 0 plain; 1 with a reverse-biased diode_2 on the node (extra junction leakage to ground: the "bleeder";
// lpflow_bleeder_1 is not usable, it is a switch from VPWR to ground for power-gated rails); 2 heavier load (two
// extra inv_1 inputs on the node); 3 beside an aggressor (a buffered aggressor net per node; that it runs beside
// the node needs placement constraints, not set yet).
// q = node level (the reader's inversion is undone in logic).
// ---------------------------------------------------------------------------------------------------------------
module sp_leak #(
    parameter VAR      = 0,
    parameter N        = 2,
    parameter DECAY_NS = 0,   // behavioural: time after release at which the nodes flip; 0 = never
    parameter DECAY_TO = 0    // behavioural: level they flip to
) (
    input  wire         we,
    input  wire         val,
    input  wire         aggr,
    output wire [N-1:0] q
);
`ifdef SP_BEHAV
  real decay_ns;
  reg  decay_to;
  reg  [N-1:0] nd;
  real t_rel;
  initial begin
    decay_ns = DECAY_NS;
    decay_to = DECAY_TO;
    nd = {N{1'b0}};
    t_rel = -1.0;
  end
  always @(we or val) if (we) nd = {N{val}};
  always @(negedge we) t_rel = $realtime;
  always @(posedge we) t_rel = -1.0;
  always #0.1 if (!we && t_rel >= 0.0 && decay_ns > 0.0 && ($realtime - t_rel) >= decay_ns) begin
    nd = {N{decay_to}};
    t_rel = -1.0;
  end
  assign q = nd;
  wire _unused = aggr;
`else
  wire pk_we, pk_dn;
  wire [N-1:0] pk_nd, rdn;
  (* keep *) sky130_fd_sc_hd__buf_1 u_ibw (.A(we), .X(pk_we));
  (* keep *) sky130_fd_sc_hd__inv_1 u_ibd (.A(val), .Y(pk_dn));
  genvar k;
  generate
    for (k = 0; k < N; k = k + 1) begin : g_n
      (* keep *) sky130_fd_sc_hd__einvp_1 pk_w (.A(pk_dn), .TE(pk_we), .Z(pk_nd[k]));
      (* keep *) sky130_fd_sc_hd__inv_1   pk_r (.A(pk_nd[k]), .Y(rdn[k]));
      if (VAR == 1) begin : g_v
        (* keep *) sky130_fd_sc_hd__diode_2 pk_d (.DIODE(pk_nd[k]));
      end else if (VAR == 2) begin : g_v
        (* keep *) sky130_fd_sc_hd__inv_1 pk_l0 (.A(pk_nd[k]), .Y());
        (* keep *) sky130_fd_sc_hd__inv_1 pk_l1 (.A(pk_nd[k]), .Y());
      end else if (VAR == 3) begin : g_v
        wire pk_ag;
        (* keep *) sky130_fd_sc_hd__buf_1 u_ag  (.A(aggr), .X(pk_ag));
        (* keep *) sky130_fd_sc_hd__inv_1 pk_al (.A(pk_ag), .Y());
      end
    end
  endgenerate
  assign q = ~rdn;
  wire _unused = (VAR == 3) ? 1'b0 : aggr;
`endif
endmodule

// ---------------------------------------------------------------------------------------------------------------
// sp_latch - N cross-coupled NAND2 cells (SR latches).  sn, rn (shared by the array):
//   sn rn = 1 0 : Q forced 0;  0 1 : Q forced 1;  0 0 : both outputs held 1 (armed);  1 1 : released / hold.
//   Going 00 -> 11 releases every cell from the balanced state: it resolves by mismatch and noise.
//   At power-up the register leaves 11, so the power-up state is kept and readable.
// OSC = 1: oscillating-release cells, two extra inverters inside each half of the loop, so that after a release the
//   cell rings for a while before it settles.
// Q is read through an inv_1, Qb carries an identical dummy inv_1 so both sides see the same load.
// Behavioural: a release 00 -> 11 resolves each cell to 1 with probability BIAS/1000 (bias_pm can be changed).
// ---------------------------------------------------------------------------------------------------------------
module sp_latch #(
    parameter N    = 48,
    parameter OSC  = 0,
    parameter BIAS = 500
) (
    input  wire         sn,
    input  wire         rn,
    output wire [N-1:0] q
);
`ifdef SP_BEHAV
  integer bias_pm;
  reg [N-1:0] st;
  reg [1:0] prev;
  integer k;
  initial begin
    bias_pm = BIAS;
    st = {N{1'b0}};
    prev = 2'b11;
  end
  always @(sn or rn) begin
    case ({sn, rn})
      2'b10: st = {N{1'b0}};
      2'b01: st = {N{1'b1}};
      2'b00: st = {N{1'b1}};
      2'b11: if (prev == 2'b00) for (k = 0; k < N; k = k + 1) st[k] = (($urandom % 1000) < bias_pm);
    endcase
    prev = {sn, rn};
  end
  assign q = st;
`else
  wire pk_sn, pk_rn;
  wire [N-1:0] rdn;
  (* keep *) sky130_fd_sc_hd__buf_2 u_ibs (.A(sn), .X(pk_sn));
  (* keep *) sky130_fd_sc_hd__buf_2 u_ibr (.A(rn), .X(pk_rn));
  genvar k;
  generate
    for (k = 0; k < N; k = k + 1) begin : g_c
      wire pk_q, pk_qb;
      if (OSC) begin : g_o
        wire pk_qi, pk_qd, pk_bi, pk_bd;
        (* keep *) sky130_fd_sc_hd__nand2_1 pk_a  (.A(pk_sn), .B(pk_bd), .Y(pk_q));
        (* keep *) sky130_fd_sc_hd__inv_1   pk_a1 (.A(pk_q), .Y(pk_qi));
        (* keep *) sky130_fd_sc_hd__inv_1   pk_a2 (.A(pk_qi), .Y(pk_qd));
        (* keep *) sky130_fd_sc_hd__nand2_1 pk_b  (.A(pk_rn), .B(pk_qd), .Y(pk_qb));
        (* keep *) sky130_fd_sc_hd__inv_1   pk_b1 (.A(pk_qb), .Y(pk_bi));
        (* keep *) sky130_fd_sc_hd__inv_1   pk_b2 (.A(pk_bi), .Y(pk_bd));
      end else begin : g_s
        (* keep *) sky130_fd_sc_hd__nand2_1 pk_a (.A(pk_sn), .B(pk_qb), .Y(pk_q));
        (* keep *) sky130_fd_sc_hd__nand2_1 pk_b (.A(pk_rn), .B(pk_q), .Y(pk_qb));
      end
      (* keep *) sky130_fd_sc_hd__inv_1 pk_rd (.A(pk_q), .Y(rdn[k]));
      (* keep *) sky130_fd_sc_hd__inv_1 pk_dm (.A(pk_qb), .Y());
    end
  endgenerate
  assign q = ~rdn;
`endif
endmodule

// ---------------------------------------------------------------------------------------------------------------
// sp_lcmp - leakage comparator: one floating node (written through its own einvp_1) held against 64 always-off
// einvp_1 (TE tied 0 by a conb_1).  The off drivers are in 7 groups of 1, 1, 2, 4, 8, 16, 32; group g's data input
// is !pull[g], so a group with pull = 1 leaks the node up, pull = 0 down.  q = node level.
// Behavioural: after release the node flips after decay_ns to 1 if more than 32 drivers pull up, else to 0.
// ---------------------------------------------------------------------------------------------------------------
module sp_lcmp #(
    parameter DECAY_NS = 0
) (
    input  wire       we,
    input  wire       val,
    input  wire [6:0] pull,
    output wire       q
);
`ifdef SP_BEHAV
  real decay_ns;
  reg  nd;
  real t_rel;
  integer up;
  initial begin
    decay_ns = DECAY_NS;
    nd = 1'b0;
    t_rel = -1.0;
  end
  always @(*) up = pull[0] + pull[1] + 2 * pull[2] + 4 * pull[3] + 8 * pull[4] + 16 * pull[5] + 32 * pull[6];
  always @(we or val) if (we) nd = val;
  always @(negedge we) t_rel = $realtime;
  always @(posedge we) t_rel = -1.0;
  always #0.1 if (!we && t_rel >= 0.0 && decay_ns > 0.0 && ($realtime - t_rel) >= decay_ns) begin
    nd = (up > 32);
    t_rel = -1.0;
  end
  assign q = nd;
`else
  wire pk_we, pk_dn, pk_nd, pk_zero, rdn;
  wire [6:0] pk_pa;
  (* keep *) sky130_fd_sc_hd__conb_1  pk_tie (.HI(), .LO(pk_zero));
  (* keep *) sky130_fd_sc_hd__buf_1   u_ibw (.A(we), .X(pk_we));
  (* keep *) sky130_fd_sc_hd__inv_1   u_ibd (.A(val), .Y(pk_dn));
  (* keep *) sky130_fd_sc_hd__einvp_1 pk_w (.A(pk_dn), .TE(pk_we), .Z(pk_nd));
  (* keep *) sky130_fd_sc_hd__inv_1   pk_r (.A(pk_nd), .Y(rdn));
  genvar g, k;
  generate
    for (g = 0; g < 7; g = g + 1) begin : g_g
      (* keep *) sky130_fd_sc_hd__inv_1 u_ip (.A(pull[g]), .Y(pk_pa[g]));
      for (k = 0; k < ((g == 0) ? 1 : (1 << (g - 1))); k = k + 1) begin : g_o
        (* keep *) sky130_fd_sc_hd__einvp_1 pk_o (.A(pk_pa[g]), .TE(pk_zero), .Z(pk_nd));
      end
    end
  endgenerate
  assign q = ~rdn;
`endif
endmodule

// ---------------------------------------------------------------------------------------------------------------
// sp_lwire - long-wire pair: a victim inverter ring (its own enable and bypass) and two aggressor nets driven by
// buffers, held 0, held 1 or toggling (mode 0: 0, 1: 1, 2: tog, 3: !tog; tog = board clock / 2).
// Keeping the victim's wire long and beside the aggressors needs placement and routing constraints (not set yet).
// ---------------------------------------------------------------------------------------------------------------
module sp_lwire #(
    parameter N = 6
) (
    input  wire       en,
    input  wire       byp,
    input  wire       bsrc,
    input  wire [1:0] mode,
    input  wire       tog,
    output wire       osc
);
  sp_ring #(.TYPE(0), .N(N), .PERIOD_PS(3100)) u_v (.en(en), .byp(byp), .bsrc(bsrc), .osc(osc));
  wire aggr = mode[1] ? (tog ^ mode[0]) : mode[0];
`ifndef SP_BEHAV
  wire pk_aw0, pk_aw1;
  (* keep *) sky130_fd_sc_hd__buf_1 u_ag0 (.A(aggr), .X(pk_aw0));
  (* keep *) sky130_fd_sc_hd__buf_1 u_ag1 (.A(aggr), .X(pk_aw1));
  (* keep *) sky130_fd_sc_hd__inv_1 pk_al0 (.A(pk_aw0), .Y());
  (* keep *) sky130_fd_sc_hd__inv_1 pk_al1 (.A(pk_aw1), .Y());
`else
  wire _unused = aggr;
`endif
endmodule

// ---------------------------------------------------------------------------------------------------------------
// sp_chaos - autonomous Boolean network of N nodes: v[i] = (v[i-1] ^ v[i+1]) & en, node 0 an XNOR so that the
// all-zero state is not a fixed point.  en = 0: every node 0, static.
// ---------------------------------------------------------------------------------------------------------------
module sp_chaos #(
    parameter N = 8,
    parameter SEED = 1
) (
    input  wire en,
    output wire osc
);
`ifdef SP_BEHAV
  reg v;
  integer s;
  initial begin
    v = 1'b0;
    s = SEED;
  end
  always begin
    if (en) begin
      #(0.3 + ($unsigned($random(s)) % 1000) / 1000.0);
      if (en) v = ~v;
    end else begin
      v = 1'b0;
      @(posedge en);
    end
  end
  assign osc = v;
`else
  wire pk_en;
  wire [N-1:0] pk_r, pk_v;
  (* keep *) sky130_fd_sc_hd__buf_1 u_ib (.A(en), .X(pk_en));
  genvar i;
  generate
    for (i = 0; i < N; i = i + 1) begin : g_n
      if (i == 0) begin : g_x
        (* keep *) sky130_fd_sc_hd__xnor2_1 pk_x (.A(pk_v[N-1]), .B(pk_v[1]), .Y(pk_r[0]));
      end else begin : g_x
        (* keep *) sky130_fd_sc_hd__xor2_1 pk_x (.A(pk_v[i-1]), .B(pk_v[(i + 1) % N]), .X(pk_r[i]));
      end
      (* keep *) sky130_fd_sc_hd__and2_1 pk_a (.A(pk_r[i]), .B(pk_en), .X(pk_v[i]));
    end
  endgenerate
  (* keep *) sky130_fd_sc_hd__buf_1 u_ob (.A(pk_v[0]), .X(osc));
`endif
endmodule

// ---------------------------------------------------------------------------------------------------------------
// sp_odd - oddities (Class C):
//   fighting drivers: two einvp_1 on one net, both enabled by fen, data fa and fb; fa != fb: the drivers fight and
//     the net sits between the rails; read by an inv_1 (fight_q = net level as the reader sees it);
//   threshold-biased inverter: nand2_1 with output fed back to input B (enabled by ten), amplified by two inv_1
//     (thr_q; ten = 0: thr_q = 1);
//   weakly coupled ring pair: two 7-stage inverter rings X and Y (own enables, common bypass); with ce = 1 an
//     einvp_1 from X node 2 drives Y node 3 and one from Y node 2 drives X node 3 (in-phase coupling).
// ---------------------------------------------------------------------------------------------------------------
module sp_odd (
    input  wire fen,
    input  wire fa,
    input  wire fb,
    input  wire ten,
    input  wire xen,
    input  wire yen,
    input  wire ce,
    input  wire byp,
    input  wire bsrc,
    output wire fight_q,
    output wire thr_q,
    output wire oscx,
    output wire oscy
);
`ifdef SP_BEHAV
  assign fight_q = fen ? ((fa == fb) ? fa : 1'bx) : 1'bx;
  assign thr_q   = ten ? 1'bx : 1'b1;
  wire _unused = ce;
  sp_ring #(.TYPE(0), .N(6), .PERIOD_PS(2900)) u_x (.en(xen), .byp(byp), .bsrc(bsrc), .osc(oscx));
  sp_ring #(.TYPE(0), .N(6), .PERIOD_PS(3000)) u_y (.en(yen), .byp(byp), .bsrc(bsrc), .osc(oscy));
`else
  // fighting drivers
  wire pk_fe, pk_fan, pk_fbn, pk_fn, frn;
  (* keep *) sky130_fd_sc_hd__buf_1   u_ibf (.A(fen), .X(pk_fe));
  (* keep *) sky130_fd_sc_hd__inv_1   u_ifa (.A(fa), .Y(pk_fan));
  (* keep *) sky130_fd_sc_hd__inv_1   u_ifb (.A(fb), .Y(pk_fbn));
  (* keep *) sky130_fd_sc_hd__einvp_1 pk_fa (.A(pk_fan), .TE(pk_fe), .Z(pk_fn));
  (* keep *) sky130_fd_sc_hd__einvp_1 pk_fb (.A(pk_fbn), .TE(pk_fe), .Z(pk_fn));
  (* keep *) sky130_fd_sc_hd__inv_1   pk_fr (.A(pk_fn), .Y(frn));
  assign fight_q = ~frn;
  // threshold-biased inverter
  wire pk_te, pk_tn, pk_t2;
  (* keep *) sky130_fd_sc_hd__buf_1   u_ibt (.A(ten), .X(pk_te));
  (* keep *) sky130_fd_sc_hd__nand2_1 pk_tb (.A(pk_te), .B(pk_tn), .Y(pk_tn));
  (* keep *) sky130_fd_sc_hd__inv_1   pk_t1 (.A(pk_tn), .Y(pk_t2));
  (* keep *) sky130_fd_sc_hd__inv_1   pk_t3 (.A(pk_t2), .Y(thr_q));
  // coupled ring pair
  wire pk_ce;
  (* keep *) sky130_fd_sc_hd__buf_1 u_ibc (.A(ce), .X(pk_ce));
  wire pk_sx, pk_ax, pk_sy, pk_ay;
  wire [6:0] pk_x, pk_y;
  (* keep *) sky130_fd_sc_hd__nand2b_1 u_snx (.A_N(byp), .B(xen), .Y(pk_sx));
  (* keep *) sky130_fd_sc_hd__and2_1   u_bax (.A(bsrc), .B(byp), .X(pk_ax));
  (* keep *) sky130_fd_sc_hd__mux2i_1  pk_hx (.A0(pk_x[6]), .A1(pk_ax), .S(pk_sx), .Y(pk_x[0]));
  (* keep *) sky130_fd_sc_hd__nand2b_1 u_sny (.A_N(byp), .B(yen), .Y(pk_sy));
  (* keep *) sky130_fd_sc_hd__and2_1   u_bay (.A(bsrc), .B(byp), .X(pk_ay));
  (* keep *) sky130_fd_sc_hd__mux2i_1  pk_hy (.A0(pk_y[6]), .A1(pk_ay), .S(pk_sy), .Y(pk_y[0]));
  genvar i;
  generate
    for (i = 0; i < 6; i = i + 1) begin : g_st
      (* keep *) sky130_fd_sc_hd__inv_1 pk_cx (.A(pk_x[i]), .Y(pk_x[i+1]));
      (* keep *) sky130_fd_sc_hd__inv_1 pk_cy (.A(pk_y[i]), .Y(pk_y[i+1]));
    end
  endgenerate
  (* keep *) sky130_fd_sc_hd__einvp_1 pk_kxy (.A(pk_x[2]), .TE(pk_ce), .Z(pk_y[3]));
  (* keep *) sky130_fd_sc_hd__einvp_1 pk_kyx (.A(pk_y[2]), .TE(pk_ce), .Z(pk_x[3]));
  (* keep *) sky130_fd_sc_hd__buf_1 u_obx (.A(pk_x[6]), .X(oscx));
  (* keep *) sky130_fd_sc_hd__buf_1 u_oby (.A(pk_y[6]), .X(oscy));
`endif
endmodule

// ---------------------------------------------------------------------------------------------------------------
// sp_dline - delay-line sampler.  A launch flop toggles every clock while en = 1; its edge runs through PRE + NT
// delay cells (dlygate4sd3_1); taps PRE+1 .. PRE+NT are captured at the next clock edge by NT flops, and the
// launch value itself by one more.  code[i] = 1: the edge reached tap i within one clock period (thermometer code,
// independent of the launch polarity).  The host chooses the board clock so that the edge lands inside the line;
// a supply dip slows the line and moves the edge back.  glitch: sticky, set when code[trip] = 0.
// The capture flops' D pins are false paths in the SDC (u_cap).
// ---------------------------------------------------------------------------------------------------------------
module sp_dline #(
    parameter NT     = 32,
    parameter PRE    = 8,
    parameter DLY_PS = 1300   // behavioural delay per cell
) (
    input  wire          clk,
    input  wire          rst,
    input  wire          en,
    input  wire [4:0]    trip,
    input  wire          clrflag,
    output wire [NT-1:0] code,
    output reg           glitch
);
  reg lq, cq;
  always @(posedge clk) begin
    if (rst) lq <= 1'b0;
    else if (en) lq <= ~lq;
    cq <= lq;
  end
  wire [NT-1:0] cap;
  wire [PRE+NT:0] pk_t;
`ifdef SP_BEHAV
  assign pk_t[0] = lq;
  genvar i;
  generate
    for (i = 0; i < PRE + NT; i = i + 1) begin : g_d
      assign #(DLY_PS / 1000.0) pk_t[i+1] = pk_t[i];
    end
    for (i = 0; i < NT; i = i + 1) begin : g_c
      reg c;
      always @(posedge clk) c <= pk_t[PRE+1+i];
      assign cap[i] = c;
    end
  endgenerate
`else
  (* keep *) sky130_fd_sc_hd__buf_2 u_dib (.A(lq), .X(pk_t[0]));
  genvar i;
  generate
    for (i = 0; i < PRE + NT; i = i + 1) begin : g_d
      (* keep *) sky130_fd_sc_hd__dlygate4sd3_1 pk_d (.A(pk_t[i]), .X(pk_t[i+1]));
    end
    for (i = 0; i < NT; i = i + 1) begin : g_c
      (* keep *) sky130_fd_sc_hd__dfxtp_1 u_cap (.CLK(clk), .D(pk_t[PRE+1+i]), .Q(cap[i]));
    end
  endgenerate
`endif
  assign code = ~(cap ^ {NT{cq}});
  always @(posedge clk) begin
    if (rst || clrflag) glitch <= 1'b0;
    else if (!code[trip]) glitch <= 1'b1;
  end
endmodule
