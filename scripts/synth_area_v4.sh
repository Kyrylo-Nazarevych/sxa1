#!/bin/bash
# Synthesis areas of the version-4 (submission) design: Yosys against the SKY130 HD typical liberty, special cells kept
# (hand-instantiated, keep).  Same cell restrictions as the layout flow (src/synth_exclude_small.cells and
# src/pnr_exclude.cells).  Variants: phases 1-4, phase 4 without the 15a additions, phase 1 + probe.
#   bash scripts/synth_area_v4.sh   -> out/synth_v4/<variant>_{hier,flat}.{json,stat,log}; then the area table
# Variants: p5 (submitted v5: no chaotic network, no oddities), p5fb (its fallback without quiet heaters), v4full
# (v5 source with SP_CHAOS_ODD = the v4 build), p5nogs (also without Galois ring and statistics mode).
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LIB=$(ls ~/ttsetup/pdk/ciel/sky130/versions/*/sky130A/libs.ref/sky130_fd_sc_hd/lib/sky130_fd_sc_hd__tt_025C_1v80.lib | head -1)
YOSYS=~/oss-cad-suite/bin/yosys
OUT=$ROOT/out/synth_v4
mkdir -p $OUT
DU=""
for c in $(cat $ROOT/src/synth_exclude_small.cells $ROOT/src/pnr_exclude.cells | grep -v '^#' | sort -u); do DU="$DU -dont_use $c"; done
run() {   # variant name, defines
  V=$1; DEFS=$2
  for MODE in hier flat; do
    FL=""; [ $MODE = flat ] && FL="-flatten"
    cat > $OUT/${V}_${MODE}.ys <<EOF
read_liberty -lib $LIB
read_verilog $DEFS $ROOT/src/sp_cells.v $ROOT/src/sp_core.v $ROOT/src/tt_um_kyrylo_nazarevych_sense.v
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
    $YOSYS -q -l $OUT/${V}_${MODE}.log -s $OUT/${V}_${MODE}.ys > /dev/null 2>&1 || { echo "yosys failed $V $MODE"; tail -5 $OUT/${V}_${MODE}.log; }
  done
}
# at most 4 Yosys runs at a time; Class C removal order of the lead: chaotic network and oddities, then Galois ring and
# statistics mode (parameters through chparam on the top's sp_core instance are awkward: defines of sp_core below)
# two Yosys runs at a time (memory rules of the v5 round)
run p5 "-DSP_PHASE=4" &
run p5fb "-DSP_PHASE=4 -DSP_NO_MULTIDRIVE" &
wait
run v4full "-DSP_PHASE=4 -DSP_CHAOS_ODD" &
run p5nogs "-DSP_PHASE=4 -DSP_NO_GARO_STAT" &
wait
python3 $ROOT/scripts/area_table_v4.py $OUT
