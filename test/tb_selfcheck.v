// tb_selfcheck.v - self-checking Verilog testbench of tt_um_kyrylo_nazarevych_sense, architecture version 3, through its pins only (works
// for the behavioural model, for the RTL with the PDK cell models, and for the gate-level netlist).  A second, local test:
// the platform's test is the cocotb test (test/test.py with test/tb.v).  Run: scripts/sim.sh.
//   SP_BEHAV : behavioural stand-ins: adds the tests that need running rings, delays and decaying nodes
//   GL       : gate-level netlist with power pins
//   SP_PHASE : the build phase the DUT was built with (1..4); SP_PROBE: phase plus the Class C structures
// Pin and chain map: docs/REGISTERS.md.  Prints "TB RESULT: PASS n checks" or "TB RESULT: FAIL e of n".
// v6 (ARCHITECTURE.md section 18): no counter C (the counters are A and B), no statistics mode, 64 leaky nodes in the
// new read map, and the GHz counter-limit probe (section 12: its sources in bypass; with SP_BEHAV also running).
// v7 (section 19): rings 14 and 15 removed (codes 16 and 17 count 0), version 0x70 + phase, and section 13: the
// side-channel target (R against S(in ^ K) through its internal register, the one internal check of this testbench;
// the key is included from src/sp_secret.vh and never printed, only counts are), its hold, the pins identical with
// the target on and off, and DL_HOLD.  Compile with -I src.  SP_NAGE: ageing rings of the build (default 2, as the
// top: pair 2/3 removed in v7).
`timescale 1ns / 1ps
`default_nettype none
`ifndef SP_PHASE
`define SP_PHASE 4
`endif
`ifndef SP_NAGE
`define SP_NAGE 2
`endif
`ifndef SP_HOLD
`define SP_HOLD 0
`endif

module tb_selfcheck;
  reg        clk = 1'b0, rst_n = 1'b1, clk_run = 1'b1;
  initial #1 rst_n = 1'b0;               // a reset edge after time 0: the asynchronous resets of the RTL model see it
  reg  [7:0] ui_in = 8'd0, uio_in = 8'd0;
  wire [7:0] uo_out, uio_out, uio_oe;
  always #20 if (clk_run) clk = ~clk;   // 25 MHz board clock

`ifdef USE_POWER_PINS
  supply1 vpwr;
  supply0 vgnd;
  tt_um_kyrylo_nazarevych_sense dut (.VPWR(vpwr), .VGND(vgnd), .ui_in(ui_in), .uo_out(uo_out), .uio_in(uio_in),
                             .uio_out(uio_out), .uio_oe(uio_oe), .ena(1'b1), .clk(clk), .rst_n(rst_n));
`else
  tt_um_kyrylo_nazarevych_sense dut (.ui_in(ui_in), .uo_out(uo_out), .uio_in(uio_in), .uio_out(uio_out), .uio_oe(uio_oe),
                             .ena(1'b1), .clk(clk), .rst_n(rst_n));
`endif

  // ---------------------------------------------------------------- expected configuration of the phase
  localparam PH = `SP_PHASE;
`ifdef SP_PROBE
  localparam PROBE = 1;
`else
  localparam PROBE = 0;
`endif
  localparam E_NR = (PH >= 2) ? 14 : 4;      // v7: rings 14 and 15 removed
  localparam E_NAGE = `SP_NAGE;              // v7: ageing rings built (4, or 2 if the second pair is removed)
  localparam E_HOLD = `SP_HOLD;              // v7: DL_HOLD built (0 in the submitted build)
  localparam E_NLEAK = (PH >= 3) ? 16 : 2;   // v6: 16 per variant
  localparam E_AGE = (PH >= 2), E_DL = (PH >= 2), E_LAT = (PH >= 3), E_LW = (PH >= 3);
  localparam E_C = (PH >= 4) || PROBE;       // chaos, Galois ring, oddities
`ifdef SP_CHAOS_ODD
  localparam E_CO = E_C;                     // chaotic network and oddities (v5 to v7: off unless SP_CHAOS_ODD)
  localparam E_PRB = 0;                      // v6 counter-limit probe: not with SP_CHAOS_ODD (shared chain bits)
  localparam E_TGT = 0;                      // v7 side-channel target and DL_HOLD: likewise
`else
  localparam E_CO = 0;
  localparam E_PRB = (PH >= 2);
  localparam E_TGT = (PH >= 2);
`endif
  // v7: the key of the side-channel target (localparam SP_TGT_KEY), used only to compute R's expected value; never
  // printed
`include "sp_secret.vh"
`ifdef SP_NO_MULTIDRIVE
  localparam E_MD = 0;                       // fallback build: no fighting drivers, no quiet heaters
`else
  localparam E_MD = 1;
`endif

  // chain fields (bit index in the 63-bit configuration word; docs/REGISTERS.md)
  localparam F_BYP = 0, F_SELA = 1, F_SELB = 6, F_DIVA = 11, F_DIVB = 14, F_RAW = 17, F_RING = 19, F_AGE = 35,
             F_QH = 39, F_NH = 42, F_LVAL = 44, F_LFLP = 45, F_LFRC = 46, F_LATV = 47, F_DLEN = 48, F_DLHI = 49,
             F_DLFALL = 50, F_LW = 51, F_AG = 52, F_CH = 54, F_GARO = 55, F_ODD = 56, F_PRB = 56,
             F_AMP = 54, F_TGT = 60, F_HOLD = 61;   // v7
  // read addresses (v6 map) and the first probe source
  localparam R_ID = 0, R_VER = 1, R_ST = 2, R_A = 3, R_B = 5, R_DL = 7, R_LEAK = 10, R_LAT = 18, R_ODD = 23;
  localparam S_PRB = 27;

  integer errors = 0, checks = 0;
  task check(input [8*48-1:0] name, input [31:0] got, input [31:0] exp);
    begin
      checks = checks + 1;
      if (got !== exp) begin
        errors = errors + 1;
        $display("FAIL %0s: got %0h expected %0h (t=%0t)", name, got, exp, $time);
      end
    end
  endtask

  // ---------------------------------------------------------------- host protocol
  reg [62:0] cw;    // configuration word as last shifted in
  reg [62:0] rb;    // configuration word shifted out by the last shift
  task shift_cfg(input [62:0] w);
    integer k;
    begin
      ui_in = R_ST;
      for (k = 62; k >= 0; k = k - 1) begin
        @(posedge clk); #5 uio_in[0] = w[k]; uio_in[1] = 1'b1;
        #10 rb[k] = uo_out[0];
      end
      @(posedge clk); #5 uio_in[1] = 1'b0; uio_in[0] = 1'b0;
      cw = w;
      repeat (2) @(posedge clk);
    end
  endtask
  task rd(input [7:0] a, output [7:0] d);
    begin ui_in = a; #15 d = uo_out; end
  endtask
  task rd16(input [7:0] a, output [15:0] v);
    begin
      ui_in = a;     #15 v[7:0]  = uo_out;
      ui_in = a + 1; #15 v[15:8] = uo_out;
    end
  endtask
  task rdall(output [15:0] a, output [15:0] b);
    begin rd16(R_A, a); rd16(R_B, b); end
  endtask
  // leaky-node write.  Behavioural nodes keep their charge after the write; the PDK cell models have no charge
  // storage (a released node is Z), so with them the write pin stays high until the bytes have been read.
  task leak_write;
    begin
      @(posedge clk); #5 uio_in[3] = 1'b1; repeat (3) @(posedge clk);
`ifdef SP_BEHAV
      #5 uio_in[3] = 1'b0;
`endif
      repeat (2) @(posedge clk);
    end
  endtask
  task arm_pulse;
    begin @(posedge clk); #5 uio_in[4] = 1'b1; repeat (2) @(posedge clk); #5 uio_in[4] = 1'b0; repeat (2) @(posedge clk); end
  endtask
  task gate_cycles(input integer n);
    begin
      @(posedge clk); #10 uio_in[2] = 1'b1;
      repeat (n) @(posedge clk);
      #10 uio_in[2] = 1'b0;
      repeat (8) @(posedge clk);
    end
  endtask
  function [62:0] fld(input [62:0] w, input integer pos, input integer width, input [31:0] v);
    integer k;
    begin
      fld = w;
      for (k = 0; k < width; k = k + 1) fld[pos + k] = v[k];
    end
  endfunction
  function integer rises16(input [15:0] c0, input [15:0] c1, input integer bitn);
    // rising edges of counter bit bitn while the counter went from c0 to c1 (forward, modulo 2^16)
    integer n, k;
    reg [15:0] c;
    begin
      n = 0; c = c0;
      for (k = 0; k < ((c1 - c0) & 16'hFFFF); k = k + 1) begin
        if (!c[bitn] && ((c + 16'd1) >> bitn) & 1) n = n + 1;
        c = c + 16'd1;
      end
      rises16 = n;
    end
  endfunction

  // monitors
  integer div_a_rises = 0, div_b_rises = 0, raw_rises = 0;
  realtime raw_t[0:31];
  always @(posedge uio_out[5]) div_a_rises = div_a_rises + 1;
  always @(posedge uio_out[6]) div_b_rises = div_b_rises + 1;
  always @(posedge uio_out[7]) begin
    if (raw_rises < 32) raw_t[raw_rises] = $realtime;
    raw_rises = raw_rises + 1;
  end
`ifdef SP_BEHAV
  integer osc_a_n = 0, osc_b_n = 0;
  always @(posedge dut.u_core.osc_a) if (uio_in[2]) osc_a_n = osc_a_n + 1;
  always @(posedge dut.u_core.osc_b) if (uio_in[2]) osc_b_n = osc_b_n + 1;
`endif

  // v7 side-channel target: R (inside the generate scope g_tr, so that a depth-1 dump of this module leaves it out)
  // and its expected value; neither is ever printed
  generate
    if (E_TGT) begin : g_tr
      wire [7:0] r;
`ifdef SP_BEHAV
      assign r = dut.u_core.g_tgt.u_tgt.r;
`elsif GL
      assign r = {dut.\u_core.g_tgt.u_tgt.g_r[7].pk_r .Q, dut.\u_core.g_tgt.u_tgt.g_r[6].pk_r .Q,
                  dut.\u_core.g_tgt.u_tgt.g_r[5].pk_r .Q, dut.\u_core.g_tgt.u_tgt.g_r[4].pk_r .Q,
                  dut.\u_core.g_tgt.u_tgt.g_r[3].pk_r .Q, dut.\u_core.g_tgt.u_tgt.g_r[2].pk_r .Q,
                  dut.\u_core.g_tgt.u_tgt.g_r[1].pk_r .Q, dut.\u_core.g_tgt.u_tgt.g_r[0].pk_r .Q};
`else
      assign r = {dut.u_core.g_tgt.u_tgt.g_r[7].pk_r.Q, dut.u_core.g_tgt.u_tgt.g_r[6].pk_r.Q,
                  dut.u_core.g_tgt.u_tgt.g_r[5].pk_r.Q, dut.u_core.g_tgt.u_tgt.g_r[4].pk_r.Q,
                  dut.u_core.g_tgt.u_tgt.g_r[3].pk_r.Q, dut.u_core.g_tgt.u_tgt.g_r[2].pk_r.Q,
                  dut.u_core.g_tgt.u_tgt.g_r[1].pk_r.Q, dut.u_core.g_tgt.u_tgt.g_r[0].pk_r.Q};
`endif
    end else begin : g_tr
      wire [7:0] r = 8'd0;
    end
  endgenerate
  function [3:0] psbox(input [3:0] x);   // PRESENT S-box
    case (x)
      4'h0: psbox = 4'hC;  4'h1: psbox = 4'h5;  4'h2: psbox = 4'h6;  4'h3: psbox = 4'hB;
      4'h4: psbox = 4'h9;  4'h5: psbox = 4'h0;  4'h6: psbox = 4'hA;  4'h7: psbox = 4'hD;
      4'h8: psbox = 4'h3;  4'h9: psbox = 4'hE;  4'hA: psbox = 4'hF;  4'hB: psbox = 4'h8;
      4'hC: psbox = 4'h4;  4'hD: psbox = 4'h7;  4'hE: psbox = 4'h1;  default: psbox = 4'h2;
    endcase
  endfunction
  function [7:0] tgt_exp(input [7:0] x);
    tgt_exp = {psbox(x[7:4] ^ SP_TGT_KEY[7:4]), psbox(x[3:0] ^ SP_TGT_KEY[3:0])};
  endfunction
  // pin samples for the no-leak check (compared with !==, so unknown pins such as floating leaky nodes count too)
  reg [23:0] s_on [0:599];
  reg [23:0] s_off [0:599];
  integer    ns;
  reg        run_on;
  task pin_sample;
    begin
      if (run_on) s_on[ns] = {uo_out, uio_out, uio_oe}; else s_off[ns] = {uo_out, uio_out, uio_oe};
      ns = ns + 1;
    end
  endtask
  task target_run(input on, input [1:0] hold, output integer nchg);
    integer q;
    reg [7:0] rp;
    reg [62:0] tw;
    begin
      @(negedge clk); rst_n = 1'b0; ui_in = 8'd0; uio_in = 8'd0;
      repeat (70) @(posedge clk); #5 rst_n = 1'b1; repeat (3) @(posedge clk);
      tw = fld(63'd0, F_BYP, 1, 1); tw = fld(tw, F_SELA, 5, 1); tw = fld(tw, F_SELB, 5, 1); tw = fld(tw, F_DLEN, 1, 1);
      tw = fld(tw, F_TGT, 1, on); tw = fld(tw, F_AMP, 1, on); tw = fld(tw, F_HOLD, 2, hold);
      shift_cfg(tw);
      ns = 0; run_on = on; nchg = 0; rp = g_tr.r;
      for (q = 0; q < 200; q = q + 1) begin
        @(negedge clk); #3 ui_in = (q * 113 + 29) ^ (q >> 3); uio_in[2] = (q / 23) % 2;
        #4 pin_sample;
        @(posedge clk); #1 pin_sample; #11 pin_sample;
        if (g_tr.r !== rp) nchg = nchg + 1;
        rp = g_tr.r;
      end
      uio_in[2] = 1'b0;
    end
  endtask

  reg [7:0]  r8, b0, b1, b2;
  reg [15:0] a0, bb0, a1, bb1;
  reg [62:0] w;
  integer    c_on, c_off;
  integer    i, k, n, v, nb, cqv, j, e;
  real       per;

  initial begin
`ifdef VCD
    $dumpfile("tb.vcd");
    $dumpvars(1, tb_selfcheck);   // v7: this module's own signals only (the target's R is in g_tr, not dumped)
`endif
    repeat (70) @(posedge clk);          // reset held for 70 cycles: the chain is flushed (63 bits)
    #5 rst_n = 1'b1;
    repeat (3) @(posedge clk);

    // ------------------------------------------------------------ 1. identity and fixed pins
    $display("[%0t ns] section 1", $time / 1000);
    rd(R_ID, r8);  check("ID", r8, 8'h53);
    rd(R_VER, r8); check("VERSION (v7: 0x70 + phase)", r8, 8'h70 | PH | (E_MD ? 8'h00 : 8'h08));
    for (k = 24; k < 32; k = k + 1) begin rd(k, r8); check("unused address reads 0", {k[7:0], r8}, {k[7:0], 8'h00}); end
    check("uio_oe", uio_oe, 8'hE0);
    check("uio_out unused low", uio_out[4:0], 5'h00);
    rd(R_ST, r8); check("status after reset", r8, 8'h00);
    rdall(a0, bb0);                      // counters are cleared by the reset (submission fix)
    check("counter A 0 after reset", a0, 16'h0000);
    check("counter B 0 after reset", bb0, 16'h0000);

    // ------------------------------------------------------------ 2. chain: reset state, shift in, shift out
    $display("[%0t ns] section 2", $time / 1000);
    shift_cfg(63'd0);
    check("chain after reset (shifted out)", rb, 63'd0);
    shift_cfg(63'h5555_5555_5555_5555);
    shift_cfg(63'h2AAA_AAAA_AAAA_AAAB); check("chain read-back 5555", rb, 63'h5555_5555_5555_5555);
    shift_cfg(63'h0123_4567_89AB_CDEF); check("chain read-back 2AAB", rb, 63'h2AAA_AAAA_AAAA_AAAB);
    shift_cfg(63'h7FFF_FFFF_FFFF_FFFF); check("chain read-back 0123", rb, 63'h0123_4567_89AB_CDEF);
    shift_cfg(63'd1);                   check("chain read-back all 1", rb, 63'h7FFF_FFFF_FFFF_FFFF);
    shift_cfg(63'd0);                   check("chain read-back BYP only", rb, 63'd1);

    // ------------------------------------------------------------ 3. counters: board clock on A and B, pin gate
    $display("[%0t ns] section 3", $time / 1000);
    w = fld(63'd0, F_BYP, 1, 1);
    w = fld(w, F_SELA, 5, 1); w = fld(w, F_SELB, 5, 1);     // test source: board clock / 2
    w = fld(w, F_DIVA, 3, 0); w = fld(w, F_DIVB, 3, 1);     // raw A = bit 4 (/32), raw B = bit 5 (/64)
    shift_cfg(w);
    rdall(a0, bb0);
    div_a_rises = 0; div_b_rises = 0;
    @(posedge clk); #10 uio_in[2] = 1'b1;
    repeat (150) @(posedge clk);
    rd(R_A, r8); check("A byte reads 0 while the gate is open", r8, 8'h00);
    rd(R_B + 1, r8); check("B byte reads 0 while the gate is open", r8, 8'h00);
    rd(R_ST, r8); check("status: gate seen by counter A", r8[1], 1'b1);
    repeat (149) @(posedge clk);          // the three reads above took 45 ns: one clock edge passed during them
    #10 uio_in[2] = 1'b0;
    repeat (8) @(posedge clk);
    rdall(a1, bb1);
    check("A = 150 (board clock / 2, gate 300 clocks)", (a1 - a0) & 16'hFFFF, 150);
    check("B = 150 (board clock / 2, gate 300 clocks)", (bb1 - bb0) & 16'hFFFF, 150);
    check("raw A rises (bit 4)", div_a_rises, rises16(a0, a1, 4));
    check("raw B rises (bit 5)", div_b_rises, rises16(bb0, bb1, 5));
    rd(R_ST, r8); check("status: gate closed", r8[1], 1'b0);
    // a second short gate: counters are free-running (cleared only by the pin reset), differences again
    rdall(a0, bb0);
    gate_cycles(37);
    rdall(a1, bb1);
    check("A = 18 or 19 (odd gate on clk/2)", ((a1 - a0) & 16'hFFFF) == 18 || ((a1 - a0) & 16'hFFFF) == 19, 1);
    check("A + B counts equal", (a1 - a0) & 16'hFFFF, (bb1 - bb0) & 16'hFFFF);

    // ------------------------------------------------------------ 4. wrap: counters A and B past 2^16
    $display("[%0t ns] section 4", $time / 1000);
    gate_cycles(70000);                   // to about 35,000 first, so that the next gate wraps them
    rdall(a0, bb0);
    gate_cycles(65500);
    rdall(a1, bb1);
    check("A wrapped (after < before)", a1 < a0, 1);
    check("B wrapped (after < before)", bb1 < bb0, 1);
    check("A = 32750 modulo 65536", (a1 - a0) & 16'hFFFF, 32750);
    check("B = 32750 modulo 65536", (bb1 - bb0) & 16'hFFFF, 32750);
    $display("wrap: A %0d -> %0d", a0, a1);

    // ------------------------------------------------------------ 5. ring bypass: every ring is a path of known count
    $display("[%0t ns] section 5", $time / 1000);
    w = fld(63'd0, F_BYP, 1, 1); w = fld(w, F_RING, 16, 16'hFFFF); w = fld(w, F_AGE, 4, 4'hF);
    w = fld(w, F_LW, 1, 1); w = fld(w, F_GARO, 1, 1);
    if (E_CO) w = fld(w, F_ODD, 7, 7'h30); else w = fld(w, F_PRB, 4, 4'hF);    // coupled X / Y, or the four probes
    for (n = 2; n <= 30; n = n + 1) begin
      // presence of source n and its expected bypass count (chaotic network: no bypass, stopped: 0; probes 27-30:
      // board clock / 2 divided by 16 = 8 in a 256-clock gate, only while enabled)
      if (n < 18) v = (n - 2 < E_NR); else if (n < 22) v = E_AGE && (n - 18 < E_NAGE); else if (n == 22) v = E_LW;
      else if (n < 26) v = E_CO; else if (n == 26) v = E_C; else v = E_PRB;
      if (v || n == 2 + E_NR || n == S_PRB) begin
        w = fld(w, F_SELA, 5, n); w = fld(w, F_SELB, 5, n);
        shift_cfg(w);
        rdall(a0, bb0);
        gate_cycles(256);
        if (n >= S_PRB) repeat (72) @(posedge clk);   // a probe in bypass: one edge per 32 clocks; the counter stops 2 later
        rdall(a1, bb1);
        nb = (!v || n == 25) ? 0 : ((n >= S_PRB) ? 8 : 128);
        check("A source in bypass", {n[7:0], (a1 - a0) & 16'hFFFF}, {n[7:0], nb[15:0]});
        check("B source in bypass", {n[7:0], (bb1 - bb0) & 16'hFFFF}, {n[7:0], nb[15:0]});
      end
    end
    w = fld(63'd0, F_BYP, 1, 1); w = fld(w, F_SELA, 5, 0); w = fld(w, F_SELB, 5, 31);   // empty sources
    shift_cfg(w);
    rdall(a0, bb0); gate_cycles(100); rdall(a1, bb1);
    check("A source 0 counts 0", (a1 - a0) & 16'hFFFF, 0);
    check("B source 31 counts 0", (bb1 - bb0) & 16'hFFFF, 0);

    // ------------------------------------------------------------ 6. leaky nodes: write from the pin, scan read
    $display("[%0t ns] section 6", $time / 1000);
    w = fld(63'd0, F_BYP, 1, 1); w = fld(w, F_LVAL, 1, 1);                       // value 1, write held
    shift_cfg(w);
    leak_write;
    for (v = 0; v < 4; v = v + 1)
      for (k = 0; k < 16; k = k + 1) begin
        n = 16 * v + k;                                   // v6 map: node k of variant v = byte 10 + n / 8, bit n % 8
        ui_in = {n[2:0], 5'(R_LEAK + n / 8)}; #15
        check("leaky node 1 (byte)", {v[3:0], k[7:0], uo_out[n % 8]}, {v[3:0], k[7:0], (k < E_NLEAK) ? 1'b1 : 1'b0});
        check("leaky node 1 (raw pin)", {v[3:0], k[7:0], uio_out[7]}, {v[3:0], k[7:0], (k < E_NLEAK) ? 1'b1 : 1'b0});
      end
    w = fld(w, F_LVAL, 1, 0); shift_cfg(w);
    leak_write;
    for (k = 0; k < 8; k = k + 1) begin rd(R_LEAK + k, r8); check("leaky bytes 0", {k[7:0], r8}, {k[7:0], 8'h00}); end
    #5 uio_in[3] = 1'b0;
`ifdef SP_BEHAV
    // post-write modes: decay time 2 us (variant v: 2 us + 100 ns * v)
    for (v = 0; v < 4; v = v + 1) ;
    dut.u_core.u_leak.g_v[0].u_lk.decay_ns = 2000.0;
    dut.u_core.u_leak.g_v[1].u_lk.decay_ns = 2100.0;
    dut.u_core.u_leak.g_v[2].u_lk.decay_ns = 2200.0;
    dut.u_core.u_leak.g_v[3].u_lk.decay_ns = 2300.0;
    // FLIP = 0: write 1, data held at 1 after the write: never flips
    w = fld(w, F_LVAL, 1, 1); w = fld(w, F_LFLP, 1, 0); shift_cfg(w);
    @(posedge clk); #5 uio_in[3] = 1'b1; repeat (3) @(posedge clk); #5 uio_in[3] = 1'b0;
    repeat (100) @(posedge clk);
    rd(R_LEAK, r8); check("FLIP 0: node holds 1 after 4 us", r8[0], 1'b1);
    // FLIP = 1: write 0, data set to 1 after the write: drifts to 1 after the decay time
    w = fld(w, F_LVAL, 1, 0); w = fld(w, F_LFLP, 1, 1); shift_cfg(w);
    @(posedge clk); #5 uio_in[3] = 1'b1; repeat (3) @(posedge clk); #5 uio_in[3] = 1'b0;
    ui_in = {3'd0, 5'(R_LEAK)}; #15;
    check("FLIP 1: node 0 right after the write", uo_out[0], 1'b0);
    n = 0;
    while (uio_out[7] == 1'b0 && n < 200) begin @(posedge clk); n = n + 1; end
    check("FLIP 1: node flips 2 clocks + 2.0 us after the write (52 +- 1 cycles)", (n >= 51 && n <= 53), 1);
    $display("leaky flip seen on the raw pin after %0d cycles", n);
    repeat (10) @(posedge clk);
    rd(R_LEAK, r8); check("FLIP 1: variant 0 nodes 1", r8[1:0], 2'b11);
    w = fld(w, F_LFLP, 1, 0); shift_cfg(w);
`endif

    // ------------------------------------------------------------ 7. latches: force, hold, release, all from the arm pin
    $display("[%0t ns] section 7", $time / 1000);
    if (E_LAT) begin
      w = fld(63'd0, F_BYP, 1, 1); w = fld(w, F_LFRC, 1, 1); w = fld(w, F_LATV, 1, 0); shift_cfg(w);
      arm_pulse;
      for (k = 0; k < 5; k = k + 1) begin rd(R_LAT + k, r8); check("latches forced 0", {k[7:0], r8}, {k[7:0], 8'h00}); end
      w = fld(w, F_LATV, 1, 1); shift_cfg(w);
      for (k = 0; k < 5; k = k + 1) begin rd(R_LAT + k, r8); check("latches untouched by a chain shift", {k[7:0], r8}, {k[7:0], 8'h00}); end
      arm_pulse;
      for (k = 0; k < 5; k = k + 1) begin rd(R_LAT + k, r8); check("latches forced 1", {k[7:0], r8}, {k[7:0], 8'hFF}); end
      w = fld(w, F_LFRC, 1, 0); w = fld(w, F_LATV, 1, 0); shift_cfg(w);
      rd(R_LAT + 2, r8); check("latches hold 1 after the force and a shift", r8, 8'hFF);
`ifdef SP_BEHAV
      dut.u_core.g_lat.u_lat.u_st.bias_pm = 1000; dut.u_core.g_lat.u_lat.u_os.bias_pm = 0;
      arm_pulse;                          // LAT_FRC = 0: arm (both outputs 1), release on the falling edge
      rd(R_LAT, r8);     check("static latches released, bias 1", r8, 8'hFF);
      rd(R_LAT + 3, r8); check("static latches 24-31 released, bias 1", r8, 8'hFF);
      rd(R_LAT + 4, r8); check("oscillating latches released, bias 0", r8, 8'h00);
      dut.u_core.g_lat.u_lat.u_st.bias_pm = 0; dut.u_core.g_lat.u_lat.u_os.bias_pm = 1000;
      arm_pulse;
      rd(R_LAT + 1, r8); check("static latches released, bias 0", r8, 8'h00);
      rd(R_LAT + 4, r8); check("oscillating latches released, bias 1", r8, 8'hFF);
      rd(R_LAT + 4, r8); ui_in = {3'd5, 5'(R_LAT + 4)}; #15 check("raw pin = oscillating latch 5", uio_out[7], r8[5]);
`endif
    end else begin
      for (k = 0; k < 5; k = k + 1) begin rd(R_LAT + k, r8); check("absent latches read 0", {k[7:0], r8}, {k[7:0], 8'h00}); end
    end

    // ------------------------------------------------------------ 8. oddities (fighting drivers agree = known answer)
    $display("[%0t ns] section 8", $time / 1000);
    if (E_CO && E_MD) begin
      w = fld(63'd0, F_BYP, 1, 1); w = fld(w, F_ODD, 7, 7'b0000_111); shift_cfg(w);
      rd(R_ODD, r8); check("fighting drivers agree 1", r8[0], 1'b1);
      w = fld(w, F_ODD, 7, 7'b0000_001); shift_cfg(w);
      rd(R_ODD, r8); check("fighting drivers agree 0", r8[0], 1'b0);
      check("threshold inverter off reads 1", r8[1], 1'b1);
      shift_cfg(fld(63'd0, F_BYP, 1, 1));
    end

    // ------------------------------------------------------------ 9. delay-line sampler and stream mode
    $display("[%0t ns] section 9", $time / 1000);
    if (E_DL) begin
`ifdef SP_BEHAV
      // behavioural line: pre-delay 1.8 ns per cell, 0.5 ns per tap, 40 ns clock.
      //   tap 18 pre-delay (32.4 ns): taps 0..14 reached; tap 12: all 24 reached; falling edge + tap 12: none
      w = fld(63'd0, F_BYP, 1, 1); w = fld(w, F_DLEN, 1, 1); w = fld(w, F_DLHI, 1, 1); w = fld(w, F_RAW, 2, 2);
      shift_cfg(w);
      repeat (4) @(posedge clk);
      for (k = 0; k < 3; k = k + 1) begin
        @(posedge clk); #5 ui_in = R_ST; #10 cqv = uo_out[4];
        @(posedge clk); @(posedge clk); #5 ui_in = R_DL + k; #10 r8 = uo_out;
        // expected raw byte: reached tap i reads cq ^ ((i+1)&1), an unreached one the opposite
        for (i = 0; i < 8; i = i + 1) b0[i] = ((8 * k + i) <= 14) ? (cqv ^ ((8 * k + i + 1) & 1)) : (~cqv ^ ((8 * k + i + 1) & 1));
        check("raw taps, pre-delay 18", {k[3:0], r8}, {k[3:0], b0});
        @(posedge clk); #15 check("stream: next clock's sample is the inverse", {k[3:0], uo_out}, {k[3:0], ~b0});
      end
      rd(R_ST, r8); check("no glitch (tap 12 reached)", r8[2], 1'b0);
      check("raw pin = glitch flag 0", uio_out[7], 1'b0);
      w = fld(w, F_DLHI, 1, 0); shift_cfg(w); repeat (3) @(posedge clk);
      @(posedge clk); #5 ui_in = R_ST; #10 cqv = uo_out[4];
      @(posedge clk); @(posedge clk); #5 ui_in = R_DL + 2; #10 r8 = uo_out;
      check("raw taps 16-23, pre-delay 12: all reached", r8, cqv ? 8'hAA : 8'h55);
      w = fld(w, F_DLFALL, 1, 1); shift_cfg(w); repeat (3) @(posedge clk);
      @(posedge clk); #5 ui_in = R_ST; #10 cqv = uo_out[4];
      @(posedge clk); @(posedge clk); #5 ui_in = R_DL; #10 r8 = uo_out;
      check("raw taps 0-7, falling edge: none reached", r8, cqv ? 8'h55 : 8'hAA);
      rd(R_ST, r8); check("glitch flag set (tap 12 missed)", r8[2], 1'b1);
      check("raw pin = glitch flag 1", uio_out[7], 1'b1);
      w = fld(w, F_DLEN, 1, 0); shift_cfg(w);
      rd(R_ST, r8); check("glitch flag cleared with the launch off", r8[2], 1'b0);
`else
      // zero/unit-delay cells: only the stream property (every clock a new sample, inverse of the last)
      w = fld(63'd0, F_BYP, 1, 1); w = fld(w, F_DLEN, 1, 1); w = fld(w, F_DLHI, 1, 0); shift_cfg(w);
      repeat (4) @(posedge clk);
      @(posedge clk); #15 ui_in = R_DL; #10 r8 = uo_out;
      @(posedge clk); #25 check("stream: next sample inverse", uo_out, r8 ^ 8'hFF);
      @(posedge clk); #25 check("stream: sample after that", uo_out, r8);
      shift_cfg(fld(63'd0, F_BYP, 1, 1));
`endif
    end else begin
      for (k = 0; k < 3; k = k + 1) begin rd(R_DL + k, r8); check("absent sampler reads 0", r8, 8'h00); end
    end

`ifdef SP_BEHAV
    // ------------------------------------------------------------ 10. counting rings with the board clock stopped
    $display("[%0t ns] section 10", $time / 1000);
    w = fld(63'd0, F_RING, 16, 16'h0003); w = fld(w, F_SELA, 5, 2); w = fld(w, F_SELB, 5, 3);
    shift_cfg(w);
    rdall(a0, bb0);
    repeat (5) @(posedge clk);
    @(negedge clk); clk_run = 1'b0;       // board clock stopped (low)
    osc_a_n = 0; osc_b_n = 0;
    #113 uio_in[2] = 1'b1;
    #1500 ui_in = R_ST;
    #15 check("stopped clock, gate open: status bit 1 (counter A's synchroniser) = 1", uo_out[1], 1'b1);
    #1485 uio_in[2] = 1'b0;
    #200 check("stopped clock, gate closed: status bit 1 = 0", uo_out[1], 1'b0);
    clk_run = 1'b1;
    repeat (10) @(posedge clk);
    rdall(a1, bb1);
    check("A stopped clock = ring edges in the gate", (a1 - a0) & 16'hFFFF, osc_a_n);
    check("B stopped clock = ring edges in the gate", (bb1 - bb0) & 16'hFFFF, osc_b_n);
    $display("stopped clock: A %0d B %0d (ring periods 4.000 / 4.010 ns, gate 3 us)", (a1 - a0) & 16'hFFFF, (bb1 - bb0) & 16'hFFFF);

    // ------------------------------------------------------------ 11. beat flop: two rings 4.000 / 4.010 ns
    $display("[%0t ns] section 11", $time / 1000);
    // beat period 4.000 * 4.010 / 0.010 = 1604 ns; the raw pin carries it retimed to the 40 ns clock
    w = fld(w, F_RAW, 2, 1); shift_cfg(w);
    repeat (40) @(posedge clk);
    raw_rises = 0;
    repeat (300) @(posedge clk);          // 12 us after the 40-cycle settling
    check("beat: 7 or 8 rises in 12 us", (raw_rises == 7 || raw_rises == 8), 1);
    per = (raw_t[raw_rises - 1] - raw_t[1]) / (raw_rises - 2);
    check("beat: mean period 1604 +- 10 ns", (per > 1594.0 && per < 1614.0), 1);
    for (k = 2; k < raw_rises; k = k + 1)
      check("beat: each period 1604 +- 44 ns (sampling at 4 ns, retiming at 40 ns)",
            (raw_t[k] - raw_t[k-1] > 1560.0) && (raw_t[k] - raw_t[k-1] < 1648.0), 1);
    $display("beat: %0d rises, mean period %0.1f ns", raw_rises, per);
    for (k = 0; k < 8; k = k + 1) $display("  raw rise %0d at %0.3f ns", k, raw_t[k]);
    shift_cfg(63'd0);

    // ------------------------------------------------------------ 12a. counter-limit probe running (v6)
    $display("[%0t ns] section 12a", $time / 1000);
    if (E_PRB) begin
      // behavioural ring periods 300, 500, 700, 900 ps, / 16: probe k alone running counts about
      // 16000 ns / (16 * period) in a 400-clock gate on its own code; the other probe codes count 0
      for (k = 0; k < 4; k = k + 1) begin
        e = 16000000 / (16 * (300 + 200 * k));
        for (j = 0; j < 4; j = j + 1) begin
          w = fld(63'd0, F_PRB, 4, 1 << k); w = fld(w, F_SELA, 5, S_PRB + j); w = fld(w, F_SELB, 5, 1);
          shift_cfg(w);
          rdall(a0, bb0); gate_cycles(400); rdall(a1, bb1);
          if (j == k) check("probe running alone: its code counts its ring / 16 (+- 2)",
                            {k[3:0], j[3:0], ((a1 - a0) & 16'hFFFF) >= e - 2 && ((a1 - a0) & 16'hFFFF) <= e + 2},
                            {k[3:0], j[3:0], 1'b1});
          else check("probe running alone: other probe codes count 0", {k[3:0], j[3:0], (a1 - a0) & 16'hFFFF},
                     {k[3:0], j[3:0], 16'd0});
          check("probe running: B on the board clock / 2 exact", (bb1 - bb0) & 16'hFFFF, 200);
        end
      end
      shift_cfg(63'd0);
    end
`endif

    // ------------------------------------------------------------ 12. counter-limit probe in bypass (v6, every level)
    $display("[%0t ns] section 12", $time / 1000);
    // with BYP = 1 a probe passes the board clock / 2 only while its own enable is on: probe k alone enabled, source
    // 27 + k counts 512 / 32 = 16 in a 512-clock gate, the other probe sources 0
    for (k = 0; k < 4; k = k + 1)
      for (j = 0; j < 4; j = j + 2) begin
        w = fld(63'd0, F_BYP, 1, 1); w = fld(w, F_PRB, 4, 1 << k);
        w = fld(w, F_SELA, 5, S_PRB + j); w = fld(w, F_SELB, 5, S_PRB + j + 1);
        shift_cfg(w);
        rdall(a0, bb0); gate_cycles(512); repeat (72) @(posedge clk); rdall(a1, bb1);
        check("probe alone enabled, bypass: A source 27 + j", {k[3:0], j[3:0], (a1 - a0) & 16'hFFFF},
              {k[3:0], j[3:0], (E_PRB && j == k) ? 16'd16 : 16'd0});
        check("probe alone enabled, bypass: B source 28 + j", {k[3:0], j[3:0], (bb1 - bb0) & 16'hFFFF},
              {k[3:0], j[3:0], (E_PRB && j + 1 == k) ? 16'd16 : 16'd0});
      end
    shift_cfg(63'd0);

    // ------------------------------------------------------------ 13. side-channel target and DL_HOLD (v7)
    $display("[%0t ns] section 13", $time / 1000);
    if (E_TGT) begin
      // R = S(in ^ K) after every rising edge, all 256 inputs (only the count of wrong values is printed)
      w = fld(63'd0, F_BYP, 1, 1); w = fld(w, F_TGT, 1, 1); shift_cfg(w);
      n = 0;
      for (k = 0; k < 256; k = k + 1) begin
        @(negedge clk); #5 ui_in = k[7:0] ^ 8'h5A;
        @(posedge clk); #5 if (g_tr.r !== tgt_exp(k[7:0] ^ 8'h5A)) n = n + 1;
      end
      check("target: R wrong after the edge (count of 256)", n, 0);
      // disabled: R holds whatever ui_in does
      shift_cfg(fld(63'd0, F_BYP, 1, 1));
      r8 = g_tr.r; n = 0;
      for (k = 0; k < 64; k = k + 1) begin
        @(negedge clk); #5 ui_in = k * 37; @(posedge clk); #5 if (g_tr.r !== r8) n = n + 1;
      end
      check("target: R changed while disabled (count of 64)", n, 0);
      // no function of R on any pin: the same sequence with the target (and amplifier) on and off, from a reset
      for (j = 0; j < 4; j = j + 2) begin   // DL_HOLD 0 and 2
        target_run(1'b1, j[1:0], c_on);
        target_run(1'b0, j[1:0], c_off);
        n = 0;
        for (k = 0; k < 600; k = k + 1) if (s_on[k] !== s_off[k]) n = n + 1;
        check("target: pin samples differ on / off (of 600)", n, 0);
        check("target: R changed in the run with it on", c_on >= 150, 1);
        check("target: R changed in the run with it off", c_off, 0);
      end
      // DL_HOLD = 2: the read byte is held (the same value for every RADDR within a clock); not built: no effect
      w = fld(63'd0, F_BYP, 1, 1); w = fld(w, F_DLEN, 1, 1); w = fld(w, F_HOLD, 2, 2); shift_cfg(w);
      if (E_HOLD) begin
        @(posedge clk); #2 ui_in = 8'd0; #1 r8 = uo_out; n = 0;
        for (k = 1; k < 32; k = k + 1) begin ui_in = k[7:0]; #1 if (uo_out !== r8) n = n + 1; end
        check("DL_HOLD 2: uo_out depends on RADDR (count of 31)", n, 0);
      end else begin
        rd(R_ID, r8); check("bits 62:61 = 2, no DL_HOLD: identity byte", r8, 8'h53);
      end
      shift_cfg(63'd0);
      rd(R_ID, r8); check("DL_HOLD 0: identity byte again", r8, 8'h53);
    end

    if (errors == 0) $display("TB RESULT: PASS %0d checks (phase %0d%0s)", checks, PH, PROBE ? " probe" : "");
    else $display("TB RESULT: FAIL %0d of %0d checks (phase %0d%0s)", errors, checks, PH, PROBE ? " probe" : "");
    $finish;
  end

  initial begin
    #40_000_000;
    $display("TB RESULT: FAIL timeout");
    $finish;
  end
endmodule