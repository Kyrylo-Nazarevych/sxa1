#!/bin/bash
# Simulation of tt_um_sense_playbench with Icarus Verilog.
#   bash scripts/sim.sh behav <phase>            behavioural stand-ins of the special cells (SP_BEHAV)
#   bash scripts/sim.sh cells <phase>            RTL with the PDK's functional cell models (rings in bypass)
#   bash scripts/sim.sh gl    <phase> <netlist>  gate-level netlist (final/nl, unpowered: with power pins the flop
#                                                primitives go to X at time 0 and the zero start below is lost)
# Output: out/sim_<mode>_p<phase>.log, last line "TB RESULT: ..."
MODE=${1:-behav}
PH=${2:-1}
NET=$3
DEFS=${SIMDEFS:-}        # e.g. SIMDEFS=-DSP_PROBE
TAG=${SIMTAG:-}
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PDKV=$(ls -d ~/ttsetup/pdk/ciel/sky130/versions/*/sky130A/libs.ref/sky130_fd_sc_hd/verilog | head -1)
OUT=$ROOT/out
mkdir -p $OUT
BIN=$OUT/sim_${MODE}_p${PH}${TAG}.vvp
LOG=$OUT/sim_${MODE}_p${PH}${TAG}.log
SRC="$ROOT/src/sp_cells.v $ROOT/src/sp_core.v $ROOT/src/tt_um_sense_playbench.v"
case $MODE in
  behav) iverilog -g2012 -o $BIN -DSP_BEHAV -DSP_PHASE=$PH $DEFS -s tb $SRC $ROOT/test/tb.v || exit 1 ;;
  cells) iverilog -g2012 -o $BIN -DFUNCTIONAL -DSIM -DUNIT_DELAY=#1 -DSP_PHASE=$PH $DEFS -s tb \
           $PDKV/primitives.v $PDKV/sky130_fd_sc_hd.v $SRC $ROOT/test/tb.v || exit 1 ;;
  gl)    # v3: the counters have no reset.  The gate-level simulation starts every edge flop at 0 instead of X (as
         # the RTL's simulation-only initial blocks do): a copy of the PDK primitives with an initial value on the
         # udp_dff$P primitives.
         # (An initial value inside the UDP is not kept by Icarus; the functional flop models' UDP instance is
         # replaced by a behavioural flop with an initial value instead.)
         sed 's/sky130_fd_sc_hd__udp_dff\$P `UNIT_DELAY dff0 (buf_Q *, D, CLK *);/sp_dff_init0 dff0 (buf_Q, D, CLK);/' \
             $PDKV/sky130_fd_sc_hd.v > $OUT/sky130_fd_sc_hd_init0.v
         printf '`timescale 1ns / 1ps\nmodule sp_dff_init0 (output reg Q, input D, input CLK);\n  initial Q = 1%sb0;\n  always @(posedge CLK) Q <= #1 D;\nendmodule\n' "'" > $OUT/sp_dff_init0.v
         grep -c sp_dff_init0 $OUT/sky130_fd_sc_hd_init0.v
         iverilog -g2012 -o $BIN -DFUNCTIONAL -DSIM -DUNIT_DELAY=#1 -DGL -DSP_PHASE=$PH $DEFS -s tb $OUT/sp_dff_init0.v \
           $PDKV/primitives.v $OUT/sky130_fd_sc_hd_init0.v $NET $ROOT/test/tb.v || exit 1 ;;
esac
START=$(date +%s)
timeout 3600 vvp -n $BIN > $LOG 2>&1
echo "$MODE phase $PH: $(grep -E 'TB RESULT' $LOG | tail -1) ($(( $(date +%s) - START )) s)"
grep -E "^FAIL" $LOG | head -20
