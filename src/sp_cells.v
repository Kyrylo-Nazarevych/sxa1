// sp_cells.v - the special structures of SXA-1 (ARCHITECTURE.md section 6 and 7; v6 counter-limit probe section 18;
// v7 side-channel target sp_target / sp_sbox, section 19).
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
//       (non-inverting), 6 clkdlybuf4s50_1 (non-inverting), 7 einvp_1 (TE tied 1), 8 xor2_1 (B tied 1),
//       9 self-timed ring (maj3_1 Muller C-elements), 10 nand4_1 with one input driven, others tied 1 ("starved"),
//       11 nor4_1 with one input driven, others tied 0 ("starved"), 12 inv_2, 13 inv_4 (architecture v2),
//       14 inv_1 loaded by the input of one extra inv_8 per stage (about 20 fF; the load cells' outputs go nowhere,
//       protected pk_ld) - the "long-wire style" ring of section 13 (review fix: v3 built it as a plain 6-stage
//       inv_1 ring, about 1.5 GHz).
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
      if (TYPE == 7 || TYPE == 8 || TYPE == 10 || TYPE == 11) begin : g_tie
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
          (* keep *) sky130_fd_sc_hd__clkdlybuf4s50_1 pk_c (.A(pk_n[i]), .X(pk_n[i+1]));
        end else if (TYPE == 7) begin : t
          (* keep *) sky130_fd_sc_hd__einvp_1 pk_c (.A(pk_n[i]), .TE(pk_one), .Z(pk_n[i+1]));
        end else if (TYPE == 8) begin : t
          (* keep *) sky130_fd_sc_hd__xor2_1 pk_c (.A(pk_n[i]), .B(pk_one), .X(pk_n[i+1]));
        end else if (TYPE == 10) begin : t
          // stacked "starved" NAND4: one input driven (the one farthest from the output, A), the others tied 1
          (* keep *) sky130_fd_sc_hd__nand4_1 pk_c (.A(pk_n[i]), .B(pk_one), .C(pk_one), .D(pk_one), .Y(pk_n[i+1]));
        end else if (TYPE == 11) begin : t
          // stacked "starved" NOR4: one input driven, the others tied 0
          (* keep *) sky130_fd_sc_hd__nor4_1 pk_c (.A(pk_n[i]), .B(pk_zero), .C(pk_zero), .D(pk_zero), .Y(pk_n[i+1]));
        end else if (TYPE == 12) begin : t
          (* keep *) sky130_fd_sc_hd__inv_2 pk_c (.A(pk_n[i]), .Y(pk_n[i+1]));
        end else if (TYPE == 14) begin : t
          (* keep *) sky130_fd_sc_hd__inv_1 pk_c (.A(pk_n[i]), .Y(pk_n[i+1]));
          (* keep *) sky130_fd_sc_hd__inv_8 pk_ld (.A(pk_n[i+1]), .Y());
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
// sp_qheat - one quiet heater unit (architecture v2, section 6): einvp_8 driving 1 and einvn_8 driving 0 on one
// shared node pk_h, both enabled together by en; nothing reads the node.  en = 0: both drivers off (Z).
// A net with two tri-state drivers enabled at once: the first flow question of section 11.
// ---------------------------------------------------------------------------------------------------------------
module sp_qheat (
    input wire en
);
`ifdef SP_BEHAV
  wire _unused = en;
`else
  wire pk_en, pk_enb, pk_hi, pk_lo, pk_h;
  (* keep *) sky130_fd_sc_hd__buf_2  u_ib  (.A(en), .X(pk_en));     // _2: the _8 drivers' enable pins (v4)
  (* keep *) sky130_fd_sc_hd__inv_2  u_ibn (.A(en), .Y(pk_enb));
  (* keep *) sky130_fd_sc_hd__conb_1 pk_tie (.HI(pk_hi), .LO(pk_lo));
  (* keep *) sky130_fd_sc_hd__einvp_8 pk_hp (.A(pk_lo), .TE(pk_en), .Z(pk_h));     // pulls the node up
  (* keep *) sky130_fd_sc_hd__einvn_8 pk_hn (.A(pk_hi), .TE_B(pk_enb), .Z(pk_h));  // pulls the node down
`endif
endmodule

// ---------------------------------------------------------------------------------------------------------------
// sp_nheat - one noisy heater unit (v2): a 3-stage ring, nand2_4 enable gate + 2 x inv_4.  Never routed to a pin or
// counter.  en = 0: static.  (No bypass: the core forces en to 0 while BYP = 1, so gate-level tests stay finite.)
// ---------------------------------------------------------------------------------------------------------------
module sp_nheat (
    input wire en
);
`ifdef SP_BEHAV
  wire _unused = en;
`else
  wire pk_en;
  wire [2:0] pk_n;
  (* keep *) sky130_fd_sc_hd__buf_1   u_ib (.A(en), .X(pk_en));
  (* keep *) sky130_fd_sc_hd__nand2_4 pk_ne (.A(pk_en), .B(pk_n[2]), .Y(pk_n[0]));
  (* keep *) sky130_fd_sc_hd__inv_4   pk_n1 (.A(pk_n[0]), .Y(pk_n[1]));
  (* keep *) sky130_fd_sc_hd__inv_4   pk_n2 (.A(pk_n[1]), .Y(pk_n[2]));
`endif
endmodule

