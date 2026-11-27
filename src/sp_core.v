// sp_core.v - read-out, interface and block assembly of the sensor playbench (ARCHITECTURE.md sections 4, 6, 8).
// Register map: docs/REGISTERS.md.  Build phases (section 12) select which blocks exist: see sp_top parameters.
`timescale 1ns / 1ps
`default_nettype none

// ---------------------------------------------------------------------------------------------------------------
// sp_ripple - 24-bit ripple counter clocked by an oscillator.  The gate (any clock domain, or the pin) is taken
// into the oscillator's domain by two flops; bit 0 toggles on rising oscillator edges while the synchronised gate
// (or freerun) is 1, every further bit on the falling edge of the bit below.  clr: asynchronous clear (a pulse from
// a flop in the clk domain).
// ---------------------------------------------------------------------------------------------------------------
module sp_ripple #(
    parameter W = 24
) (
    input  wire         osc,
    input  wire         gate,
    input  wire         freerun,
    input  wire         clr,
    output wire [W-1:0] q
);
  reg s1, s2;
  always @(posedge osc or posedge clr) begin
    if (clr) begin
      s1 <= 1'b0;
      s2 <= 1'b0;
    end else begin
      s1 <= gate;
      s2 <= s1;
    end
  end
  reg [W-1:0] c;
  always @(posedge osc or posedge clr) begin
    if (clr) c[0] <= 1'b0;
    else if (s2 | freerun) c[0] <= ~c[0];
  end
  genvar i;
  generate
    for (i = 1; i < W; i = i + 1) begin : g_b
      always @(negedge c[i-1] or posedge clr) begin
        if (clr) c[i] <= 1'b0;
        else c[i] <= ~c[i];
      end
    end
  endgenerate
  assign q = c;
endmodule

