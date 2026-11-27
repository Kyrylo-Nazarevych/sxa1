#!/bin/bash
# Tiny Tapeout precheck of a local build, run inside the LibreLane 3.0.14 image (it has magic and klayout).
#   bash ~/tile-sense-work/scripts/precheck.sh <run-name>
NAME=${1:-p1_d72}
H=~/tile-sense-harden/$NAME
source ~/ttsetup/env.sh
cd $H || exit 1
mkdir -p precheck_in
cp runs/wokwi/final/gds/tt_um_kyrylo_nazarevych_sense.gds precheck_in/
cp runs/wokwi/final/lef/tt_um_kyrylo_nazarevych_sense.lef precheck_in/
cp runs/wokwi/final/pnl/tt_um_kyrylo_nazarevych_sense.pnl.v precheck_in/tt_um_kyrylo_nazarevych_sense.v
cp info.yaml precheck_in/
PDKR=$(readlink -f $PDK_ROOT)
docker run --rm -u $(id -u):$(id -g) -v $HOME:$HOME -v $PDKR:$PDKR -e PDK_ROOT=$PDKR -e PDK=sky130A \
  -e HOME=$HOME -w $H/tt/precheck ghcr.io/librelane/librelane:3.0.14 \
  bash -c "python3 -c 'import yaml, klayout, gdstk' 2>&1; python3 precheck.py --gds $H/precheck_in/tt_um_kyrylo_nazarevych_sense.gds" \
  > precheck.log 2>&1
echo "precheck rc=$?"
grep -E "INFO: |ERROR|FAIL|Traceback|Error" precheck.log | tail -40
