// sp_core.v - read-out and block assembly of SXA-1, architecture version 3 (ARCHITECTURE.md
// section 15 and 15a), design version 7 (section 19).  Pin and configuration-chain map: docs/REGISTERS.md.
// Build phases (section 15): 1 read-out + 4 rings + 2 quiet / 2 noisy heater units + 8 leaky nodes + beat flop;
// 2 all Class A (v6: + the GHz counter-limit probe; v7: + the side-channel target); 3 + Class B; 4 + Class C (chaotic
// network, Galois ring, oddities).
// v6 (owner's decision): counter C and the bit-statistics mode removed (the host knows the gate length and counts
// 1s and transitions from the RAW pin); 64 leaky nodes (16 per variant); the GHz counter-limit probe (sp_probe).
// v7 (owner's decision): rings 14 and 15 removed (counter codes 16 and 17 count 0, chain bits 33 and 34 have no
// effect); ageing pair 2/3 removed because the layout with both pairs exceeded 84 % utilisation (codes 20 and 21
// count 0, chain bits 37 and 38 have no effect); a side-channel target for a key-recovery experiment (sp_target: two
// PRESENT S-boxes into an 8-bit register R, R never observable, a switchable leak amplifier; enables on chain bits 60
// and 54); the option DL_HOLD (bits 62:61, EN_HOLD / define SP_HOLD, not in the submitted build) holds the read byte
// at a delay-line tap byte so the host can stream the taps while ui_in carries the target's input.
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
// Two more flops retime it to the board clock for the raw pin and the status byte, so the pin never toggles faster
// than clk / 2 whatever the two rings do.  All flops are cleared asynchronously by rst (their clocks c may not
// run during reset), so the status byte and the raw pin read 0 after reset.  (v6: the previous-sample flop of the
// statistics mode is gone with that mode.)
// ---------------------------------------------------------------------------------------------------------------
module sp_beat (
    input  wire clk,
    input  wire rst,    // asynchronous, active high
    input  wire d,
    input  wire c,
    output reg  qr      // the sample retimed to clk by two flops (review fix: one flop could go metastable on the pin)
);
  reg q, qr1;
  always @(posedge c or posedge rst) begin
    if (rst) q <= 1'b0;
    else q <= d;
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

