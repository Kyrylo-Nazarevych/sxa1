// sp_core.v - read-out and block assembly of the sensor playbench, architecture version 3 (ARCHITECTURE.md
// section 15 and 15a).  Pin and configuration-chain map: docs/REGISTERS.md.
// Build phases (section 15): 1 read-out + 4 rings + 2 quiet / 2 noisy heater units + 8 leaky nodes + beat flop;
// 2 all Class A; 3 + Class B; 4 + Class C (chaotic network, Galois ring, oddities, bit-statistics mode).
`timescale 1ns / 1ps
`default_nettype none

// ---------------------------------------------------------------------------------------------------------------
// sp_ripple - W-bit free-running ripple counter (section 15 rule 3).  The gate (any clock domain, or the pin) is
// taken into the counter's own clock domain by two flops; bit 0 toggles on rising edges of osc while the
// synchronised gate is 1; bit i is clocked by the inverted bit i-1 (one flop and one inverter per bit; the inverter
// is both the toggle input of its own bit and the clock of the next).  The host reads the counter before and after
// a gate and takes the difference modulo 2^W.
// Reset (added for submission): every flop of the counter, the two gate synchronisers included, is a reset-type
// flop cleared asynchronously while rst = 1, so the counter starts at 0 after the pin reset (a gate-level
// simulation with flops starting unknown, and the silicon, then agree).  Asserting rst forces all bits to 0; a
// rising clock edge that this causes on bit i (bit i-1 falling) is ignored because bit i is held in reset too.
// ---------------------------------------------------------------------------------------------------------------
module sp_ripple #(
    parameter W = 16
) (
    input  wire         osc,
    input  wire         rst,    // asynchronous, active high
    input  wire         gate,
    output wire         gs,     // the synchronised gate
    output wire [W-1:0] q
);
  reg s1, s2;
  reg [W-1:0] c;
  always @(posedge osc or posedge rst) begin
    if (rst) begin
      s1 <= 1'b0;
      s2 <= 1'b0;
    end else begin
      s1 <= gate;
      s2 <= s1;
    end
  end
  wire [W-1:0] nc = ~c;
  always @(posedge osc or posedge rst) begin
    if (rst) c[0] <= 1'b0;
    else if (s2) c[0] <= nc[0];
  end
  genvar i;
  generate
    for (i = 1; i < W; i = i + 1) begin : g_b
      always @(posedge nc[i-1] or posedge rst) begin
        if (rst) c[i] <= 1'b0;
        else c[i] <= nc[i];
      end
    end
  endgenerate
  assign q = c;
  assign gs = s2;
endmodule

