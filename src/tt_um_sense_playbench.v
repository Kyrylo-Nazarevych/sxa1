// tt_um_sense_playbench - Tiny Tapeout top of the sensor playbench (ARCHITECTURE.md).
// The build phase (section 12) is chosen with the define SP_PHASE (1 skeleton, 2 Class A, 3 A + B, 4 A + B + C);
// default 1.  Every block can also be switched individually through the parameters of sp_core.
// SP_PROBE adds the oddities and the leakage comparator to the chosen phase (flow trial of every unusual cell).
`timescale 1ns / 1ps
`default_nettype none
`ifndef SP_PHASE
`define SP_PHASE 1
`endif

module tt_um_sense_playbench (
    input  wire [7:0] ui_in,
    output wire [7:0] uo_out,
    input  wire [7:0] uio_in,
    output wire [7:0] uio_out,
    output wire [7:0] uio_oe,
    input  wire       ena,
    input  wire       clk,
    input  wire       rst_n
);
`ifdef SP_PROBE
  // layout probe: the phase plus the oddities (fighting drivers, threshold inverter, coupled rings) and the leakage
  // comparator (64 always-off tri-states), to test the flow on every unusual cell in one tile
  sp_core #(.PHASE(`SP_PHASE), .EN_ODD(1), .EN_LCMP(1)) u_core (
`else
  sp_core #(.PHASE(`SP_PHASE)) u_core (
`endif
      .ui_in(ui_in), .uo_out(uo_out), .uio_in(uio_in), .uio_out(uio_out), .uio_oe(uio_oe),
      .clk(clk), .rst_n(rst_n));
  wire _unused = ena;
endmodule