// ageing rings: pairs 0/1 and 2/3 (stress one, rest its twin); v7: NA = 4 keeps both pairs, NA = 2 only pair 0/1
module sp_ageset #(
    parameter N  = 18,
    parameter NA = 4
) (
    input  wire [3:0] en,
    input  wire       byp,
    input  wire       bsrc,
    output wire [3:0] osc
);
  genvar r;
  generate
    // instance names as in v6 (g_r[r].u_ring)
    for (r = 0; r < NA; r = r + 1) begin : g_r
      sp_ring #(.TYPE(0), .N(N), .PERIOD_PS(4600 + 10 * r)) u_ring (.en(en[r]), .byp(byp), .bsrc(bsrc), .osc(osc[r]));
    end
    for (r = NA; r < 4; r = r + 1) begin : g_off
      assign osc[r] = 1'b0;
    end
  endgenerate
  wire _unused = &{1'b0, en};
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

// leaky nodes: 4 variants x NPV nodes (v6: up to 16), all written together by the write pin;
// q[16*v + k] = node k of variant v (v6; v5: 12 per variant, q[12*v + k])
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
    output wire [63:0] q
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
      if (NPV < 16) begin : g_pad
        assign q[16*v+:16] = {{(16 - NPV){1'b0}}, qv};
      end else begin : g_full
        assign q[16*v+:16] = qv;
      end
    end
  endgenerate
endmodule

// GHz counter-limit probe (v6, section 18): probe k = ring of 3 + 2k inverting stages and a /16 divider
// (sp_probe in sp_cells.v); behavioural periods 300, 500, 700, 900 ps (distinct, so a count identifies the probe)
module sp_probes (
    input  wire [3:0] en,
    input  wire       byp,
    input  wire       bsrc,
    input  wire       rstn,
    output wire [3:0] osc
);
  genvar k;
  generate
    for (k = 0; k < 4; k = k + 1) begin : g_p
      sp_probe #(.N(3 + 2 * k), .ND(4), .PERIOD_PS(300 + 200 * k)) u_p (.en(en[k]), .byp(byp), .bsrc(bsrc),
          .rstn(rstn), .osc(osc[k]));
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
    parameter NR      = (PHASE >= 2) ? 14 : 4,     // rings of the oscillator set (v7: 14, rings 14 and 15 removed)
    parameter EN_AGE  = (PHASE >= 2) ? 1 : 0,      // ageing pairs
    parameter NAGE    = 2,                         // ageing rings built (v7: 2 = pair 0/1 only; 4 = both pairs as in v6)
    parameter EN_DL   = (PHASE >= 2) ? 1 : 0,      // delay-line sampler
    parameter NQH     = (PHASE >= 2) ? 12 : 2,     // quiet heater units
    parameter NNH     = (PHASE >= 2) ? 8 : 2,      // noisy heater units
    parameter NLEAK   = (PHASE >= 3) ? 16 : 2,     // leaky nodes per variant (4 variants; v6: 16, was 12)
    parameter EN_LAT  = (PHASE >= 3) ? 1 : 0,      // latch arrays (32 static + 8 oscillating-release)
    parameter EN_LW   = (PHASE >= 3) ? 1 : 0,      // long-wire pair
    parameter EN_CH   = (PHASE >= 4) ? 1 : 0,      // chaotic network
    parameter EN_GARO = (PHASE >= 4) ? 1 : 0,      // Galois ring oscillator (15a)
    parameter EN_ODD  = (PHASE >= 4) ? 1 : 0,      // oddities
    // v6: GHz counter-limit probe (4 short rings + /16 dividers, sp_probe).  Its enables are chain bits 56-59, the
    // oddities' bits: the two cannot be built together (the top builds no probe with SP_CHAOS_ODD)
    parameter EN_PRB  = (PHASE >= 2) ? 1 : 0,
    // v7: side-channel target (sp_target) and the read-byte hold DL_HOLD.  Enables on chain bits 60 (target) and 54
    // (leak amplifier), DL_HOLD on 62:61: bits of the chaotic network and the oddities, so not with SP_CHAOS_ODD
    parameter EN_TGT  = (PHASE >= 2) ? 1 : 0,
    // v7: DL_HOLD built (with the target only); off in the submitted build (area: section 19)
    parameter EN_HOLD = 0,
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
    //   13 starved nor4 (4), 14 inv_1 (28), 15 spare inv_1 (20); v7: rings 14 and 15 are not built (NR = 14)
    // Thermometer pair: inverter ring 0 with the nand4 ring 2 (rings 0 and 1 are the identical inverter twin);
    // supply pair: nand4 ring 2 with nor4 ring 6.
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
  // v7: 0x70 + phase (v6: 0x60, v5: 0x30), so a host can tell v7 (rings 14 / 15 gone, target, DL_HOLD) from v6
  localparam [7:0]  VERSION = 8'h70 | PHASE | ((EN_MD != 0) ? 8'h00 : 8'h08);
  localparam        CL      = 63;
  localparam [15:0] RMASK   = (NR >= 16) ? 16'hFFFF : ((16'd1 << NR) - 16'd1);
  localparam [3:0]  AMASK   = (EN_AGE == 0) ? 4'h0 : ((NAGE >= 4) ? 4'hF : ((4'd1 << NAGE) - 4'd1));
  // the secret key of the key-recovery experiment (localparam SP_TGT_KEY); its first line says not to open it
  // before that experiment is done.  Used only as the KEY parameter of sp_target.
`include "sp_secret.vh"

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
  // oddities 56-62 (fighting drivers, threshold inverter, coupled rings and their coupling); v6: probe enables 56-59;
  // v7: leak amplifier 54, target 60, DL_HOLD 62:61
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
  wire [3:0]  age_en   = cfg[38:35] & AMASK & {4{~rst}};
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
  // v6: probe k (3 + 2k stages) enable = bit 56 + k
  wire [3:0]  prb_en   = cfg[59:56] & {4{~rst}};
  // fen, fa, fb, ten, xen, yen, ce; the enables (fen, ten, xen, yen, ce) forced off while rst = 1
  wire [6:0]  odd      = cfg[62:56] & {~rst, ~rst, ~rst, ~rst, 1'b1, 1'b1, ~rst};
  // v7 side-channel target: enable bit 60, forced off while rst = 1 and while the chain shifts (R then holds, so a
  // reconfiguration is quiet and R depends only on the inputs given while the target runs); leak amplifier bit 54
  wire        tgt_en   = cfg[60] & ~rst & ~cfg_sh;
  wire        amp_en   = cfg[54] & ~rst;
  // v7 DL_HOLD (bits 62:61; only with EN_HOLD, off in the submitted build): 1, 2, 3 hold the read byte at the
  // delay-line tap bytes 7, 8, 9 whatever RADDR is, so the host can stream the taps while ui_in carries the target's
  // input; not while the chain shifts (read-back)
  wire [1:0]  dl_hold  = cfg[62:61] & {2{(EN_TGT != 0) && (EN_HOLD != 0)}};
  wire [4:0]  raddr_e  = ((dl_hold != 2'd0) && !cfg_sh) ? (5'd6 + {3'd0, dl_hold}) : raddr;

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
      sp_ageset #(.N(AGE_N), .NA(NAGE)) u_age (.en(age_en), .byp(byp), .bsrc(bsrc), .osc(osc_age));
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

  // GHz counter-limit probe (v6): off and its dividers cleared while rst = 1 (enables forced off, bypass forced)
  wire [3:0] osc_prb;
  generate
    if (EN_PRB) begin : g_prb
      sp_probes u_prb (.en(prb_en), .byp(byp), .bsrc(bsrc), .rstn(rst_n), .osc(osc_prb));
    end else begin : g_noprb
      assign osc_prb = 4'd0;
    end
  endgenerate

  // v7 side-channel target: no output port; ui_in is its input (the host's plaintext)
  generate
    if (EN_TGT) begin : g_tgt
      sp_target #(.KEY(SP_TGT_KEY)) u_tgt (.clk(clk), .rstn(rst_n), .en(tgt_en), .amp(amp_en), .din(ui_in));
    end
  endgenerate

  wire [63:0] leak_q;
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
  //   0: 0, 1: !bsrc (board clock / 2), 2-17: ring set (v7: 16, 17 = rings 14, 15 not built: 0), 18-21: ageing
  //   rings, 22: long-wire victim, 23-24: coupled pair, 25: chaotic network, 26: Galois ring, 27-30: probes 0-3
  //   (3, 5, 7, 9 stages, / 16), 31: 0 (v6: the bit-statistics mode that used it on channel B is removed)
  wire [31:0] osc_src = {1'b0, osc_prb, osc_garo, osc_ch, osc_y, osc_x, osc_lw, osc_age, osc_r, ~bsrc, 1'b0};
  localparam [31:0] OMASK = {1'b0, {4{EN_PRB != 0}}, EN_GARO != 0, EN_CH != 0, {2{EN_ODD != 0}}, EN_LW != 0,
                             AMASK, RMASK, 2'b10};
  wire osc_a, osc_b;
  sp_omux #(.MASK(OMASK)) u_omux (.src_i(osc_src), .sel_a(sel_a), .sel_b(sel_b), .osc_a(osc_a), .osc_b(osc_b));

  wire beat_r;
  sp_beat u_beat (.clk(clk), .rst(rst), .d(osc_a), .c(osc_b), .qr(beat_r));

  // ------------------------------------------------------------------ counters (16-bit, free-running, reset to 0)
  // v6: counter C removed (the host knows the gate length); status bit 1 is counter A's synchronised gate
  wire [15:0] cnt_a, cnt_b;
  wire        cnt_a_gs;
  sp_ripple u_cnta (.osc(osc_a), .rst(rst), .gate(gate_pin), .gs(cnt_a_gs), .q(cnt_a));
  sp_ripple u_cntb (.osc(osc_b), .rst(rst), .gate(gate_pin), .gs(),         .q(cnt_b));

  // divided raw outputs: bit 4 + sel of A and B (divide by 32 to 4096)
  wire dv_a = cnt_a[4'd4 + {1'b0, div_a}];
  wire dv_b = cnt_b[4'd4 + {1'b0, div_b}];

  // ------------------------------------------------------------------ read multiplexer
  //   v6: 0 ID, 1 version, 2 status, 3-4 A, 5-6 B, 7-9 delay-line taps (raw), 10-17 leaky nodes (variant v in
  //   bytes 10 + 2v, 11 + 2v), 18-22 latches, 23 oddities, 24-31 0.  Counter A and B bytes read 0 while the gate
  //   pin is high (their low bits toggle at the oscillator rate: never onto a pin).
  //   Status: [0] chain output, [1] the gate as counter A's synchroniser sees it (v6; v5: counter C's), [2] glitch
  //   flag, [3] beat flop (retimed), [4] delay-line launch value of the last capture.
  //   v7: the address is raddr_e (DL_HOLD may hold it at 7, 8 or 9).  Nothing of the side-channel target is a source
  //   of this multiplexer (sp_target has no output).
  wire        ab_vis = ~gate_pin;
  wire [7:0]  status = {3'd0, dl_cq, beat_r, glitch, cnt_a_gs, cfg_out};
  wire [255:0] rd_src = {64'd0, 6'd0, thr_q, fight_q, lat_q, leak_q, dl_cap,
                         cnt_b & {16{ab_vis}}, cnt_a & {16{ab_vis}}, status, VERSION, ID};
  localparam [15:0]  LVM   = (NLEAK >= 16) ? 16'hFFFF : ((16'd1 << NLEAK) - 16'd1);
  localparam [255:0] RDMASK = {64'd0, 6'd0, EN_ODD != 0, (EN_ODD != 0) && (EN_MD != 0), {40{EN_LAT != 0}}, {4{LVM}}, {24{EN_DL != 0}},
                               32'hFFFF_FFFF, 8'h1F, 8'hFF, 8'hFF};
  wire [7:0] rd;
  wire       rd_bit;
  sp_rdmux #(.MASK(RDMASK)) u_rdmux (.src_i(rd_src), .addr(raddr_e), .bsel(rbit), .byte_o(rd), .bit_o(rd_bit));

  // raw pin: 0 the selected bit of the read byte (node level for the host's own flip timing), 1 beat flop
  // (retimed to clk), 2 glitch flag, 3 low
  wire raw = raw_sel[1] ? (~raw_sel[0] & glitch) : (raw_sel[0] ? beat_r : rd_bit);

  assign uo_out  = rd;
  assign uio_out = {raw, dv_b, dv_a, 5'b00000};
  assign uio_oe  = 8'b1110_0000;
  wire _unused_in = &{1'b0, uio_in[7:5]};
endmodule
