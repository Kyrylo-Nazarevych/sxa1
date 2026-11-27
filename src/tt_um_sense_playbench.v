// tt_um_sense_playbench - Tiny Tapeout top of the sensor playbench (ARCHITECTURE.md, version 3).
// The build phase (section 15) is chosen with the define SP_PHASE (1 read-out skeleton, 2 Class A, 3 A + B,
// 4 A + B + C); default 1.  Every block can also be switched individually through the parameters of sp_core.
//   SP_PROBE : the phase plus every Class C structure (oddities, chaotic network, Galois ring, statistics mode),
//              to try the flow on every unusual cell in one tile
//   SP_NO15A : the phase without the section-15a additions (Galois ring, statistics mode), for area accounting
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
  sp_core #(.PHASE(`SP_PHASE), .EN_ODD(1), .EN_CH(1), .EN_GARO(1), .EN_STAT(1)) u_core (
`elsif SP_NO15A
  sp_core #(.PHASE(`SP_PHASE), .EN_GARO(0), .EN_STAT(0)) u_core (
`else
  sp_core #(.PHASE(`SP_PHASE)) u_core (
`endif
      .ui_in(ui_in), .uo_out(uo_out), .uio_in(uio_in), .uio_out(uio_out), .uio_oe(uio_oe),
      .clk(clk), .rst_n(rst_n));
  wire _unused = ena;
endmodule