// ---------------------------------------------------------------------------------------------------------------
// sp_leak - N leaky (floating) nodes of one variant, written together.
// Each node is the output of a tri-state inverter einvp_1 (writer, enabled by we).  After we falls the node floats
// and keeps its charge until leakage takes it.  dat is the level the writer drives when enabled; after the write
// the core either holds dat at the written value (node should never flip) or sets it to the opposite value (the
// writer's off-state leakage then pulls the node towards a flip): LEAK.FLIP (architecture v2, section 7).
// Readers (v2): VAR 0 plain (inv_1); 1 high-threshold gate (nand4_1, node on input A, B-D tied 1: four-high
// pull-down stack raises the switching point); 2 low-threshold gate (nor4_1, node on A, B-D tied 0: four-high
// pull-up stack lowers it); 3 plain reader beside an aggressor net (that the aggressor runs beside the node needs
// placement constraints, not set yet).  Every reader inverts; q = node level.
// ---------------------------------------------------------------------------------------------------------------
module sp_leak #(
    parameter VAR      = 0,
    parameter N        = 2,
    parameter DECAY_NS = 0    // behavioural: time after release at which a node drifts to dat; 0 = never
) (
    input  wire         we,
    input  wire         dat,
    input  wire         aggr,
    output wire [N-1:0] q
);
`ifdef SP_BEHAV
  real decay_ns;
  reg  [N-1:0] nd;
  real t_rel;
  initial begin
    decay_ns = DECAY_NS;
    nd = {N{1'b0}};
    t_rel = -1.0;
  end
  always @(we or dat) begin
    if (we) begin
      nd = {N{dat}};
      t_rel = -1.0;
    end else if (nd != {N{dat}}) t_rel = $realtime;   // released with the data input opposite: drift starts
    else t_rel = -1.0;
  end
  always #0.1 if (!we && t_rel >= 0.0 && decay_ns > 0.0 && ($realtime - t_rel) >= decay_ns) begin
    nd = {N{dat}};
    t_rel = -1.0;
  end
  assign q = nd;
  wire _unused = aggr;
`else
  // v6: one write-enable driver (buf_2) and one data driver (inv_2) per group of 8 nodes (one read byte), so each
  // driver has 8 writer pins (about 20 fF) plus the group's wire, and the slow-corner slew stays well inside the
  // 0.75 ns limit on these protected nets, which the flow may not repair.  (v5: one buf_4 and one inv_1 per
  // variant of 12 nodes; v3: buf_1 for 12 TE pins, 0.85 ns.)
  localparam NG = (N + 7) / 8;
  wire pk_one, pk_zero;
  wire [NG-1:0] pk_we, pk_dn;
  wire [N-1:0] pk_nd, rdn;
  genvar k;
  generate
    for (k = 0; k < NG; k = k + 1) begin : g_g
      (* keep *) sky130_fd_sc_hd__buf_2 u_ibw (.A(we), .X(pk_we[k]));
      (* keep *) sky130_fd_sc_hd__inv_2 u_ibd (.A(dat), .Y(pk_dn[k]));
    end
    if (VAR == 1 || VAR == 2) begin : g_tie
      (* keep *) sky130_fd_sc_hd__conb_1 pk_tie (.HI(pk_one), .LO(pk_zero));
    end else begin : g_notie
      assign pk_one = 1'b1;
      assign pk_zero = 1'b0;
    end
    for (k = 0; k < N; k = k + 1) begin : g_n
      (* keep *) sky130_fd_sc_hd__einvp_1 pk_w (.A(pk_dn[k / 8]), .TE(pk_we[k / 8]), .Z(pk_nd[k]));
      if (VAR == 1) begin : g_v
        (* keep *) sky130_fd_sc_hd__nand4_1 pk_r (.A(pk_nd[k]), .B(pk_one), .C(pk_one), .D(pk_one), .Y(rdn[k]));
      end else if (VAR == 2) begin : g_v
        (* keep *) sky130_fd_sc_hd__nor4_1 pk_r (.A(pk_nd[k]), .B(pk_zero), .C(pk_zero), .D(pk_zero), .Y(rdn[k]));
      end else begin : g_v
        (* keep *) sky130_fd_sc_hd__inv_1 pk_r (.A(pk_nd[k]), .Y(rdn[k]));
      end
      if (VAR == 3) begin : g_ag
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
// sp_latch - N cross-coupled NAND3 cells (review fix: v3 used NAND2 with separate set and reset nets, which reached
// each cell 10-24 ps apart at release, against a 52 ps resolution time constant, and biased the whole array).
// Side A: Q = !(rel & fs & Qb'), side B: Qb = !(rel & fr & Q') (OSC = 0: Qb' = Qb, Q' = Q).  Inputs (shared):
//   rel = 0           : both outputs held 1 (armed);
//   rel = 1, fs fr = 0 1 : Q forced 1;  1 0 : Q forced 0;  1 1 : hold;
//   rel 0 -> 1 with fs = fr = 1 releases every cell from the balanced state: it resolves by mismatch and noise.
//   The release comes from one net per cell: both NAND3 of a cell take rel from the same leaf driver (one buf_4 per
//   8 cells, 16 loads), so the two sides of a cell see the release at the same instant; the force inputs are static
//   at release.  Both sides are identical in cell type, pin use and load.
//   At power-up the cells resolve on their own and the state is kept and readable.
// OSC = 1: oscillating-release cells, two extra inverters inside each half of the loop, so that after a release the
//   cell rings for a while before it settles.
// Q is read through an inv_1, Qb carries an identical dummy inv_1 so both sides see the same load.
// Behavioural: a release resolves each cell to 1 with probability BIAS/1000 (bias_pm can be changed).
// ---------------------------------------------------------------------------------------------------------------
module sp_latch #(
    parameter N    = 48,
    parameter OSC  = 0,
    parameter BIAS = 500
) (
    input  wire         rel,
    input  wire         fs,     // 0: force Q = 1
    input  wire         fr,     // 0: force Q = 0
    output wire [N-1:0] q
);
`ifdef SP_BEHAV
  integer bias_pm;
  reg [N-1:0] st;
  reg prev;
  integer k;
  initial begin
    bias_pm = BIAS;
    st = {N{1'b0}};
    prev = 1'b1;
  end
  always @(rel or fs or fr) begin
    if (!rel) st = {N{1'b1}};
    else if (!fs && fr) st = {N{1'b1}};
    else if (fs && !fr) st = {N{1'b0}};
    else if (fs && fr && !prev) for (k = 0; k < N; k = k + 1) st[k] = (($urandom % 1000) < bias_pm);
    prev = rel;
  end
  assign q = st;
`else
  localparam NR = (N + 7) / 8;      // release leaves: 8 cells (16 NAND3 inputs) each
  localparam NF = (N + 15) / 16;    // force drivers: 16 cells each
  wire [NR-1:0] pk_rel;
  wire [NF-1:0] pk_fs, pk_fr;
  wire [N-1:0] rdn;
  genvar k;
  generate
    for (k = 0; k < NR; k = k + 1) begin : g_r
      (* keep *) sky130_fd_sc_hd__buf_4 u_ibl (.A(rel), .X(pk_rel[k]));
    end
    for (k = 0; k < NF; k = k + 1) begin : g_f
      (* keep *) sky130_fd_sc_hd__buf_2 u_ibs (.A(fs), .X(pk_fs[k]));
      (* keep *) sky130_fd_sc_hd__buf_2 u_ibr (.A(fr), .X(pk_fr[k]));
    end
    for (k = 0; k < N; k = k + 1) begin : g_c
      wire pk_q, pk_qb;
      if (OSC) begin : g_o
        wire pk_qi, pk_qd, pk_bi, pk_bd;
        (* keep *) sky130_fd_sc_hd__nand3_1 pk_a  (.A(pk_rel[k / 8]), .B(pk_fs[k / 16]), .C(pk_bd), .Y(pk_q));
        (* keep *) sky130_fd_sc_hd__inv_1   pk_a1 (.A(pk_q), .Y(pk_qi));
        (* keep *) sky130_fd_sc_hd__inv_1   pk_a2 (.A(pk_qi), .Y(pk_qd));
        (* keep *) sky130_fd_sc_hd__nand3_1 pk_b  (.A(pk_rel[k / 8]), .B(pk_fr[k / 16]), .C(pk_qd), .Y(pk_qb));
        (* keep *) sky130_fd_sc_hd__inv_1   pk_b1 (.A(pk_qb), .Y(pk_bi));
        (* keep *) sky130_fd_sc_hd__inv_1   pk_b2 (.A(pk_bi), .Y(pk_bd));
      end else begin : g_s
        (* keep *) sky130_fd_sc_hd__nand3_1 pk_a (.A(pk_rel[k / 8]), .B(pk_fs[k / 16]), .C(pk_qb), .Y(pk_q));
        (* keep *) sky130_fd_sc_hd__nand3_1 pk_b (.A(pk_rel[k / 8]), .B(pk_fr[k / 16]), .C(pk_q), .Y(pk_qb));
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
    parameter N = 24    // review fix: was 6 (about 1.5 GHz); 24 stages after the head, about 0.45 GHz typical
) (
    input  wire       en,
    input  wire       byp,
    input  wire       bsrc,
    input  wire       aggr,   // v3: the aggressor level is made in the core (shared with leaky variant 3)
    output wire       osc
);
  sp_ring #(.TYPE(0), .N(N), .PERIOD_PS(3100)) u_v (.en(en), .byp(byp), .bsrc(bsrc), .osc(osc));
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
//   coupled ring pair: two inverter rings X and Y of head + NS stages (own enables, common bypass); with ce = 1 an
//     einvp_1 from X node 2 drives Y node 3 and one from Y node 2 drives X node 3 (in-phase coupling).  The
//     einvp_1 is as strong as the inv_1 it fights, so the coupling is strong, not weak (review note).
// ---------------------------------------------------------------------------------------------------------------
module sp_odd #(
    parameter MD = 1,   // 0: without the two-driver nets (no fighting drivers, ring pair uncoupled): fallback build
    parameter NS = 24   // stages of rings X and Y after the head (review fix: was 6, about 1.5 GHz)
) (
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
  assign fight_q = MD ? (fen ? ((fa == fb) ? fa : 1'bx) : 1'bx) : 1'b0;
  assign thr_q   = ten ? 1'bx : 1'b1;
  wire _unused = ce;
  sp_ring #(.TYPE(0), .N(NS), .PERIOD_PS(2900)) u_x (.en(xen), .byp(byp), .bsrc(bsrc), .osc(oscx));
  sp_ring #(.TYPE(0), .N(NS), .PERIOD_PS(3000)) u_y (.en(yen), .byp(byp), .bsrc(bsrc), .osc(oscy));
`else
  genvar i;
  generate
    if (MD) begin : g_fight
      // fighting drivers
      wire pk_fe, pk_fan, pk_fbn, pk_fn, frn;
      (* keep *) sky130_fd_sc_hd__buf_1   u_ibf (.A(fen), .X(pk_fe));
      (* keep *) sky130_fd_sc_hd__inv_1   u_ifa (.A(fa), .Y(pk_fan));
      (* keep *) sky130_fd_sc_hd__inv_1   u_ifb (.A(fb), .Y(pk_fbn));
      (* keep *) sky130_fd_sc_hd__einvp_1 pk_fa (.A(pk_fan), .TE(pk_fe), .Z(pk_fn));
      (* keep *) sky130_fd_sc_hd__einvp_1 pk_fb (.A(pk_fbn), .TE(pk_fe), .Z(pk_fn));
      (* keep *) sky130_fd_sc_hd__inv_1   pk_fr (.A(pk_fn), .Y(frn));
      assign fight_q = ~frn;
    end else begin : g_nofight
      assign fight_q = 1'b0;
      wire _unused_f = &{1'b0, fen, fa, fb};
    end
  endgenerate
  // threshold-biased inverter
  wire pk_te, pk_tn, pk_t2;
  (* keep *) sky130_fd_sc_hd__buf_1   u_ibt (.A(ten), .X(pk_te));
  (* keep *) sky130_fd_sc_hd__nand2_1 pk_tb (.A(pk_te), .B(pk_tn), .Y(pk_tn));
  (* keep *) sky130_fd_sc_hd__inv_1   pk_t1 (.A(pk_tn), .Y(pk_t2));
  (* keep *) sky130_fd_sc_hd__inv_1   pk_t3 (.A(pk_t2), .Y(thr_q));
  // coupled ring pair
  wire pk_sx, pk_ax, pk_sy, pk_ay;
  wire [NS:0] pk_x, pk_y;
  (* keep *) sky130_fd_sc_hd__nand2b_1 u_snx (.A_N(byp), .B(xen), .Y(pk_sx));
  (* keep *) sky130_fd_sc_hd__and2_1   u_bax (.A(bsrc), .B(byp), .X(pk_ax));
  (* keep *) sky130_fd_sc_hd__mux2i_1  pk_hx (.A0(pk_x[NS]), .A1(pk_ax), .S(pk_sx), .Y(pk_x[0]));
  (* keep *) sky130_fd_sc_hd__nand2b_1 u_sny (.A_N(byp), .B(yen), .Y(pk_sy));
  (* keep *) sky130_fd_sc_hd__and2_1   u_bay (.A(bsrc), .B(byp), .X(pk_ay));
  (* keep *) sky130_fd_sc_hd__mux2i_1  pk_hy (.A0(pk_y[NS]), .A1(pk_ay), .S(pk_sy), .Y(pk_y[0]));
  generate
    for (i = 0; i < NS; i = i + 1) begin : g_st
      (* keep *) sky130_fd_sc_hd__inv_1 pk_cx (.A(pk_x[i]), .Y(pk_x[i+1]));
      (* keep *) sky130_fd_sc_hd__inv_1 pk_cy (.A(pk_y[i]), .Y(pk_y[i+1]));
    end
    if (MD) begin : g_cpl
      wire pk_ce;
      (* keep *) sky130_fd_sc_hd__buf_1 u_ibc (.A(ce), .X(pk_ce));
      (* keep *) sky130_fd_sc_hd__einvp_1 pk_kxy (.A(pk_x[2]), .TE(pk_ce), .Z(pk_y[3]));
      (* keep *) sky130_fd_sc_hd__einvp_1 pk_kyx (.A(pk_y[2]), .TE(pk_ce), .Z(pk_x[3]));
    end else begin : g_nocpl
      wire _unused_c = ce;
    end
  endgenerate
  (* keep *) sky130_fd_sc_hd__buf_1 u_obx (.A(pk_x[NS]), .X(oscx));
  (* keep *) sky130_fd_sc_hd__buf_1 u_oby (.A(pk_y[NS]), .X(oscy));
`endif
endmodule

// ---------------------------------------------------------------------------------------------------------------
// sp_dline - delay-line sampler (architecture v3, section 15).  A launch flop toggles every clock while en = 1; its
// edge runs through a fixed pre-delay of PRE dlygate4sd3_1 cells (tap after PRE_LO or after PRE cells, sel_hi), then
// through NT inv_1 taps.  The NT taps and the launch value (cq) are captured by flops on the rising clock edge after
// the launch edge, or (fall = 1) on the falling edge half a period after it.
// v3: the raw captured taps are read out (no decode on the chip; raw first).  Tap i is inverted i+1 times, so a
// reached tap reads cq ^ ((i+1) & 1) and an unreached one the opposite; the host finds the edge where the
// alternation breaks.  Only the trip tap is decoded on the chip, for the sticky glitch flag (set when the edge did
// not reach tap TRIP in some clock; cleared by reset and while en = 0).  The capture flops' D pins are false paths
// in the SDC (u_cap).
// ---------------------------------------------------------------------------------------------------------------
module sp_dline #(
    parameter NT     = 24,
    parameter PRE    = 18,
    parameter PRE_LO = 12,
    parameter TRIP   = 12,
    parameter DLY_PS = 1800,  // behavioural delay of a pre-delay cell
    parameter INV_PS = 500    // behavioural delay of a tap
) (
    input  wire          clk,
    input  wire          rst,
    input  wire          en,
    input  wire          sel_hi,
    input  wire          fall,
    output wire [NT-1:0] cap,
    output reg           cq,
    output reg           glitch
);
  reg lq;
  always @(posedge clk) begin
    if (rst) lq <= 1'b0;
    else if (en) lq <= ~lq;
  end
  wire cclk = fall ? ~clk : clk;   // capture clock
  always @(posedge cclk) cq <= lq;
  wire [PRE:0]  pk_p;
  wire [NT:0]   pk_t;
`ifdef SP_BEHAV
  assign pk_p[0] = lq;
  genvar i;
  generate
    for (i = 0; i < PRE; i = i + 1) begin : g_p
      assign #(DLY_PS / 1000.0) pk_p[i+1] = pk_p[i];
    end
    assign pk_t[0] = sel_hi ? pk_p[PRE] : pk_p[PRE_LO];
    for (i = 0; i < NT; i = i + 1) begin : g_d
      assign #(INV_PS / 1000.0) pk_t[i+1] = ~pk_t[i];
    end
    for (i = 0; i < NT; i = i + 1) begin : g_c
      reg c;
      always @(posedge cclk) c <= pk_t[i+1];
      assign cap[i] = c;
    end
  endgenerate
`else
  (* keep *) sky130_fd_sc_hd__buf_2 u_dib (.A(lq), .X(pk_p[0]));
  genvar i;
  generate
    for (i = 0; i < PRE; i = i + 1) begin : g_p
      (* keep *) sky130_fd_sc_hd__dlygate4sd3_1 pk_d (.A(pk_p[i]), .X(pk_p[i+1]));
    end
  endgenerate
  (* keep *) sky130_fd_sc_hd__mux2_1 u_pm (.A0(pk_p[PRE_LO]), .A1(pk_p[PRE]), .S(sel_hi), .X(pk_t[0]));
  generate
    for (i = 0; i < NT; i = i + 1) begin : g_d
      (* keep *) sky130_fd_sc_hd__inv_1 pk_i (.A(pk_t[i]), .Y(pk_t[i+1]));
    end
    for (i = 0; i < NT; i = i + 1) begin : g_c
      (* keep *) sky130_fd_sc_hd__dfxtp_1 u_cap (.CLK(cclk), .D(pk_t[i+1]), .Q(cap[i]));
    end
  endgenerate
`endif
  wire trip_ok = ~(cap[TRIP] ^ cq ^ (((TRIP + 1) % 2) == 1));
  always @(posedge clk) begin
    if (rst || !en) glitch <= 1'b0;
    else if (!trip_ok) glitch <= 1'b1;
  end
endmodule

// ---------------------------------------------------------------------------------------------------------------
// sp_garo - Galois ring oscillator (architecture 15a; replaces the second chaotic network).  Head mux2i_1 as in
// sp_ring (enable and bypass), then N stages: inv_1, or xnor2_1 at the tap stages, whose second input is the
// feedback line = the head output.  Taking the feedback from the head (not from the chain's end) means the only
// loop runs through the head, so en = 0 or byp = 1 breaks every loop: en = 0 holds the head at 1 and the chain is
// static; byp = 1 drives the head with !bsrc (feed-forward, finite in a zero-delay simulation) and the output is
// replaced by !bsrc after the output buffer, as for the self-timed ring.  1 + N inversions (N even): odd.
// ---------------------------------------------------------------------------------------------------------------
module sp_garo #(
    parameter N    = 10,
    parameter TAPS = 10'b00_1011_0100,   // stages 2, 4, 5, 7 carry an XNOR tap (stage 0 never: its input is the head)
    parameter SEED = 3
) (
    input  wire en,
    input  wire byp,
    input  wire bsrc,
    output wire osc
);
`ifdef SP_BEHAV
  reg v;
  integer s;
  initial begin
    v = 1'b0;
    s = SEED;
  end
  wire run = en & ~byp;
  always begin
    if (run) begin
      #(0.4 + ($unsigned($random(s)) % 1000) / 800.0);
      if (run) v = ~v;
    end else begin
      v = 1'b0;
      @(posedge run);
    end
  end
  assign osc = byp ? ~bsrc : v;
`else
  wire pk_s, pk_a1;
  wire [N:0] pk_n;
  (* keep *) sky130_fd_sc_hd__nand2b_1 u_sn (.A_N(byp), .B(en), .Y(pk_s));
  (* keep *) sky130_fd_sc_hd__and2_1   u_ba (.A(bsrc), .B(byp), .X(pk_a1));
  (* keep *) sky130_fd_sc_hd__mux2i_1  pk_hd (.A0(pk_n[N]), .A1(pk_a1), .S(pk_s), .Y(pk_n[0]));
  genvar i;
  generate
    for (i = 0; i < N; i = i + 1) begin : g_st
      if (TAPS[i] && i > 0) begin : t
        (* keep *) sky130_fd_sc_hd__xnor2_1 pk_c (.A(pk_n[i]), .B(pk_n[0]), .Y(pk_n[i+1]));
      end else begin : t
        (* keep *) sky130_fd_sc_hd__inv_1 pk_c (.A(pk_n[i]), .Y(pk_n[i+1]));
      end
    end
  endgenerate
  wire ro;
  (* keep *) sky130_fd_sc_hd__buf_1 u_ob (.A(pk_n[N]), .X(ro));
  assign osc = byp ? ~bsrc : ro;
`endif
endmodule

// ---------------------------------------------------------------------------------------------------------------
// sp_probe - one ring of the GHz counter-limit probe (v6, ARCHITECTURE.md section 18): a short ring of N inverting
// stages and a ripple divider of ND = 4 toggle flops (/16) whose output goes to an oscillator-multiplexer code.  The
// first toggle flop (pk_f0) is the device under test: it is clocked directly by the ring's last node, and whether it
// still divides correctly at the ring's frequency is the experiment.  The four probes (3, 5, 7, 9 stages) counted
// against their stage counts show where the flops stop dividing, and how that moves with temperature and supply.
// Ring (pk_n[0] .. pk_n[N-1], N odd = N inversions):
//   stage 0 = enable NAND  pk_hd nand2_2: A = feedback pk_n[N-1], B = run = en & !byp (u_en);
//   stage 1 = bypass NAND  pk_bs nand2_2: A = pk_n[0], B = !(bsrc & byp & en) (u_bp);
//   stages 2 .. N-1        g_st[i].pk_c inv_2.
//   en = 0, byp = 0: stage 0 = 1, the ring is static (last node 1).
//   en = 1, byp = 0: stage 1's B input is 1, so it inverts: the ring runs.
//   byp = 1        : stage 0 is held at 1, the loop is open (finite in a zero-delay simulation); with en = 1 stage 1
//                    passes bsrc (board clock / 2) and the last node is !bsrc delayed, as in sp_ring; with en = 0
//                    the ring is static.  Unlike sp_ring the bypass source is gated by the probe's own enable, so a
//                    gate-level test can tell the four probes apart (only the enabled one counts in bypass).
// Divider: pk_f0, g_d[j].pk_f dfrtp_2 (reset type: their clock does not run during reset and the gate-level test
//   needs known values; dfrtp_2 because counters A and B are built from it, synthesis excludes dfrtp_1, so the probe
//   measures the counters' own flop); toggle inverter pk_i0, g_d[j].pk_i inv_1 = D of its own flop and clock of the
//   next (ripple, as sp_ripple; the simulated toggle stage was dfxtp_1 + inv_1); output flop ND-1 through u_ob.
// Every ring and divider cell and net is protected (pk_): the flow may neither buffer the ring nor move the tap.
// ---------------------------------------------------------------------------------------------------------------
module sp_probe #(
    parameter N         = 3,
    parameter ND        = 4,
    parameter PERIOD_PS = 300    // behavioural model only
) (
    input  wire en,
    input  wire byp,
    input  wire bsrc,
    input  wire rstn,            // asynchronous reset of the divider, active low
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
  wire tap = run ? ro : ((byp & en) ? ~bsrc : 1'b1);   // the DUT flop's clock (last ring node)
  reg  [ND-1:0] dq;
  wire [ND-1:0] dn = ~dq;
  always @(posedge tap or negedge rstn) begin
    if (!rstn) dq[0] <= 1'b0;
    else dq[0] <= dn[0];
  end
  genvar j;
  generate
    for (j = 1; j < ND; j = j + 1) begin : g_d
      always @(posedge dn[j-1] or negedge rstn) begin
        if (!rstn) dq[j] <= 1'b0;
        else dq[j] <= dn[j];
      end
    end
  endgenerate
  assign osc = dq[ND-1];
`else
  wire pk_run, pk_bpn, pk_rb;
  wire [N-1:0]  pk_n;
  wire [ND-1:0] pk_q, pk_d;
  (* keep *) sky130_fd_sc_hd__and2b_1 u_en (.A_N(byp), .B(en), .X(pk_run));
  (* keep *) sky130_fd_sc_hd__nand3_1 u_bp (.A(bsrc), .B(byp), .C(en), .Y(pk_bpn));
  (* keep *) sky130_fd_sc_hd__buf_1   u_rb (.A(rstn), .X(pk_rb));
  (* keep *) sky130_fd_sc_hd__nand2_2 pk_hd (.A(pk_n[N-1]), .B(pk_run), .Y(pk_n[0]));
  (* keep *) sky130_fd_sc_hd__nand2_2 pk_bs (.A(pk_n[0]), .B(pk_bpn), .Y(pk_n[1]));
  genvar i;
  generate
    for (i = 2; i < N; i = i + 1) begin : g_st
      (* keep *) sky130_fd_sc_hd__inv_2 pk_c (.A(pk_n[i-1]), .Y(pk_n[i]));
    end
  endgenerate
  // device under test: the first toggle flop, clocked by the last ring node
  (* keep *) sky130_fd_sc_hd__dfrtp_2 pk_f0 (.CLK(pk_n[N-1]), .D(pk_d[0]), .RESET_B(pk_rb), .Q(pk_q[0]));
  (* keep *) sky130_fd_sc_hd__inv_1   pk_i0 (.A(pk_q[0]), .Y(pk_d[0]));
  generate
    for (i = 1; i < ND; i = i + 1) begin : g_d
      (* keep *) sky130_fd_sc_hd__dfrtp_2 pk_f (.CLK(pk_d[i-1]), .D(pk_d[i]), .RESET_B(pk_rb), .Q(pk_q[i]));
      (* keep *) sky130_fd_sc_hd__inv_1   pk_i (.A(pk_q[i]), .Y(pk_d[i]));
    end
  endgenerate
  (* keep *) sky130_fd_sc_hd__buf_1 u_ob (.A(pk_q[ND-1]), .X(osc));
`endif
endmodule

// ---------------------------------------------------------------------------------------------------------------
// sp_sbox - the 4-bit PRESENT S-box (S = C 5 6 B 9 0 A D 3 E F 8 4 7 1 2) from 13 hand-instantiated cells (v7,
// ARCHITECTURE.md section 19): the 14-operation bitsliced form of the PRESENT S-box (9 XOR / XNOR, 2 AND, 2 OR),
// with each AND / OR built as NAND2 / NOR2 and its inversion folded into the following XNOR / XOR (93.8 um2).
// a b c d = x[3] x[2] x[1] x[0]; y[0] is the least significant output bit.  Every cell and internal net is
// protected (pk_); the structure signature (scripts/netcheck.py) evaluates the cell network for all 16 inputs.
// ---------------------------------------------------------------------------------------------------------------
module sp_sbox (
    input  wire [3:0] x,
    output wire [3:0] y
);
  wire pk_t1, pk_n2, pk_t3, pk_n4, pk_t1b, pk_t2c, pk_n5, pk_t2d, pk_n6;
  (* keep *) sky130_fd_sc_hd__xor2_1  pk_g1  (.A(x[1]),   .B(x[2]),   .X(pk_t1));    // T1 = c ^ b
  (* keep *) sky130_fd_sc_hd__nand2_1 pk_g2  (.A(x[2]),   .B(pk_t1),  .Y(pk_n2));    // !(b & T1)
  (* keep *) sky130_fd_sc_hd__xnor2_1 pk_g3  (.A(x[3]),   .B(pk_n2),  .Y(pk_t3));    // T3 = a ^ (b & T1)
  (* keep *) sky130_fd_sc_hd__xor2_1  pk_g4  (.A(x[0]),   .B(pk_t3),  .X(y[0]));     // y0 = d ^ T3
  (* keep *) sky130_fd_sc_hd__nand2_1 pk_g5  (.A(pk_t1),  .B(pk_t3),  .Y(pk_n4));    // !(T1 & T3)
  (* keep *) sky130_fd_sc_hd__xor2_1  pk_g6  (.A(pk_t1),  .B(y[0]),   .X(pk_t1b));   // T1' = T1 ^ y0
  (* keep *) sky130_fd_sc_hd__xnor2_1 pk_g7  (.A(pk_n4),  .B(x[2]),   .Y(pk_t2c));   // T2' = (T1 & T3) ^ b
  (* keep *) sky130_fd_sc_hd__nor2_1  pk_g8  (.A(x[0]),   .B(pk_t2c), .Y(pk_n5));    // !(d | T2')
  (* keep *) sky130_fd_sc_hd__xnor2_1 pk_g9  (.A(pk_t1b), .B(pk_n5),  .Y(y[1]));     // y1 = T1' ^ (d | T2')
  (* keep *) sky130_fd_sc_hd__xnor2_1 pk_g10 (.A(pk_t2c), .B(x[0]),   .Y(pk_t2d));   // T2'' = T2' ^ !d
  (* keep *) sky130_fd_sc_hd__xor2_1  pk_g11 (.A(y[1]),   .B(pk_t2d), .X(y[3]));     // y3 = y1 ^ T2''
  (* keep *) sky130_fd_sc_hd__nor2_1  pk_g12 (.A(pk_t2d), .B(pk_t1b), .Y(pk_n6));    // !(T2'' | T1')
  (* keep *) sky130_fd_sc_hd__xnor2_1 pk_g13 (.A(pk_t3),  .B(pk_n6),  .Y(y[2]));     // y2 = T3 ^ (T2'' | T1')
endmodule

// ---------------------------------------------------------------------------------------------------------------
// sp_target - side-channel target of the key-recovery experiment (v7, ARCHITECTURE.md section 19).
//   R <= {S(din[7:4] ^ KEY[7:4]), S(din[3:0] ^ KEY[3:0])} on every rising clk edge while en = 1 (S = PRESENT S-box);
//   while en = 0 the clock of R is gated off, so R holds and nothing in the target switches.  R is 8 reset-type flops
//   (cleared by rstn).  KEY is the secret constant of src/sp_secret.vh (never printed by any test or script).
//   The module has NO output port: R, the S-box nets and the amplifier wires reach nothing but the target's own cells
//   and the dummy loads, so no function of R can appear on a pin or in the read multiplexer (the structure signature
//   checks the loads of every target net in the laid-out netlist; test_target_no_leak checks the pins).
//   Leak amplifier (amp = 1): each R bit also drives an and2_4 (R & amp) into a long dummy wire ending in an inv_2
//   whose output goes nowhere (inv_2: the area of an inv_1 with twice its input capacitance and gate area, which
//   halves the long wire's antenna ratio); the wire length comes from the steered placement (src/config.json).
//   amp = 0: the and2_4 outputs stay 0, so only R itself and the and2_4 input pins switch (plain leakage).
//   Cells: the clock gate u_icg (sp_icg), the reset buffer u_rb, the amplifier-enable buffer u_ae; the key stage
//   g_k[i].u_kx (xor2_1, B tied to pk_one or pk_zero of the target's own conb_1 by the key bit: the same cells for
//   every key, so no cell count depends on it); the two S-boxes g_s[n].u_sb (sp_sbox); per bit g_r[i]: pk_r
//   (dfrtp_1, R bit i), pk_ad (and2_4) and pk_al (inv_2, dummy load).  All target nets except the gated clock and the
//   inputs are protected (pk_): the flow may neither buffer nor resize them.
// Behavioural (SP_BEHAV): the same function from a table, the clock gate's behavioural model and aw = R & amp.
// ---------------------------------------------------------------------------------------------------------------
module sp_target #(
    parameter [7:0] KEY = 8'h00
) (
    input  wire       clk,
    input  wire       rstn,    // asynchronous reset of R, active low
    input  wire       en,      // target enable (the core forces it off in reset and while the chain shifts)
    input  wire       amp,     // leak amplifier enable
    input  wire [7:0] din      // = ui_in
);
  wire gclk;
  sp_icg u_icg (.clk(clk), .gate(en), .gclk(gclk));
`ifdef SP_BEHAV
  function [3:0] sbox(input [3:0] v);
    case (v)
      4'h0: sbox = 4'hC;  4'h1: sbox = 4'h5;  4'h2: sbox = 4'h6;  4'h3: sbox = 4'hB;
      4'h4: sbox = 4'h9;  4'h5: sbox = 4'h0;  4'h6: sbox = 4'hA;  4'h7: sbox = 4'hD;
      4'h8: sbox = 4'h3;  4'h9: sbox = 4'hE;  4'hA: sbox = 4'hF;  4'hB: sbox = 4'h8;
      4'hC: sbox = 4'h4;  4'hD: sbox = 4'h7;  4'hE: sbox = 4'h1;  default: sbox = 4'h2;
    endcase
  endfunction
  reg  [7:0] r;
  always @(posedge gclk or negedge rstn) begin
    if (!rstn) r <= 8'd0;
    else r <= {sbox(din[7:4] ^ KEY[7:4]), sbox(din[3:0] ^ KEY[3:0])};
  end
  wire [7:0] aw = r & {8{amp}};   // the amplifier wires
`else
  wire pk_rb, pk_ae, pk_one, pk_zero;
  wire [7:0] pk_x, pk_d, pk_q, pk_aw;
  (* keep *) sky130_fd_sc_hd__buf_1  u_rb   (.A(rstn), .X(pk_rb));
  (* keep *) sky130_fd_sc_hd__buf_2  u_ae   (.A(amp), .X(pk_ae));
  (* keep *) sky130_fd_sc_hd__conb_1 pk_tie (.HI(pk_one), .LO(pk_zero));
  genvar i;
  generate
    for (i = 0; i < 8; i = i + 1) begin : g_k
      // both branches have the same instance path (g_k[i].g_t.u_kx): no instance name depends on the key
      if (KEY[i]) begin : g_t
        (* keep *) sky130_fd_sc_hd__xor2_1 u_kx (.A(din[i]), .B(pk_one), .X(pk_x[i]));
      end else begin : g_t
        (* keep *) sky130_fd_sc_hd__xor2_1 u_kx (.A(din[i]), .B(pk_zero), .X(pk_x[i]));
      end
    end
    for (i = 0; i < 2; i = i + 1) begin : g_s
      sp_sbox u_sb (.x(pk_x[4*i+:4]), .y(pk_d[4*i+:4]));
    end
    for (i = 0; i < 8; i = i + 1) begin : g_r
      (* keep *) sky130_fd_sc_hd__dfrtp_1 pk_r  (.CLK(gclk), .D(pk_d[i]), .RESET_B(pk_rb), .Q(pk_q[i]));
      (* keep *) sky130_fd_sc_hd__and2_4  pk_ad (.A(pk_q[i]), .B(pk_ae), .X(pk_aw[i]));
      (* keep *) sky130_fd_sc_hd__inv_2   pk_al (.A(pk_aw[i]), .Y());
    end
  endgenerate
`endif
endmodule

// ---------------------------------------------------------------------------------------------------------------
// sp_icg - clock gate of the configuration chain (and, v7, of the target's R): GCLK = CLK while GATE (latched while
// CLK is low) is 1.
// The cell is the library's integrated clock gate, so clock-tree synthesis and timing treat it as a clock gater.
// ---------------------------------------------------------------------------------------------------------------
module sp_icg (
    input  wire clk,
    input  wire gate,
    output wire gclk
);
`ifdef SP_BEHAV
  reg en_l;
  always @(clk or gate) if (!clk) en_l = gate;
  assign gclk = clk & en_l;
`else
  (* keep *) sky130_fd_sc_hd__dlclkp_1 u_icg (.CLK(clk), .GATE(gate), .GCLK(gclk));
`endif
endmodule
