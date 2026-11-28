#!/bin/bash
# Simulation of tt_um_kyrylo_nazarevych_sense with Icarus Verilog and the self-checking Verilog testbench
# test/tb_selfcheck.v (the second, local test; the platform's test is the cocotb test, scripts/cocotb.sh).
#   bash scripts/sim.sh behav <phase>            behavioural stand-ins of the special cells (SP_BEHAV)
#   bash scripts/sim.sh cells <phase>            RTL with the PDK's functional cell models (rings in bypass)
#   bash scripts/sim.sh gl    <phase> <netlist>  powered gate-level netlist (final/pnl), flops start unknown, as in
#                                                the platform's gl_test (since the counters have a reset)
# Output: out/sim_<mode>_p<phase>.log, last line "TB RESULT: ..."
MODE=${1:-behav}
PH=${2:-4}
NET=$3
DEFS=${SIMDEFS:-}        # e.g. SIMDEFS=-DSP_PROBE or -DSP_NO_MULTIDRIVE
TAG=${SIMTAG:-}
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PDKV=$(ls -d ~/ttsetup/pdk/ciel/sky130/versions/*/sky130A/libs.ref/sky130_fd_sc_hd/verilog | head -1)
OUT=$ROOT/out
mkdir -p $OUT
BIN=$OUT/sim_${MODE}_p${PH}${TAG}.vvp
LOG=$OUT/sim_${MODE}_p${PH}${TAG}.log
SRC="$ROOT/src/sp_cells.v $ROOT/src/sp_core.v $ROOT/src/tt_um_kyrylo_nazarevych_sense.v"
TB="-s tb_selfcheck $ROOT/test/tb_selfcheck.v"
case $MODE in
  # -I src: sp_core.v and tb_selfcheck.v include src/sp_secret.vh (v7)
  behav) iverilog -g2012 -o $BIN -I$ROOT/src -DSP_BEHAV -DSP_PHASE=$PH $DEFS $SRC $TB || exit 1 ;;
  cells) iverilog -g2012 -o $BIN -I$ROOT/src -DFUNCTIONAL -DSIM -DUNIT_DELAY=#1 -DSP_PHASE=$PH $DEFS \
           $PDKV/primitives.v $PDKV/sky130_fd_sc_hd.v $SRC $TB || exit 1 ;;
  gl)    iverilog -g2012 -o $BIN -I$ROOT/src -DFUNCTIONAL -DSIM -DUNIT_DELAY=#1 -DUSE_POWER_PINS -DGL -DSP_PHASE=$PH $DEFS \
           $PDKV/primitives.v $PDKV/sky130_fd_sc_hd.v $NET $TB || exit 1 ;;
esac
START=$(date +%s)
( ulimit -v ${MEM_KB:-3000000}; exec timeout -s KILL ${WALL:-1200} vvp -n $BIN ) > $LOG 2>&1
RC=$?; [ $RC -eq 124 -o $RC -eq 137 ] && echo "TB RESULT: FAIL wall-clock limit ${WALL:-1200} s reached (simulation hung)" >> $LOG
echo "$MODE phase $PH: $(grep -E 'TB RESULT' $LOG | tail -1) ($(( $(date +%s) - START )) s)"
grep -E "^FAIL" $LOG | head -20