// ---------------------------------------------------------------------------------------------------------------
// sp_chain - configuration shift chain (section 15 rule 2): CL plain flops, no shadow, no decode.  Shifts on the
// board clock while shift = 1 (clock gated by the library's integrated clock gate, so the flops need no hold
// multiplexer).  Reset: while rst = 1 the gate is open and zeros are shifted in, so a reset held for at least CL
// clock cycles clears the whole chain (everything off).  q[0] is next to the data input; dout = q[CL-1].
// ---------------------------------------------------------------------------------------------------------------
// Review fix: the flops in ARST (enables of everything that draws steady or large current) are reset-type flops
// cleared asynchronously while rst = 1, so they are 0 even with no clock at power-up or after a reset shorter than
// CL clocks; the others are cleared by shifting as before.
module sp_chain #(
    parameter CL = 63,
    parameter [CL-1:0] ARST = {CL{1'b0}}
) (
    input  wire          clk,
    input  wire          rst,
    input  wire          shift,
    input  wire          din,
    output wire [CL-1:0] q,
    output wire          dout
);
  wire gclk;
  sp_icg u_icg (.clk(clk), .gate(shift | rst), .gclk(gclk));
  reg [CL-1:0] r;
  wire [CL-1:0] nx = {r[CL-2:0], din & ~rst};
  genvar i;
  generate
    for (i = 0; i < CL; i = i + 1) begin : g_b
      if (ARST[i]) begin : g_ar
        always @(posedge gclk or posedge rst) begin
          if (rst) r[i] <= 1'b0;
          else r[i] <= nx[i];
        end
      end else begin : g_pl
        always @(posedge gclk) r[i] <= nx[i];
      end
    end
  endgenerate
  assign q = r;
  assign dout = r[CL-1];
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
// sp_rdmux - the one shared read multiplexer (counters, identity, status, delay-line taps, every leaky node, latch
// and oddity bit): byte addr of 32 onto uo_out, and bit bsel of that byte for the raw pin.
// ---------------------------------------------------------------------------------------------------------------
module sp_rdmux #(
    parameter [255:0] MASK = {256{1'b1}}
) (
    input  wire [255:0] src_i,
    input  wire [4:0]   addr,
    input  wire [2:0]   bsel,
    output wire [7:0]   byte_o,
    output wire         bit_o
);
  wire [255:0] src = src_i & MASK;
  assign byte_o = src[{addr, 3'b000} +: 8];
  assign bit_o  = byte_o[bsel];
endmodule

// ---------------------------------------------------------------------------------------------------------------
// sp_beat - beat flop (section 15 rule 6): samples d (channel-A source) on rising edges of c (channel-B source).
// A second flop retimes it to the board clock for the raw pin and the status byte, so the pin never toggles faster
// than clk / 2 whatever the two rings do.  All three flops are cleared asynchronously by rst (their clocks c may not
// run during reset), so the status byte and the raw pin read 0 after reset.
// ---------------------------------------------------------------------------------------------------------------
module sp_beat (
    input  wire clk,
    input  wire rst,    // asynchronous, active high
    input  wire d,
    input  wire c,
    output reg  q,
    output reg  qp,     // q one sample earlier (15a: the 0-to-1 transitions are q & !qp)
    output reg  qr      // q retimed to clk by two flops (review fix: one flop could go metastable on the pin)
);
  reg qr1;
  always @(posedge c or posedge rst) begin
    if (rst) begin
      q  <= 1'b0;
      qp <= 1'b0;
    end else begin
      q  <= d;
      qp <= q;
    end
  end
  always @(posedge clk or posedge rst) begin
    if (rst) begin
      qr1 <= 1'b0;
      qr  <= 1'b0;
    end else begin
      qr1 <= q;
      qr  <= qr1;
    end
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
  wire _unused = &{1'b0, en};
endmodule

module sp_ageset #(
    parameter N = 18
) (
    input  wire [3:0] en,
    input  wire       byp,
    input  wire       bsrc,
    output wire [3:0] osc
);
  genvar r;
  generate
    for (r = 0; r < 4; r = r + 1) begin : g_r
      sp_ring #(.TYPE(0), .N(N), .PERIOD_PS(4600 + 10 * r)) u_ring (.en(en[r]), .byp(byp), .bsrc(bsrc), .osc(osc[r]));
    end
  endgenerate
endmodule

// heaters: unit u is enabled by group u / 4 (quiet: 3 groups of 4 = near / mid / far; noisy: 2 groups of 4)
module sp_qheats #(
    parameter NU = 2
) (
    input wire [2:0] grp
);
  genvar u;
  generate
    for (u = 0; u < NU; u = u + 1) begin : g_u
      sp_qheat u_qh (.en(grp[u / 4]));
    end
  endgenerate
  wire _unused = &{1'b0, grp};
endmodule

module sp_nheats #(
    parameter NU = 2
) (
    input wire [1:0] grp
);
  genvar u;
  generate
    for (u = 0; u < NU; u = u + 1) begin : g_u
      sp_nheat u_nh (.en(grp[u / 4]));
    end
  endgenerate
  wire _unused = &{1'b0, grp};
endmodule

// leaky nodes: 4 variants x NPV nodes, all written together by the write pin; q[12*v + k] = node k of variant v
// Review fix: with FLIP = 1 the writers' data changes only when the write-enable, taken into the board-clock domain
// by two flops (we_s), has also fallen, i.e. one to two clocks after the write ends, so the data never changes while
// a writer may still be on.  With the board clock stopped the data does not flip until the clock runs again.
module sp_leakarr #(
    parameter NPV = 2,
    parameter DECAY_NS = 0
) (
    input  wire        clk,
    input  wire        rst,
    input  wire        we,
    input  wire        val,
    input  wire        flip,    // 0: after the write hold the writer's data at the value, 1: set it opposite
    input  wire        aggr,
    output wire [47:0] q
);
  reg we_1, we_s;
  always @(posedge clk or posedge rst) begin
    if (rst) begin
      we_1 <= 1'b0;
      we_s <= 1'b0;
    end else begin
      we_1 <= we;
      we_s <= we_1;
    end
  end
  wire dat = val ^ (flip & ~(we | we_s));
  genvar v;
  generate
    for (v = 0; v < 4; v = v + 1) begin : g_v
      wire [NPV-1:0] qv;
      sp_leak #(.VAR(v), .N(NPV), .DECAY_NS((DECAY_NS == 0) ? 0 : DECAY_NS + 100 * v)) u_lk (
          .we(we), .dat(dat), .aggr(aggr), .q(qv));
      if (NPV < 12) begin : g_pad
        assign q[12*v+:12] = {{(12 - NPV){1'b0}}, qv};
      end else begin : g_full
        assign q[12*v+:12] = qv;
      end
    end
  endgenerate
endmodule

module sp_latarr #(
    parameter NS = 32,
    parameter NO = 8
) (
    input  wire          rel,
    input  wire          fs,
    input  wire          fr,
    output wire [NS+NO-1:0] q
);
  wire [NS-1:0] qs;
  wire [NO-1:0] qo;
  sp_latch #(.N(NS), .OSC(0), .BIAS(500)) u_st (.rel(rel), .fs(fs), .fr(fr), .q(qs));
  sp_latch #(.N(NO), .OSC(1), .BIAS(500)) u_os (.rel(rel), .fs(fs), .fr(fr), .q(qo));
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
    parameter NLEAK   = (PHASE >= 3) ? 12 : 2,     // leaky nodes per variant (4 variants)
    parameter EN_LAT  = (PHASE >= 3) ? 1 : 0,      // latch arrays (32 static + 8 oscillating-release)
    parameter EN_LW   = (PHASE >= 3) ? 1 : 0,      // long-wire pair
    parameter EN_CH   = (PHASE >= 4) ? 1 : 0,      // chaotic network
    parameter EN_GARO = (PHASE >= 4) ? 1 : 0,      // Galois ring oscillator (15a)
    parameter EN_ODD  = (PHASE >= 4) ? 1 : 0,      // oddities
    parameter EN_STAT = (PHASE >= 4) ? 1 : 0,      // bit-statistics mode of the beat flop (15a)
    // structures that put two enabled drivers on one net (quiet heaters, fighting drivers, coupling of the ring
    // pair): Yosys reports them as "multiple conflicting drivers", so the flow needs ERROR_ON_SYNTH_CHECKS = false.
    // 0 = fallback without them (define SP_NO_MULTIDRIVE); version byte bit 3 tells the host which build it has
    parameter EN_MD   = 1,
    parameter AGE_N   = 18,                        // stages of an ageing ring (inv_1, after the head)
    parameter LEAK_DECAY_NS = 0,                   // behavioural model only
    // ring set (architecture v2 lengths, unchanged): type, stages after the head, behavioural period (ps)
    //   0 ref A (inv_1 28), 1 ref B (inv_1 28), 2 nand4 tied (10), 3 self-timed (8), 4 nand2 tied (20),
    //   5 nor2 tied (14), 6 nor4 tied (4), 7 dlygate4sd3 (3), 8 clkdlybuf4s50 (3), 9 einvp (16), 10 xor2 (8),
    //   11 inv_1 + inv_8 load per stage (10; review fix, was a plain 6-stage inv_1 ring), 12 starved nand4 (10),
    //   13 starved nor4 (4), 14 inv_1 (28), 15 spare inv_1 (20)
    // Thermometer pair: inverter ring 0 (or 14) with the nand4 ring 2; supply pair: nand4 ring 2 with nor4 ring 6.
    parameter [16*4-1:0]  RTYPES = {4'd0, 4'd0, 4'd11, 4'd10, 4'd14, 4'd8, 4'd7, 4'd6, 4'd5, 4'd4, 4'd2, 4'd1,
                                    4'd9, 4'd3, 4'd0, 4'd0},
    parameter [16*5-1:0]  RLENS  = {5'd20, 5'd28, 5'd4, 5'd10, 5'd10, 5'd8, 5'd16, 5'd3, 5'd3, 5'd4, 5'd14, 5'd20,
                                    5'd8, 5'd10, 5'd28, 5'd28},
    parameter [16*16-1:0] RPER   = {16'd2500, 16'd3300, 16'd9000, 16'd8000, 16'd4300, 16'd4500, 16'd4100,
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
  localparam [7:0]  ID      = 8'h53;
  localparam [7:0]  VERSION = 8'h30 | PHASE | ((EN_MD != 0) ? 8'h00 : 8'h08);
  localparam        CL      = 63;
  localparam [15:0] RMASK   = (NR >= 16) ? 16'hFFFF : ((16'd1 << NR) - 16'd1);

  wire rst = ~rst_n;

  // ------------------------------------------------------------------ pins
  wire [4:0] raddr    = ui_in[4:0];   // read byte address
  wire [2:0] rbit     = ui_in[7:5];   // bit of the read byte for the raw pin
  wire       cfg_din  = uio_in[0];
  wire       cfg_sh   = uio_in[1];
  wire       gate_pin = uio_in[2];
  wire       leak_we  = uio_in[3];
  wire       lat_arm  = uio_in[4];

  // ------------------------------------------------------------------ configuration chain
  wire [CL-1:0] cfg;
  wire          cfg_out;
  // asynchronously reset chain flops (review fix): heater groups 39-43, chaotic network 54, Galois ring 55,
  // oddities 56-62 (fighting drivers, threshold inverter, coupled rings and their coupling)
  localparam [CL-1:0] CFG_ARST = (63'h7F << 56) | (63'h3 << 54) | (63'h1F << 39);
  sp_chain #(.CL(CL), .ARST(CFG_ARST)) u_chain (.clk(clk), .rst(rst), .shift(cfg_sh), .din(cfg_din), .q(cfg),
      .dout(cfg_out));
  // BYP is also forced while the chain shifts (and during reset): no ring or other loop runs on the random bits
  // passing by, so a reconfiguration is quiet and a zero-delay gate-level simulation stays finite
  wire        byp      = cfg[0] | cfg_sh | rst;
  wire [4:0]  sel_a    = cfg[5:1];
  wire [4:0]  sel_b    = cfg[10:6];
  wire [2:0]  div_a    = cfg[13:11];
  wire [2:0]  div_b    = cfg[16:14];
  wire [1:0]  raw_sel  = cfg[18:17];
  // every enable is also forced off while rst = 1 (review fix), whatever the chain holds
  wire [15:0] ring_en  = cfg[34:19] & RMASK & {16{~rst}};
  wire [3:0]  age_en   = cfg[38:35] & {4{~rst}};
  wire [2:0]  qh_grp   = cfg[41:39] & {3{~rst}};
  wire [1:0]  nh_grp   = cfg[43:42] & {2{~rst}};
  wire        leak_val = cfg[44];
  wire        leak_flp = cfg[45];
  wire        lat_frc  = cfg[46];
  wire        lat_val  = cfg[47];
  wire        dl_en    = cfg[48];
  wire        dl_hi    = cfg[49];
  wire        dl_fall  = cfg[50];
  wire        lw_en    = cfg[51] & ~rst;
  wire [1:0]  ag_mode  = cfg[53:52];
  wire        ch_en    = cfg[54] & ~rst;
  wire        garo_en  = cfg[55] & ~rst;
  // fen, fa, fb, ten, xen, yen, ce; the enables (fen, ten, xen, yen, ce) forced off while rst = 1
  wire [6:0]  odd      = cfg[62:56] & {~rst, ~rst, ~rst, ~rst, 1'b1, 1'b1, ~rst};

  // clk/2 toggles: tog (rising edge) for the aggressors, bsrc (falling edge) as the ring bypass source and the
  // board-clock test source of counters A and B (the clock net itself never enters logic: CTS)
  reg tog, bsrc;
  always @(posedge clk) tog <= rst ? 1'b0 : ~tog;
  always @(negedge clk) bsrc <= rst ? 1'b0 : ~bsrc;
  wire aggr = ag_mode[1] ? (tog ^ ag_mode[0]) : ag_mode[0];

  // ------------------------------------------------------------------ structures
  wire [15:0] osc_r;
  sp_ringset #(.NR(NR), .TYPES(RTYPES), .LENS(RLENS), .PERIODS(RPER)) u_rings (
      .en(ring_en), .byp(byp), .bsrc(bsrc), .osc(osc_r));

  wire [3:0] osc_age;
  generate
    if (EN_AGE) begin : g_age
      sp_ageset #(.N(AGE_N)) u_age (.en(age_en), .byp(byp), .bsrc(bsrc), .osc(osc_age));
    end else begin : g_noage
      assign osc_age = 4'd0;
    end
    if (NQH > 0 && EN_MD != 0) begin : g_qh
      sp_qheats #(.NU(NQH)) u_qheat (.grp(qh_grp));
    end
    if (NNH > 0) begin : g_nh
      sp_nheats #(.NU(NNH)) u_nheat (.grp(nh_grp & {2{~byp}}));  // BYP stops every free-running loop
    end
  endgenerate

  wire [47:0] leak_q;
  sp_leakarr #(.NPV(NLEAK), .DECAY_NS(LEAK_DECAY_NS)) u_leak (
      .clk(clk), .rst(rst), .we(leak_we), .val(leak_val), .flip(leak_flp), .aggr(aggr), .q(leak_q));

  // latches, all from the arm pin so that shifting the chain never disturbs them: arm pin high with LAT_FRC = 0 holds
  // both outputs at 1 (armed) and its falling edge releases; with LAT_FRC = 1 the pin forces Q = LAT_VAL; pin low: hold
  wire [39:0] lat_q;
  generate
    if (EN_LAT) begin : g_lat
      wire rel = ~(lat_arm & ~lat_frc);           // 0 = armed; rises at the falling edge of the arm pin
      wire fs  = ~(lat_arm & lat_frc & lat_val);   // 0 = force Q = 1
      wire fr  = ~(lat_arm & lat_frc & ~lat_val);  // 0 = force Q = 0
      sp_latarr u_lat (.rel(rel), .fs(fs), .fr(fr), .q(lat_q));
    end else begin : g_nolat
      assign lat_q = 40'd0;
    end
  endgenerate

  wire osc_lw, osc_x, osc_y, osc_ch, osc_garo, fight_q, thr_q;
  generate
    if (EN_LW) begin : g_lw
      sp_lwire u_lwire (.en(lw_en), .byp(byp), .bsrc(bsrc), .aggr(aggr), .osc(osc_lw));
    end else begin : g_nolw
      assign osc_lw = 1'b0;
    end
    if (EN_CH) begin : g_ch
      sp_chaos #(.SEED(1)) u_chaos (.en(ch_en & ~byp), .osc(osc_ch));
    end else begin : g_noch
      assign osc_ch = 1'b0;
    end
    if (EN_GARO) begin : g_garo
      sp_garo u_garo (.en(garo_en), .byp(byp), .bsrc(bsrc), .osc(osc_garo));
    end else begin : g_nogaro
      assign osc_garo = 1'b0;
    end
    if (EN_ODD) begin : g_odd
      // fighting drivers and the ring-pair coupling off while rst = 1 (rings and the threshold inverter: byp)
      sp_odd #(.MD(EN_MD)) u_odd (.fen(odd[0]), .fa(odd[1]), .fb(odd[2]), .ten(odd[3] & ~byp), .xen(odd[4]),
                    .yen(odd[5]), .ce(odd[6]), .byp(byp), .bsrc(bsrc), .fight_q(fight_q), .thr_q(thr_q),
                    .oscx(osc_x), .oscy(osc_y));
    end else begin : g_noodd
      assign fight_q = 1'b0;
      assign thr_q   = 1'b0;
      assign osc_x   = 1'b0;
      assign osc_y   = 1'b0;
    end
  endgenerate

  wire [23:0] dl_cap;
  wire        dl_cq, glitch;
  generate
    if (EN_DL) begin : g_dl
      sp_dline u_dl (.clk(clk), .rst(rst), .en(dl_en), .sel_hi(dl_hi), .fall(dl_fall), .cap(dl_cap), .cq(dl_cq),
                     .glitch(glitch));
    end else begin : g_nodl
      assign dl_cap = 24'd0;
      assign dl_cq  = 1'b0;
      assign glitch = 1'b0;
    end
  endgenerate

  // ------------------------------------------------------------------ oscillator multiplexers
  //   0: 0, 1: !bsrc (board clock / 2), 2-17: ring set, 18-21: ageing rings, 22: long-wire victim,
  //   23-24: coupled pair, 25: chaotic network, 26: Galois ring, 27-30: 0,
  //   31: on channel B only, bit-statistics mode (15a): the beat flop samples channel A's source with !bsrc,
  //       counter A counts the beat flop's rising edges, counter B counts the samples that are 1
  wire [31:0] osc_src = {~bsrc & (EN_STAT != 0), 4'd0, osc_garo, osc_ch, osc_y, osc_x, osc_lw, osc_age, osc_r,
                         ~bsrc, 1'b0};
  localparam [31:0] OMASK = {EN_STAT != 0, 4'd0, EN_GARO != 0, EN_CH != 0, {2{EN_ODD != 0}}, EN_LW != 0,
                             {4{EN_AGE != 0}}, RMASK, 2'b10};
  wire mux_a, mux_b;
  sp_omux #(.MASK(OMASK)) u_omux (.src_i(osc_src), .sel_a(sel_a), .sel_b(sel_b), .osc_a(mux_a), .osc_b(mux_b));
  wire stat = (EN_STAT != 0) && (sel_b == 5'd31);

  wire beat_q, beat_p, beat_r;
  wire beat_d = mux_a;   // a named net: the testbench drives a behavioural bit source here
  sp_beat u_beat (.clk(clk), .rst(rst), .d(beat_d), .c(mux_b), .q(beat_q), .qp(beat_p), .qr(beat_r));

  // statistics mode: both counters run on the sample clock (!bsrc); A is enabled on samples that are a 0-to-1
  // transition, B on samples that are 1 (the gate sync then adds a fixed latency of two samples).
  // Review fix: each counter's enable comes from sample flops clocked by the same net as that counter, so a
  // sample can be neither counted twice nor missed through clock skew between the two: counter B and the beat
  // flop share mux_b; counter A gets its own pair of sample flops (sa_q, sa_p) on its clock net osc_a.
  wire osc_a  = stat ? mux_b : mux_a;
  wire osc_b  = mux_b;
  reg  sa_q, sa_p;
  always @(posedge osc_a or posedge rst) begin
    if (rst) begin
      sa_q <= 1'b0;
      sa_p <= 1'b0;
    end else begin
      sa_q <= beat_d;
      sa_p <= sa_q;
    end
  end
  wire gate_a = gate_pin & (~stat | (sa_q & ~sa_p));
  wire gate_b = gate_pin & (~stat | beat_q);

  // ------------------------------------------------------------------ counters (16-bit, free-running, reset to 0)
  wire [15:0] cnt_a, cnt_b, cnt_c;
  wire        cnt_gate_s;
  sp_ripple u_cnta (.osc(osc_a), .rst(rst), .gate(gate_a),   .gs(), .q(cnt_a));
  sp_ripple u_cntb (.osc(osc_b), .rst(rst), .gate(gate_b),   .gs(), .q(cnt_b));
  sp_ripple u_cntc (.osc(clk),   .rst(rst), .gate(gate_pin), .gs(cnt_gate_s), .q(cnt_c));

  // divided raw outputs: bit 4 + sel of A and B (divide by 32 to 4096)
  wire dv_a = cnt_a[4'd4 + {1'b0, div_a}];
  wire dv_b = cnt_b[4'd4 + {1'b0, div_b}];

  // ------------------------------------------------------------------ read multiplexer
  //   0 ID, 1 version, 2 status, 3-4 A, 5-6 B, 7-8 C, 9-11 delay-line taps (raw), 12-17 leaky nodes,
  //   18-22 latches, 23 oddities, 24-31 0.  Counter A and B bytes read 0 while the gate pin is high (their low
  //   bits toggle at the oscillator rate: never onto a pin).
  wire        ab_vis = ~gate_pin;
  wire [7:0]  status = {3'd0, dl_cq, beat_r, glitch, cnt_gate_s, cfg_out};
  wire [255:0] rd_src = {64'd0, 6'd0, thr_q, fight_q, lat_q, leak_q, dl_cap, cnt_c,
                         cnt_b & {16{ab_vis}}, cnt_a & {16{ab_vis}}, status, VERSION, ID};
  localparam [11:0]  LVM   = (NLEAK >= 12) ? 12'hFFF : ((12'd1 << NLEAK) - 12'd1);
  localparam [255:0] RDMASK = {64'd0, 6'd0, EN_ODD != 0, (EN_ODD != 0) && (EN_MD != 0), {40{EN_LAT != 0}}, {4{LVM}}, {24{EN_DL != 0}},
                               48'hFFFF_FFFF_FFFF, 8'h1F, 8'hFF, 8'hFF};
  wire [7:0] rd;
  wire       rd_bit;
  sp_rdmux #(.MASK(RDMASK)) u_rdmux (.src_i(rd_src), .addr(raddr), .bsel(rbit), .byte_o(rd), .bit_o(rd_bit));

  // raw pin: 0 the selected bit of the read byte (node level for the host's own flip timing), 1 beat flop
  // (retimed to clk), 2 glitch flag, 3 low
  wire raw = raw_sel[1] ? (~raw_sel[0] & glitch) : (raw_sel[0] ? beat_r : rd_bit);

  assign uo_out  = rd;
  assign uio_out = {raw, dv_b, dv_a, 5'b00000};
  assign uio_oe  = 8'b1110_0000;
  wire _unused_in = &{1'b0, uio_in[7:5]};
endmodule
