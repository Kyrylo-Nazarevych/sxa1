#!/bin/bash
# Synthesis areas of the version-6 design against version 5: Yosys against the SKY130 HD typical liberty, special cells
# kept (hand-instantiated, keep), the same cell restrictions as the layout flow (src/synth_exclude_small.cells and
# src/pnr_exclude.cells).  Hierarchical (per block) and flattened (as the layout flow does).
#   bash scripts/synth_area_v6.sh   -> out/synth_v6/<variant>_{hier,flat}.{json,stat,log}; then results/areas_v6.txt
# Variants: v5 (source of the tag v5-verified, re-synthesised here for a like-for-like comparison), v6 (main build),
# v6fb (fallback without quiet heaters), v6noprb (v6 without the counter-limit probe, area accounting only).
# Two Yosys runs at a time (memory rules of the project), each with a 3 GB memory cap and a wall-clock limit.
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LIB=$(ls ~/ttsetup/pdk/ciel/sky130/versions/*/sky130A/libs.ref/sky130_fd_sc_hd/lib/sky130_fd_sc_hd__tt_025C_1v80.lib | head -1)
YOSYS=~/oss-cad-suite/bin/yosys
OUT=$ROOT/out/synth_v6
mkdir -p $OUT/v5src
# the v5 source from the tag (the Windows repository is the one with the git history; the work copy has none)
GITDIR="/mnt/c/Users/Kyrylo/Desktop/Claude Folder/SXA-1 sensor chip"
for f in sp_cells.v sp_core.v tt_um_kyrylo_nazarevych_sense.v; do
  git -C "$GITDIR" show v5-verified:src/$f | sed 's/\r$//' > $OUT/v5src/$f
done
DU=""
for c in $(cat $ROOT/src/synth_exclude_small.cells $ROOT/src/pnr_exclude.cells | grep -v '^#' | sort -u); do DU="$DU -dont_use $c"; done
run() {   # variant name, source dir, defines
  V=$1; S=$2; DEFS=$3
  for MODE in hier flat; do
    FL=""; [ $MODE = flat ] && FL="-flatten"
    cat > $OUT/${V}_${MODE}.ys <<EOF
read_liberty -lib $LIB
read_verilog $DEFS $S/sp_cells.v $S/sp_core.v $S/tt_um_kyrylo_nazarevych_sense.v
hierarchy -check -top tt_um_kyrylo_nazarevych_sense
synth -top tt_um_kyrylo_nazarevych_sense $FL
dfflibmap -liberty $LIB $DU
abc -liberty $LIB $DU
opt_clean
setundef -zero
hilomap -singleton -hicell sky130_fd_sc_hd__conb_1 HI -locell sky130_fd_sc_hd__conb_1 LO
opt_clean
tee -o $OUT/${V}_${MODE}.stat stat -liberty $LIB
tee -q -o $OUT/${V}_${MODE}.json stat -json -liberty $LIB
EOF
    ( ulimit -v 3000000; timeout -s KILL 1200 $YOSYS -q -l $OUT/${V}_${MODE}.log -s $OUT/${V}_${MODE}.ys > /dev/null 2>&1 ) \
      || { echo "yosys failed $V $MODE"; tail -5 $OUT/${V}_${MODE}.log; }
  done
}
run v5 $OUT/v5src "-DSP_PHASE=4" &
run v6 $ROOT/src "-DSP_PHASE=4" &
wait
run v6fb $ROOT/src "-DSP_PHASE=4 -DSP_NO_MULTIDRIVE" &
run v6noprb $ROOT/src "-DSP_PHASE=4 -DSP_NO_PROBE" &
wait
python3 $ROOT/scripts/area_table_v6.py $OUT
