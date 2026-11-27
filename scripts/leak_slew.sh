#!/bin/bash
# Leaky-node driver slews of a finished run at the slow corner (ss, 100 C, 1.60 V, maximum RC), through the flow's own
# OpenSTA in the LibreLane 3.0.14 image (scripts/leak_slew.tcl).  Output: <run>/../leak_slew.txt (collect_v6.sh).
#   bash ~/tile-sense-work/scripts/leak_slew.sh <run-name>
NAME=${1:-v6}
H=~/tile-sense-harden/$NAME
source ~/ttsetup/env.sh
R=$H/runs/wokwi
PDKR=$(readlink -f $PDK_ROOT)
LIB=$(ls $PDKR/ciel/sky130/versions/*/sky130A/libs.ref/sky130_fd_sc_hd/lib/sky130_fd_sc_hd__ss_100C_1v60.lib | head -1)
NL=$(ls $R/final/nl/*.nl.v | head -1)
SPEF=$(ls $R/final/spef/max/*.spef | head -1)
SDC=$(ls $R/final/sdc/*.sdc | head -1)
docker run --rm -u $(id -u):$(id -g) -v $HOME:$HOME -v $PDKR:$PDKR -e LIB=$LIB -e NL=$NL -e SPEF=$SPEF -e SDC=$SDC \
  -e HOME=$HOME ghcr.io/librelane/librelane:3.0.14 \
  bash -c "timeout 600 sta -no_init -exit ~/tile-sense-work/scripts/leak_slew.tcl" > $H/leak_slew.log 2>&1
grep -E "pk_(we|dn)|nets, worst|Error|ERROR" $H/leak_slew.log | tee $H/leak_slew.txt
