#!/bin/bash
# Synthesis areas: Yosys against the SKY130 HD typical liberty, special cells kept (hand-instantiated, keep).
# Same cell restrictions as the layout flow (src/synth_exclude_small.cells and src/pnr_exclude.cells).
#   bash scripts/synth_area.sh            -> out/synth/p<phase>_{hier,flat}.json, .log ; then the area table
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LIB=$(ls ~/ttsetup/pdk/ciel/sky130/versions/*/sky130A/libs.ref/sky130_fd_sc_hd/lib/sky130_fd_sc_hd__tt_025C_1v80.lib | head -1)
YOSYS=~/oss-cad-suite/bin/yosys
OUT=$ROOT/out/synth
mkdir -p $OUT
DU=""
for c in $(cat $ROOT/src/synth_exclude_small.cells $ROOT/src/pnr_exclude.cells | grep -v '^#' | sort -u); do DU="$DU -dont_use $c"; done
for P in 1 2 3 4; do
  for MODE in hier flat; do
    FL=""; [ $MODE = flat ] && FL="-flatten"
    cat > $OUT/p${P}_${MODE}.ys <<EOF
read_liberty -lib $LIB
read_verilog -DSP_PHASE=$P $ROOT/src/sp_cells.v $ROOT/src/sp_core.v $ROOT/src/tt_um_sense_playbench.v
hierarchy -check -top tt_um_sense_playbench
synth -top tt_um_sense_playbench $FL
dfflibmap -liberty $LIB $DU
abc -liberty $LIB $DU
opt_clean
setundef -zero
hilomap -singleton -hicell sky130_fd_sc_hd__conb_1 HI -locell sky130_fd_sc_hd__conb_1 LO
opt_clean
tee -o $OUT/p${P}_${MODE}.stat stat -liberty $LIB
tee -q -o $OUT/p${P}_${MODE}.json stat -json -liberty $LIB
EOF
    $YOSYS -q -l $OUT/p${P}_${MODE}.log -s $OUT/p${P}_${MODE}.ys > /dev/null 2>&1 || { echo "yosys failed p$P $MODE"; tail -5 $OUT/p${P}_${MODE}.log; }
  done
done
python3 $ROOT/scripts/area_table.py $OUT
