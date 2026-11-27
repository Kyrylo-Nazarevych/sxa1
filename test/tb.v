// tb.v - self-checking testbench of tt_um_sense_playbench through its pins only (works for the behavioural model,
// for the RTL with the PDK cell models, and for the gate-level netlist).
//   SP_BEHAV : behavioural stand-ins: adds the tests that need running rings, delays and decaying nodes
//   GL       : gate-level netlist with power pins
//   SP_PHASE : the build phase the DUT was built with (1..4)
// Prints "TB RESULT: PASS n checks" or "TB RESULT: FAIL e of n".
`timescale 1ns / 1ps
`default_nettype none
`ifndef SP_PHASE
`define SP_PHASE 1
`endif

module tb;
  reg        clk = 1'b0, rst_n = 1'b0, clk_run = 1'b1;
  reg  [7:0] ui_in = 8'd0, uio_in = 8'd0;
  wire [7:0] uo_out, uio_out, uio_oe;
  always #20 if (clk_run) clk = ~clk;   // 25 MHz board clock

`ifdef GL
  tt_um_sense_playbench dut (.VPWR(1'b1), .VGND(1'b0), .ui_in(ui_in), .uo_out(uo_out), .uio_in(uio_in),
                             .uio_out(uio_out), .uio_oe(uio_oe), .ena(1'b1), .clk(clk), .rst_n(rst_n));
`else
  tt_um_sense_playbench dut (.ui_in(ui_in), .uo_out(uo_out), .uio_in(uio_in), .uio_out(uio_out), .uio_oe(uio_oe),
                             .ena(1'b1), .clk(clk), .rst_n(rst_n));
`endif

  integer errors = 0, checks = 0;
  integer cyc = 0;
  always @(posedge clk) cyc = cyc + 1;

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
  task strobe(input integer bitn);
    begin
      @(posedge clk); #5 uio_in[bitn] = 1'b1;
      repeat (4) @(posedge clk);
      #5 uio_in[bitn] = 1'b0;
      repeat (4) @(posedge clk);
    end
  endtask
  task wa(input [7:0] a);
    begin ui_in = a; uio_in[1] = 1'b1; strobe(0); end
  endtask
  task wdat(input [7:0] dd);
    begin ui_in = dd; uio_in[1] = 1'b0; strobe(0); end
  endtask
  task wr(input [7:0] a, input [7:0] dd);
    begin wa(a); wdat(dd); end
  endtask
  task rd(input [7:0] a, output [7:0] dd);
    begin wa(a); #5 dd = uo_out; end
  endtask
  task adv;
    strobe(2);
  endtask
  task rd24(input [7:0] a, output [23:0] v);
    begin
      wa(a); #5 v[7:0] = uo_out;
      adv;   #5 v[15:8] = uo_out;
      adv;   #5 v[23:16] = uo_out;
    end
  endtask

  // ---------------------------------------------------------------- expected configuration of the phase
  localparam PH = `SP_PHASE;
  localparam E_NR = (PH >= 2) ? 16 : 4;
  localparam E_NQH = (PH >= 2) ? 12 : 2;
  localparam E_NNH = (PH >= 2) ? 8 : 2;
  localparam E_NLEAK = (PH >= 3) ? 16 : 2;
  `ifdef SP_PROBE
  localparam PROBE = 1;
`else
  localparam PROBE = 0;
`endif
  localparam E_AGE = (PH >= 2), E_DL = (PH >= 2), E_LAT = (PH >= 3), E_LCMP = 0, E_LW = (PH >= 3);
  localparam E_CH = (PH >= 4), E_ODD = (PH >= 4) || PROBE;
  localparam [15:0] RMASK = (E_NR >= 16) ? 16'hFFFF : ((16'd1 << E_NR) - 1);
  localparam [11:0] QMASK = (E_NQH >= 12) ? 12'hFFF : ((12'd1 << E_NQH) - 1);
  localparam [7:0]  NMASK = (E_NNH >= 8) ? 8'hFF : ((8'd1 << E_NNH) - 1);

  function [7:0] rmask(input [7:0] a);
    case (a)
      8'h04, 8'h05, 8'h06: rmask = 8'h1F;
      8'h07, 8'h08, 8'h1A: rmask = 8'hFF;
      8'h0B: rmask = 8'h0F;
      8'h0C: rmask = RMASK[7:0];
      8'h0D: rmask = RMASK[15:8];
      8'h0E: rmask = E_AGE ? 8'h0F : 8'h00;
      8'h0F: rmask = QMASK[7:0];
      8'h10: rmask = {4'd0, QMASK[11:8]};
      8'h11: rmask = NMASK;
      8'h12: rmask = 8'h7F;
      8'h1B: rmask = E_DL ? 8'h03 : 8'h00;
      8'h13: rmask = E_LAT ? 8'h0F : 8'h00;
      8'h14: rmask = E_LCMP ? 8'h7F : 8'h00;
      8'h15: rmask = E_LCMP ? 8'h03 : 8'h00;
      8'h16: rmask = E_LW ? 8'h07 : 8'h00;
      8'h17: rmask = E_DL ? 8'hFF : 8'h00;
      8'h18: rmask = E_CH ? 8'h03 : 8'h00;
      8'h19: rmask = E_ODD ? 8'h7F : 8'h00;
      default: rmask = 8'h00;
    endcase
  endfunction

  // monitors
  integer div_a_rises = 0, div_b_rises = 0;
  always @(posedge uio_out[4]) div_a_rises = div_a_rises + 1;
  always @(posedge uio_out[5]) div_b_rises = div_b_rises + 1;
  integer rise_cyc = 0;                   // clock cycle (value of cyc) at which the raw node pin last rose
  always @(posedge uio_out[6]) rise_cyc = cyc;