// ---------------------------------------------------------------------------------------------------------------
// sp_ccnt - counter C: 24-bit synchronous counter of the board clock, and the self-ending gate.
//   start: gate_self rises at the next edge (the counter is cleared by clr in the same cycle);
//   gate_self falls at the edge at which C reaches 2^gbit, so a self-ending gate gives C = 2^gbit exactly.
// ---------------------------------------------------------------------------------------------------------------
module sp_ccnt (
    input  wire        clk,
    input  wire        rst,
    input  wire        clr,
    input  wire        start,
    input  wire        stop,
    input  wire        gsrc,       // 0: gate from the pin (synchronised), 1: self-ending gate
    input  wire        gpin_s,     // synchronised pin gate
    input  wire [4:0]  gbit,
    output reg         gate_self,
    output wire        gate_c,
    output reg  [23:0] c
);
  wire [4:0]  gb   = (gbit > 5'd23) ? 5'd23 : gbit;
  wire [23:0] cmax = (24'd1 << gb) - 24'd1;
  assign gate_c = gsrc ? gate_self : gpin_s;
  always @(posedge clk) begin
    if (rst) gate_self <= 1'b0;
    else if (start) gate_self <= 1'b1;
    else if (stop) gate_self <= 1'b0;
    else if (gate_self && c == cmax) gate_self <= 1'b0;
    if (rst || clr) c <= 24'd0;
    else if (gate_c) c <= c + 24'd1;
  end
endmodule

// ---------------------------------------------------------------------------------------------------------------
// sp_omux - oscillator multiplexer: one of 32 sources onto counter A's and counter B's clock.
// ---------------------------------------------------------------------------------------------------------------
module sp_omux #(
    parameter [31:0] MASK = 32'hFFFF_FFFF   // present sources
) (
    input  wire [31:0] src_i,
    input  wire [4:0]  sel_a,
    input  wire [4:0]  sel_b,
    output wire        osc_a,
    output wire        osc_b
);
  wire [31:0] src = src_i & MASK;
  assign osc_a = src[sel_a];
  assign osc_b = src[sel_b];
endmodule

// ---------------------------------------------------------------------------------------------------------------
// sp_smux - scan multiplexer: one of 256 node / latch bits.
// ---------------------------------------------------------------------------------------------------------------
module sp_smux #(
    parameter [255:0] MASK = {256{1'b1}}   // present sources (absent ones are constant 0 inside this module)
) (
    input  wire [255:0] src,
    input  wire [7:0]   addr,
    output wire         bit_o
);
  wire [255:0] s = src & MASK;
  assign bit_o = s[addr];
endmodule

// ---------------------------------------------------------------------------------------------------------------
// sp_tstamp - flip time-stamp: the selected scan bit is synchronised (two flops); once armed, the first change of
// it captures counter C and sets flipped.
// ---------------------------------------------------------------------------------------------------------------
module sp_tstamp (
    input  wire        clk,
    input  wire        rst,
    input  wire        bit_i,
    input  wire        arm,
    input  wire        clrflag,
    input  wire [23:0] c,
    output wire        bit_s,
    output reg         armed,
    output reg         flipped,
    output reg  [23:0] ts
);
  reg s1, s2, s3;
  always @(posedge clk) begin
    s1 <= bit_i;
    s2 <= s1;
    s3 <= s2;
    if (rst) begin
      armed   <= 1'b0;
      flipped <= 1'b0;
      ts      <= 24'd0;
    end else if (arm) begin
      armed   <= 1'b1;
      flipped <= 1'b0;
    end else begin
      if (clrflag) flipped <= 1'b0;
      if (armed && (s2 != s3)) begin
        ts      <= c;
        flipped <= 1'b1;
        armed   <= 1'b0;
      end
    end
  end
  assign bit_s = s2;
endmodule

// ---------------------------------------------------------------------------------------------------------------
// sp_wdog - heater watchdog: counts board-clock cycles since the last write strobe; hit = bit (8 + cfg) set
// (2^8 to 2^23 cycles).  The counter stops at the hit.
// ---------------------------------------------------------------------------------------------------------------
module sp_wdog (
    input  wire       clk,
    input  wire       rst,
    input  wire       kick,
    input  wire [3:0] cfg,
    output wire       hit
);
  reg [23:0] w;
  assign hit = w[5'd8 + {1'b0, cfg}];
  always @(posedge clk) begin
    if (rst || kick) w <= 24'd0;
    else if (!hit) w <= w + 24'd1;
  end
endmodule

// ---------------------------------------------------------------------------------------------------------------
// Block wrappers (one module per area-table row).
// ---------------------------------------------------------------------------------------------------------------
module sp_ringset #(
    parameter NR = 4,
    parameter [16*4-1:0] TYPES = 0,
    parameter [16*5-1:0] LENS = 0,
    parameter [16*16-1:0] PERIODS = 0
) (
    input  wire [15:0] en,
    input  wire        byp,
    input  wire        bsrc,
    output wire [15:0] osc
);
  genvar r;
  generate
    for (r = 0; r < 16; r = r + 1) begin : g_r
      if (r < NR) begin : g_on
        sp_ring #(.TYPE(TYPES[r*4+:4]), .N(LENS[r*5+:5]), .PERIOD_PS(PERIODS[r*16+:16])) u_ring (
            .en(en[r]), .byp(byp), .bsrc(bsrc), .osc(osc[r]));
      end else begin : g_off
        assign osc[r] = 1'b0;
      end
    end
  endgenerate
endmodule

module sp_ageset #(
    parameter N = 14
) (
    input  wire [3:0] en,
    input  wire       byp,
    input  wire       bsrc,
    output wire [3:0] osc
);
  genvar r;
  generate
    for (r = 0; r < 4; r = r + 1) begin : g_r
      sp_ring #(.TYPE(0), .N(N), .PERIOD_PS(4000 + 10 * r)) u_ring (.en(en[r]), .byp(byp), .bsrc(bsrc), .osc(osc[r]));
    end
  endgenerate
endmodule

