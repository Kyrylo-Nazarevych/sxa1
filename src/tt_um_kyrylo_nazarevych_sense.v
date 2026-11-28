// tt_um_kyrylo_nazarevych_sense - Tiny Tapeout top of SXA-1, the Standard-cell Sensor eXploration Array (ARCHITECTURE.md,
// version 3; design version 7, section 19).  Pin and configuration-chain map: docs/REGISTERS.md.
// The build phase (section 15) is chosen with the define SP_PHASE (1 read-out skeleton, 2 Class A, 3 A + B,
// 4 A + B + C); default 4.  Every block can also be switched individually through the parameters of sp_core.
// v5 (lead's decision): the submitted build is phase 4 WITHOUT the chaotic network and the oddities (fighting
// drivers, threshold-biased inverter, coupled ring pair X / Y); the Galois ring stays.
// v6 (owner's decision): counter C and the bit-statistics mode removed, 64 leaky nodes, GHz counter-limit probe.
// v7 (owner's decision): rings 14 and 15 removed; side-channel target (two PRESENT S-boxes into a register R that is
//   never observable, switchable leak amplifier) and DL_HOLD; the key is in src/sp_secret.vh (included by sp_core.v).
//   SP_CHAOS_ODD     : put the chaotic network and the oddities back (v4 build; not submitted).  They use chain bits
//                      54 and 56-62, so this build has neither the counter-limit probe (enables 56-59) nor the
//                      side-channel target (54, 60) and DL_HOLD (61, 62)
//   SP_NO_MULTIDRIVE : fallback build without the nets that have two enabled drivers (in v5 to v7 only the 12 quiet
//                      heaters), for a flow with ERROR_ON_SYNTH_CHECKS = true (src/config_fallback.json); the
//                      version byte then reads 0x7C
//   SP_NO_GARO       : without the Galois ring (area accounting only)
//   SP_NO_PROBE      : without the counter-limit probe (area accounting only)
//   SP_NO_TARGET     : without the side-channel target and DL_HOLD (area accounting only)
//   SP_NAGE=<n>      : number of ageing rings built: 2 (pair 0/1 only, the v7 default: with both pairs the layout
//                      reached 85.1 % utilisation, above the 84 % limit) or 4 (both pairs, as in v6)
//   SP_HOLD=<0|1>    : DL_HOLD (chain bits 62:61, read byte held at a delay-line tap byte) built or not; default 0:
//                      with it the layout reached 84.65 % utilisation, without it 84.44 % (ARCHITECTURE.md section 19)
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
`ifdef SP_NO_MULTIDRIVE
`define SP_MD 0
`else
`define SP_MD 1
`endif
`ifdef SP_CHAOS_ODD
`define SP_CO 1
`else
`define SP_CO 0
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
`ifdef SP_CHAOS_ODD
  localparam PRB = 0;
`elsif SP_NO_PROBE
  localparam PRB = 0;
`else
  localparam PRB = (`SP_PHASE >= 2) ? 1 : 0;
`endif
`ifdef SP_CHAOS_ODD
  localparam TGT = 0;
`elsif SP_NO_TARGET
  localparam TGT = 0;
`else
  localparam TGT = (`SP_PHASE >= 2) ? 1 : 0;
`endif
`ifdef SP_NO_GARO
  localparam GARO = 0;
`else
  localparam GARO = (`SP_PHASE >= 4) ? 1 : 0;
`endif
  sp_core #(.PHASE(`SP_PHASE), .EN_MD(`SP_MD), .EN_CH(`SP_CO), .EN_ODD(`SP_CO), .EN_GARO(GARO), .EN_PRB(PRB),
            .EN_TGT(TGT), .EN_HOLD(`SP_HOLD), .NAGE(`SP_NAGE)) u_core (
      .ui_in(ui_in), .uo_out(uo_out), .uio_in(uio_in), .uio_out(uio_out), .uio_oe(uio_oe),
      .clk(clk), .rst_n(rst_n));
  wire _unused = ena;
endmodule
