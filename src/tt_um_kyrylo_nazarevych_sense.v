// tt_um_kyrylo_nazarevych_sense - Tiny Tapeout top of the sensor playbench "tile-sense" (ARCHITECTURE.md,
// version 3).  Pin and configuration-chain map: docs/REGISTERS.md.
// The build phase (section 15) is chosen with the define SP_PHASE (1 read-out skeleton, 2 Class A, 3 A + B,
// 4 A + B + C); default 4, the full design that is submitted.  Every block can also be switched individually
// through the parameters of sp_core.
//   SP_NO_MULTIDRIVE : fallback build without the nets that have two enabled drivers (quiet heaters, fighting
//                      drivers, coupling of the ring pair), for a flow with ERROR_ON_SYNTH_CHECKS = true
//                      (src/config_fallback.json); the version byte then reads 0x38 + phase
//   SP_PROBE         : the phase plus every Class C structure (oddities, chaotic network, Galois ring, statistics
//                      mode), to try the flow on every unusual cell in one tile
//   SP_NO15A         : the phase without the section-15a additions (Galois ring, statistics mode), for area
//                      accounting
`timescale 1ns / 1ps
`default_nettype none
`ifndef SP_PHASE
`define SP_PHASE 4
`endif
`ifdef SP_NO_MULTIDRIVE
`define SP_MD 0
`else
`define SP_MD 1
`endif

module tt_um_kyrylo_nazarevych_sense (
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
  sp_core #(.PHASE(`SP_PHASE), .EN_MD(`SP_MD), .EN_ODD(1), .EN_CH(1), .EN_GARO(1), .EN_STAT(1)) u_core (
`elsif SP_NOC1
  // area fallback 1 (lead's order): without the chaotic network and the oddities
  sp_core #(.PHASE(`SP_PHASE), .EN_MD(`SP_MD), .EN_CH(0), .EN_ODD(0)) u_core (
`elsif SP_NOC
  // area fallback 2: also without the Galois ring and the statistics mode
  sp_core #(.PHASE(`SP_PHASE), .EN_MD(`SP_MD), .EN_CH(0), .EN_ODD(0), .EN_GARO(0), .EN_STAT(0)) u_core (
`elsif SP_NO15A
  sp_core #(.PHASE(`SP_PHASE), .EN_MD(`SP_MD), .EN_GARO(0), .EN_STAT(0)) u_core (
`else
  sp_core #(.PHASE(`SP_PHASE), .EN_MD(`SP_MD)) u_core (
`endif
      .ui_in(ui_in), .uo_out(uo_out), .uio_in(uio_in), .uio_out(uio_out), .uio_oe(uio_oe),
      .clk(clk), .rst_n(rst_n));
  wire _unused = ena;
endmodule