`ifdef SP_BEHAV
  reg     win = 1'b0;
  integer osc_a_n = 0, osc_b_n = 0;
  always @(posedge dut.u_core.osc_a) if (win) osc_a_n = osc_a_n + 1;
  always @(posedge dut.u_core.osc_b) if (win) osc_b_n = osc_b_n + 1;
`endif

  reg [7:0]  r8;
  reg [23:0] va, vb, vc, vt;
  integer    i, k, v, n, g_cyc, f_cyc;
  reg [7:0]  pat [0:2];

  initial begin
`ifdef VCD
    $dumpfile("tb.vcd");
    $dumpvars(0, tb);
`endif
    repeat (5) @(posedge clk);
    #5 rst_n = 1'b1;
    repeat (3) @(posedge clk);

    // ------------------------------------------------------------ 1. identity
    rd(8'h00, r8); check("ID", r8, 8'h53);
    rd(8'h01, r8); check("VERSION", r8, 8'h10 | PH);
    rd(8'h30, r8); check("CAPS", r8, {1'b0, E_ODD[0], E_CH[0], E_LW[0], E_LCMP[0], E_LAT[0], E_DL[0], E_AGE[0]});
    rd(8'h31, r8); check("NR", r8, E_NR);
    rd(8'h32, r8); check("NQH", r8, E_NQH);
    rd(8'h33, r8); check("NNH", r8, E_NNH);
    rd(8'h34, r8); check("NLEAK", r8, E_NLEAK);
    rd(8'h0A, r8); check("STATUS after reset", r8, 8'h02);
    check("uio_oe", uio_oe, 8'hF0);
    check("uio_out low nibble", uio_out[3:0], 4'h0);

    // ------------------------------------------------------------ 2. write and read back every configuration bit
    // BYP = 1 first: every ring is opened and every free-running loop is off, so this also runs at gate level.
    wr(8'h02, 8'h08);
    rd(8'h02, r8); check("CTRL BYP", r8, 8'h08);
    wr(8'h02, 8'h0D); rd(8'h02, r8); check("CTRL 0D", r8, 8'h0D);
    wr(8'h02, 8'h08);
    pat[0] = 8'h55; pat[1] = 8'hAA; pat[2] = 8'hFF;
    for (i = 8'h04; i <= 8'h1B; i = i + 1) begin
      if (i != 8'h09 && i != 8'h0A && i != 8'h13) begin
        for (k = 0; k < 3; k = k + 1) begin
          wr(i, pat[k]);
          rd(i, r8);
          check("readback", {i[7:0], r8}, {i[7:0], pat[k] & rmask(i)});
        end
        wr(i, 8'h00);
        rd(i, r8); check("readback 0", {i[7:0], r8}, {i[7:0], 8'h00});
      end
    end
    // latch control: never release from 00 (both outputs high) at gate level: that is a zero-delay oscillation
    rd(8'h13, r8); check("LATCTL reset", r8, E_LAT ? 8'h0F : 8'h00);
    wr(8'h13, 8'h05); rd(8'h13, r8); check("LATCTL 5", r8, 8'h05 & rmask(8'h13));
    wr(8'h13, 8'h0A); rd(8'h13, r8); check("LATCTL A", r8, 8'h0A & rmask(8'h13));
    wr(8'h13, 8'h00); rd(8'h13, r8); check("LATCTL 0", r8, 8'h00);
    wr(8'h13, 8'h05); wr(8'h13, 8'h0F); rd(8'h13, r8); check("LATCTL F", r8, 8'h0F & rmask(8'h13));
    wr(8'h0B, 8'h0F);   // watchdog at its longest for the following tests

    // ------------------------------------------------------------ 3. self-ending gate, test input on A and B
    wr(8'h05, 8'h01); wr(8'h06, 8'h01);   // A and B: test input (board clock / 2)
    wr(8'h04, 8'd10);                     // gate ends when C reaches 2^10
    wr(8'h02, 8'h09);                     // GSRC = self, BYP
    div_a_rises = 0; div_b_rises = 0;
    wr(8'h07, 8'h10);                     // raw A = bit 3 (/16), raw B = bit 4 (/32)
    div_a_rises = 0; div_b_rises = 0;
    wr(8'h03, 8'h02);                     // START (clears the counters)
    rd(8'h0A, r8); check("gate open", r8[1:0], 2'b01);
    check("ready pin low", uio_out[7], 1'b0);
    repeat (1100) @(posedge clk);
    rd(8'h0A, r8); check("gate closed", r8[1:0], 2'b10);
    check("ready pin high", uio_out[7], 1'b1);
    rd24(8'h26, vc); check("C self-ending 2^10", vc, 24'd1024);
    rd24(8'h20, va); check("A test input", va, 24'd512);
    rd24(8'h23, vb); check("B test input", vb, 24'd512);
    check("raw A rises (/16)", div_a_rises, 512 / 16);
    check("raw B rises (/32)", div_b_rises, 512 / 32);

    // ------------------------------------------------------------ 4. ring bypass: every ring is a path of known count
    // (bypass source = board clock / 2: a 2^8-cycle gate gives 128)
    wr(8'h0C, 8'hFF); wr(8'h0D, 8'hFF);
    wr(8'h04, 8'd8);
    for (n = 0; n < E_NR; n = n + 2) begin
      wr(8'h05, 8'd2 + n); wr(8'h06, 8'd3 + n);
      wr(8'h03, 8'h02);
      repeat (300) @(posedge clk);
      rd24(8'h20, va); check("A ring bypass 2^8", {n[7:0], va}, {n[7:0], 24'd128});
      rd24(8'h23, vb); check("B ring bypass 2^8", {n[7:0], vb}, {n[7:0], 24'd128});
    end
    if (E_AGE) begin
      wr(8'h0E, 8'h0F);
      wr(8'h05, 8'd18); wr(8'h06, 8'd21);
      wr(8'h03, 8'h02); repeat (300) @(posedge clk);
      rd24(8'h20, va); check("A ageing ring bypass", va, 24'd128);
      rd24(8'h23, vb); check("B ageing ring bypass", vb, 24'd128);
      wr(8'h0E, 8'h00);
    end
    if (E_LW || E_ODD) begin
      wr(8'h16, 8'h01); wr(8'h19, 8'h70);
      wr(8'h05, E_LW ? 8'd22 : 8'd1); wr(8'h06, E_ODD ? 8'd24 : 8'd1);
      wr(8'h03, 8'h02); repeat (300) @(posedge clk);
      rd24(8'h20, va); check("A long-wire bypass", va, 24'd128);
      rd24(8'h23, vb); check("B coupled ring bypass", vb, 24'd128);
      wr(8'h16, 8'h00); wr(8'h19, 8'h00);
    end
    wr(8'h0C, 8'h00); wr(8'h0D, 8'h00);

    // ------------------------------------------------------------ 5. gate from the pin
    wr(8'h05, 8'h01); wr(8'h06, 8'h01);
    wr(8'h02, 8'h08);                     // GSRC = pin
    wr(8'h03, 8'h01);                     // CLEAR
    @(posedge clk); #10 uio_in[3] = 1'b1;
    repeat (300) @(posedge clk);
    check("ready pin low (pin gate)", uio_out[7], 1'b0);
    #10 uio_in[3] = 1'b0;
    repeat (10) @(posedge clk);
    rd24(8'h26, vc); check("C pin gate 300", vc, 24'd300);
    rd24(8'h20, va); check("A pin gate 300", va, 24'd150);
    rd24(8'h23, vb); check("B pin gate 300", vb, 24'd150);

    // ------------------------------------------------------------ 6. STOP command
    wr(8'h02, 8'h09); wr(8'h04, 8'd20);
    wr(8'h03, 8'h02);
    repeat (50) @(posedge clk);
    wr(8'h03, 8'h04);
    rd(8'h0A, r8); check("gate stopped", r8[0], 1'b0);
    rd24(8'h26, vc);
    repeat (50) @(posedge clk);
    rd24(8'h26, va); check("C still after STOP", va, vc);
    rd24(8'h20, vb); check("A = C/2 after STOP", (2 * vb + 1 >= vc) && (2 * vb <= vc + 1), 1'b1);

    // ------------------------------------------------------------ 7. scan read of nodes and latches
    wr(8'h12, 8'h1F);                     // all leaky nodes written with 1 (write held)
    for (v = 0; v < 4; v = v + 1)
      for (k = 0; k < E_NLEAK; k = k + 1) begin
        wr(8'h08, 16 * v + k); rd(8'h09, r8); check("leak 1", {v[3:0], k[7:0], r8}, {v[3:0], k[7:0], 8'h01});
        check("raw node pin 1", uio_out[6], 1'b1);
      end
    if (E_NLEAK < 16) begin
      wr(8'h08, E_NLEAK); rd(8'h09, r8); check("absent node reads 0", r8, 8'h00);
    end
`ifdef SP_BEHAV
    wr(8'h12, 8'h10);                     // released: behavioural nodes keep their value (no decay set)
    wr(8'h08, 8'h00); rd(8'h09, r8); check("leak held after release", r8, 8'h01);
`endif
    wr(8'h12, 8'h0F);                     // all written with 0
    for (v = 0; v < 4; v = v + 1)
      for (k = 0; k < E_NLEAK; k = k + 1) begin
        wr(8'h08, 16 * v + k); rd(8'h09, r8); check("leak 0", {v[3:0], k[7:0], r8}, {v[3:0], k[7:0], 8'h00});
      end
    wr(8'h12, 8'h00);
    if (E_LAT) begin
      wr(8'h13, 8'h05);                   // force Q = 0
      for (k = 0; k < 64; k = k + 1) begin
        wr(8'h08, 8'h40 + k); rd(8'h09, r8); check("latch 0", {k[7:0], r8}, {k[7:0], 8'h00});
      end
      wr(8'h13, 8'h0A);                   // force Q = 1
      for (k = 0; k < 64; k = k + 1) begin
        wr(8'h08, 8'h40 + k); rd(8'h09, r8); check("latch 1", {k[7:0], r8}, {k[7:0], 8'h01});
      end
      wr(8'h13, 8'h0F);                   // release from a forced state: holds
      wr(8'h08, 8'h45); rd(8'h09, r8); check("latch holds after release", r8, 8'h01);
`ifdef SP_BEHAV
      dut.u_core.g_lat.u_lat.u_st.bias_pm = 1000;
      wr(8'h13, 8'h00); wr(8'h13, 8'h0F);  // arm (both high) and release: bias 1000 -> all 1
      wr(8'h08, 8'h41); rd(8'h09, r8); check("latch release bias 1", r8, 8'h01);
      dut.u_core.g_lat.u_lat.u_st.bias_pm = 0;
      wr(8'h13, 8'h00); wr(8'h13, 8'h0F);
      wr(8'h08, 8'h41); rd(8'h09, r8); check("latch release bias 0", r8, 8'h00);
`endif
    end
    if (E_LCMP) begin
      wr(8'h15, 8'h03); wr(8'h08, 8'h80); rd(8'h09, r8); check("comparator node 1", r8, 8'h01);
      wr(8'h15, 8'h01); rd(8'h09, r8); check("comparator node 0", r8, 8'h00);
`ifdef SP_BEHAV
      dut.u_core.g_lc.u_lcmp.decay_ns = 2000.0;
      wr(8'h14, 8'h7F);                   // 64 drivers pull up
      wr(8'h15, 8'h00);                   // release at 0
      repeat (80) @(posedge clk);
      rd(8'h09, r8); check("comparator pulled up", r8, 8'h01);
      wr(8'h14, 8'h00);
`endif
      wr(8'h15, 8'h00);
    end
    if (E_ODD) begin
      wr(8'h19, 8'h07); wr(8'h08, 8'h81); rd(8'h09, r8); check("fighting drivers agree 1", r8, 8'h01);
      wr(8'h19, 8'h01); rd(8'h09, r8); check("fighting drivers agree 0", r8, 8'h00);
      wr(8'h19, 8'h00);
      wr(8'h08, 8'h82); rd(8'h09, r8); check("threshold inverter off", r8, 8'h01);
    end

    // ------------------------------------------------------------ 8. flip time-stamp (from the pins)
    wr(8'h02, 8'h08);                     // gate from the pin
    wr(8'h12, 8'h01);                     // variant 0 written with 0, held
    wr(8'h08, 8'h00);
    wr(8'h03, 8'h01);                     // CLEAR
    @(posedge clk); #10 uio_in[3] = 1'b1;
    @(posedge clk); #1 g_cyc = cyc;          // e1: C after edge e_k = cyc - g_cyc - 1
    wr(8'h03, 8'h08);                     // ARM
    rd(8'h0A, r8); check("armed", r8[3:2], 2'b10);
    rise_cyc = -1;
`ifdef SP_BEHAV
    dut.u_core.u_leak.g_v[0].u_lk.decay_ns = 3000.0;
    wr(8'h12, 8'h40);                     // release at 0 with FLIP: data input opposite, the node drifts to 1 after 3 us
`else
    wr(8'h12, 8'h11);                     // write 1: the node flips now
`endif
    wait (rise_cyc >= 0);
    f_cyc = rise_cyc + 2;                 // the flip is sampled at the next edge f1 and again at f2
    repeat (5) @(posedge clk);
    #10 uio_in[3] = 1'b0;
    repeat (10) @(posedge clk);
    rd(8'h0A, r8); check("flipped", r8[3:2], 2'b01);
    rd24(8'h29, vt); check("time-stamp", vt, f_cyc - g_cyc - 1);
    $display("time-stamp %0d cycles", vt);
    wr(8'h12, 8'h00);
    wr(8'h03, 8'h10);                     // clear flags
    rd(8'h0A, r8); check("flags cleared", r8[3:2], 2'b00);

    // ------------------------------------------------------------ 9. heater watchdog
    wr(8'h0B, 8'h00);                     // 2^8 = 256 cycles
    wr(8'h0F, 8'hFF); wr(8'h10, 8'hFF); wr(8'h11, 8'hFF);
    repeat (150) @(posedge clk);
    rd(8'h0F, r8); check("heaters on before timeout", r8, QMASK[7:0]);
    rd(8'h11, r8); check("noisy heaters on", r8, NMASK);
    for (k = 0; k < 40; k = k + 1) adv;   // 320 cycles of read-pointer strobes: they do not restart the watchdog
    rd(8'h0F, r8); check("quiet heaters off after timeout", r8, 8'h00);
    rd(8'h10, r8); check("quiet heaters 8-11 off", r8, 8'h00);
    rd(8'h11, r8); check("noisy heaters off after timeout", r8, 8'h00);
    rd(8'h0A, r8); check("watchdog flag", r8[5], 1'b1);
    wr(8'h03, 8'h10);
    rd(8'h0A, r8); check("watchdog flag cleared", r8[5], 1'b0);
    wr(8'h0B, 8'h0F);

    // ------------------------------------------------------------ 10. stream mode
    if (E_DL) begin
      // behavioural line: 24 x 1.3 ns pre-delay + 0.5 ns per tap, 40 ns clock -> taps 0..16 reached
      wr(8'h1B, 8'h01);                   // pre-delay tap 24, rising-edge capture
      wr(8'h17, 8'h80 | 8'd16);           // launch on, trip tap 16
      wr(8'h03, 8'h10);
      for (k = 0; k < 4; k = k + 1) begin
        wr(8'h17, 8'h80 | (k << 5) | 8'd16);
        wr(8'h02, 8'h0A);                 // STREAM (+BYP)
        repeat (4) @(posedge clk); #5
`ifdef SP_BEHAV
        check("stream window", {k[3:0], uo_out}, {k[3:0], (k < 2) ? 8'hFF : (k == 2) ? 8'h01 : 8'h00});
`else
        check("stream window", {k[3:0], uo_out}, {k[3:0], 8'hFF});
`endif
        wr(8'h02, 8'h08);
      end
      rd(8'h0A, r8); check("no glitch at tap 16", r8[4], 1'b0);
`ifdef SP_BEHAV
      rd24(8'h2C, vt); check("code 23:0 (pre 24)", vt, 24'h01FFFF);
      wr(8'h17, 8'h80 | 8'd17);
      rd(8'h0A, r8); check("glitch at tap 17", r8[4], 1'b1);
      wr(8'h1B, 8'h00);                   // pre-delay tap 18: every tap reached
      repeat (3) @(posedge clk);
      rd24(8'h2D, vt); check("code 31:8 (pre 18)", vt, 24'hFFFFFF);
      wr(8'h1B, 8'h03);                   // tap 24, falling-edge capture: 20 ns, nothing reached
      repeat (3) @(posedge clk);
      rd24(8'h2C, vt); check("code 23:0 (falling edge)", vt, 24'h000000);
`else
      wr(8'h1B, 8'h03);                   // falling-edge capture, zero-delay line: everything reached
      repeat (3) @(posedge clk);
      rd24(8'h2C, vt); check("code 23:0 (falling edge)", vt, 24'hFFFFFF);
`endif
      wr(8'h17, 8'h00); wr(8'h1B, 8'h00);
      wr(8'h03, 8'h10);    end else begin
      wr(8'h02, 8'h0A); repeat (2) @(posedge clk); #5 check("stream without sampler", uo_out, 8'hFF);
      wr(8'h02, 8'h08);
    end

`ifdef SP_BEHAV
    // ------------------------------------------------------------ 11. counting rings with the board clock stopped
    wr(8'h02, 8'h00);                     // BYP off, gate from the pin
    wr(8'h0C, 8'h03);                     // reference rings A and B on
    wr(8'h05, 8'd2); wr(8'h06, 8'd3);
    wr(8'h03, 8'h01);
    repeat (5) @(posedge clk);
    @(negedge clk); clk_run = 1'b0;       // board clock stopped (low)
    #113 uio_in[3] = 1'b1; win = 1'b1;
    #3000 uio_in[3] = 1'b0; win = 1'b0;
    #200 clk_run = 1'b1;
    repeat (10) @(posedge clk);
    rd24(8'h20, va); check("A stopped clock", va, osc_a_n);
    rd24(8'h23, vb); check("B stopped clock", vb, osc_b_n);
    rd24(8'h26, vc); check("C stopped clock", vc, 24'd0);
    $display("stopped clock: A %0d B %0d (ring periods 4.000 / 4.010 ns, gate 3 us)", va, vb);
    wr(8'h0C, 8'h00);
`endif

    if (errors == 0) $display("TB RESULT: PASS %0d checks (phase %0d)", checks, PH);
    else $display("TB RESULT: FAIL %0d of %0d checks (phase %0d)", errors, checks, PH);
    $finish;
  end

  initial begin
    #20_000_000;
    $display("TB RESULT: FAIL timeout");
    $finish;
  end
endmodule