module sp_qheats #(
    parameter NU = 2
) (
    input wire [11:0] en
);
  genvar u;
  generate
    for (u = 0; u < NU; u = u + 1) begin : g_u
      sp_qheat u_qh (.en(en[u]));
    end
  endgenerate
  wire _unused = &{1'b0, en};
endmodule

module sp_nheats #(
    parameter NU = 2
) (
    input wire [7:0] en
);
  genvar u;
  generate
    for (u = 0; u < NU; u = u + 1) begin : g_u
      sp_nheat u_nh (.en(en[u]));
    end
  endgenerate
  wire _unused = &{1'b0, en};
endmodule

// leaky nodes: 4 variants x NPV nodes; q[16*v + k] = node k of variant v
module sp_leakarr #(
    parameter NPV = 2,
    parameter DECAY_NS = 0
) (
    input  wire [3:0]  we,
    input  wire        val,
    input  wire        flip,    // 0: after the write hold the writer's data at the value, 1: set it opposite
    input  wire        aggr,
    output wire [63:0] q
);
  genvar v;
  generate
    for (v = 0; v < 4; v = v + 1) begin : g_v
      wire [NPV-1:0] qv;
      sp_leak #(.VAR(v), .N(NPV), .DECAY_NS((DECAY_NS == 0) ? 0 : DECAY_NS + 100 * v)) u_lk (
          .we(we[v]), .dat(val ^ (~we[v] & flip)), .aggr(aggr), .q(qv));
      if (NPV < 16) begin : g_pad
        assign q[16*v+:16] = {{(16 - NPV){1'b0}}, qv};
      end else begin : g_full
        assign q[16*v+:16] = qv;
      end
    end
  endgenerate
endmodule

module sp_latarr #(
    parameter NS = 48,
    parameter NO = 16
) (
    input  wire [3:0]  ctl,     // [1:0] sn, rn of the static cells; [3:2] of the oscillating cells
    output wire [63:0] q
);
  wire [NS-1:0] qs;
  wire [NO-1:0] qo;
  sp_latch #(.N(NS), .OSC(0), .BIAS(500)) u_st (.sn(ctl[0]), .rn(ctl[1]), .q(qs));
  sp_latch #(.N(NO), .OSC(1), .BIAS(500)) u_os (.sn(ctl[2]), .rn(ctl[3]), .q(qo));
  assign q = {qo, qs};
endmodule

// ---------------------------------------------------------------------------------------------------------------
// sp_core
// ---------------------------------------------------------------------------------------------------------------
module sp_core #(
    parameter PHASE   = 1,
    // blocks (defaults from the phase; each can be overridden)
    parameter NR      = (PHASE >= 2) ? 16 : 4,     // rings of the oscillator set
    parameter EN_AGE  = (PHASE >= 2) ? 1 : 0,      // ageing pairs (4 rings)
    parameter EN_DL   = (PHASE >= 2) ? 1 : 0,      // delay-line sampler
    parameter NQH     = (PHASE >= 2) ? 12 : 2,     // quiet heater units
    parameter NNH     = (PHASE >= 2) ? 8 : 2,      // noisy heater units
    parameter NLEAK   = (PHASE >= 3) ? 16 : 2,     // leaky nodes per variant (4 variants)
    parameter EN_LAT  = (PHASE >= 3) ? 1 : 0,      // latch arrays
    parameter EN_LCMP = 0,                         // leakage comparator: removed in architecture v2 (kept off)
    parameter EN_LW   = (PHASE >= 3) ? 1 : 0,      // long-wire pair
    parameter EN_CH   = (PHASE >= 4) ? 1 : 0,      // chaotic networks
    parameter EN_ODD  = (PHASE >= 4) ? 1 : 0,      // oddities
    // structure sizes (placeholders until the circuit-simulation study reports)
    parameter AGE_N   = 28,                        // stages of an ageing ring (inv_1, after the head)
    parameter LEAK_DECAY_NS = 0,                   // behavioural model only
    parameter LCMP_DECAY_NS = 0,                   // behavioural model only
    // ring set (architecture v2, section 7 and 13: about 0.65 x the 250 MHz stage counts, for 350-400 MHz typical):
    // type, stages after the head (the head mux2i_1 is the enable gate and one inversion: inverting types use an
    // even count, so the loop has an odd number of inversions), behavioural period (ps); ring r in bits [r*w +: w]
    //   0 ref A (inv_1 28), 1 ref B (inv_1 28), 2 nand4 tied (10), 3 self-timed (8), 4 nand2 tied (20),
    //   5 nor2 tied (14), 6 nor4 tied (4), 7 dlygate4sd3 (3), 8 clkdlybuf4s50 (3), 9 einvp (16), 10 xor2 (8),
    //   11 long-wire inv (6), 12 starved nand4 one input (10), 13 starved nor4 one input (4), 14 inv_1 (28), 15 spare inv_1 (20)
    // Thermometer pair: inverter ring (0, or 14) with the nand4 ring 2; supply pair: nand4 ring 2 with nor4 ring 6.
    parameter [16*4-1:0]  RTYPES = {4'd0, 4'd0, 4'd11, 4'd10, 4'd0, 4'd8, 4'd7, 4'd6, 4'd5, 4'd4, 4'd2, 4'd1,
                                    4'd9, 4'd3, 4'd0, 4'd0},
    parameter [16*5-1:0]  RLENS  = {5'd20, 5'd28, 5'd4, 5'd10, 5'd6, 5'd8, 5'd16, 5'd3, 5'd3, 5'd4, 5'd14, 5'd20,
                                    5'd8, 5'd10, 5'd28, 5'd28},
    parameter [16*16-1:0] RPER   = {16'd2500, 16'd3300, 16'd9000, 16'd8000, 16'd2600, 16'd4500, 16'd4100,
                                    16'd7000, 16'd6000, 16'd5500, 16'd4800, 16'd4200, 16'd3800, 16'd5000,
                                    16'd4010, 16'd4000}
) (
    input  wire [7:0] ui_in,
    output wire [7:0] uo_out,
    input  wire [7:0] uio_in,
    output wire [7:0] uio_out,
    output wire [7:0] uio_oe,
    input  wire       clk,
    input  wire       rst_n
);
  localparam [7:0] ID      = 8'h53;
  localparam [7:0] VERSION = 8'h10 | PHASE;
  localparam [15:0] RMASK  = (NR >= 16) ? 16'hFFFF : ((16'd1 << NR) - 16'd1);
  localparam [11:0] QMASK  = (NQH >= 12) ? 12'hFFF : ((12'd1 << NQH) - 12'd1);
  localparam [7:0]  NMASK  = (NNH >= 8) ? 8'hFF : ((8'd1 << NNH) - 8'd1);

  wire rst = ~rst_n;

  // ------------------------------------------------------------------ byte interface
  reg [2:0] ws, as;   // write strobe and advance strobe: two synchronising flops and one for the edge
  always @(posedge clk) begin
    if (rst) begin
      ws <= 3'd0;
      as <= 3'd0;
    end else begin
      ws <= {ws[1:0], uio_in[0]};
      as <= {as[1:0], uio_in[2]};
    end
  end
  wire       wr_ev  = ws[1] & ~ws[2];
  wire       adv_ev = as[1] & ~as[2];
  wire       is_adr = uio_in[1];
  wire [7:0] d      = ui_in;
  reg  [7:0] ptr;
  wire       wr     = wr_ev & ~is_adr;
  always @(posedge clk) begin
    if (rst) ptr <= 8'd0;
    else if (wr_ev & is_adr) ptr <= d;
    else if (wr | adv_ev) ptr <= ptr + 8'd1;
  end

  // ------------------------------------------------------------------ configuration registers
  reg [3:0]  ctrl;      // 02: [0] GSRC, [1] STREAM, [2] FREERUN, [3] BYP
  reg [4:0]  gbit;      // 04
  reg [4:0]  sel_a;     // 05
  reg [4:0]  sel_b;     // 06
  reg [7:0]  divsel;    // 07: [3:0] A, [7:4] B
  reg [7:0]  scan;      // 08
  reg [3:0]  wdcfg;     // 0B
  reg [15:0] ring_en;   // 0C, 0D
  reg [3:0]  age_en;    // 0E
  reg [11:0] qheat;     // 0F, 10
  reg [7:0]  nheat;     // 11
  reg [6:0]  leak;      // 12: [3:0] write enables per variant, [4] value, [5] aggressor toggling, [6] FLIP
  reg [3:0]  latctl;    // 13
  reg [6:0]  lc_pull;   // 14
  reg [1:0]  lc_ctl;    // 15: [0] write enable, [1] value
  reg [2:0]  lwire;     // 16: [0] victim ring enable, [2:1] aggressor mode
  reg [7:0]  dlcfg;     // 17: [4:0] trip tap, [6:5] window, [7] launch enable
  reg [1:0]  dlcfg2;    // 1B: [0] pre-delay tap 24 (else 18), [1] capture on the falling edge
  reg [1:0]  chaos;     // 18
  reg [6:0]  odd;       // 19
  reg [7:0]  scratch;   // 1A

  // commands (03, write-only)
  reg clr_q, start_q, stop_q, arm_q, clrf_q;
  wire wd_hit;
  reg  wd_trip;

  always @(posedge clk) begin
    if (rst) begin
      ctrl <= 4'd0; gbit <= 5'd0; sel_a <= 5'd0; sel_b <= 5'd0; divsel <= 8'd0; scan <= 8'd0; wdcfg <= 4'd0;
      ring_en <= 16'd0; age_en <= 4'd0; qheat <= 12'd0; nheat <= 8'd0; leak <= 7'd0;
      latctl <= EN_LAT ? 4'hF : 4'h0;
      lc_pull <= 7'd0; lc_ctl <= 2'd0; lwire <= 3'd0; dlcfg <= 8'd0; dlcfg2 <= 2'd0; chaos <= 2'd0; odd <= 7'd0;
      scratch <= 8'd0;
      clr_q <= 1'b0; start_q <= 1'b0; stop_q <= 1'b0; arm_q <= 1'b0; clrf_q <= 1'b0;
      wd_trip <= 1'b0;
    end else begin
      clr_q   <= wr && ptr == 8'h03 && (d[0] | d[1]);
      start_q <= wr && ptr == 8'h03 && d[1];
      stop_q  <= wr && ptr == 8'h03 && d[2];
      arm_q   <= wr && ptr == 8'h03 && d[3];
      clrf_q  <= wr && ptr == 8'h03 && d[4];
      if (wr) begin
        case (ptr)
          8'h02: ctrl    <= d[3:0];
          8'h04: gbit    <= d[4:0];
          8'h05: sel_a   <= d[4:0];
          8'h06: sel_b   <= d[4:0];
          8'h07: divsel  <= d;
          8'h08: scan    <= d;
          8'h0B: wdcfg   <= d[3:0];
          8'h0C: ring_en[7:0]  <= d & RMASK[7:0];
          8'h0D: ring_en[15:8] <= d & RMASK[15:8];
          8'h0E: age_en  <= EN_AGE ? d[3:0] : 4'd0;
          8'h12: leak    <= d[6:0];
          8'h13: latctl  <= EN_LAT ? d[3:0] : 4'd0;
          8'h14: lc_pull <= EN_LCMP ? d[6:0] : 7'd0;
          8'h15: lc_ctl  <= EN_LCMP ? d[1:0] : 2'd0;
          8'h16: lwire   <= EN_LW ? d[2:0] : 3'd0;
          8'h17: dlcfg   <= EN_DL ? d : 8'd0;
          8'h1B: dlcfg2  <= EN_DL ? d[1:0] : 2'd0;
          8'h18: chaos   <= EN_CH ? d[1:0] : 2'd0;
          8'h19: odd     <= EN_ODD ? d[6:0] : 7'd0;
          8'h1A: scratch <= d;
          default: ;
        endcase
      end
      // heaters: a write wins over the watchdog (the write also restarts it)
      if (wr && ptr == 8'h0F) qheat[7:0] <= d & QMASK[7:0];
      else if (wr && ptr == 8'h10) qheat[11:8] <= d[3:0] & QMASK[11:8];
      else if (wd_hit) qheat <= 12'd0;
      if (wr && ptr == 8'h11) nheat <= d & NMASK;
      else if (wd_hit) nheat <= 8'd0;
      if (clrf_q) wd_trip <= 1'b0;
      else if (wd_hit && ((|qheat) || (|nheat))) wd_trip <= 1'b1;
    end
  end

  wire gsrc    = ctrl[0];
  wire stream  = ctrl[1];
  wire freerun = ctrl[2];
  wire byp     = ctrl[3];
  reg  tog, bsrc;    // clk/2 toggles (aggressors; ring bypass source), defined below

  sp_wdog u_wdog (.clk(clk), .rst(rst), .kick(wr_ev), .cfg(wdcfg), .hit(wd_hit));

  // ------------------------------------------------------------------ gate and counters
  reg gp1, gp2;
  always @(posedge clk) begin
    gp1 <= uio_in[3];
    gp2 <= gp1;
  end
  wire        gate_self, gate_c;
  wire [23:0] cnt_c;
  sp_ccnt u_cntc (.clk(clk), .rst(rst), .clr(clr_q), .start(start_q), .stop(stop_q), .gsrc(gsrc), .gpin_s(gp2),
                  .gbit(gbit), .gate_self(gate_self), .gate_c(gate_c), .c(cnt_c));
  wire gate_raw = gsrc ? gate_self : uio_in[3];
  reg  rst_q;
  always @(posedge clk) rst_q <= rst;
  wire clr_ab = clr_q | rst_q;

  // oscillator sources (fixed slots, absent blocks read 0):
  //   0: 0, 1: !bsrc (test input: board clock / 2 from a flop on the falling edge; the clock net itself made STA and
  //   CTS treat counters A and B as clk-domain flops: clock trees on osc_a/osc_b and 1,400 um2 of hold buffers in the
  //   first skeleton build), 2-17: ring set, 18-21: ageing rings, 22: long-wire victim, 23-24: coupled pair,
  //   25-26: chaotic networks, 27-31: 0
  wire [15:0] osc_r;
  wire [3:0]  osc_age;
  wire        osc_lw, osc_x, osc_y, osc_ch0, osc_ch1;
  wire [31:0] osc_src = {5'd0, osc_ch1, osc_ch0, osc_y, osc_x, osc_lw, osc_age, osc_r, ~bsrc, 1'b0};
  wire        osc_a, osc_b;
  localparam [31:0] OMASK = {5'd0, {2{EN_CH != 0}}, {2{EN_ODD != 0}}, EN_LW != 0, {4{EN_AGE != 0}}, RMASK, 2'b10};
  sp_omux #(.MASK(OMASK)) u_omux (.src_i(osc_src), .sel_a(sel_a), .sel_b(sel_b), .osc_a(osc_a), .osc_b(osc_b));

  wire [23:0] cnt_a, cnt_b;
  sp_ripple u_cnta (.osc(osc_a), .gate(gate_raw), .freerun(freerun), .clr(clr_ab), .q(cnt_a));
  sp_ripple u_cntb (.osc(osc_b), .gate(gate_raw), .freerun(freerun), .clr(clr_ab), .q(cnt_b));

  // divided raw outputs: bit 3 + min(sel, 8) of A and B (divide by 16 to 4096)
  wire [3:0] dva = (divsel[3:0] > 4'd8) ? 4'd8 : divsel[3:0];
  wire [3:0] dvb = (divsel[7:4] > 4'd8) ? 4'd8 : divsel[7:4];
  wire       div_a = cnt_a[4'd3 + dva];
  wire       div_b = cnt_b[4'd3 + dvb];

  // gate-closed / data-ready: gate low (as seen in the clk domain) for 4 cycles
  reg [3:0] dr;
  always @(posedge clk) begin
    if (rst) dr <= 4'd0;
    else dr <= {dr[2:0], ~(gate_c | (gsrc ? 1'b0 : gp1))};
  end
  wire ready = &dr;

  // ------------------------------------------------------------------ structures
  sp_ringset #(.NR(NR), .TYPES(RTYPES), .LENS(RLENS), .PERIODS(RPER)) u_rings (
      .en(ring_en), .byp(byp), .bsrc(bsrc), .osc(osc_r));

  generate
    if (EN_AGE) begin : g_age
      sp_ageset #(.N(AGE_N)) u_age (.en(age_en), .byp(byp), .bsrc(bsrc), .osc(osc_age));
    end else begin : g_noage
      assign osc_age = 4'd0;
    end
  endgenerate

  if (NQH > 0) begin : g_qh
    sp_qheats #(.NU(NQH)) u_qheat (.en(qheat));
  end
  if (NNH > 0) begin : g_nh
    sp_nheats #(.NU(NNH)) u_nheat (.en(nheat & {8{~byp}}));  // BYP stops every free-running loop
  end

  // toggle at clk/2 for aggressors, and a second one on the falling edge as the ring bypass source (the clock
  // net itself must not enter the rings: CTS failed on that)
  always @(posedge clk) tog <= rst ? 1'b0 : ~tog;
  always @(negedge clk) bsrc <= rst ? 1'b0 : ~bsrc;

  wire [63:0] leak_q;
  sp_leakarr #(.NPV(NLEAK), .DECAY_NS(LEAK_DECAY_NS)) u_leak (
      .we(leak[3:0]), .val(leak[4]), .flip(leak[6]), .aggr(leak[5] & tog), .q(leak_q));

  wire [63:0] lat_q;
  generate
    if (EN_LAT) begin : g_lat
      sp_latarr u_lat (.ctl(latctl), .q(lat_q));
    end else begin : g_nolat
      assign lat_q = 64'd0;
    end
  endgenerate

  wire lc_q;
  generate
    if (EN_LCMP) begin : g_lc
      sp_lcmp #(.DECAY_NS(LCMP_DECAY_NS)) u_lcmp (.we(lc_ctl[0]), .val(lc_ctl[1]), .pull(lc_pull), .q(lc_q));
    end else begin : g_nolc
      assign lc_q = 1'b0;
    end
    if (EN_LW) begin : g_lw
      sp_lwire u_lwire (.en(lwire[0]), .byp(byp), .bsrc(bsrc), .mode(lwire[2:1]), .tog(tog), .osc(osc_lw));
    end else begin : g_nolw
      assign osc_lw = 1'b0;
    end
    if (EN_CH) begin : g_ch
      sp_chaos #(.SEED(1)) u_chaos0 (.en(chaos[0] & ~byp), .osc(osc_ch0));
      sp_chaos #(.SEED(2)) u_chaos1 (.en(chaos[1] & ~byp), .osc(osc_ch1));
    end else begin : g_noch
      assign osc_ch0 = 1'b0;
      assign osc_ch1 = 1'b0;
    end
  endgenerate

  wire fight_q, thr_q;
  generate
    if (EN_ODD) begin : g_odd
      sp_odd u_odd (.fen(odd[0]), .fa(odd[1]), .fb(odd[2]), .ten(odd[3] & ~byp), .xen(odd[4]), .yen(odd[5]), .ce(odd[6]),
                    .byp(byp), .bsrc(bsrc), .fight_q(fight_q), .thr_q(thr_q), .oscx(osc_x), .oscy(osc_y));
    end else begin : g_noodd
      assign fight_q = 1'b0;
      assign thr_q   = 1'b0;
      assign osc_x   = 1'b0;
      assign osc_y   = 1'b0;
    end
  endgenerate

  wire [31:0] dl_code;
  wire        glitch;
  generate
    if (EN_DL) begin : g_dl
      sp_dline u_dl (.clk(clk), .rst(rst), .en(dlcfg[7]), .sel24(dlcfg2[0]), .fall(dlcfg2[1]), .trip(dlcfg[4:0]), .clrflag(clrf_q), .code(dl_code),
                     .glitch(glitch));
    end else begin : g_nodl
      assign dl_code = 32'hFFFF_FFFF;
      assign glitch  = 1'b0;
    end
  endgenerate
  wire [7:0] dl_win = dl_code[{dlcfg[6:5], 3'b000}+:8];

  // ------------------------------------------------------------------ scan read and time-stamp
  //   00-3F leaky nodes (16 per variant), 40-6F static latches, 70-7F oscillating latches,
  //   80 leakage comparator, 81 fighting-driver net, 82 threshold-biased inverter, others 0
  wire [255:0] scan_src = {125'd0, thr_q, fight_q, lc_q, lat_q, leak_q};
  wire         scan_raw;
  localparam [15:0]  LVMASK = (NLEAK >= 16) ? 16'hFFFF : ((16'd1 << NLEAK) - 16'd1);
  localparam [255:0] SMASK  = {125'd0, {2{EN_ODD != 0}}, EN_LCMP != 0, {64{EN_LAT != 0}}, {4{LVMASK}}};
  sp_smux #(.MASK(SMASK)) u_smux (.src(scan_src), .addr(scan), .bit_o(scan_raw));

  wire        scan_s, armed, flipped;
  wire [23:0] ts;
  sp_tstamp u_ts (.clk(clk), .rst(rst), .bit_i(scan_raw), .arm(arm_q), .clrflag(clrf_q), .c(cnt_c), .bit_s(scan_s),
                  .armed(armed), .flipped(flipped), .ts(ts));

  // ------------------------------------------------------------------ read multiplexer
  wire [7:0] caps = {1'b0, EN_ODD != 0, EN_CH != 0, EN_LW != 0, EN_LCMP != 0, EN_LAT != 0, EN_DL != 0, EN_AGE != 0};
  wire [7:0] status = {2'b00, wd_trip, glitch, armed, flipped, ready, gate_c};
  reg  [7:0] rd;
  always @(*) begin
    case (ptr)
      8'h00: rd = ID;
      8'h01: rd = VERSION;
      8'h02: rd = {4'd0, ctrl};
      8'h04: rd = {3'd0, gbit};
      8'h05: rd = {3'd0, sel_a};
      8'h06: rd = {3'd0, sel_b};
      8'h07: rd = divsel;
      8'h08: rd = scan;
      8'h09: rd = {7'd0, scan_s};
      8'h0A: rd = status;
      8'h0B: rd = {4'd0, wdcfg};
      8'h0C: rd = ring_en[7:0];
      8'h0D: rd = ring_en[15:8];
      8'h0E: rd = {4'd0, age_en};
      8'h0F: rd = qheat[7:0];
      8'h10: rd = {4'd0, qheat[11:8]};
      8'h11: rd = nheat;
      8'h12: rd = {1'd0, leak};
      8'h13: rd = {4'd0, latctl};
      8'h14: rd = {1'b0, lc_pull};
      8'h15: rd = {6'd0, lc_ctl};
      8'h16: rd = {5'd0, lwire};
      8'h17: rd = dlcfg;
      8'h18: rd = {6'd0, chaos};
      8'h19: rd = {1'b0, odd};
      8'h1A: rd = scratch;
      8'h1B: rd = {6'd0, dlcfg2};
      8'h20: rd = cnt_a[7:0];
      8'h21: rd = cnt_a[15:8];
      8'h22: rd = cnt_a[23:16];
      8'h23: rd = cnt_b[7:0];
      8'h24: rd = cnt_b[15:8];
      8'h25: rd = cnt_b[23:16];
      8'h26: rd = cnt_c[7:0];
      8'h27: rd = cnt_c[15:8];
      8'h28: rd = cnt_c[23:16];
      8'h29: rd = ts[7:0];
      8'h2A: rd = ts[15:8];
      8'h2B: rd = ts[23:16];
      8'h2C: rd = dl_code[7:0];
      8'h2D: rd = dl_code[15:8];
      8'h2E: rd = dl_code[23:16];
      8'h2F: rd = dl_code[31:24];
      8'h30: rd = caps;
      8'h31: rd = NR[7:0];
      8'h32: rd = NQH[7:0];
      8'h33: rd = NNH[7:0];
      8'h34: rd = NLEAK[7:0];
      default: rd = 8'd0;
    endcase
  end

  assign uo_out  = stream ? dl_win : rd;
  assign uio_out = {ready, scan_raw, div_b, div_a, 4'b0000};
  assign uio_oe  = 8'hF0;
  wire _unused_in = &{1'b0, uio_in[7:4]};
endmodule
